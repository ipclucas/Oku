"""Fix coordinates of LLM place refs with OpenStreetMap Nominatim (LLM coordinates are often tens of km off).

    python3 pipeline/geocode.py        # updates llm_extractions.json in place

For every `{"lookup": true}` place ref without `"geocoded"`, searches Nominatim for its Japanese name
(then its Latin name), keeps the first hit inside the ref's prefecture, and writes lat/lon plus
`"geocoded": "osm"`. Refs with no hit get `"geocoded": "none"` and keep the LLM coordinates — check
those in the review page. Responses are cached in cache/nominatim.json; Nominatim's policy is
max 1 request/second with an identifying User-Agent, which this follows.
"""
import json
import time
import urllib.parse
import urllib.request

from common import PIPELINE_DIR, load_json, save_json, urlopen
from gazetteer import PREF_JA, PREF_JA_SUFFIX

LLM_FILE = PIPELINE_DIR / "llm_extractions.json"
CACHE_FILE = PIPELINE_DIR / "cache" / "nominatim.json"
USER_AGENT = "oku-personal-trip-planner/0.1 (hobby project, low volume)"


def search(query, cache):
    if query not in cache:
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"q": query, "countrycodes": "jp", "format": "jsonv2", "limit": 5})
        with urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT})) as r:
            cache[query] = [{"lat": float(x["lat"]), "lon": float(x["lon"]), "name": x["display_name"]}
                            for x in json.load(r)]
        time.sleep(1.1)
    return cache[query]


def geocode_ref(ref, cache):
    pref = ref.get("prefecture") or ""
    # Full name (福岡県, not 福岡) so a place that merely shares the prefecture's name doesn't pass.
    pref_ja = PREF_JA[pref] + PREF_JA_SUFFIX.get(pref, "県") if pref in PREF_JA else None
    for query in (ref.get("nameJa"), ref.get("name")):
        if not query:
            continue
        for hit in search(query, cache):
            if pref_ja is None or pref_ja in hit["name"]:
                return hit
    return None


def main():
    llm = load_json(LLM_FILE, default={})
    cache = load_json(CACHE_FILE, default={})
    fixed = missing = 0
    try:
        for entry in llm.values():
            refs = list(entry.get("places") or []) + ([entry["region"]] if isinstance(entry.get("region"), dict) else [])
            for ref in refs:
                if not isinstance(ref, dict) or not ref.get("lookup") or "geocoded" in ref:
                    continue
                hit = geocode_ref(ref, cache)
                if hit:
                    ref.update(lat=round(hit["lat"], 4), lon=round(hit["lon"], 4), geocoded="osm")
                    fixed += 1
                else:
                    ref["geocoded"] = "none"
                    missing += 1
                    print("no geocode for %s (%s, %s)" % (ref.get("name"), ref.get("nameJa"), ref.get("prefecture")))
    finally:
        save_json(CACHE_FILE, cache)
        save_json(LLM_FILE, llm, indent=1)
    print("geocoded %d refs, %d without a hit" % (fixed, missing))


if __name__ == "__main__":
    main()
