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
  - Pins are small dots; regional places get a hollow ring.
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

## Phase 3 — Ratings (per person)
- **Who's rating:** on first visit the page asks "Who's rating?" and stores the name in
  localStorage. It can be switched from a menu.
- **Rating form** in the place panel:
  - Overall, 1–5 stars.
  - Food, Scenery, Off-the-beaten-path and Ease of access, each 1–5 and optional.
  - Status: new, watched, want to go or skip.
  - Notes.
  - Changes save automatically.
  - Playing a video moves a "new" place to "watched".
- **Pins reflect your own ratings only:** colour shows the overall score, a glyph shows the
  status, and skipped places are faded.
- **Storage:** the key is `oku.ratings.<rater>` in localStorage, and the page calls
  `navigator.storage.persist()`.
- **Export and import:**
  - Export downloads `oku-ratings-<rater>-<date>.json`.
  - Import merges a file, keeping whichever rating is newer for each place.
  - A banner appears when the last export is more than 7 days old.
- **Export format:**
  ```jsonc
  { "schemaVersion": 1, "rater": "lucas", "exportedAt": "ISO-8601",
    "ratings": { "<placeId>": { "overall": 4, "food": 5, "scenery": null, "offbeat": 3, "access": 2,
                                "status": "wantToGo", "notes": "…", "updatedAt": "ISO-8601" } } }
  ```
  Ratings for places no longer in the catalog are kept and listed in a small "orphans" section.
- **Installable:** a web manifest and icons, so "Add to Home Screen" works. That also exempts the
  site from Safari's 7-day eviction of site data.
- **Tests:** import/merge, the export format, and orphan handling.

## Phase 4 — Rail and expressway overlay
- `pipeline/overlays.py` turns government data from MLIT's National Land Numerical Information into
  simplified GeoJSON in `docs/data/`, aiming for a few MB:
  - railways (N02): Shinkansen, JR and major private lines
  - expressways (N06)
- Faint lines are drawn under the pins, with a toggle for each layer.
- Attribution: 国土数値情報 (MLIT).

## Phase 5 — Filters, trip zones, Compare
- **Filters:** minimum overall rating, status, category minimums, scope, and channel (from phase 6).
- **Zones:**
  - Group high-rated places (overall ≥ 4, or "want to go") when they're within about 60 km of each
    other.
  - Draw each group as a padded outline coloured by its average rating.
  - Suggest a path through each group: nearest neighbour, then a 2-opt cleanup.
  - Show the total distance.
  - Thresholds can be adjusted on the page.
- **Compare view:**
  - Load two export files with a file picker; nothing is uploaded.
  - For each place, show both scores side by side, plus a combined score.
  - List places both of us rated highly or both marked "want to go", and the biggest disagreements.
  - Zones can use the combined score.
- **Tests:** clustering, the outline shape, the suggested path, and combining ratings.

## Phase 6 — More channels
- Add channels to `pipeline/channels.json`; each new channel gets its own extraction and translation
  pass.
- In the app: a channel filter, plus a channel label on each video.
