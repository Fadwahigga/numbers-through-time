#!/usr/bin/env python3
"""Add English subtitles and Arabic and Spanish titles to every uploaded video (YouTube Data API).

Standard library only, same credentials as upload_youtube.py. Run after the uploads in the Publish
workflow; it also catches up on videos uploaded before it existed.

Usage: python scripts/extras.py

For each video in state/uploaded.txt:
- Subtitles: state/captions/<slug>.srt (the voice lines timed to the video, written by
  render_race.py and copied there by the workflow) is uploaded as an English caption track
  (captions.insert, 400 quota units). Done videos are listed in state/captioned.txt.
- Translations: videos/i18n/<slug>.json ({"ar": {"title", "summary"}, "es": {...}}) becomes the
  video's localizations (videos.update part=localizations, 50 units): viewers whose YouTube is in
  Arabic or Spanish see that title, and a description made of the summary followed by the English
  description. Done videos are listed in state/localized.txt.
A video without the file is skipped and tried again on a later run.

Best-effort: an API error (for example the daily quota) prints a warning and stops this step
without failing the run; the next run carries on from the lists.
"""
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

from upload_youtube import NETWORK_ERRORS, UPLOADED_FILE, access_token, api_get, check_channel, error_body

CAPTIONED_FILE = "state/captioned.txt"
LOCALIZED_FILE = "state/localized.txt"
API = "https://www.googleapis.com/youtube/v3"
CAPTIONS_URL = "https://www.googleapis.com/upload/youtube/v3/captions?uploadType=multipart&part=snippet"


def listed(path):
    return set(open(path).read().split()) if os.path.exists(path) else set()


def mark(path, vid):
    with open(path, "a") as f:
        f.write(f"{vid}\n")


def add_captions(token, vid, srt_path):
    """captions.insert as a multipart upload: the snippet as JSON, then the SRT file."""
    boundary = uuid.uuid4().hex
    meta = json.dumps({"snippet": {"videoId": vid, "language": "en", "name": "English"}})
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
            f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
    body += open(srt_path, "rb").read() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(CAPTIONS_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": f"multipart/related; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def localize(token, vid, i18n):
    """videos.update part=localizations; each description is the translated summary, then the
    video's English description as it is on YouTube (with its chapter times)."""
    items = api_get(token, f"{API}/videos?part=snippet&id={vid}").get("items", [])
    if not items:
        raise KeyError(f"video {vid} not found")
    english = items[0]["snippet"]["description"]
    clean = lambda t: t.replace("<", "").replace(">", "")
    loc = {lang: {"title": clean(t["title"])[:100],
                  "description": clean(f"{t['summary']}\n\n{english}")[:4900]}
           for lang, t in i18n.items()}
    req = urllib.request.Request(f"{API}/videos?part=localizations", method="PUT",
                                 data=json.dumps({"id": vid, "localizations": loc}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    if not os.path.exists(UPLOADED_FILE):
        return 0
    uploads = [line.split()[:2] for line in open(UPLOADED_FILE) if line.strip()]
    captioned, localized = listed(CAPTIONED_FILE), listed(LOCALIZED_FILE)
    todo = []
    for slug, vid in uploads:
        srt, i18n = f"state/captions/{slug}.srt", f"videos/i18n/{slug}.json"
        if vid not in captioned and os.path.exists(srt):
            todo.append(("captions", slug, vid, srt))
        if vid not in localized and os.path.exists(i18n):
            todo.append(("localize", slug, vid, i18n))
    if not todo:
        print("Nothing to add: every uploaded video with a subtitle file or translations has them.")
        return 0
    token = access_token()
    check_channel(token)
    try:
        for kind, slug, vid, path in todo:
            if kind == "captions":
                add_captions(token, vid, path)
                mark(CAPTIONED_FILE, vid)
                print(f"{slug}: English subtitles added")
            else:
                localize(token, vid, json.load(open(path, encoding="utf-8")))
                mark(LOCALIZED_FILE, vid)
                print(f"{slug}: Arabic and Spanish titles added")
    except urllib.error.HTTPError as e:
        print(f"::warning::could not add subtitles or translations ({e.code}): {error_body(e)}")
    except (*NETWORK_ERRORS, KeyError) as e:
        print(f"::warning::could not add subtitles or translations: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
