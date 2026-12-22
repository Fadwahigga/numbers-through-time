# Numbers Through Time

Pipeline for the YouTube channel [@NumbersThroughTimeTV](https://www.youtube.com/@NumbersThroughTimeTV): animated charts made from free public data (World Bank, UN, USGS, SIPRI and others), rendered and uploaded automatically.

## Setup

- Google Cloud project: `numbers-through-time` (account fadwa.20abdo@gmail.com), YouTube Data API v3 on, OAuth app External and In production
- Home page and privacy policy for the OAuth app: public repo `Fadwahigga/numbers-through-time-site`
- Upload key: run `python3 scripts/get_refresh_token.py` once in your own terminal and sign in with the channel's account
- GitHub secrets: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`

## Make a video locally

```
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
# Kokoro model files into models/ (links in .github/workflows/render.yml)
.venv/bin/python scripts/fetch_data.py videos/001-biggest-economies.json
.venv/bin/python scripts/make_voice.py videos/001-biggest-economies.json
.venv/bin/python scripts/render_race.py videos/001-biggest-economies.json
```

Or run the "Render video" workflow in GitHub Actions; the MP4 is kept as a run artifact.

Never commit the client JSON file or the refresh token. This repo is public.
