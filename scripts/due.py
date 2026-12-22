#!/usr/bin/env python3
"""Print the configs to upload now, one path per line, earliest publish_at first.

A config is due when its publish_at is less than WINDOW away (or already past) and its slug is not
in state/uploaded.txt. Configs without publish_at are never picked: they are drafts.

Usage: due.py [hours]   (default 40)
"""
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

UPLOADED_FILE = "state/uploaded.txt"


def main():
    window = timedelta(hours=float(sys.argv[1]) if len(sys.argv) > 1 else 40)
    done = set()
    if os.path.exists(UPLOADED_FILE):
        with open(UPLOADED_FILE) as f:
            done = {line.split()[0] for line in f if line.strip()}
    now = datetime.now(timezone.utc)
    due = []
    for path in sorted(glob.glob("videos/*.json")):
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        when = cfg.get("publish_at")
        if not when or cfg["slug"] in done:
            continue
        at = datetime.fromisoformat(when.replace("Z", "+00:00"))
        if at - now <= window:
            due.append((at, path))
    for _, path in sorted(due):
        print(path)


if __name__ == "__main__":
    main()
