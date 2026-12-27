import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  normalizeRating, setRating, markWatched, buildExport, exportFilename, parseImport, mergeRatings,
  orphanIds, exportIsStale, RatingsFileError,
} from '../lib/ratings.js';
import { offbeatScore, offbeatFromReviews, pinStyle, jgLevel, fmtCount, clusterMix, LEVEL_COLORS, NO_SCORE_COLOR } from '../lib/scores.js';

const T1 = '2026-12-01T00:00:00Z', T2 = '2026-12-02T00:00:00Z', T3 = '2026-12-10T00:00:00Z';

test('normalizeRating fills defaults and drops bad values', () => {
  assert.deepEqual(normalizeRating({ overall: 4, food: 9, scenery: 2.5, status: 'bogus', extra: 1 }),
    { overall: 4, food: null, scenery: null, status: 'new', notes: '', updatedAt: null });
});

test('setRating stamps the time and removes empty ratings', () => {
  let r = setRating({}, 'gn:1', { overall: 5 }, T1);
  assert.deepEqual(r['gn:1'], { overall: 5, food: null, scenery: null, status: 'new', notes: '', updatedAt: T1 });
  r = setRating(r, 'gn:1', { food: 3 }, T2);
  assert.equal(r['gn:1'].overall, 5);
  assert.equal(r['gn:1'].updatedAt, T2);
  r = setRating(r, 'gn:1', { overall: null, food: null }, T3);
  assert.ok(!('gn:1' in r));
});

test('markWatched only moves new places', () => {
  let r = markWatched({}, 'gn:1', T1);
  assert.equal(r['gn:1'].status, 'watched');
  r = setRating(r, 'gn:1', { status: 'wantToGo' }, T2);
  assert.equal(markWatched(r, 'gn:1', T3), r);
});

test('export round-trips through import', () => {
  const ratings = setRating({}, 'gn:1', { overall: 4, notes: 'hi' }, T1);
  const file = buildExport('Lucas', ratings, T2);
  assert.equal(file.kind, 'oku-ratings');
  assert.equal(file.schemaVersion, 1);
  const parsed = parseImport(JSON.parse(JSON.stringify(file)));
  assert.equal(parsed.kind, 'ratings');
  assert.equal(parsed.rater, 'Lucas');
  assert.deepEqual(parsed.ratings, ratings);
  assert.equal(exportFilename('Lucas N.', T2), 'oku-ratings-lucas-n-2026-12-02.json');
});

test('import recognises the benchmark file and rejects others', () => {
  const b = parseImport({ schemaVersion: 1, kind: 'oku-benchmark', source: 'x', fetchedAt: T1,
    places: { 'gn:1': { score: 3.7, reviews: 1234, url: 'u' }, 'gn:2': { reviews: 5 } } });
  assert.equal(b.kind, 'benchmark');
  assert.deepEqual(Object.keys(b.places), ['gn:1']);
  assert.throws(() => parseImport({ kind: 'something' }), RatingsFileError);
  assert.throws(() => parseImport({ kind: 'oku-ratings', schemaVersion: 2, ratings: {} }), RatingsFileError);
  assert.throws(() => parseImport(null), RatingsFileError);
});

test('merge keeps the newer rating per place', () => {
  const mine = { a: { ...normalizeRating({ overall: 1 }), updatedAt: T2 }, b: { ...normalizeRating({ overall: 2 }), updatedAt: T2 } };
  const incoming = {
    a: { ...normalizeRating({ overall: 5 }), updatedAt: T3 },   // newer → replaces
    b: { ...normalizeRating({ overall: 5 }), updatedAt: T1 },   // older → kept mine
    c: { ...normalizeRating({ overall: 3 }), updatedAt: T1 },   // new place → added
  };
  const m = mergeRatings(mine, incoming);
  assert.deepEqual([m.ratings.a.overall, m.ratings.b.overall, m.ratings.c.overall], [5, 2, 3]);
  assert.deepEqual([m.added, m.updated, m.kept], [1, 1, 1]);
});

test('orphans are ratings for places not in the catalog', () => {
  assert.deepEqual(orphanIds({ 'gn:2': {}, 'gn:1': {}, 'gn:9': {} }, id => id !== 'gn:9' && id !== 'gn:2'), ['gn:2', 'gn:9']);
});

test('export nag once unexported changes are 7+ days old', () => {
  const old = { updatedAt: T1 }, recent = { updatedAt: '2026-12-09T00:00:00Z' };
  assert.equal(exportIsStale({}, null, T3), false);
  assert.equal(exportIsStale({ a: recent }, null, T3), false);           // new work, not a week old yet
  assert.equal(exportIsStale({ a: old, b: recent }, null, T3), true);    // never exported, oldest change 9 days ago
  assert.equal(exportIsStale({ a: old }, T2, T3), false);               // exported after the change
  assert.equal(exportIsStale({ a: old, b: { updatedAt: '2026-12-02T12:00:00Z' } }, T2, T3), true);
});

test('off-beat leans on Japan Guide reviews when present', () => {
  assert.equal(offbeatFromReviews(5000), 1);
  assert.equal(offbeatFromReviews(10), 5);
  assert.equal(offbeatScore({ offbeat: 3 }, null), 3);
  assert.equal(offbeatScore({ offbeat: 4 }, { score: 4, reviews: 2000 }), 2);   // (3*1 + 4) / 4 = 1.75
  assert.equal(offbeatScore({ offbeat: 1 }, { score: 4, reviews: 20 }), 4);     // (3*5 + 1) / 4 = 4
  assert.equal(offbeatScore({}, { score: 4, reviews: 500 }), 2);
  assert.equal(offbeatScore({}, null), null);
});

test('pin style per mode', () => {
  const place = { offbeat: 5, access: 2 };
  assert.deepEqual(pinStyle('mine', place, undefined, undefined), { level: null, color: null, hollow: true, glyph: null, faded: false });
  const rated = pinStyle('mine', place, { overall: 4, status: 'wantToGo' });
  assert.equal(rated.color, LEVEL_COLORS[3]);
  assert.equal(rated.glyph, '★');
  assert.equal(pinStyle('mine', place, { overall: null, status: 'skip' }).faded, true);
  assert.equal(pinStyle('access', place).level, 2);
  assert.equal(pinStyle('jg', place, undefined, { score: 4.6 }).level, 5);
  assert.equal(pinStyle('jg', place).hollow, true);
  assert.equal(jgLevel(3.1), 1);
});

test('cluster mix runs best to worst, unscored last, and fills the ring', () => {
  assert.deepEqual(clusterMix([1, null, 5, 5]), [
    { color: LEVEL_COLORS[4], from: 0, to: 0.5 },
    { color: LEVEL_COLORS[0], from: 0.5, to: 0.75 },
    { color: NO_SCORE_COLOR, from: 0.75, to: 1 },
  ]);
  assert.deepEqual(clusterMix([undefined, null]), [{ color: NO_SCORE_COLOR, from: 0, to: 1 }]);
});

test('review counts format compactly', () => {
  assert.deepEqual([fmtCount(950), fmtCount(1000), fmtCount(2345), fmtCount(12345), fmtCount(null)], ['950', '1k', '2.3k', '12k', '']);
});
