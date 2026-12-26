#!/usr/bin/env python3
"""Render a bar chart race with the voice lines from make_voice.py.

Usage: render_race.py videos/001-biggest-economies.json [--subtitles-only]
Needs data/<indicator>.json and data/countries.json (World Bank API), out/<slug>/voice/ and ffmpeg.
Writes out/<slug>/<slug>.mp4.

Config keys used here: "format" short (1080x1920, the default) or long (1920x1080); "unit" usd
(the default), usd_small, people, percent, years, count, tons, mt_co2 (data in million tonnes), km2,
density or decimal (one decimal place, for rates such as children per woman); optional "min_population" to leave out countries
below that population in a year (needs data/SP.POP.TOTL.json, which fetch_data.py then downloads);
optional "region" (a World Bank region name, e.g. "Sub-Saharan Africa") or "countries" (ISO3 codes)
to show only those countries; optional "exclude" (ISO3 codes) to leave countries out; optional
"drop" ([ISO3, year] pairs) to remove single data points that are not what they claim to be.

Chapters: a config with "segments" (a list of partial configs) renders each segment as its own race,
with every key it does not set taken from the top level, and joins them into one video. Each segment
needs at least title, subtitle, indicator, first_year, last_year, source and lines. The chapter start
times go to out/<slug>/chapters.txt, which upload_youtube.py puts in place of "{chapters}".
Every video also gets out/<slug>/<slug>.srt, its voice lines timed to the video, which
scripts/extras.py uploads as English subtitles; --subtitles-only writes just that file (needs the
voice from make_voice.py, renders nothing). A long video also gets out/<slug>/<slug>_thumb.jpg (1280x720), which upload_youtube.py sets as the
custom thumbnail: the YouTube title's headline and years, and the first chapter's top bars.

Music: when music/ holds .mp3 tracks (YouTube Audio Library, kept in a private repo that the publish
workflow checks out there, since the licence forbids sharing the files), each race gets one track,
picked from its slug, looped if short, MUSIC_DB below the voice and faded in and out. With no
music/ the video is rendered with the voice only.

Timing: voice lines play one after another with GAP seconds between them. A line with a "year"
starts when the race reaches that year; the race speed between those anchors is linear. The first
line's year is held until it and any undated lines right after it end, so the opening describes
what is on screen.
"""
import glob
import json
import os
import re
import subprocess
import sys
import zlib

import numpy as np
import soundfile as sf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

FPS = 30
LAYOUTS = {
    # axes box, bar label size, title/years/subtitle/source (x, y, size), year label, caption (y, width, size)
    "short": dict(size=(1080, 1920), axes=[0.07, 0.345, 0.86, 0.385], label=30, value=28,
                  title=(0.07, 0.95, 56, 24), years=(0.07, 0.848, 40), subtitle=(0.07, 0.812, 26),
                  source=(0.07, 0.785, 17, 78), year=(0.93, 0.35, 150), caption=(0.5, 0.325, 36, 34),
                  caption_va="top", caption_lines=5),
    "long": dict(size=(1920, 1080), axes=[0.05, 0.17, 0.74, 0.57], label=21, value=20,
                 title=(0.05, 0.94, 40, 60), years=(0.05, 0.878, 28), subtitle=(0.05, 0.838, 20),
                 source=(0.05, 0.806, 13, 150), year=(0.95, 0.17, 120), caption=(0.5, 0.02, 26, 78),
                 caption_va="bottom", caption_lines=3),
}
LEAD, GAP, TAIL = 0.8, 0.35, 1.8
SMOOTH = 0.3  # how fast bars move to a new rank each frame
TIE = 0.002  # neighbours closer than this share of their own value count as tied
MUSIC_DB, MUSIC_FADE = -20, (1.5, 3.0)  # music level against the voice (dB of RMS); fade in, fade out

BG = "#101216"
TEXT = "#f2f1ec"
MUTED = "#9a9890"
GRID = "#262a31"
COLORS = {
    "USA": "#4e79a7", "CHN": "#e15759", "JPN": "#f28e8c", "DEU": "#76b7b2", "GBR": "#59a14f",
    "FRA": "#8cd17d", "IND": "#f1a340", "ITA": "#b6992d", "CAN": "#d37295", "RUS": "#a0cbe8",
    "BRA": "#edc948", "KOR": "#b07aa1", "AUS": "#ff9da7", "ESP": "#9d7660", "MEX": "#86bcb6",
}
FALLBACK = ["#79706e", "#bab0ac", "#d4a6c8", "#fabfd2", "#d7b5a6", "#9ecae9", "#c6d5a1"]
SHORT = {
    "Russian Federation": "Russia", "Korea, Rep.": "South Korea", "Iran, Islamic Rep.": "Iran",
    "Egypt, Arab Rep.": "Egypt", "Turkiye": "Turkey", "Venezuela, RB": "Venezuela",
    "Hong Kong SAR, China": "Hong Kong", "Viet Nam": "Vietnam", "Slovak Republic": "Slovakia",
    "Congo, Dem. Rep.": "DR Congo", "Congo, Rep.": "Congo", "Yemen, Rep.": "Yemen",
    "Syrian Arab Republic": "Syria", "Lao PDR": "Laos",
    "Korea, Dem. People's Rep.": "North Korea", "Kyrgyz Republic": "Kyrgyzstan", "Gambia, The": "Gambia",
    "Cote d'Ivoire": "Ivory Coast", "Czechia": "Czech Republic", "United Arab Emirates": "UAE",
    "Somalia, Fed. Rep.": "Somalia", "Bahamas, The": "Bahamas", "Micronesia, Fed. Sts.": "Micronesia",
    "Macao SAR, China": "Macao", "St. Martin (French part)": "St. Martin", "Puerto Rico (US)": "Puerto Rico",
    "Sint Maarten (Dutch part)": "Sint Maarten", "Virgin Islands (U.S.)": "US Virgin Islands",
    "St. Vincent and the Grenadines": "St. Vincent", "Central African Republic": "Central African Rep.",
    "Brunei Darussalam": "Brunei",
}

for f in os.listdir("fonts"):
    if f.endswith(".ttf"):
        font_manager.fontManager.addfont(f"fonts/{f}")
plt.rcParams["font.family"] = "Inter"


def load(indicator):
    countries = json.load(open("data/countries.json"))[1]
    names = {c["id"]: SHORT.get(c["name"], c["name"]) for c in countries if c["region"]["value"] != "Aggregates"}
    values = {}
    for r in json.load(open(f"data/{indicator}.json"))[1]:
        if r["countryiso3code"] in names and r["value"] is not None:
            values.setdefault(r["countryiso3code"], {})[int(r["date"])] = r["value"]
    return names, values


def fmt(v, unit):
    if unit == "usd":
        return f"${v / 1e12:.1f}T" if v >= 1e12 else f"${v / 1e9:,.0f}B" if v >= 1e9 else f"${v / 1e6:,.0f}M"
    if unit == "usd_small":
        return f"${v:,.0f}"
    if unit == "people":
        return f"{v / 1e9:.2f}B" if v >= 1e9 else f"{v / 1e6:,.0f}M" if v >= 1e6 else f"{v / 1e3:,.0f}K"
    if unit == "percent":
        return f"{v:.0f}%"
    if unit == "years":
        return f"{v:.1f}"
    if unit == "count":
        return (f"{v / 1e9:.2f}B" if v >= 1e9 else f"{v / 1e6:,.0f}M" if v >= 1e7 else f"{v / 1e6:.1f}M" if v >= 1e6
                else f"{v / 1e3:,.0f}K" if v >= 1e3 else f"{v:,.0f}")
    if unit == "tons":
        return f"{v / 1e6:,.0f}M t" if v >= 1e6 else f"{v / 1e3:,.0f}K t"
    if unit == "mt_co2":
        return f"{v / 1e3:.1f}B t" if v >= 1e3 else f"{v:,.0f}M t"
    if unit == "km2":
        return f"{v / 1e6:.2f}M km²" if v >= 1e6 else f"{v / 1e3:,.0f}K km²"
    if unit == "density":
        return f"{v:,.0f}/km²"
    if unit == "decimal":  # small rates: children per woman, tonnes of CO2 per person (the subtitle says which)
        return f"{v:.1f}"
    raise SystemExit(f"unknown unit {unit!r}")


def keep_countries(cfg, values):
    """values limited to the config's region or country list, minus its exclude list."""
    values = {c: v for c, v in values.items() if c not in set(cfg.get("exclude", []))}
    for c, y in cfg.get("drop", []):  # single bad data points, e.g. a Soviet total filed under Russia
        values.get(c, {}).pop(y, None)
    if cfg.get("countries"):
        keep = set(cfg["countries"])
    elif cfg.get("region"):
        regions = {c["id"]: c["region"]["value"].strip() for c in json.load(open("data/countries.json"))[1]}
        keep = {c for c, r in regions.items() if r == cfg["region"]}
        if not keep:
            raise SystemExit(f"no countries in region {cfg['region']!r}")
    else:
        return values
    return {c: v for c, v in values.items() if c in keep}


def population_filter(cfg):
    """Year -> set of countries big enough to show, or None when the config sets no minimum."""
    if not cfg.get("min_population"):
        return None
    _, pop = load("SP.POP.TOTL")
    keep = {}
    for c, series in pop.items():
        for y, v in series.items():
            if v >= cfg["min_population"]:
                keep.setdefault(y, set()).add(c)
    return keep


def timeline(cfg, durations):
    """Start time of each line, and (time, year) anchors for the race."""
    starts, t = [], LEAD
    anchors = []
    opening = True  # the first line and any undated lines right after it describe the starting year
    for i, (line, d) in enumerate(zip(cfg["lines"], durations)):
        starts.append(t)
        if line["year"] is not None and i > 0:
            opening = False
        if line["year"] is not None:
            anchors.append((t, line["year"]))
        if opening:  # hold the starting year until the opening lines end
            anchors.append((t + d, cfg["lines"][0]["year"]))
        t += d + GAP
    return starts, anchors, t - GAP + TAIL


def year_at(t, anchors):
    ts, ys = zip(*anchors)
    return float(np.interp(t, ts, ys))


def value_at(series, y):
    y0 = int(np.floor(y))
    a, b = series.get(y0), series.get(y0 + 1)
    if a is None or b is None:
        return a
    return a + (b - a) * (y - y0)


def parts(cfg):
    """The races a config renders: itself, or one merged config per segment."""
    if not cfg.get("segments"):
        return [cfg]
    base = {k: v for k, v in cfg.items() if k not in ("segments", "youtube", "publish_at")}
    return [{**base, **seg, "slug": f"{cfg['slug']}-c{i + 1}"} for i, seg in enumerate(cfg["segments"])]


def main():
    cfg = json.load(open(sys.argv[1]))
    races = parts(cfg)
    if "--subtitles-only" in sys.argv:
        subtitles(cfg, races)
        return
    for race in races:
        render(race)
    subtitles(cfg, races)
    if len(races) > 1:
        os.makedirs(f"out/{cfg['slug']}", exist_ok=True)
        listing = f"out/{cfg['slug']}/parts.txt"
        with open(listing, "w") as f:
            f.writelines(f"file '../{r['slug']}/{r['slug']}.mp4'\n" for r in races)
        video = f"out/{cfg['slug']}/{cfg['slug']}.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", listing,
                        "-c", "copy", video], check=True)
        # chapter start times for the YouTube description ("{chapters}" in it is replaced on upload)
        t, rows = 0.0, []
        for r in races:
            rows.append(f"{int(t // 60)}:{int(t % 60):02d} {r['title'].partition(',')[0]}")
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                  f"out/{r['slug']}/{r['slug']}.mp4"], capture_output=True, text=True, check=True)
            t += float(out.stdout)
        with open(f"out/{cfg['slug']}/chapters.txt", "w") as f:
            f.write("\n".join(rows) + "\n")
        print(f"wrote {video} ({len(races)} chapters)")
    if cfg.get("format") == "long":
        thumbnail(cfg, races)


def subtitles(cfg, races):
    """out/<slug>/<slug>.srt: each voice line from its start to its end, chapters placed one after
    another at the length render() gives them (whole frames)."""
    rows, offset = [], 0.0
    stamp = lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{int(t * 1000 % 1000):03d}"
    for race in races:
        durations = json.load(open(f"out/{race['slug']}/voice/lines.json"))["durations"]
        starts, _, total = timeline(race, durations)
        for line, s, d in zip(race["lines"], starts, durations):
            rows.append(f"{len(rows) + 1}\n{stamp(offset + s)} --> {stamp(offset + s + d)}\n{line['text']}\n")
        offset += int(total * FPS) / FPS
    os.makedirs(f"out/{cfg['slug']}", exist_ok=True)
    path = f"out/{cfg['slug']}/{cfg['slug']}.srt"
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(rows))
    print(f"wrote {path}")


def music(slug, voice, rate):
    """A music bed as long as the voice track, MUSIC_DB below the voice, or silence without music/."""
    tracks = sorted(glob.glob("music/*.mp3"))
    if not tracks:
        print("no music/ tracks: rendering with the voice only")
        return np.zeros_like(voice)
    track = tracks[zlib.crc32(slug.encode()) % len(tracks)]
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", track, "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    bed = np.resize(np.frombuffer(raw, dtype=np.float32), len(voice))  # loops a short track
    rms = lambda x: np.sqrt(np.mean(x ** 2))
    bed = bed * (rms(voice[np.abs(voice) > 0.01]) / rms(bed) * 10 ** (MUSIC_DB / 20))
    fade_in, fade_out = (int(t * rate) for t in MUSIC_FADE)
    bed[:fade_in] *= np.linspace(0, 1, fade_in)
    bed[-fade_out:] *= np.linspace(1, 0, fade_out)
    print(f"music: {os.path.basename(track)}")
    return bed


def render(cfg):
    slug, n = cfg["slug"], cfg["top_n"]
    voice = f"out/{slug}/voice"
    meta = json.load(open(f"{voice}/lines.json"))
    rate, durations = meta["rate"], meta["durations"]
    starts, anchors, total = timeline(cfg, durations)
    names, values = load(cfg["indicator"])
    values = keep_countries(cfg, values)
    unit, big = cfg.get("unit", "usd"), population_filter(cfg)
    L = LAYOUTS[cfg.get("format", "short")]
    W, H = L["size"]

    # audio track: every line placed at its start time
    audio = np.zeros(int(total * rate) + rate, dtype=np.float32)
    for i, s in enumerate(starts):
        clip, _ = sf.read(f"{voice}/{i:02d}.wav", dtype="float32")
        a = int(s * rate)
        audio[a:a + len(clip)] += clip
    audio += music(slug, audio, rate)
    sf.write(f"out/{slug}/audio.wav", audio, rate)

    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=BG)
    ax = fig.add_axes(L["axes"], facecolor=BG)
    color_of, pos, xmax, prev_rank = {}, {}, None, {}
    video = f"out/{slug}/{slug}.mp4"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", f"out/{slug}/audio.wav", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-crf", "18", "-preset", "medium", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-shortest", video],
        stdin=subprocess.PIPE)

    frames = int(total * FPS)
    for f in range(frames):
        t = f / FPS
        y = min(max(year_at(t, anchors), cfg["first_year"]), cfg["last_year"])
        cur = {c: v for c in values if (v := value_at(values[c], y)) is not None
               and (big is None or c in big.get(int(y), ()))}
        # neighbours whose values differ by less than TIE of their own size keep their previous order,
        # so near-equal values do not flicker; any real gap, however small next to the leader, shows
        order = sorted(cur, key=lambda c: -cur[c])
        for i in range(len(order) - 1):
            a, b = order[i], order[i + 1]
            if prev_rank.get(b, n + 1) < prev_rank.get(a, n + 1) and cur[a] <= cur[b] * (1 + TIE):
                order[i], order[i + 1] = b, a
        prev_rank = {c: i for i, c in enumerate(order)}
        target = {c: i for i, c in enumerate(order[: n + 1])}
        for c in list(pos):
            if c not in target:
                pos[c] += (n + 1.5 - pos[c]) * SMOOTH
                if pos[c] > n + 1:
                    del pos[c]
        for c, r in target.items():
            pos[c] = pos.get(c, n + 1.0) + (r - pos.get(c, n + 1.0)) * SMOOTH
        top = cur[order[0]] * 1.18
        xmax = top if xmax is None else xmax + (top - xmax) * 0.12

        ax.clear()
        ax.set_facecolor(BG)
        ax.set_xlim(0, xmax)
        ax.set_ylim(n - 0.4, -0.6)
        ax.axis("off")
        for c, p in pos.items():
            if c not in cur or p > n - 0.5:
                continue
            col = color_of.setdefault(c, COLORS.get(c, FALLBACK[len(color_of) % len(FALLBACK)]))
            v = cur[c]
            ax.barh(p, v, height=0.78, color=col)
            if v > xmax * 0.38:  # name inside the bar, value after it
                ax.text(xmax * 0.012, p, names[c], va="center", ha="left", fontsize=L["label"], weight="bold",
                        color=BG)
                ax.text(v + xmax * 0.012, p, fmt(v, unit), va="center", ha="left", fontsize=L["value"],
                        weight="semibold", color=TEXT)
            else:  # short bar: name and value both after it
                ax.text(v + xmax * 0.012, p, f"{names[c]}  {fmt(v, unit)}", va="center", ha="left",
                        fontsize=L["value"], weight="semibold", color=TEXT)

        fig.texts.clear()
        header(fig, cfg, L, H)
        # the year sits behind the bars so it never covers a label
        ax.text(0.995, 0.01, f"{int(y)}", transform=ax.transAxes, fontsize=L["year"][2], weight="bold",
                color=TEXT, alpha=0.22, ha="right", va="bottom", zorder=0)
        cy, cs, cw = L["caption"][1], L["caption"][2], L["caption"][3]
        for i, s in enumerate(starts):
            if s <= t < s + durations[i] + GAP:
                # long videos anchor the caption's bottom edge so a longer line grows upward, never off screen
                fig.text(L["caption"][0], cy, wrap(cfg["lines"][i]["text"], cw), fontsize=cs, weight="semibold",
                         color=TEXT, ha="center", va=L["caption_va"], linespacing=1.35)

        fig.canvas.draw()
        ff.stdin.write(fig.canvas.buffer_rgba().tobytes())
        if f % (FPS * 5) == 0:
            print(f"{t:5.1f}s / {total:.1f}s  year {y:.1f}", flush=True)
    ff.stdin.close()
    ff.wait()
    print(f"wrote {video} ({total:.1f}s)")


def thumbnail(cfg, races):
    """out/<slug>/<slug>_thumb.jpg: the headline (YouTube title before ":" or the first ",", years
    removed) shrunk until it fits beside the bars, the years every chapter spans, and the first
    chapter's top five bars in its last year. A country named in the headline (a country video's
    focus) always gets a bar; in "<region> vs <region>" both regions get at least two."""
    title, race = cfg["youtube"]["title"], races[0]
    head = re.split(r"[:,]", title)[0]
    head = re.sub(r"\s*(in the World|by Country)?\s*(\d{4} to \d{4}|Since \d{4})?\s*$", "", head).strip()
    years = f"{min(r['first_year'] for r in races)} to {max(r['last_year'] for r in races)}"
    names, values = load(race["indicator"])
    values = keep_countries(race, values)
    big, y = population_filter(race), race["last_year"]
    cur = {c: v[y] for c, v in values.items() if y in v and v[y] and (big is None or c in big.get(y, ()))}
    ranked = sorted(cur, key=lambda c: -cur[c])
    top = ranked[:5]
    named = [c for c in cur if names[c] in head and c not in top]
    if named:
        top = top[:4] + named[:1]
    sides = [side_members(s) for s in head.split(" vs ")] if " vs " in head and "Peers" not in head else []
    for side in sides:
        missing = [c for c in ranked if c in side and c not in top][:max(0, 2 - sum(c in side for c in top))]
        for c in missing:
            other = [t for t in top if t not in side]
            top.remove(other[-1])
            top.append(c)
    top.sort(key=lambda c: -cur[c])
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor=BG)
    renderer = fig.canvas.get_renderer()
    for size, width in ((66, 14), (58, 16), (50, 18), (44, 20)):
        text = "\n".join(wrap(part, width) for part in head.replace(" vs ", "\nvs ").split("\n"))
        t = fig.text(0.055, 0.86, text, fontsize=size, weight="bold", color=TEXT, va="top",
                     linespacing=1.05)
        box = t.get_window_extent(renderer)
        if box.width <= 0.46 * 1280 and box.height <= 0.62 * 720:
            break
        t.remove()
    fig.text(0.055, 0.12, years, fontsize=30, weight="semibold", color=MUTED, va="bottom")
    ax = fig.add_axes([0.56, 0.14, 0.4, 0.72], facecolor=BG)
    ax.axis("off")
    xmax = cur[top[0]] * 1.02
    ax.set_xlim(0, xmax)
    ax.set_ylim(len(top) - 0.4, -0.6)
    for i, c in enumerate(top):
        ax.barh(i, cur[c], height=0.74, color=COLORS.get(c, FALLBACK[i % len(FALLBACK)]))
        inside = cur[c] > xmax * 0.45
        x = xmax * 0.03 if inside else cur[c] + xmax * 0.03
        ax.text(x, i - 0.08, names[c], va="center", ha="left", fontsize=22, weight="bold",
                color=BG if inside else TEXT)
        ax.text(x, i + 0.24, fmt(cur[c], race.get("unit", "usd")), va="center", ha="left", fontsize=15,
                weight="semibold", color=BG if inside else MUTED)
    os.makedirs(f"out/{cfg['slug']}", exist_ok=True)
    path = f"out/{cfg['slug']}/{cfg['slug']}_thumb.jpg"
    fig.savefig(path, dpi=100, facecolor=BG, pil_kwargs={"quality": 90})
    plt.close(fig)
    print(f"wrote {path}")


def side_members(name):
    """ISO3 codes of a region named in a "<region> vs <region>" headline, from docs/scopes.json."""
    plan = json.load(open("docs/content-plan.json"))
    key = {v.removeprefix("the "): k for k, v in plan["scope_names"].items()}.get(name.strip().removeprefix("The "))
    scope = json.load(open("docs/scopes.json")).get(key, {})
    if "region" in scope:
        return {c["id"] for c in json.load(open("data/countries.json"))[1] if c["region"]["value"].strip() == scope["region"]}
    return set(scope.get("countries", []))


def header(fig, cfg, L, H):
    """Title, years, subtitle and source stacked from the top, each placed under the one before, so
    a long title pushes the rest down instead of overlapping it. Fails when the stack would reach
    the chart, so an overlong title is caught at render time, not by a viewer."""
    head, _, years = cfg["title"].partition(",")
    x, y, size, width = L["title"]
    parts = [(wrap(head, width), size, "bold", TEXT, 1.15),
             (years.strip(), L["years"][2], "semibold", MUTED, 1.15),
             (cfg["subtitle"], L["subtitle"][2], "normal", MUTED, 1.15),
             (wrap(cfg["source"], L["source"][3]), L["source"][2], "normal", MUTED, 1.4)]
    for text, size, weight, color, spacing in parts:
        if not text:
            continue
        fig.text(x, y, text, fontsize=size, weight=weight, color=color, va="top", linespacing=spacing)
        lines = text.count("\n") + 1
        y -= (size * 100 / 72) * (1 + (lines - 1) * spacing * 1.2 + 0.35) / H
    chart_top = L["axes"][1] + L["axes"][3]
    if y < chart_top:
        raise SystemExit(f"header reaches the chart ({y:.3f} < {chart_top:.3f}): shorten the title, subtitle "
                         "or source")


def wrap(text, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return "\n".join(lines + [cur])


if __name__ == "__main__":
    main()
