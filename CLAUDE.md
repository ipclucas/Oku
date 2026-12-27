# Oku — personal Japan trip planner (web)

Personal hobby tool for two people (me and my wife), never a product. Map of Japan with a pin per
place covered by travel YouTubers' videos; tap to watch, rate places, filter, and visualize trip
zones. Static site on GitHub Pages; no backend, no accounts, no analytics. Prefer the boring solution.

See `DECISIONS.md` for judgment calls and `PLAN.md` for the phase plan. Don't relitigate decisions.

## Layout
```
docs/                    The app: static files, served as-is by GitHub Pages (no build step; the folder
                         is named docs/ because Pages' "deploy from branch" mode serves main:/docs)
  index.html, app.js     Entry page + UI wiring (ES modules)
  lib/                   Pure logic (catalog indexing, region anchor rule, ratings merge, zones) — unit-tested
  data/catalog.json      Written by the pipeline (`build.py --install`); transport.geojson: rail/expressway lines (`overlays.py`)
  test/                  node --test tests (+ fixtures/sample_catalog.json)
pipeline/                Python 3.10 offline data pipeline → writes docs/data/catalog.json
.githooks/pre-push       Runs both test suites before every push (enable once: git config core.hooksPath .githooks)
```

## Conventions
- Plain HTML/CSS/JS, ES modules, no bundler, no npm dependencies. Libraries from unpkg with pinned
  versions (Leaflet 1.9.4, Leaflet.markercluster). Map: OpenFreeMap "bright"
  vector style with English labels (MapLibre GL inside Leaflet, keyless); GSI "pale" tiles are the fallback.
- Pure logic lives in `docs/lib/*.js` with no DOM access, so `node --test docs/test/*.test.js` can run it.
- Run locally: `python3 -m http.server -d docs 8000` (or the `oku-web` entry in .claude/launch.json) (ES modules and fetch() don't work from file://).
- Deploy = push to `main`; Pages serves `main:/docs` at https://ipclucas.github.io/Oku/ (~1 min).
  `docs/.nojekyll` stops Jekyll processing. No GitHub Actions workflow on purpose (DECISIONS.md).
- Tests: `node --test docs/test/*.test.js` (Node 21 is installed) and `pipeline/.venv/bin/pytest pipeline/tests`.
- The repo is PUBLIC. Never commit ratings exports, `.env`, or anything personal.
- Secrets: `YOUTUBE_API_KEY` lives in `.env` (gitignored). Load it from there; never print, log,
  hardcode, or commit it. Send it as the `X-Goog-Api-Key` header, never in a URL.

## Catalog contract (`docs/data/catalog.json`, schemaVersion 1)
The pipeline and app are linked only by this file. JS reader: `docs/lib/catalog.js`.
```jsonc
{
  "schemaVersion": 1,
  "generatedAt": "ISO-8601",
  "channels": [{ "id": "UC…", "title": "Maibaru Travel" }],
  "places": [{
    "id": "gn:1854345",          // "gn:<geonameid>" from GeoNames, or "custom:<slug>" from overrides. STABLE — ratings key on it.
    "name": "Onomichi", "prefecture": "Hiroshima",   // prefecture may be null
    "lat": 34.41, "lon": 133.20,
    "kind": "city",              // spot|city|town|village|island|area|prefecture|region
    // optional enrichment (pipeline/enrich_merge.py; DECISIONS.md "Computed place info"):
    "wiki": {"title", "url", "description", "extract"} | null,
    "photos": [{"src", "caption", "credit", "sourceUrl", "articleUrl"}],   // Wikimedia, show the credit
    "offbeat": 1-5, "access": 1-5, "accessHub": {"name", "kind": "shinkansen"|"airport", "km"},
    "japanGuideUrl": "https://www.japan-guide.com/…"    // link only — scores are private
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
python3 pipeline/enrich_wiki.py [ids]  # Wikipedia article, pageviews, photos (cached; ids = only those places)
python3 pipeline/enrich_access.py      # nearest Shinkansen station / airport
python3 pipeline/japan_guide.py        # PRIVATE scores → pipeline/private/ + out/oku-benchmark-japan-guide.json
python3 pipeline/build.py --install    # copy catalog into docs/data/
python3 pipeline/overlays.py           # rail/expressway lines → docs/data/ (only for a new yearly MLIT edition)
pipeline/.venv/bin/pytest pipeline/tests
```
Manual fixes go in `pipeline/overrides.json` (places), `pipeline/wiki_overrides.json` (place id → article),
`pipeline/japan_guide_overrides.json` (place id → URL or null). The JS tests use `docs/test/fixtures/sample_catalog.json`,
not the real catalog.
