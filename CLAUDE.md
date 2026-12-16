# Oku — personal Japan trip planner (web)

Personal hobby tool for two people (me and my wife), never a product. Map of Japan with a pin per
place covered by travel YouTubers' videos; tap to watch, rate places, filter, and visualize trip
zones. Static site on GitHub Pages; no backend, no accounts, no analytics. Prefer the boring solution.

See `DECISIONS.md` for judgment calls and `PLAN.md` for the phase plan. Don't relitigate decisions.

## Layout
```
web/                     The app: static files, deployed as-is to GitHub Pages (no build step)
  index.html, app.js     Entry page + UI wiring (ES modules)
  lib/                   Pure logic (catalog indexing, region anchor rule, ratings merge, zones) — unit-tested
  data/catalog.json      Written by the pipeline (`build.py --install`); later rail/expressway GeoJSON
  test/                  node --test tests (+ fixtures/sample_catalog.json)
pipeline/                Python 3.10 offline data pipeline → writes web/data/catalog.json
.github/workflows/pages.yml   Deploys web/ to GitHub Pages on push to main
```

## Conventions
- Plain HTML/CSS/JS, ES modules, no bundler, no npm dependencies. Libraries from unpkg with pinned
  versions (Leaflet 1.9.4, Leaflet.markercluster). Map tiles: GSI "pale" (keyless; attribution 地理院タイル).
- Pure logic lives in `web/lib/*.js` with no DOM access, so `node --test web/test` can run it.
- Run locally: `python3 -m http.server -d web 8000` (ES modules and fetch() don't work from file://).
- Tests: `node --test web/test` (Node 21 is installed) and `pipeline/.venv/bin/pytest pipeline/tests`.
- The repo is PUBLIC. Never commit ratings exports, `.env`, or anything personal.
- Secrets: `YOUTUBE_API_KEY` lives in `.env` (gitignored). Load it from there; never print, log,
  hardcode, or commit it. Send it as the `X-Goog-Api-Key` header, never in a URL.

## Catalog contract (`web/data/catalog.json`, schemaVersion 1)
The pipeline and app are linked only by this file. JS reader: `web/lib/catalog.js`.
```jsonc
{
  "schemaVersion": 1,
  "generatedAt": "ISO-8601",
  "channels": [{ "id": "UC…", "title": "Maibaru Travel" }],
  "places": [{
    "id": "gn:1854345",          // "gn:<geonameid>" from GeoNames, or "custom:<slug>" from overrides. STABLE — ratings key on it.
    "name": "Onomichi", "prefecture": "Hiroshima",   // prefecture may be null
    "lat": 34.41, "lon": 133.20,
    "kind": "city"               // spot|city|town|village|island|area|prefecture|region
  }],
  "videos": [{
    "id": "<youtube id>", "channelId": "UC…", "title": "…", "publishedAt": "ISO-8601",
    "titleEn": "…",              // English translation (pipeline/translations.json), may be null
    "durationSec": 1260,         // may be null
    "embeddable": true,          // from videos.list status.embeddable
    "scope": "spot",             // spot|multi|route|region (see DECISIONS.md)
    "placeIds": ["gn:…"],        // ordered; for region scope these are optional member places
    "regionId": null,            // region scope only: the place that gets the pin
    "anchor": null,              // [lat, lon] manual override for the region pin, else null
    "confidence": "high"         // high|medium|low|manual
  }]
}
```
Invariants: every `placeIds`/`regionId` references an existing place; region-scope videos have a
`regionId`; non-region videos have `regionId: null` and ≥1 placeId. Every place is referenced.
Videos with no location are left out of the catalog (excluded in overrides or unresolved).

## Ratings (per person, in the browser)
Each person rates independently in their own browser (localStorage), keyed by `placeId` — never by
catalog position — so regenerating the catalog never loses ratings; ratings for places missing from the
catalog are kept (orphans). Export/import JSON files are the backup and the way to combine ratings
(AirDrop → Compare view). Format in `PLAN.md` (phase 3).

## Pipeline workflow (details: `pipeline/README.md`)
```
python3 pipeline/build.py              # cached fetch → extract → out/catalog.json, out/review.html, out/llm_queue.json
python3 pipeline/build.py --refresh    # re-fetch from YouTube (only step that uses quota)
# new videos in out/llm_queue.json → run a Haiku subagent pass with pipeline/LLM_PROMPT.md,
# merge into pipeline/llm_extractions.json; titles in out/translate_queue.json → Haiku translation pass
# (same file) → merge into pipeline/translations.json; then:
python3 pipeline/geocode.py            # fix LLM coordinates via OSM Nominatim (cached, 1 req/s)
python3 pipeline/build.py --install    # copy catalog into web/data/
pipeline/.venv/bin/pytest pipeline/tests
```
Manual fixes go in `pipeline/overrides.json`. The JS tests use `web/test/fixtures/sample_catalog.json`,
not the real catalog.
