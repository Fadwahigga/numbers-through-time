# Numbers Through Time

Pipeline for the YouTube channel @NumbersThroughTimeTV: World Bank data, Kokoro voice, matplotlib bar chart race, ffmpeg. See `README.md`.

- Every claim in a voice line must be checked against the downloaded data before rendering.
- Never commit the OAuth client JSON, the refresh token, `models/`, `data/`, `out/` or `music/` (Audio Library tracks: the licence forbids sharing them). This repo is public.

## Change log

Entries live in `docs/change-log/<YYYY-MM>.md` (newest first), convention in `docs/change-log/README.md`. Before changing code, search history with `grep -rn "<symbol>" docs/change-log/`.
