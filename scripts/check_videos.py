#!/usr/bin/env python3
"""Check every video config before it is queued: required keys, header fits above the chart,
voice line years inside the data range and in order, no two videos in the same publish slot, and
the estimated speech length (from word counts, so no voice has to be generated to size a script).

Usage: check_videos.py [videos/*.json ...]   (default: all of videos/)
Exits 1 when any config fails.
"""
import glob
import json
import os
import re
import sys

import matplotlib.pyplot as plt

import render_race as R

SEC_PER_WORD, SEC_PER_LINE = 0.422, 0.042  # fitted on 1,784 Kokoro af_heart lines; about 3 s error per Short
SHORT_TARGET, SHORT_MAX = 52, 62  # estimated seconds: aim at or under 52 (warning above), refuse only above 62
LONG_MIN, LONG_MAX = 400, 720  # estimates for long videos run about 5% low; these only catch scripts far off


def speech_estimate(races):
    """Estimated seconds of speech, from word counts, so scripts can be sized without running the voice."""
    return sum(SEC_PER_WORD * len(l["text"].split()) + SEC_PER_LINE for r in races for l in r["lines"])


REQUIRED = ["slug", "title", "subtitle", "indicator", "first_year", "last_year", "top_n", "source", "voice",
            "lines", "youtube"]


def check(path, slots):
    top = json.load(open(path, encoding="utf-8"))
    errors = []
    if not path.endswith(f"{top.get('slug')}.json"):
        errors.append("file name does not match slug")
    for c in R.parts(top):
        errors += [f"{c['slug']}: {e}" if top.get("segments") else e for e in check_race(c)]
    est = speech_estimate(R.parts(top))
    if top.get("format", "short") == "short" and est > SHORT_MAX:
        errors.append(f"estimated speech {est:.0f} s is over {SHORT_MAX} s: shorten the lines")
    elif top.get("format", "short") == "short" and est > SHORT_TARGET:
        print(f"note {path}: estimated speech {est:.0f} s, above the {SHORT_TARGET} s target")
    if top.get("format") == "long" and not LONG_MIN <= est <= LONG_MAX:
        errors.append(f"estimated speech {est:.0f} s is outside {LONG_MIN} to {LONG_MAX} s")
    yt = top.get("youtube") or {}
    if not yt.get("title") or len(yt["title"]) > 100:
        errors.append("youtube.title missing or over 100 characters")
    if re.search(r"\bTS\d+\b", yt.get("description", "")):
        errors.append("description has TS placeholders: use {chapters} for chapter times")
    if top.get("segments") and not re.search(r"\{chapters\}|\n0:00 ", yt.get("description", "")):
        errors.append("long video description needs {chapters} (or real times starting at 0:00)")
    if "—" in json.dumps(top, ensure_ascii=False):
        errors.append("contains an em dash")
    i18n = os.path.join(os.path.dirname(path), "i18n", os.path.basename(path))
    if os.path.exists(i18n):  # Arabic and Spanish title and summary, used by scripts/extras.py
        tr = json.load(open(i18n, encoding="utf-8"))
        for lang in ("ar", "es"):
            t = tr.get(lang) or {}
            if not t.get("title") or not t.get("summary"):
                errors.append(f"i18n {lang}: title and summary are both needed")
            elif len(t["title"]) > 100 or any(c in t["title"] + t["summary"] for c in "<>—"):
                errors.append(f"i18n {lang}: title over 100 characters, or an em dash or < > in it")
    if top.get("publish_at"):
        if top["publish_at"] in slots:
            errors.append(f"publish_at {top['publish_at']} also used by {slots[top['publish_at']]}")
        slots[top["publish_at"]] = top["slug"]
    return errors


def check_race(c):
    errors = [f"missing {k}" for k in REQUIRED if k not in c and k != "youtube"]
    if errors:
        return errors
    if "," not in c["title"]:
        errors.append("title needs ', <years>' after the name")
    L = R.LAYOUTS[c.get("format", "short")]
    fig = plt.figure(figsize=(L["size"][0] / 100, L["size"][1] / 100), dpi=100)
    try:
        R.header(fig, c, L, L["size"][1])
    except SystemExit as e:
        errors.append(str(e))
    plt.close(fig)
    width, most = L["caption"][3], L["caption_lines"]
    for line in c["lines"]:
        rows = R.wrap(line["text"], width).count("\n") + 1
        if rows > most:
            errors.append(f"caption wraps to {rows} rows (most {most}): split or shorten \"{line['text'][:40]}...\"")
    years = [line["year"] for line in c["lines"] if line["year"] is not None]
    if not years or years[0] != c["first_year"]:
        errors.append("the first voice line must be anchored to first_year")
    if years != sorted(years) or len(set(years)) != len(years):
        errors.append("voice line years must go up")
    if years and not c["first_year"] <= years[-1] <= c["last_year"]:
        errors.append("a voice line year is outside first_year to last_year")
    return errors


def main():
    paths = sys.argv[1:] or sorted(glob.glob("videos/*.json"))
    slots, bad = {}, 0
    for p in paths:
        errs = check(p, slots)
        if errs:
            bad += 1
            print(f"FAIL {p}: " + "; ".join(errs))
    print(f"{len(paths) - bad} of {len(paths)} configs pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
