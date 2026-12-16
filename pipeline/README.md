# Oku data pipeline

Offline Python 3.10 (stdlib only; pytest in a venv for tests). Turns YouTube channels into
`docs/data/catalog.json` (contract: `CLAUDE.md`, scope rules: `DECISIONS.md`).

```
channels.json ─► fetch.py ─► cache/raw_<channelId>.json
                                   │
GeoNames (data/) ─► gazetteer.py ─►│ extract.py (title first, description second)
                                   ▼
        llm_extractions.json ─► overrides.json ─► build.py ─► out/catalog.json
                                                              out/review.html
                                                              out/llm_queue.json
```

## Usage
```sh
python3 pipeline/build.py            # fetch (cached) -> extract -> catalog + review page
python3 pipeline/build.py --refresh  # re-fetch from YouTube first (the only thing that uses the API)
python3 pipeline/build.py --install  # also copy catalog.json to docs/data/catalog.json

python3 -m venv pipeline/.venv && pipeline/.venv/bin/pip install pytest   # once
pipeline/.venv/bin/pytest pipeline/tests
```
- `YOUTUBE_API_KEY` is read from the repo-root `.env` (sent only as the `X-Goog-Api-Key` header).
  Re-runs make **zero API calls** unless `--refresh`.
- First run downloads GeoNames `JP.zip` + `admin1CodesASCII.txt` into `data/` (once).
- Everything under `cache/`, `data/`, `out/`, `.venv/` is gitignored. `overrides.json`,
  `llm_extractions.json`, `aliases.json`, `channels.json` are meant to be committed.
- More channels: add `{"handle": "@Name"}` and/or `{"id": "UC..."}` to `channels.json`.
  A handle that cannot be resolved falls back to one `search.list` call (then copy the id into the file).

## How extraction works
1. Non-Japan videos are skipped (foreign place keywords, Thai/Hangul script, flag emoji other than the Japanese one).
2. Place names in the title are matched against GeoNames (Japanese *and* romanized names; the Maibaru
   titles are Japanese). A prefecture named in the title/hashtags (or a clear anchor town) makes
   other prefectures' lookalikes unlikely, and decides ambiguous names. Weak names and English words don't match.
3. Chapter lines (`03:12 尾道`) and the intro blurb add places; links, affiliate text and the
   Google-Maps lists are ignored.
4. Scope: 1 place = spot; 2-6 = multi (route when the title has route cues: 鉄道, 縦断, "to", →, cycling...);
   only a prefecture / named region = region; more than `MAX_PLACES_PER_VIDEO` (6) = region with the
   majority prefecture as `regionId`. All thresholds and cue lists are constants at the top of `extract.py`.
5. Confidence: `high` clear title matches, `medium` context-resolved or description-only,
   `low` ambiguous (or a prefecture-only title that lists sights we couldn't place),
   unresolved = not in the catalog. `manual` = an override was applied.

## Review and fix workflow
1. `python3 pipeline/build.py`, open `pipeline/out/review.html`. Flagged rows come first (⚠: places pinned by
   name lookup instead of GeoNames, title matching disagreeing with the LLM, places >150 km apart, low
   confidence). Tick "reviewed" as you go (stored in your browser only) and use "hide reviewed".
   Click a row to zoom the map to it; the filter box searches titles, places, scope, confidence.
2. For a wrong row, open its "override" fold, copy the JSON snippet (pre-filled with the current guess)
   into `overrides.json`, fix it, and re-run `build.py`. Skipped non-Japan videos are listed at the bottom.
3. Videos that are unresolved or low confidence also go to `out/llm_queue.json` (`id`, `title`,
   `description` first 800 chars) unless already in `llm_extractions.json`/`overrides.json`.
   Whoever runs the LLM pass writes results into `llm_extractions.json`.

Precedence: `overrides.json` > `llm_extractions.json` (used for every video it covers) > GeoNames extraction.
LLM place refs are `{"name", "nameJa", "prefecture", "lat", "lon", "kind", "lookup": true}`: they snap to the
GeoNames place of that name if it lies within 15 km (stable `gn:` id), otherwise become `custom:` places.

### Entry format (overrides.json and llm_extractions.json, keyed by YouTube video id)
```jsonc
{
  "abc123XYZ_-": { "exclude": true },                          // no single location (Q&A, tips...)
  "def456": { "places": ["Onomichi, Hiroshima", "Imabari"] },   // scope derived from the places (+ route cues)
  "ghi789": { "scope": "route", "places": ["Onomichi", "Imabari"] },
  "jkl012": { "scope": "region", "region": "Shimane", "places": ["Hagi, Yamaguchi"],
              "anchor": [35.1, 132.6], "note": "free text, ignored by the app" },
  "mno345": { "scope": "spot", "places": [
      { "name": "Secret Beach", "lat": 33.12, "lon": 131.2, "kind": "spot", "prefecture": "Oita" } ] }
}
```
- Fields: `scope` (spot|multi|route|region), `places` (ordered list of refs), `region` (ref or `null`),
  `anchor` (`[lat, lon]`, region scope only), `note`. A field you give **fully replaces** the extracted
  one; fields you omit keep the extracted value. Confidence becomes `manual`.
- Without `scope`: `region` given -> region scope; otherwise it is derived from `places` by the usual rules.
  Region scope without `region` uses the prefecture most places fall in.
- `llm_extractions.json` has the same shape plus `"noLocation": true`; its confidence becomes `medium`.
- Place refs: `"Name"`, `"Name, Prefecture"` (Latin or Japanese; `"Nara, Nara"` is the city, plain
  `"Nara"` the prefecture), `"gn:1854345"` (exact GeoNames id), or a custom place object
  `{"name", "lat", "lon", "kind"?, "prefecture"?}` which gets id `custom:<slug-of-name>` (stable: ratings key on it).
- Keys starting with `_` are ignored. A bad ref, unknown field or invariant violation makes `build.py` fail loudly.

### aliases.json
`{"白川郷": "Shirakawa-go, Gifu"}`: extra names for places GeoNames knows under another name, used when
matching titles. Add one when a sight keeps resolving to the wrong neighbouring town.

## Files
`fetch.py` YouTube channel -> raw cache · `gazetteer.py` GeoNames index · `extract.py` matching + scope rules ·
`refs.py` place references · `catalog.py` overrides/LLM merge + invariants · `review.py` HTML page ·
`build.py` CLI + summary · `tests/` pytest (tiny in-memory gazetteer).

## Enrichment (photos, off-beat, access, Japan Guide)
Run after a catalog change, then `build.py --install` merges the committed results into the catalog:
```sh
python3 pipeline/enrich_wiki.py      # enrichment/wiki.json   — article, pageviews (incl. same-name redirects), photos
python3 pipeline/enrich_access.py    # enrichment/access.json — nearest Shinkansen station / airport (hubs.json)
python3 pipeline/japan_guide.py      # private/japan_guide.json + out/oku-benchmark-japan-guide.json (gitignored)
```
Scores are computed in `enrich_merge.py` (fixed thresholds). Japan Guide scores never leave `private/`
and `out/` (their terms forbid republishing); only page URLs are committed.
