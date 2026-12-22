#!/usr/bin/env python3
"""Render a vertical (1080x1920) bar chart race with the voice lines from make_voice.py.

Usage: render_race.py videos/001-biggest-economies.json
Needs data/<indicator>.json and data/countries.json (World Bank API), out/<slug>/voice/ and ffmpeg.
Writes out/<slug>/<slug>.mp4.

Timing: voice lines play one after another with GAP seconds between them. A line with a "year"
starts when the race reaches that year; the race speed between those anchors is linear.
"""
import json
import os
import subprocess
import sys

import numpy as np
import soundfile as sf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

W, H, FPS = 1080, 1920, 30
LEAD, GAP, TAIL = 0.8, 0.35, 1.8
SMOOTH = 0.3  # how fast bars move to a new rank each frame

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


def money(v):
    return f"${v / 1e12:.1f}T" if v >= 1e12 else f"${v / 1e9:,.0f}B"


def timeline(cfg, durations):
    """Start time of each line, and (time, year) anchors for the race."""
    starts, t = [], LEAD
    anchors = []
    for line, d in zip(cfg["lines"], durations):
        starts.append(t)
        if line["year"] is not None:
            anchors.append((t, line["year"]))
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


def main():
    cfg = json.load(open(sys.argv[1]))
    slug, n = cfg["slug"], cfg["top_n"]
    voice = f"out/{slug}/voice"
    meta = json.load(open(f"{voice}/lines.json"))
    rate, durations = meta["rate"], meta["durations"]
    starts, anchors, total = timeline(cfg, durations)
    names, values = load(cfg["indicator"])

    # audio track: every line placed at its start time
    audio = np.zeros(int(total * rate) + rate, dtype=np.float32)
    for i, s in enumerate(starts):
        clip, _ = sf.read(f"{voice}/{i:02d}.wav", dtype="float32")
        a = int(s * rate)
        audio[a:a + len(clip)] += clip
    sf.write(f"out/{slug}/audio.wav", audio, rate)

    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=BG)
    ax = fig.add_axes([0.07, 0.345, 0.86, 0.385], facecolor=BG)
    color_of, pos, xmax = {}, {}, None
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
        cur = {c: v for c in values if (v := value_at(values[c], y)) is not None}
        order = sorted(cur, key=lambda c: -cur[c])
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
                ax.text(xmax * 0.012, p, names[c], va="center", ha="left", fontsize=30, weight="bold", color=BG)
                ax.text(v + xmax * 0.012, p, money(v), va="center", ha="left", fontsize=28, weight="semibold",
                        color=TEXT)
            else:  # short bar: name and value both after it
                ax.text(v + xmax * 0.012, p, f"{names[c]}  {money(v)}", va="center", ha="left", fontsize=28,
                        weight="semibold", color=TEXT)

        fig.texts.clear()
        head, _, years = cfg["title"].partition(",")
        fig.text(0.07, 0.95, wrap(head, 24), fontsize=56, weight="bold", color=TEXT, va="top", linespacing=1.15)
        fig.text(0.07, 0.848, years.strip(), fontsize=40, weight="semibold", color=MUTED, va="top")
        fig.text(0.07, 0.812, cfg["subtitle"], fontsize=26, color=MUTED, va="top")
        fig.text(0.07, 0.785, wrap(cfg["source"], 78), fontsize=17, color=MUTED, va="top", linespacing=1.4)
        fig.text(0.93, 0.35, f"{int(y)}", fontsize=150, weight="bold", color=TEXT, alpha=0.22,
                 ha="right", va="bottom")
        for i, s in enumerate(starts):
            if s <= t < s + durations[i] + GAP:
                fig.text(0.5, 0.325, wrap(cfg["lines"][i]["text"], 34), fontsize=36, weight="semibold",
                         color=TEXT, ha="center", va="top", linespacing=1.35)

        fig.canvas.draw()
        ff.stdin.write(fig.canvas.buffer_rgba().tobytes())
        if f % (FPS * 5) == 0:
            print(f"{t:5.1f}s / {total:.1f}s  year {y:.1f}", flush=True)
    ff.stdin.close()
    ff.wait()
    print(f"wrote {video} ({total:.1f}s)")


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
