# Oku — personal Japan trip planner (iOS)

Personal hobby app, never shipped. Map of Japan with a pin per place covered by travel
YouTubers' videos; tap to watch, rate places, filter, and visualize trip zones.
Local-only: no backend, no accounts, no analytics. Prefer the boring solution.

See `DECISIONS.md` for judgment calls (regional videos, rating model). Don't relitigate them.

## Layout
```
Oku/                     SwiftUI app (Xcode file-synced groups: new files are picked up automatically)
  Catalog/               Codable catalog structs + CatalogStore (read-only, in memory)
  Ratings/               SwiftData models — the ONLY persisted data
  Map/                   MKMapView wrapper (UIViewRepresentable): clustering, overlays, extents
  Places/                Place sheet, rating form, video player (WKWebView)
  Trip/                  Zone/path logic (pure, unit-tested)
  Resources/             catalog.json (+ later rail/expressway GeoJSON)
OkuTests/                Swift Testing
pipeline/                Python 3.10 offline data pipeline → writes Oku/Resources/catalog.json
```

## Conventions
- iOS 26.0, SwiftUI, Swift 5 mode with `SWIFT_DEFAULT_ACTOR_ISOLATION = MainActor`.
  Value types used off the main actor (Codable models, pure logic) are marked `nonisolated`.
- Signing: Personal Team `QU8L7274P7` only. No capabilities that need a paid account.
- State: `@Observable` stores, injected via `.environment(...)`. SwiftData `@Query` for ratings.
- Map is UIKit `MKMapView` (SwiftUI `Map` can't cluster). Clustering via `clusteringIdentifier`.
- Tests: Swift Testing (`import Testing`, `@Test`, `#expect`) in OkuTests; pytest in pipeline/tests.
- Build: `xcodebuild -project Oku.xcodeproj -scheme Oku -destination 'platform=iOS Simulator,name=iPhone 17 Pro' build`
  (use `xcrun simctl list devices available` if that device doesn't exist).
- Secrets: `YOUTUBE_API_KEY` lives in `.env` (gitignored). Load it from there; never print, log,
  hardcode, or commit it. Send it as the `X-Goog-Api-Key` header, never in a URL.

## Catalog contract (`Oku/Resources/catalog.json`, schemaVersion 1)
The pipeline and app are linked only by this file. Swift mirror: `Oku/Catalog/CatalogModels.swift`.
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

## Ratings (SwiftData)
Keyed by `placeId` string, never by a relationship to catalog objects, so regenerating the
catalog never loses ratings. Ratings for places missing from the catalog are kept (orphans).

## Pipeline workflow (details: `pipeline/README.md`)
```
python3 pipeline/build.py              # cached fetch → extract → out/catalog.json, out/review.html, out/llm_queue.json
python3 pipeline/build.py --refresh    # re-fetch from YouTube (only step that uses quota)
# new videos in out/llm_queue.json → run a Haiku subagent pass with pipeline/LLM_PROMPT.md,
# merge into pipeline/llm_extractions.json; titles in out/translate_queue.json → Haiku translation pass
# (same file) → merge into pipeline/translations.json; then:
python3 pipeline/geocode.py            # fix LLM coordinates via OSM Nominatim (cached, 1 req/s)
python3 pipeline/build.py --install    # copy catalog into Oku/Resources/
pipeline/.venv/bin/pytest pipeline/tests
```
Manual fixes go in `pipeline/overrides.json`. The Swift tests use `OkuTests/Fixtures/sample_catalog.json`,
not the real catalog.
