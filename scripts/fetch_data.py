#!/usr/bin/env python3
"""Download the World Bank data a video config needs into data/.

Usage: fetch_data.py videos/001-biggest-economies.json
Writes data/<indicator>.json and data/countries.json (World Bank API v2, free, no key), for every
indicator the config or its segments use. Always the full 1960 to 2026 range, so two videos (or two
chapters) using the same indicator never overwrite each other's years.
"""
import json
import os
import sys
import urllib.request

API = "https://api.worldbank.org/v2"


def get(url, path):
    with urllib.request.urlopen(url, timeout=120) as r:
        body = json.load(r)
    if not isinstance(body, list) or len(body) < 2 or body[0].get("pages") != 1:
        raise SystemExit(f"unexpected answer from {url}: {str(body)[:300]}")
    json.dump(body, open(path, "w"))
    print(f"{path}: {len(body[1])} rows")


YEARS = "1960:2026"


def main():
    cfg = json.load(open(sys.argv[1]))
    os.makedirs("data", exist_ok=True)
    races = cfg.get("segments") or [cfg]
    indicators = {r.get("indicator", cfg.get("indicator")) for r in races}
    if any(r.get("min_population", cfg.get("min_population")) for r in races):
        indicators.add("SP.POP.TOTL")
    for ind in sorted(indicators):
        get(f"{API}/country/all/indicator/{ind}?format=json&per_page=20000&date={YEARS}", f"data/{ind}.json")
    get(f"{API}/country?format=json&per_page=400", "data/countries.json")


if __name__ == "__main__":
    main()
