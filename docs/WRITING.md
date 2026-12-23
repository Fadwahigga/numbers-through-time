# Writing a video

Every video is one JSON file in `videos/`. The pipeline renders and uploads it on its `publish_at`. This guide is the contract for writing one; `scripts/check_videos.py` enforces the mechanical parts.

## The one rule

**Every sentence must be true in the data the video draws.** Before writing, run:

```
.venv/bin/python scripts/facts.py videos/<slug>.json 10
```

It prints the top 10 every decade, every change of first place, every pass inside the top 10, and when each country entered. Only claim what it shows, or what you computed from `data/<indicator>.json` with the same filters. Round honestly ("about", "almost", "more than"), and say "by the World Bank's count" when the data differs from a figure most viewers know (for example India passing China: World Bank 2021, UN 2023).

Never leave out a country that answers the video's own question (Bahrain in "most crowded in the Gulf", Nigeria in "Africa's biggest economies"): drop its bad years with `drop`, or start later, or choose another topic.

Look at the facts output for artifacts before writing. Leave a period or a country out when its numbers are not real, and say so in `source`. Known ones:
- No Soviet Union series anywhere; Russia starts in 1988 or later. Say so when Russia would matter. Watch Russia's first year: some series file the whole Soviet total under Russia for one year (air passengers 1991). Remove such a point with `"drop": [["RUS", 1991]]`.
- Official exchange rates make some countries look huge or tiny in some years: Iraq around 1990, Myanmar 2003 to 2005, Poland in the 1960s and 1970s military data, Venezuela after 2015. Start later or `exclude` them.
- Single points known to be wrong or unverifiable, already handled in earlier videos: Ethiopia's 2025 exports (doubling, unverified: end exports chapters with Ethiopia at 2024), Russia's 1991 air passengers and 1989 to 1993 exports, Vietnam 1985 to 1988, Laos 1984 to 1987, Guinea before 1986, Iraq 1989 to 1996, Iran before 1995, Argentina before 1991, Sudan 1990 to 1991, Azerbaijan 1992, Kazakhstan 1992, Zimbabwe 2017, Israel's 1961 and 1962 life expectancy, Myanmar's military figures, Ukraine's 2024 life expectancy and 2025 population (end such chapters a year earlier), Qatar's 2025 population. Bolivia from 2023 and Argentina in 2022 and 2023 use fixed official exchange rates far from the market rate: keep them, but never call them first or fastest without saying so.
- A series whose latest year has far fewer countries than the year before (check the facts header) ends one year earlier.
- A series where a big country starts late (manufacturing: US 1997, China 2004) shows the wrong leader in the early years: start the video when all the big countries are present.
- Some series are counted differently in each country (tourist arrivals: some include day trips). If the ranking itself is not comparable, do not make the video. Tourist arrivals (ST.INT.ARVL) are not used on this channel at all. Resident patent applications (IP.PAT.RESD) count national offices only, so they are not comparable inside Europe, where most applicants file at the European Patent Office.
- Money is in US dollars of each year (`unit` usd): never say "grew" for a fall in a currency, and say "in dollars" when a change is a currency effect.

## Config keys

```json
{
  "slug": "015-co2-emitters",
  "format": "short",
  "title": "The Biggest CO2 Emitters, 1970 to 2024",
  "subtitle": "Carbon dioxide emissions, per year",
  "indicator": "EN.GHG.CO2.MT.CE.AR5",
  "unit": "mt_co2",
  "first_year": 1970,
  "last_year": 2024,
  "top_n": 10,
  "source": "Source: World Bank (EN.GHG.CO2.MT.CE.AR5)",
  "voice": "af_heart",
  "lines": [{"year": 1970, "text": "..."}, {"year": null, "text": "Follow for more of the world, in numbers."}],
  "publish_at": "2026-12-31T15:00:00Z",
  "youtube": {"title": "The Biggest CO2 Emitters, 1970 to 2024 #shorts", "description": "...", "tags": ["..."]}
}
```

- `title`: "Name, first to last". The part before the comma is the on-screen title; keep it under about 40 characters.
- `subtitle`: what one bar measures, short (under about 45 characters).
- `unit`: usd, usd_small (per person), people, percent, years, count, tons, mt_co2, km2, density, decimal (one decimal place: children per woman, tonnes of CO2 per person; the subtitle names the measure).
- Filters: `drop` ([ISO3, year] pairs, for single bad points), `countries` (ISO3 list), `region` (World Bank region, e.g. "Sub-Saharan Africa", "Latin America & Caribbean", "East Asia & Pacific", "Europe & Central Asia", "South Asia"), `exclude`, `min_population` (for per-person and percent series, use 20000000 for world lists, smaller for regions).
- `source`: "Source: World Bank (<code>)" plus any caveat. Long lists of countries go in the YouTube description, not here.

## Lines

- **Short** (vertical, `format` short): 6 to 8 lines, 35 to 58 seconds of speech in total. The first line is anchored to `first_year` and describes that year (the chart holds still while it plays). Each later line has the year where its event starts on screen, a little before the event itself, years going up. The last story line is usually the final year. Then one line with `"year": null` for a closing fact, and the call to action `Follow for more of the world, in numbers.`
- **Long** (horizontal, `format` long, `top_n` 12 to 15): 4 or 5 chapters in `segments`, each its own race with its own title, subtitle, indicator, years, source and 12 to 18 lines; 8 to 12 minutes in total. Open chapter 1 with one line that says what the whole video covers. Close the last chapter with a line that ties the chapters together, then `Subscribe for a new full story every Wednesday and Saturday.` Chapters must each say something the Shorts did not; a long video is not five Shorts glued together.
- Each line is one caption on screen: a Short caption may wrap to 5 rows (about 170 characters), a long-video caption to 3 rows (about 230 characters). Split longer thoughts into two lines; the second may have `"year": null`. The checker enforces this.
- Write for the ear: short sentences, numbers spoken in words ("about four hundred and fifty billion dollars", "one point four trillion"), years as digits. One idea per line.
- Plain words, no em dashes, no hype ("shocking", "insane"), no opinions about countries or people, no politics beyond what the numbers show.

## YouTube block

- `title`: the video title, plus ` #shorts` for a Short. Under 100 characters.
- `description`: one or two sentences on what the video shows; a blank line; `Data: World Bank, <indicator name> (<code>).` plus caveats and any country list; then the schedule line is added by the writer: `New Shorts every day at 09:00, 13:00, 17:00 and 21:00 UTC, and a full story every Wednesday and Saturday.`
- Long videos: under `Chapters:` put the single line `{chapters}`. The upload replaces it with real start times from the render (`out/<slug>/chapters.txt`); never type times or placeholders.
- `tags`: 6 to 10, specific to the video.

## Before committing

```
.venv/bin/python scripts/check_videos.py videos/<slug>.json
```

Then render it once (`make_voice.py`, `render_race.py`) and look at a frame near the start, middle and end: no overlapping text, the first frame matches the first line.
