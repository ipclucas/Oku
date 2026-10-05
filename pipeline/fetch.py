"""Step 1: enumerate every video of each channel in channels.json.

Writes cache/raw_<channelId>.json. Re-runs make zero API calls unless --refresh.
The API key is sent only as the X-Goog-Api-Key header, never in the URL.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from common import CACHE_DIR, load_api_key, load_channels, load_json, save_json, slugify, urlopen

API = "https://www.googleapis.com/youtube/v3/"
SHORTS_MAX_SEC = 60

_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$"
)


def parse_duration(iso):
    """'PT1H2M3S' -> 3723. Returns None if unparseable."""
    m = _DURATION_RE.match(iso or "")
    if not m:
        return None
    d, h, mi, s = (float(x) if x else 0 for x in m.groups())
    return int(d * 86400 + h * 3600 + mi * 60 + s)


def api_get(endpoint, params, api_key):
    url = API + endpoint + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"X-Goog-Api-Key": api_key})
    try:
        with urlopen(req) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        raise SystemExit("YouTube API %s failed: HTTP %s %s" % (endpoint, e.code, msg))
    except urllib.error.URLError as e:
        raise SystemExit("YouTube API %s failed: %s" % (endpoint, e.reason))


def resolve_channel(entry, api_key, refresh=False):
    """Return {id, title, uploads} for a channels.json entry. Cached."""
    key = entry.get("id") or entry.get("handle")
    cache_path = CACHE_DIR / ("channel_%s.json" % slugify(key))
    cached = None if refresh else load_json(cache_path)
    if cached:
        return cached

    part = "snippet,contentDetails"
    items = []
    if entry.get("id"):
        items = api_get("channels", {"part": part, "id": entry["id"]}, api_key).get("items", [])
    else:
        handle = entry["handle"]
        bare = handle.lstrip("@")
        # Try the handle as given, then a few common variants.
        for candidate in dict.fromkeys(["@" + bare, bare, "@" + bare.lower()]):
            items = api_get("channels", {"part": part, "forHandle": candidate}, api_key).get("items", [])
            if items:
                break
        if not items:
            print("  handle %s not found; falling back to one search.list call" % handle)
            found = api_get(
                "search",
                {"part": "snippet", "type": "channel", "q": entry.get("title") or bare, "maxResults": 3},
                api_key,
            ).get("items", [])
            for f in found:
                print("    candidate: %s (%s)" % (f["snippet"]["title"], f["snippet"]["channelId"]))
            if found:
                items = api_get("channels", {"part": part, "id": found[0]["snippet"]["channelId"]}, api_key).get("items", [])
    if not items:
        raise SystemExit("Could not resolve channel %r" % key)
    ch = items[0]
    info = {
        "id": ch["id"],
        "title": ch["snippet"]["title"],
        "uploads": ch["contentDetails"]["relatedPlaylists"]["uploads"],
    }
    save_json(cache_path, info)
    return info


def fetch_channel(entry, api_key, refresh=False):
    info = resolve_channel(entry, api_key, refresh)
    raw_path = CACHE_DIR / ("raw_%s.json" % info["id"])
    if raw_path.exists() and not refresh:
        raw = load_json(raw_path)
        print("%s: cached (%d videos, %d shorts skipped)" % (info["title"], len(raw["videos"]), raw["shortsSkipped"]))
        return raw

    ids, token = [], None
    while True:
        params = {"part": "contentDetails", "playlistId": info["uploads"], "maxResults": 50}
        if token:
            params["pageToken"] = token
        page = api_get("playlistItems", params, api_key)
        ids += [i["contentDetails"]["videoId"] for i in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    ids = list(dict.fromkeys(ids))

    videos, shorts = [], 0
    for i in range(0, len(ids), 50):
        batch = ids[i:i + 50]
        resp = api_get(
            "videos",
            {"part": "snippet,contentDetails,status", "id": ",".join(batch), "maxResults": 50},
            api_key,
        )
        for v in resp.get("items", []):
            dur = parse_duration(v["contentDetails"].get("duration"))
            if dur is not None and dur <= SHORTS_MAX_SEC:
                shorts += 1
                continue
            videos.append({
                "id": v["id"],
                "title": v["snippet"]["title"],
                "description": v["snippet"].get("description", ""),
                "publishedAt": v["snippet"]["publishedAt"],
                "durationSec": dur,
                "embeddable": bool(v.get("status", {}).get("embeddable", True)),
            })
    videos.sort(key=lambda v: v["publishedAt"], reverse=True)
    raw = {
        "channel": {"id": info["id"], "title": info["title"]},
        "fetchedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "playlistVideoCount": len(ids),
        "shortsSkipped": shorts,
        "videos": videos,
    }
    save_json(raw_path, raw)
    print("%s: fetched %d videos (%d ids in uploads, %d shorts skipped)" % (info["title"], len(videos), len(ids), shorts))
    return raw


def fetch_all(refresh=False):
    """Fetch (or load from cache) every channel. Returns list of raw dicts."""
    channels = load_channels()
    need_key = refresh or any(
        not (CACHE_DIR / ("channel_%s.json" % slugify(c.get("id") or c.get("handle")))).exists()
        for c in channels
    )
    api_key = load_api_key() if need_key else None
    out = []
    for entry in channels:
        key = api_key
        if key is None:
            # channel cached; raw may still be missing, so load key lazily
            info = load_json(CACHE_DIR / ("channel_%s.json" % slugify(entry.get("id") or entry.get("handle"))))
            if not (CACHE_DIR / ("raw_%s.json" % info["id"])).exists():
                key = load_api_key()
        out.append(fetch_channel(entry, key, refresh))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true", help="ignore the cache and call the API again")
    fetch_all(ap.parse_args().refresh)
