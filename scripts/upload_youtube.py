#!/usr/bin/env python3
"""Upload one rendered video to the Numbers Through Time channel (YouTube Data API, videos.insert).

Standard library only. Reads credentials from environment variables (GitHub secrets):
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN

Usage:
  python scripts/upload_youtube.py videos/001-biggest-economies.json out/001-biggest-economies/001-biggest-economies.mp4

Title, description and tags come from the config's "youtube" block. "{chapters}" in the description
is replaced with the chapter start times render_race.py wrote to chapters.txt next to the video. If the config has "publish_at"
(ISO time in UTC, for example 2026-12-25T15:00:00Z) and it is still at least 15 minutes away, the
video is uploaded private with that publishAt, so YouTube itself makes it public at that minute. A
publish_at that has passed (a late run) uploads it public at once. Without publish_at it stays
private. DRY_RUN=1 checks everything and prints the request without uploading.

Channel guard: before anything is uploaded, the key's channel is read (channels.list mine=true) and
the run fails unless it is CHANNEL_ID below. A key for any other channel can never upload here.

The slug is the dedupe key in state/uploaded.txt ("<slug> <video id> <privacy>"). The upload is
tried up to three times on network errors and YouTube 5xx/429/408 answers, using the resumable
protocol's status query between attempts so a video that did arrive is never sent twice. Auth,
quota and bad-request errors fail at once.

One refusal is not a failure: "uploadLimitExceeded" (the channel's own upload limit, which moves
from day to day) prints a warning, writes refused=true to $GITHUB_OUTPUT and exits 0. Nothing was
uploaded or recorded, so the next run tries again.

Before uploading, the channel's 100 newest uploads are checked for a video with the same title.
That covers a run that uploaded the video but died before the dedupe list was committed.
"""
import http.client
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
import urllib.error
import urllib.parse
import urllib.request

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)
CHANNEL_ID = "UC6NFaTfDmxSNIIDEuA5EKLQ"  # Numbers Through Time; the guard refuses any other channel
UPLOADED_FILE = "state/uploaded.txt"
CATEGORY_EDUCATION = "27"
SCHEDULE_MARGIN = timedelta(minutes=15)  # a publishAt closer than this is treated as already due
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels?part=contentDetails&mine=true"
UPLOADS_LIST_URL = "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet&maxResults=50&playlistId="
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId="
UPLOAD_ATTEMPTS = 3
RETRY_WAIT_SEC = 30  # times the attempt number
TRANSIENT_CODES = (308, 408, 429, 500, 502, 503, 504)  # 308 = Resume Incomplete: ask the session, then resume


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def limit_reached():
    """YouTube refused the upload for the channel's upload limit: nothing arrived, nothing is
    recorded. Exit 0 with refused=true so the workflow pauses the schedule instead of failing."""
    print("::warning::YouTube refused the upload: the channel's upload limit is reached "
          "(uploadLimitExceeded). Nothing was uploaded; the next run tries again.")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write("refused=true\n")
    sys.exit(0)


def already_uploaded(slug):
    if not os.path.exists(UPLOADED_FILE):
        return False
    with open(UPLOADED_FILE) as f:
        return slug in {line.split()[0] for line in f if line.strip()}


def read_metadata(cfg):
    yt = cfg.get("youtube") or {}
    title = (yt.get("title") or "").strip()
    description = (yt.get("description") or "").strip()
    if not title:
        fail("config has no youtube.title")
    if len(title) > 100:
        title = title[:97] + "..."
    # YouTube rejects < and > in titles/descriptions, and descriptions over 5000 bytes.
    title = title.replace("<", "").replace(">", "")
    description = description.replace("<", "").replace(">", "")
    while len(description.encode("utf-8")) > 4900:
        description = description[:-50]
    return title, description


def access_token():
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        if not os.environ.get(k):
            fail(f"missing secret/environment variable {k}")
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=data), timeout=60) as r:
            return json.load(r)["access_token"]
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        fail(f"token refresh failed ({e.code}): {body}. If this says invalid_grant, "
             "the refresh token expired or was revoked: create a new one (see docs).")


# What a dropped or garbled connection can raise. http.client's IncompleteRead and BadStatusLine
# are not OSErrors, so they are named separately.
NETWORK_ERRORS = (urllib.error.URLError, OSError, http.client.HTTPException)


def transient(e):
    """Network trouble or a YouTube-side error, worth another attempt. Auth, quota and bad
    request errors are not: they come back the same every time."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code in TRANSIENT_CODES
    return isinstance(e, NETWORK_ERRORS)


def start_session(token, body, size):
    """Open a resumable upload session and return its URI."""
    init = urllib.request.Request(
        UPLOAD_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(size),
            "X-Upload-Content-Type": "video/mp4",
        },
        method="POST",
    )
    with urllib.request.urlopen(init, timeout=60) as r:
        return r.headers["Location"]


def send(session, data, offset):
    """PUT the video bytes from `offset` to the session; returns the finished video resource."""
    size = len(data)
    headers = {"Content-Type": "video/mp4", "Content-Length": str(size - offset)}
    if offset:
        headers["Content-Range"] = f"bytes {offset}-{size - 1}/{size}"
    req = urllib.request.Request(session, data=data[offset:], method="PUT", headers=headers)
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)


def session_status(session, size):
    """Ask the session what it holds, the resumable protocol's status query. Returns
    ("done", video resource) when the upload already completed, ("partial", offset) when
    `offset` bytes arrived, ("gone", None) when YouTube says the session no longer exists (404 or
    410), and ("unknown", None) when the query itself failed. Unknown is not gone: the upload may
    have finished, so starting a new session then would send the video a second time."""
    req = urllib.request.Request(
        session, data=b"", method="PUT",
        headers={"Content-Type": "video/mp4", "Content-Length": "0", "Content-Range": f"bytes */{size}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return "done", json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 308:  # Resume Incomplete; Range is "bytes=0-N", absent when nothing arrived
            rng = e.headers.get("Range")
            return "partial", (int(rng.split("-")[-1]) + 1) if rng else 0
        return ("gone", None) if e.code in (404, 410) else ("unknown", None)
    except NETWORK_ERRORS:
        return "unknown", None


def upload_video(token, body, video, size):
    """The resumable upload, up to UPLOAD_ATTEMPTS tries. After a failed send the session is asked
    what it received, so a video that did arrive is never sent twice (a duplicate on the channel is
    worse than a lost slot) and a partial one continues from where it stopped. Errors that would
    repeat (auth, quota, bad request) fail at once, as before."""
    with open(video, "rb") as f:
        data = f.read()
    session, offset, unsure = None, 0, False
    for attempt in range(1, UPLOAD_ATTEMPTS + 1):
        try:
            if unsure:  # the last status query failed: ask again before sending anything
                state, info = session_status(session, size)
                if state == "unknown":
                    raise OSError("could not ask the upload session what it holds")
                unsure = False
                if state == "done":
                    return info
                if state == "partial":
                    offset = info
                else:
                    session = None
            if session is None:
                session, offset = start_session(token, body, size), 0
            return send(session, data, offset)
        except NETWORK_ERRORS as e:  # HTTPError is a URLError
            if not transient(e):
                detail = e.read().decode("utf-8", "replace")[:500] if isinstance(e, urllib.error.HTTPError) else str(e)
                if "uploadLimitExceeded" in detail:
                    limit_reached()
                fail(f"upload failed ({getattr(e, 'code', type(e).__name__)}): {detail}")
            print(f"::warning::upload attempt {attempt} of {UPLOAD_ATTEMPTS} failed: {e}")
            if session is not None:
                state, info = session_status(session, size)
                if state == "done":
                    return info
                if state == "partial":
                    offset = info
                elif state == "gone":
                    session = None
                else:
                    unsure = True
            if attempt < UPLOAD_ATTEMPTS:
                time.sleep(RETRY_WAIT_SEC * attempt)
    fail(f"upload failed after {UPLOAD_ATTEMPTS} attempts; nothing was recorded, the next run retries this "
         "video (its title check finds the video if it did arrive)")


def api_get(token, url):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def check_channel(token):
    """Fail unless the key belongs to CHANNEL_ID. Runs before every upload."""
    try:
        items = api_get(token, CHANNELS_URL).get("items", [])
    except NETWORK_ERRORS as e:
        fail(f"could not read the key's channel, not uploading: {e}")
    ids = [i.get("id") for i in items]
    if ids != [CHANNEL_ID]:
        fail(f"the key belongs to channel {ids}, not Numbers Through Time ({CHANNEL_ID}); not uploading")


def already_on_channel(token, title):
    """Video id of a video with exactly this title among the channel's 100 newest uploads, or
    None. The dedupe list misses a video when a run died after the upload and before the list
    was committed (a rejected push, a killed runner); this catches that before a second upload.
    Costs 2 or 3 quota units. Best-effort: on any error it returns None and the upload goes
    ahead, which is no worse than before this check existed."""
    try:
        uploads = api_get(token, CHANNELS_URL)["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        page = ""
        for _ in range(2):
            d = api_get(token, UPLOADS_LIST_URL + uploads + (f"&pageToken={page}" if page else ""))
            for item in d.get("items", []):
                if item["snippet"]["title"] == title:
                    return item["snippet"]["resourceId"]["videoId"]
            page = d.get("nextPageToken")
            if not page:
                break
    except (*NETWORK_ERRORS, KeyError, IndexError, ValueError) as e:
        print(f"::warning::could not check the channel for an earlier upload of this title: {e}")
    return None


def record(slug, vid, privacy):
    """Append the video to the dedupe list. Done before the best-effort extras so a failure
    there can never cause a second upload."""
    os.makedirs(os.path.dirname(UPLOADED_FILE), exist_ok=True)
    with open(UPLOADED_FILE, "a") as f:
        f.write(f"{slug} {vid} {privacy}\n")


def error_body(e):
    """The first 300 characters of an HTTPError's body, for a warning after record(). Reading it is
    network I/O too; a timeout here must not fail the run any more than the request itself."""
    try:
        return e.read().decode("utf-8", "replace")[:300]
    except (OSError, http.client.HTTPException):
        return ""


def tags_for(cfg):
    """The config's youtube.tags, deduplicated and kept under YouTube's 500-character total."""
    out, total = [], 0
    for t in dict.fromkeys(t.strip() for t in (cfg.get("youtube") or {}).get("tags", []) if t.strip()):
        if total + len(t) + 2 > 480:
            break
        out.append(t)
        total += len(t) + 2
    return out


def schedule(cfg):
    """(privacyStatus, publishAt or None) from the config's publish_at."""
    when = cfg.get("publish_at")
    if not when:
        return "private", None
    at = datetime.fromisoformat(when.replace("Z", "+00:00"))
    if at.tzinfo is None:
        fail(f"publish_at must say its time zone (end it with Z for UTC): {when}")
    if at - datetime.now(timezone.utc) < SCHEDULE_MARGIN:
        return "public", None
    return "private", at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def set_thumbnail(token, vid, path):
    """Set the custom thumbnail. Best-effort: warns and returns False on any API error."""
    with open(path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(
        THUMBNAIL_URL + urllib.parse.quote(vid), data=data, method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg",
                 "Content-Length": str(len(data))},
    )
    try:
        with urllib.request.urlopen(req, timeout=120):
            return True
    except urllib.error.HTTPError as e:
        print(f"::warning::uploaded, but could not set the thumbnail ({e.code}): "
              f"{error_body(e)}")
        return False
    except NETWORK_ERRORS as e:
        print(f"::warning::uploaded, but could not set the thumbnail: {e}")
        return False


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    cfg_path, video = sys.argv[1], sys.argv[2]
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)
    slug = cfg["slug"]
    if not os.path.exists(video):
        fail(f"video not found: {video}")
    if already_uploaded(slug):
        print(f"{slug} is already listed in {UPLOADED_FILE}; skipping.")
        return 0

    title, description = read_metadata(cfg)
    if "{chapters}" in description:
        listing = os.path.join(os.path.dirname(video), "chapters.txt")
        if not os.path.exists(listing):
            fail(f"description asks for {{chapters}} but {listing} is missing (render the video first)")
        with open(listing, encoding="utf-8") as f:
            description = description.replace("{chapters}", f.read().strip())
    privacy, publish_at = schedule(cfg)
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if publish_at:
        status["publishAt"] = publish_at
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "categoryId": CATEGORY_EDUCATION,
            "tags": tags_for(cfg),
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": status,
    }
    size = os.path.getsize(video)
    thumb = video[:-4] + "_thumb.jpg"
    thumb = thumb if os.path.exists(thumb) else None
    print(f"{slug}: {title}")
    print(f"Privacy: {privacy}{f', publishes at {publish_at}' if publish_at else ''}. File: {video} ({size} bytes)")
    if os.environ.get("DRY_RUN") == "1":
        print("DRY_RUN=1, not uploading. Request body:")
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0

    token = access_token()
    check_channel(token)
    earlier = already_on_channel(token, title)
    if earlier:
        record(slug, earlier, privacy)
        print(f"{slug} is already on the channel as https://www.youtube.com/watch?v={earlier} "
              "(same title); recorded it, not uploading again.")
        return 0
    result = upload_video(token, body, video, size)

    vid = result.get("id")
    if not vid:
        fail(f"upload response had no video id: {result}")
    record(slug, vid, privacy)
    print(f"Uploaded: https://www.youtube.com/watch?v={vid} ({privacy}"
          f"{f', publishes at {publish_at}' if publish_at else ''})")
    if thumb and set_thumbnail(token, vid, thumb):
        print("Thumbnail set.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
