#!/usr/bin/env python3
"""Check every video config before it is queued: required keys, header fits above the chart,
voice line years inside the data range and in order, no two videos in the same publish slot.

Usage: check_videos.py [videos/*.json ...]   (default: all of videos/)
Exits 1 when any config fails.
"""
import glob
import json
import sys

import matplotlib.pyplot as plt

import render_race as R

REQUIRED = ["slug", "title", "subtitle", "indicator", "first_year", "last_year", "top_n", "source", "voice",
            "lines", "youtube"]


def check(path, slots):
    c = json.load(open(path, encoding="utf-8"))
    errors = [f"missing {k}" for k in REQUIRED if k not in c]
    if errors:
        return errors
    if not path.endswith(f"{c['slug']}.json"):
        errors.append("file name does not match slug")
    if "," not in c["title"]:
        errors.append("title needs ', <years>' after the name")
    L = R.LAYOUTS[c.get("format", "short")]
    fig = plt.figure(figsize=(L["size"][0] / 100, L["size"][1] / 100), dpi=100)
    try:
        R.header(fig, c, L, L["size"][1])
    except SystemExit as e:
        errors.append(str(e))
    plt.close(fig)
    years = [line["year"] for line in c["lines"] if line["year"] is not None]
    if not years or years[0] != c["first_year"]:
        errors.append("the first voice line must be anchored to first_year")
    if years != sorted(years) or len(set(years)) != len(years):
        errors.append("voice line years must go up")
    if years and not c["first_year"] <= years[-1] <= c["last_year"]:
        errors.append("a voice line year is outside first_year to last_year")
    yt = c["youtube"]
    if not yt.get("title") or len(yt["title"]) > 100:
        errors.append("youtube.title missing or over 100 characters")
    if "—" in json.dumps(c, ensure_ascii=False):
        errors.append("contains an em dash")
    if c.get("publish_at"):
        if c["publish_at"] in slots:
            errors.append(f"publish_at {c['publish_at']} also used by {slots[c['publish_at']]}")
        slots[c["publish_at"]] = c["slug"]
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
