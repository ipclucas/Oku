# Decisions

Short log of judgment calls. Change by editing here, not by drifting in code.

## Ratings are per place, not per video (user-approved)
Pins are places; a place can have many videos (and later many channels). Rating = overall 1–5,
categories Food / Scenery / Off-the-beaten-path / Ease of access (1–5 each, optional), status
(new / watched / wantToGo / skip), notes. Pin color = overall rating, glyph = status.

## Regional videos: `scope` field
- **spot** — one place. Pin at that place.
- **multi** — 2–6 unordered places. Video listed under each place's pin; when selected, the
  places are outlined together.
- **route** — 2–6 ordered places (a walk, ride, drive). Same as multi, but selected → polyline in order.
- **region** — prefecture / named area, or more than 6 places (`MAX_PLACES_PER_VIDEO = 6` in the
  pipeline). One pin on the region place (`regionId`) with the distinct "regional" marker; member
  `placeIds` only define its extent and anchor, they don't get pins from this video.

A place gets a pin if any spot/multi/route video lists it, or any region video uses it as `regionId`.

Tradeoffs: attaching multi/route videos to every place makes them findable from each, at the cost
of some repetition. Region videos stay one pin rather than scattering pins. Revisit once real data
is on the map (user plans to experiment).

## Region pin position: `RegionAnchorRule` (app side)
The rule lives in the app (`docs/lib`) so it can be changed without re-running the pipeline. Precedence:
1. video `anchor` override (from pipeline overrides) wins;
2. default rule `medoid` of member places (the member minimizing summed distance to the others —
   always a real place, never the sea, unlike a centroid) when there are ≥2 members;
3. otherwise the region place's own coordinate (GeoNames).
Alternatives kept selectable for experiments: `centroid`, `first`, `regionPlace`.

## Location extraction
Maibaru Travel titles are Japanese and only ~56 of ~300 videos are about Japan, so:
1. Non-Japan videos are skipped by a keyword/script/flag filter (a Haiku pass double-checks the skipped list).
2. GeoNames JP matching (Japanese + romanized names) gives a first guess and the coordinates.
3. A Haiku subagent pass, run from Claude Code (no Anthropic API key), extracts places for **every**
   Japan video; it beats GeoNames because substring matching misfires on Japanese titles
   (谷中銀座 → "Ginza", 鶴岡八幡宮 → "Hachiman"). Its place refs carry lat/lon and snap to the
   GeoNames place of the same name within 15 km (stable `gn:` id), else become `custom:` places.
   Results live in `pipeline/llm_extractions.json` (committed) and are never re-run; new videos
   show up in `pipeline/out/llm_queue.json` for the next pass.
   LLM coordinates are unreliable (often 20–90 km off), so `pipeline/geocode.py` replaces them with
   OpenStreetMap Nominatim hits for the Japanese name inside the stated prefecture before the build.
4. `pipeline/overrides.json` (manual) always wins.

## Web app instead of iOS (2026-12, user-approved)
Started as SwiftUI/MapKit; switched to a static web app on GitHub Pages. Reasons: free Personal Team
iOS builds expire after 7 days; watching 20–30 min videos and comparing regions is a big-screen
activity; two people need access without a laptop running; YouTube embeds and map overlays are
simpler on the web. The Swift code is in git history (commit f72f327) if ever wanted.

## Two raters, independent, combined by file (user-approved)
Me and my wife rate separately, each in our own browser (localStorage, keyed by rater name).
Nobody sees the other's ratings while rating. To combine: each exports a JSON file, AirDrops it, and
the Compare view loads both files. Nothing is uploaded or committed (the repo is public).
Risk: Safari evicts site data after 7 days without a visit unless the site is added to the Home
Screen — so the app is installable (web manifest), asks for persistent storage, and nags when the
last export is older than 7 days.

## Deploy: Pages "from branch" (main:/docs), no Actions workflow (user-approved)
Simplest setup with nothing to maintain. The tradeoff is the app folder being called `docs/` and no
server-side test gate; a local `.githooks/pre-push` hook runs the tests before every push instead.

## Map: Leaflet + markercluster, GSI tiles
Leaflet is what the review page already uses; markercluster handles several hundred pins.
GSI "pale" tiles are keyless and allowed from any origin (tile.openstreetmap.org blocks file://
pages; CARTO now needs a key).
