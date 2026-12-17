// Per-person ratings: storage format, import/merge, export. Pure logic, no DOM or localStorage —
// app.js owns persistence and passes plain objects in and out. Format: PLAN.md phase 4.

export const RATINGS_KIND = 'oku-ratings';
export const BENCHMARK_KIND = 'oku-benchmark';
export const SUPPORTED_FILE_VERSION = 1;
export const STATUSES = ['new', 'watched', 'wantToGo', 'skip'];
export const SCORE_FIELDS = ['overall', 'food', 'scenery'];
export const EXPORT_NAG_DAYS = 7;

export class RatingsFileError extends Error {}

const isScore = v => v === null || (Number.isInteger(v) && v >= 1 && v <= 5);

/** A rating with every field present; unknown fields dropped, bad values reset. */
export function normalizeRating(r = {}) {
  const out = {};
  for (const f of SCORE_FIELDS) out[f] = isScore(r[f] ?? null) ? (r[f] ?? null) : null;
  out.status = STATUSES.includes(r.status) ? r.status : 'new';
  out.notes = typeof r.notes === 'string' ? r.notes : '';
  out.updatedAt = typeof r.updatedAt === 'string' ? r.updatedAt : null;
  return out;
}

/** True if the rating holds nothing worth keeping (so it can be deleted instead of stored). */
export function isEmptyRating(r) {
  return SCORE_FIELDS.every(f => r[f] == null) && (r.status ?? 'new') === 'new' && !(r.notes ?? '').trim();
}

/**
 * Returns a new ratings map with `patch` applied to one place, stamped with `now` (ISO string).
 * Empty ratings are removed.
 */
export function setRating(ratings, placeId, patch, now) {
  const next = { ...ratings };
  const r = normalizeRating({ ...ratings[placeId], ...patch, updatedAt: now });
  if (isEmptyRating(r)) delete next[placeId]; else next[placeId] = r;
  return next;
}

/** Playing a video marks a "new" place as watched; any other status is left alone. */
export function markWatched(ratings, placeId, now) {
  const status = ratings[placeId]?.status ?? 'new';
  return status === 'new' ? setRating(ratings, placeId, { status: 'watched' }, now) : ratings;
}

export function buildExport(rater, ratings, now) {
  return { schemaVersion: SUPPORTED_FILE_VERSION, kind: RATINGS_KIND, rater, exportedAt: now, ratings };
}

export function exportFilename(rater, now) {
  const safe = String(rater).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'me';
  return `oku-ratings-${safe}-${now.slice(0, 10)}.json`;
}

/**
 * Identifies an imported file. Returns {kind:'ratings', rater, ratings} or
 * {kind:'benchmark', source, fetchedAt, places}; throws RatingsFileError otherwise.
 */
export function parseImport(json) {
  if (!json || typeof json !== 'object') throw new RatingsFileError('Not an Oku file.');
  if (json.kind !== RATINGS_KIND && json.kind !== BENCHMARK_KIND) throw new RatingsFileError('Not an Oku ratings or benchmark file.');
  if (json.schemaVersion !== SUPPORTED_FILE_VERSION) throw new RatingsFileError(`Unsupported file version ${json.schemaVersion}.`);
  if (json.kind === BENCHMARK_KIND) {
    if (!json.places || typeof json.places !== 'object') throw new RatingsFileError('Benchmark file has no places.');
    const places = {};
    for (const [id, p] of Object.entries(json.places)) {
      if (p && typeof p.score === 'number') places[id] = { score: p.score, reviews: Number.isInteger(p.reviews) ? p.reviews : null, url: p.url ?? null };
    }
    return { kind: 'benchmark', source: json.source ?? null, fetchedAt: json.fetchedAt ?? null, places };
  }
  if (!json.ratings || typeof json.ratings !== 'object') throw new RatingsFileError('Ratings file has no ratings.');
  const ratings = {};
  for (const [id, r] of Object.entries(json.ratings)) {
    const n = normalizeRating(r);
    if (!isEmptyRating(n)) ratings[id] = n;
  }
  return { kind: 'ratings', rater: json.rater ?? null, ratings };
}

/**
 * Merges imported ratings into mine, keeping the newer rating per place (by updatedAt; a rating
 * with no timestamp loses to one with a timestamp, and on a tie mine wins).
 * Returns {ratings, added, updated, kept}.
 */
export function mergeRatings(mine, incoming) {
  const ratings = { ...mine };
  let added = 0, updated = 0, kept = 0;
  for (const [id, r] of Object.entries(incoming)) {
    const cur = mine[id];
    if (!cur) { ratings[id] = r; added++; }
    else if ((r.updatedAt ?? '') > (cur.updatedAt ?? '')) { ratings[id] = r; updated++; }
    else kept++;
  }
  return { ratings, added, updated, kept };
}

/** Place ids that have a rating but are no longer in the catalog (kept, never deleted). */
export function orphanIds(ratings, hasPlace) {
  return Object.keys(ratings).filter(id => !hasPlace(id)).sort();
}

/**
 * True when some change hasn't been exported and the oldest such change is more than
 * EXPORT_NAG_DAYS old — i.e. that work has gone a week without a backup.
 */
export function exportIsStale(ratings, lastExportAt, now) {
  const unexported = Object.values(ratings).map(r => r.updatedAt).filter(t => t && (!lastExportAt || t > lastExportAt));
  if (!unexported.length) return false;
  const oldest = unexported.reduce((a, b) => (a < b ? a : b));
  return Date.parse(now) - Date.parse(oldest) > EXPORT_NAG_DAYS * 86_400_000;
}
