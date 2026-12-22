#!/usr/bin/env python3
"""Download the World Bank data a video config needs into data/.

Usage: fetch_data.py videos/001-biggest-economies.json
Writes data/<indicator>.json and data/countries.json (World Bank API v2, free, no key).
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


def main():
    cfg = json.load(open(sys.argv[1]))
    os.makedirs("data", exist_ok=True)
    years = f"{cfg['first_year']}:{cfg['last_year']}"
    get(f"{API}/country/all/indicator/{cfg['indicator']}?format=json&per_page=20000&date={years}",
        f"data/{cfg['indicator']}.json")
    get(f"{API}/country?format=json&per_page=400", "data/countries.json")
    if cfg.get("min_population") and cfg["indicator"] != "SP.POP.TOTL":
        get(f"{API}/country/all/indicator/SP.POP.TOTL?format=json&per_page=20000&date={years}",
            "data/SP.POP.TOTL.json")


if __name__ == "__main__":
    main()
