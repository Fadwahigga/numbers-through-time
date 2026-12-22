#!/usr/bin/env python3
"""Print the facts a script may claim about one video's data, so every voice line is checked
against the same numbers the renderer draws.

Usage: facts.py videos/<slug>.json [top]
Prints the top N every ten years and in the last year, every change of first place, every pass
between two countries inside the top N, and when each country entered the top N.
Uses the same filters as render_race.py (min_population) and the same country names.
"""
import json
import sys

from render_race import fmt, keep_countries, load, population_filter


def main():
    cfg = json.load(open(sys.argv[1]))
    top = int(sys.argv[2]) if len(sys.argv) > 2 else cfg["top_n"]
    unit = cfg.get("unit", "usd")
    names, values = load(cfg["indicator"])
    values = keep_countries(cfg, values)
    big = population_filter(cfg)
    first, last = cfg["first_year"], cfg["last_year"]

    def ranking(y):
        cur = [(v[y], c) for c, v in values.items() if y in v and (big is None or c in big.get(y, ()))]
        return [c for _, c in sorted(cur, reverse=True)]

    years = [y for y in range(first, last + 1) if ranking(y)]
    print(f"{cfg['indicator']}: data {years[0]} to {years[-1]}, unit {unit}")
    for y in sorted(set(list(range(years[0], years[-1] + 1, 10)) + [years[-1]])):
        r = ranking(y)
        print(f"\n{y} ({len(r)} countries):")
        for i, c in enumerate(r[:top], 1):
            print(f"  {i:2d}. {names[c]} {fmt(values[c][y], unit)}")

    print("\nFirst place changes:")
    prev = None
    for y in years:
        lead = ranking(y)[0]
        if lead != prev:
            print(f"  {y}: {names[lead]} {fmt(values[lead][y], unit)}")
            prev = lead

    print(f"\nPasses inside the top {top} (A passes B, both in the top {top} that year):")
    for y0, y1 in zip(years, years[1:]):
        r0, r1 = ranking(y0), ranking(y1)
        for a in r1[:top]:
            for b in r1[:top]:
                if a in r0 and b in r0 and r1.index(a) < r1.index(b) and r0.index(a) > r0.index(b):
                    print(f"  {y1}: {names[a]} passes {names[b]}"
                          f" ({fmt(values[a][y1], unit)} vs {fmt(values[b][y1], unit)})")

    print(f"\nEntered the top {top}:")
    seen = set()
    for y in years:
        for c in ranking(y)[:top]:
            if c not in seen:
                seen.add(c)
                print(f"  {y}: {names[c]} (rank {ranking(y).index(c) + 1})")

    print("\nMissing data for countries in the last year's top list:")
    for c in ranking(years[-1])[:top]:
        gaps = [y for y in years if y not in values[c]]
        if gaps:
            print(f"  {names[c]}: no data for {gaps[0]} to {gaps[-1]} ({len(gaps)} years)")


if __name__ == "__main__":
    main()
