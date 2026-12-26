# Numbers Through Time

Pipeline for the YouTube channel [@NumbersThroughTimeTV](https://www.youtube.com/@NumbersThroughTimeTV): animated charts made from free public data (World Bank, UN, USGS, SIPRI and others), rendered and uploaded automatically.

## Setup

- Google Cloud project: `numbers-through-time` (account fadwa.20abdo@gmail.com), YouTube Data API v3 on, OAuth app External and In production
- Home page and privacy policy for the OAuth app: public repo `Fadwahigga/numbers-through-time-site`
- Upload key: run `python3 scripts/get_refresh_token.py` once in your own terminal and sign in with the channel's account
- GitHub secrets: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`, and `MUSIC_TOKEN` (fine-grained token, Contents read-only on the private music repo, no expiry)
- Background music: YouTube Audio Library tracks in the private repo `Fadwahigga/numbers-through-time-music` (their licence forbids sharing the files, so never copy them here). The workflows check it out into `music/`; for a local render, clone it into `music/` yourself. Without `music/` a video renders with the voice only.

## Make a video locally

```
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
# Kokoro model files into models/ (links in .github/workflows/render.yml)
.venv/bin/python scripts/fetch_data.py videos/001-biggest-economies.json
.venv/bin/python scripts/make_voice.py videos/001-biggest-economies.json
.venv/bin/python scripts/render_race.py videos/001-biggest-economies.json
```

Or run the "Render video" workflow in GitHub Actions; the MP4 is kept as a run artifact.

## Publishing

- Each video is one config in `videos/`. A config with `publish_at` (UTC, e.g. `2026-12-24T15:00:00Z`) is queued; without it, it is a draft.
- The **Publish** workflow runs every 4 hours, started by a cron-job.org job through the workflow_dispatch API (GitHub's own scheduler never fired), renders every queued video due within 40 hours and uploads it as a scheduled video, so YouTube publishes it at that minute. Uploads are listed in `state/uploaded.txt`.
- `scripts/upload_youtube.py` refuses to upload unless the key belongs to the Numbers Through Time channel.
- Long videos get a custom thumbnail (`out/<slug>/<slug>_thumb.jpg`, made by `render_race.py`). After the uploads, `scripts/playlists.py` puts every uploaded video in its playlist (country videos, region vs region, the world in data, and Shorts by region), creating playlists as needed; ids in `state/playlists.json`, done videos in `state/playlisted.txt`.
- Subtitles and translations: `render_race.py` writes each video's voice lines as an SRT file, which the workflow keeps in `state/captions/`; `scripts/extras.py` uploads it as English subtitles and adds the Arabic and Spanish title and summary from `videos/i18n/<slug>.json` (done videos in `state/captioned.txt` and `state/localized.txt`). `render_race.py <config> --subtitles-only` makes just the SRT from an existing voice.
- Schedule: Shorts at 09:00, 13:00, 17:00 and 21:00 UTC every day, a long video (`"format": "long"`) every Wednesday and Saturday at 14:00 UTC.
- Before writing a script: `.venv/bin/python scripts/facts.py videos/<slug>.json` prints the leaders, passes and entries the voice lines may claim.

Never commit the client JSON file or the refresh token. This repo is public.
