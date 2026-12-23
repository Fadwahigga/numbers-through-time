#!/usr/bin/env python3
"""Put every uploaded video in its playlist (YouTube Data API, playlists.insert and playlistItems.insert).

Standard library only, same credentials as upload_youtube.py (YT_CLIENT_ID, YT_CLIENT_SECRET,
YT_REFRESH_TOKEN). Run after the uploads in the Publish workflow; it also catches up on videos
uploaded before it existed.

Usage: python scripts/playlists.py

Each video in state/uploaded.txt goes to one playlist, chosen from its config: long videos by kind
(country vs its peers, region vs region, the rest), Shorts by the region in their title. A playlist
is created (public) the first time it is needed and its id kept in state/playlists.json; videos
already added are listed in state/playlisted.txt. A scheduled video can be added before it is
public: it shows in the playlist once it goes public.

Best-effort: an API error prints a warning and stops this step without failing the run; the next
run carries on from the lists.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from upload_youtube import NETWORK_ERRORS, UPLOADED_FILE, access_token, api_get, check_channel, error_body

PLAYLISTS_FILE = "state/playlists.json"
PLAYLISTED_FILE = "state/playlisted.txt"
API = "https://www.googleapis.com/youtube/v3"
CONFLICT_RETRY_SEC = 10
SCHEDULE = "New Shorts every day at 09:00, 13:00, 17:00 and 21:00 UTC, and a full story every Wednesday and Saturday."
LONG = {
    "peers": ("Countries vs Their Peers", "Full stories: one country against the countries closest to it, "
              "in economy, income, population and life expectancy. Animated charts from World Bank data."),
    "versus": ("Region vs Region", "Full stories: two regions in one race, chapter by chapter. "
               "Animated charts from World Bank data."),
    "world": ("The World in Data", "Full stories: how the world and its regions changed, in animated charts "
              "from World Bank data."),
}
# Longest names first, so "Southeast Asia" is not read as "Asia"
REGIONS = ["Southeast Asia", "South Asia", "Middle East", "Latin America", "the Gulf", "Gulf", "Africa",
           "Europe", "Asia"]


def playlist_for(cfg):
    """(title, description) of the playlist a config belongs in."""
    title = cfg["youtube"]["title"]
    if cfg.get("format") == "long":
        head = title.split(":")[0]
        if " vs " not in head:
            return LONG["world"]
        left = head.split(" vs ")[0].removeprefix("The ").strip()
        return LONG["versus"] if left in REGIONS else LONG["peers"]
    region = next((r for r in REGIONS if re.search(rf"\b{r}\b", title)), None)
    name = {"the Gulf": "the Gulf", "Gulf": "the Gulf", "Middle East": "the Middle East"}.get(region, region)
    if not name:
        return "Shorts: The World", f"Shorts: the world's biggest, richest and fastest changing countries, in animated charts. {SCHEDULE}"
    return f"Shorts: {name[0].upper()}{name[1:]}", f"Shorts about {name}, in animated charts from World Bank data. {SCHEDULE}"


def api_post(token, path, body):
    req = urllib.request.Request(f"{API}/{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def add(token, playlist, vid):
    """Insert the video into the playlist. A playlist created moments before is not ready yet:
    YouTube answers the first insert with 404 "not found" or 409 "already exists" and adds nothing
    (both seen on the first runs). On either, wait and, unless the video turns out to be there,
    insert once more."""
    body = {"snippet": {"playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": vid}}}
    try:
        api_post(token, "playlistItems?part=snippet", body)
    except urllib.error.HTTPError as e:
        if e.code not in (404, 409):
            raise
        time.sleep(CONFLICT_RETRY_SEC)
        found = api_get(token, f"{API}/playlistItems?part=id&playlistId={playlist}&videoId={vid}")
        if not found.get("items"):
            api_post(token, "playlistItems?part=snippet", body)


def main():
    if not os.path.exists(UPLOADED_FILE):
        return 0
    uploads = [line.split()[:2] for line in open(UPLOADED_FILE) if line.strip()]
    done = set(open(PLAYLISTED_FILE).read().split()) if os.path.exists(PLAYLISTED_FILE) else set()
    todo = [(slug, vid) for slug, vid in uploads if vid not in done]
    if not todo:
        print("Every uploaded video is in its playlist.")
        return 0
    ids = json.load(open(PLAYLISTS_FILE)) if os.path.exists(PLAYLISTS_FILE) else {}
    token = access_token()
    check_channel(token)
    try:
        for slug, vid in todo:
            with open(f"videos/{slug}.json", encoding="utf-8") as f:
                name, about = playlist_for(json.load(f))
            if name not in ids:
                made = api_post(token, "playlists?part=snippet,status", {
                    "snippet": {"title": name, "description": about, "defaultLanguage": "en"},
                    "status": {"privacyStatus": "public"}})
                ids[name] = made["id"]
                with open(PLAYLISTS_FILE, "w") as f:
                    json.dump(ids, f, indent=1, sort_keys=True)
                    f.write("\n")
                print(f"Created playlist {name}: {made['id']}")
                time.sleep(CONFLICT_RETRY_SEC)  # a new playlist takes a few seconds to accept items
            add(token, ids[name], vid)
            with open(PLAYLISTED_FILE, "a") as f:
                f.write(f"{vid}\n")
            print(f"{slug} -> {name}")
    except urllib.error.HTTPError as e:
        print(f"::warning::could not update playlists ({e.code}): {error_body(e)}")
    except NETWORK_ERRORS as e:
        print(f"::warning::could not update playlists: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
