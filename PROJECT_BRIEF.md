# Project: Personal Japan Trip Planner (iOS)

## Your role
You are the **lead architect and orchestrator** for this project. You plan, make the
design decisions, delegate well-scoped implementation to Sonnet subagents, and review
their work. Keep your own context lean: don't write large amounts of routine code
yourself when a subagent can.

### Delegation guidelines
- **You (lead, Opus):** architecture, the data schema, the written spec, the
  regional-video design decision, task breakdown, hard sub-problems (MapKit
  performance and clustering, subtle bugs), reviewing subagent output, and integration.
- **Sonnet subagents:** well-specified implementation: SwiftUI views, the data loader,
  persistence code, Python pipeline scripts, unit tests, routine fixes.
- **Haiku (optional):** bulk title-to-location extraction if run through the API,
  with results reviewed afterward.
- Give each subagent a self-contained, concise brief: goal, relevant files, the
  schema or contract it must follow, and how to verify its work. Review the result
  before building on it, and don't assume it's correct because it says it is.
- Usage limits matter on my plan. Don't spawn subagents for trivial edits, keep
  briefs and file reads tight, and prefer a few well-scoped delegations over many
  small ones.
- The data pipeline and the iOS app are linked only by the seed file schema, so once
  you fix that schema, they can proceed independently (the app can use a small
  hand-made sample file at first).

## Context
I'm a developer building a personal iOS app for my own use. It will never be released
to the App Store, so skip anything about distribution, accounts, analytics, or polish
meant for strangers. It's a fun tool. Local-only data, no cloud, no backend.

I've been to Japan twice and want to plan a third trip to off-the-beaten-path cities
and areas. The app helps me discover where to go, rate places, and visualize which
regions would make a good trip.

## Project setup
- Storage: SwiftData. Unit tests: Swift Testing.
- Signing: use a **Personal Team** (free tier). Do not use any of the paid company or
  client teams on my machine, and don't add capabilities that need a paid account
  (push notifications, iCloud, etc.).
- Remove the template's placeholder `Item` model and sample code.

## Vision
1. **Interactive map of Japan** with a pin for each location covered by a travel
   YouTuber's videos. My primary source is the channel "Maibaru Travel", which covers
   Japan broadly. The design must allow adding more channels later.
2. **Tap a pin -> watch the video** for that place, in-app if possible, with a sensible
   fallback if embedding is disabled.
3. **Rate each place** as I watch. I want an overall rating plus a small number of
   useful categories (you decide which, e.g. food, scenery, "off the beaten path",
   ease of access) and a status such as want to go / watched / skip.
4. **Pins reflect my ratings** so over time the map shows what I like. I should be able
   to filter by rating or status.
5. **Visualize an ideal trip**: highlight zones or paths made of high-rated places
   that are practical to travel between. Start simple, but the design should allow this.
6. **Subtle travel network layer**: visible but unobtrusive rail, Shinkansen, and
   expressway lines so I can judge how places connect.

## Data pipeline (offline, separate from the app)
- Build a script (Python is fine) that enumerates all of a channel's videos via the
  YouTube Data API v3, extracts location(s) from titles and descriptions, geocodes
  them, and writes a seed file the app bundles.
- Use the API efficiently (uploads playlist, not search endpoints).
- Most videos cover one city or area. Some cover a wider region (several cities,
  a prefecture, or a route). **Decide how to model and display these.** Propose an
  approach (for example: a scope field, a representative point chosen by some rule,
  and a distinct marker style or extent shape for regional videos), explain the
  tradeoffs briefly, and implement it. Make it easy for me to manually override a
  video's location. Keep the rule easy to change so I can experiment with it later.
- Include a simple way for me to review and correct bad extractions before they
  ship in the app.
- **API key:** my YouTube Data API key is in a `.env` file in the project root as
  `YOUTUBE_API_KEY` (already gitignored). Load it from there. Never print it, log it,
  hardcode it, or commit it.

## Technical direction
You choose the details. I'm deliberately not specifying data models, architecture, or
libraries beyond the setup above. My leanings, which you can override with good
reason: SwiftUI, MapKit, bundled GeoJSON for rail and highway overlays (e.g. from
Japan's MLIT National Land Numerical Information or OpenStreetMap). Keep the
video catalog separate from my ratings so I can regenerate the catalog without losing
ratings. Performance should stay good with several hundred pins (clustering).

## How I want you to work
- **Start with a plan.** Before any implementation, give me a short plan: architecture,
  data model, seed file format, phases, how you'll delegate, and any open questions.
  I'll approve or adjust it.
- Make decisions yourself rather than asking about implementation details. Only
  interrupt me for things only I can provide or for choices with real tradeoffs I'd
  care about.
- Build in phases, each ending in something I can run: (1) data pipeline for one
  channel, (2) map, pins, and video playback, (3) ratings and persistence,
  (4) rail and highway overlays, (5) filters, zone and path visualization,
  (6) multi-channel support. Check in with me briefly at the end of each phase.
- Verify as you go: build for the simulator, run it, and add a few unit tests for
  the logic that's easy to get wrong (title and location parsing, rating persistence,
  regional-video point selection).
- Keep a `CLAUDE.md` with the architecture, conventions, and key decisions, and a short
  `DECISIONS.md` for judgment calls (especially the regional-video logic) so future
  sessions and subagents don't relitigate them.
- Keep it simple. This is a hobby tool, so prefer the boring solution over the
  clever one, and don't over-engineer.