# Haiku extraction prompt

Used for `out/llm_queue.json` → `llm_extractions.json`. Run as a Claude Code subagent with
model `haiku` (no API key), ~30 videos per agent. Replace `<IN>` / `<OUT>` with scratch paths, merge
the outputs into `llm_extractions.json`, then run `geocode.py` (LLM coordinates are unreliable).
Spot-check romaji names and `kind` values afterwards (Haiku tends to garble romaji and invent kinds).

---

Extract Japanese travel locations from YouTube video titles and descriptions. Input: `<IN>`, a JSON
array of `{id, title, description}`. The titles are mostly Japanese. Descriptions may contain chapter
lines like `03:12 尾道`, which are a strong signal for the places visited.

Read the file, then write `<OUT>`. It must be a single JSON object keyed by video id, with exactly one
entry per input video. Use your own knowledge to do the extraction. Don't edit any other file.

Each entry is one of these two forms:

1. A video with no specific destination in Japan, such as a channel announcement, a recap or a
   non-Japan trip: `{"noLocation": true, "note": "<why, short>"}`
2. Otherwise: `{"scope": "spot"|"multi"|"route"|"region", "places": [PLACE...], "region": PLACE|null,
   "note": "<short English gloss of the title>"}`

PLACE = `{"name": "<common English/romaji name>", "nameJa": "<Japanese name as written>",
"prefecture": "<prefecture in English>", "lat": <number>, "lon": <number>, "kind": "<kind>", "lookup": true}`

`kind` is one of: spot, city, town, village, island, area, prefecture, region.

Rules:
- **Places are the destinations visited**, in the order the video visits them. List the town or city,
  and add a notable sight as its own place only when it lies more than about 10 km outside the town.
  Don't list the departure city.
- At most 6 places.
- **scope**: one destination → "spot". 2–6 destinations → "route" if the video travels along a line
  (a train line, road trip, hike or cycling), otherwise "multi".
- **Region scope**: use it for a whole prefecture or named area without clear specific towns, or for
  more than 6 places. Set "region" to that prefecture or area. "places" holds up to 6 members and may
  be empty.
- Non-region scopes must have `"region": null`.
- **Watch for substring traps**: 谷中銀座 is not Ginza, and 鶴岡八幡宮 is not a town called Hachiman.
- **Accuracy over completeness.** Leave out places you're unsure of, and never invent ones that aren't
  named in the title or description.

Check that the output parses as JSON and has one key per input id. Reply with the count of entries
and the noLocation ids.

---

# Haiku title-translation prompt

Used for `out/translate_queue.json` → merge into `translations.json` (`{video id: English title}`).

Translate YouTube travel-video titles (mostly Japanese) into natural English. Input: `<IN>`, a JSON
array of `{id, title}`. Write `<OUT>`: one JSON object `{"<id>": "<English title>"}` with one entry
per input id.

Style:
- Natural and concise, at most about 90 characters. Keep the structure, separating segments with " | ".
- Romanize place names with standard spellings, and keep natural Japanese terms (onsen, ryokan, -juku).
- Drop emoji and decorative symbols, but keep episode markers like "EP.3".
- If a title is already English, return it cleaned up.

Verify the output parses and has one key per input id. Reply with the count only.
