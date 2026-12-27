# Decisions

Short log of judgment calls. Change by editing here, not by drifting in code.

## Ratings are per place, not per video (user-approved, revised 2026-12)
Pins are places; a place can have many videos (and later many channels). Each person rates:
**Overall** 1–5 — a standalone gut rating, NOT an average of the others (an average punishes places
that are great at one thing); **Food** and **Scenery** 1–5 (optional, informative, usable as filters);
**status** (new / watched / wantToGo / skip); **notes**.
"Off the beaten path" and "Ease of access" are not rated — they're computed (below), because a video
can't tell you either.

## Computed place info (public, in the catalog)
- **Off the beaten path (1–5):** from English Wikipedia monthly pageviews (foreign-tourist interest);
  no article counts as most off-beat. Fixed thresholds (not percentiles, so scores don't drift as the
  catalog grows) in `pipeline/enrich_merge.py`. That's the public score in the catalog. Once the
  private Japan Guide benchmark is imported (below), the app recomputes it in the browser with the
  Japan Guide **review count** weighted 3× the Wikipedia score (user-approved 2026-12-16: reviews are a
  better popularity signal than English Wikipedia reading). Constants in `docs/lib/scores.js`
  (≥1000 reviews → 1, ≥400 → 2, ≥150 → 3, ≥50 → 4, else 5); the private numbers never leave the browser.
- **Ease of access (1–5):** straight-line km to the nearest fast-transport hub (Shinkansen station or
  major airport), bucketed. Crude but explainable; thresholds are constants in the pipeline.
- **Photos:** 3–4 Wikimedia Commons / Wikipedia images of the place and its most-viewed nearby
  landmarks, shown with a credit line (author, license, link). Japan Guide photos need permission.

## Japan Guide ratings: private benchmark file (user-approved)
japan-guide.com shows a user-review score + count per destination and sight (e.g. Tokyo 4.6 (6,685)).
Their terms allow personal non-commercial use but forbid redistribution "that includes publishing on
a personal web site", so the scores never go into the public catalog, repo, or site. The pipeline
fetches them politely (cached) into a gitignored benchmark file; each of us imports it into the app
once (AirDrop). The public catalog may hold the Japan Guide *URL* for a place (a link is fine).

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

## Map: Leaflet + markercluster, English OpenFreeMap (user request, 2026-12-26)
Leaflet is what the review page already uses; markercluster handles several hundred pins.
Basemap: OpenFreeMap "bright", a keyless vector style whose labels we rewrite to English
(`docs/lib/basemap.js`), drawn by MapLibre GL inside Leaflet. If it can't load, the app falls back to
GSI "pale" tiles (Japanese labels, whose white city circles look like our "no score" pins).
Rejected: GSI English (stops at zoom 11, strong terrain colours), Esri Street (busy, half Japanese up
close), CARTO (needs a key), tile.openstreetmap.org (Japanese labels, blocks file:// pages).
Clicking empty map deselects, after 250 ms so a double-click zoom keeps the selection.

## Pins: "Colour pins by" switch, not double encoding
A pin is too small for two colour scales (e.g. fill + border). The pin colour shows one thing at a
time — my rating (default), Japan Guide score, off-beat, or access — chosen by a switch. Unrated places
are hollow dots.

## Clustering: only when pins would cover each other (user feedback, 2026-12-26)
The point of the map is seeing liked vs. disliked areas at a glance, so pins stay separate as long as
possible: `maxClusterRadius` is 5px (was 45), and pins shrink and lose their status glyph at zoom ≤ 6.
Clusters that remain are a ring showing the mix of scores inside (`clusterMix`), never a plain colour.
Scored pins draw above unscored ones.
Every pin is a dot, regions included; the score is always the fill. The outline is dark because light
maps swallow a white one. Rating while pins are coloured by something else shows a toast saying so.

## Train and expressway lines (phase 5, 2026-12-26)
MLIT 国土数値情報 N02 (railways) and N06 (expressways), 2025 editions, CC BY 4.0 — credited in the map
corner. Merged and simplified to within 60–100 m by `pipeline/overlays.py`. MapLibre draws them beneath
the place names (`withTransport` in `docs/lib/basemap.js`), so they stay subtle. Three switches, all on by
default; local trains only from zoom 7, as a solid line
as thick as the expressways (dashes looked like prefecture borders). The backup GSI map can't draw them, but shows its own railways.
Access scores still use straight-line distance.
