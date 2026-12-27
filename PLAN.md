# Plan

Each phase ends with something usable on the deployed site, then a short check-in.
Decisions behind this live in `DECISIONS.md`.

## Phase 1 — Data pipeline ✅
YouTube fetch → place extraction (GeoNames + Haiku + Nominatim) → English titles → `docs/data/catalog.json`.
Review page (`pipeline/out/review.html`) for checking and correcting extractions.
GitHub Pages serving `docs/` from `main` (placeholder page showing catalog stats); pre-push test hook.

## Phase 2 — Map, pins, video player ✅
- **Logic:** `docs/lib/catalog.js` loads the catalog and builds its indexes. It ports the rules
  from the Swift `CatalogStore`:
  - `pinnedPlaces`: spot/multi/route places plus region places; region members get no pin.
  - `videosForPlace`: newest first.
  - `memberPlaces`
  - `pinCoordinate`, which uses `regionAnchor` (medoid, centroid, first or region place; an
    override always wins).
  - Tests cover these with the sample fixture.
- **Map:**
  - Full-screen Leaflet map with GSI tiles and markercluster.
  - Pins are small dots; regional places are dots too (user, 2026-12-26).
  - Clicking a cluster zooms in with padding.
- **Place panel:** a side panel on desktop and a bottom sheet on a phone. It shows:
  - the name, prefecture and kind
  - its videos, each with a thumbnail, the English title with the Japanese below, duration,
    a scope caption like "Route · 3 places", and chips for the video's other places
- **Extents:** while a place is selected, its videos are drawn on the map. Routes are a solid
  line, multi-place videos a dashed line, and regions a shaded circle.
- **Player:** the YouTube IFrame API inside the panel. Non-embeddable videos, and any player
  error, fall back to an "Open in YouTube" button.
- **Checkpoint:** the deployed site works on a laptop and on an iPhone.

## Phase 3 — Enrichment (pipeline) ✅
Standalone scripts, each writing a JSON keyed by place id; `build.py` merges the public ones.
- `enrich_wiki.py` → `pipeline/enrichment/wiki.json` (committed):
  - per place: its English Wikipedia article (title, URL, short description) and monthly pageviews
  - 3–4 photos of the place and its most-viewed nearby landmarks, each with credit (author, license,
    Commons link)
- `enrich_access.py` → `pipeline/enrichment/access.json` (committed):
  - Shinkansen stations (Wikidata) plus major airports
  - per place: the nearest hub and its straight-line km
- `japan_guide.py` → `pipeline/private/japan_guide.json` (gitignored):
  - matches places to japan-guide.com destination and sight pages
  - stores score, review count and URL
  - fetches politely (cached, about 1 request a second)
  - writes `out/oku-benchmark-japan-guide.json` for importing into the app
- `build.py` adds these optional fields to each place in the public catalog (still schemaVersion 1):
  `wiki`, `photos`, `offbeat` (1–5), `access` (1–5), `accessHub`, `japanGuideUrl`.
  The bucket thresholds are constants.
- Tests: the off-beat and access bucketing, and Japan Guide name matching.
- Review page: shows photos, the computed scores and the Japan Guide match, so we can check them.

## Phase 4 — Place panel redesign + ratings (per person) ✅
- MacBook-first. The panel (about 440px) is laid out like Google Maps, top to bottom:
  - a photo strip with credits
  - the name and prefecture
  - info badges: `Japan Guide 4.2 (2.3k) ↗` (if the benchmark is imported), `Off the beaten path ●●●●○`,
    `Access ●●○○○ · 18 km to Nagano Stn`
  - **Your rating**: large Overall stars, status buttons, Food and Scenery, notes
  - videos, with the player and the YouTube link
- **Who's rating:** a first-visit prompt that stores the name in localStorage, switchable from a menu.
- **Ratings:** stored under `oku.ratings.<rater>` in localStorage, with `navigator.storage.persist()`.
  Changes save automatically. Playing a video moves a "new" place to "watched".
- **Export and import:**
  - Export downloads `oku-ratings-<rater>-<date>.json`.
  - Import merges a file, keeping the newer rating per place.
  - A nag appears when the last export is more than 7 days old.
  - The same import button loads the Japan Guide benchmark file (it's recognised by its `kind`).
    Once loaded, off-beat is recomputed in the browser with Japan Guide review counts weighted 3×
    (`docs/lib/scores.js`).
- **Export format:**
  ```jsonc
  { "schemaVersion": 1, "kind": "oku-ratings", "rater": "lucas", "exportedAt": "ISO-8601",
    "ratings": { "<placeId>": { "overall": 4, "food": 5, "scenery": null,
                                "status": "wantToGo", "notes": "…", "updatedAt": "ISO-8601" } } }
  ```
  Ratings for places no longer in the catalog are kept and listed as orphans.
- **"Colour pins by" switch:** my rating (default), Japan Guide, off-beat or access. Unrated places are
  hollow; a glyph shows status; skipped places are faded.
- **Installable:** a web manifest and icons for Add to Home Screen / Add to Dock, so Safari keeps the
  stored data.
- **Tests:** rating import and merge, the export format, orphans, and pin colour scales.

## Phase 5 — Rail and expressway overlay ✅
- `pipeline/overlays.py` turns MLIT National Land Numerical Information data into simplified GeoJSON,
  `docs/data/transport.geojson` (0.6 MB):
  - railways (N02): Shinkansen, JR and major private lines
  - expressways (N06)
- Lines are drawn under the place names and pins, with a menu switch for each kind. Attribution: 国土数値情報 (MLIT).
- Optionally, access could later use rail lines instead of straight-line distance.

## Phase 6 — Filters, trip zones, Compare
- **Filters:** minimum overall rating, status, Food and Scenery minimums, off-beat, access, Japan Guide
  score, scope, and channel.
- **Zones:**
  - Group high-rated places (overall ≥ 4, or "want to go") when they're within about 60 km of each
    other.
  - Draw each group as a padded outline coloured by its average rating.
  - Suggest a path through each group: nearest neighbour, then a 2-opt cleanup.
  - Show the total distance.
  - Thresholds can be adjusted on the page.
- **Compare view:**
  - Load two exported rating files with a file picker; nothing is uploaded.
  - Show both scores side by side, plus a combined score.
  - List places both of us rated highly or both marked "want to go", and the biggest disagreements.
  - Zones can use the combined score.
- **Tests:** clustering, the outline shape, the suggested path, and combining ratings.

## Phase 7 — More channels
- Add channels to `pipeline/channels.json`; each new channel gets its own extraction and translation
  pass.
- In the app: a channel filter, plus a channel label on each video.
