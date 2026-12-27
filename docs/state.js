// Who is rating, their ratings, the benchmark, pin mode — kept in memory and mirrored to localStorage.
// All localStorage access is wrapped; if it fails `state.storageOk` goes false and the UI warns.

import { setRating, markWatched, normalizeRating, isEmptyRating } from './lib/ratings.js';
import { PIN_MODES } from './lib/scores.js';
import { TRANSPORT } from './lib/basemap.js';

const K = {
  rater: 'oku.rater', raters: 'oku.raters', benchmark: 'oku.benchmark', pinMode: 'oku.pinMode', transport: 'oku.transport',
  ratings: r => `oku.ratings.${r}`, lastExport: r => `oku.lastExport.${r}`,
};

export const state = {
  rater: null, raters: [], ratings: {}, benchmark: null, pinMode: 'mine', lastExport: null,
  transport: Object.fromEntries(Object.keys(TRANSPORT).map(k => [k, true])),   // which line kinds are drawn
  transportAvailable: true,   // false on the backup map, which can't draw them
  storageOk: true, laterChosen: false,
};

const listeners = new Set();
const flushers = new Set();
/** fn(type) with type: ratings | rater | benchmark | mode | transport | import | export | storage */
export const onChange = fn => listeners.add(fn);
const emit = type => listeners.forEach(fn => fn(type));
/** Pending debounced edits (notes) register here so they are saved before a view/rater change. */
export const addFlusher = fn => { flushers.add(fn); return () => flushers.delete(fn); };
export const flush = () => flushers.forEach(fn => fn());

function read(key) {
  try { return localStorage.getItem(key); } catch { fail(); return null; }
}
function write(key, value) {
  try { localStorage.setItem(key, value); return true; } catch { fail(); return false; }
}
function readJson(key, fallback) {
  const s = read(key);
  if (s == null) return fallback;
  try { return JSON.parse(s) ?? fallback; } catch { return fallback; }
}
function fail() { if (state.storageOk) { state.storageOk = false; emit('storage'); } }

function loadRatings(rater) {
  const raw = readJson(K.ratings(rater), {}), out = {};
  for (const [id, r] of Object.entries(raw)) { const n = normalizeRating(r); if (!isEmptyRating(n)) out[id] = n; }
  return out;
}

export function loadState() {
  state.rater = read(K.rater) || null;
  const raters = readJson(K.raters, []);
  state.raters = Array.isArray(raters) ? raters.filter(x => typeof x === 'string') : [];
  state.benchmark = readJson(K.benchmark, null);
  if (state.benchmark && !state.benchmark.places) state.benchmark = null;
  const mode = read(K.pinMode);
  state.pinMode = PIN_MODES.includes(mode) ? mode : 'mine';
  if (state.pinMode === 'jg' && !state.benchmark) state.pinMode = 'mine';
  const shown = readJson(K.transport, {});
  for (const k of Object.keys(TRANSPORT)) if (typeof shown[k] === 'boolean') state.transport[k] = shown[k];
  loadRater();
}

function loadRater() {
  state.ratings = state.rater ? loadRatings(state.rater) : {};
  state.lastExport = state.rater ? read(K.lastExport(state.rater)) : null;
}

export function setRater(name) {
  name = name.trim().slice(0, 40);
  if (!name) return;
  flush();
  state.rater = name;
  if (!state.raters.includes(name)) state.raters.push(name);
  write(K.rater, name);
  write(K.raters, JSON.stringify(state.raters));
  state.laterChosen = false;
  loadRater();
  emit('rater');
}

let persistAsked = false;
export function saveRatings(next, type = 'ratings') {
  state.ratings = next;
  if (state.rater) write(K.ratings(state.rater), JSON.stringify(next));
  if (!persistAsked && Object.keys(next).length) {
    persistAsked = true;
    try { navigator.storage?.persist?.(); } catch { /* ignore */ }
  }
  emit(type);
}

export const rate = (placeId, patch) => saveRatings(setRating(state.ratings, placeId, patch, new Date().toISOString()));

/** Returns true if the place's status changed. */
export function watched(placeId) {
  if (!state.rater) return false;
  const next = markWatched(state.ratings, placeId, new Date().toISOString());
  if (next === state.ratings) return false;
  saveRatings(next);
  return true;
}

export function saveBenchmark(b) {
  state.benchmark = b;
  write(K.benchmark, JSON.stringify(b));
  emit('benchmark');
}

export function setPinMode(mode) {
  state.pinMode = mode;
  write(K.pinMode, mode);
  emit('mode');
}

export function setTransport(kind, on) {
  state.transport[kind] = on;
  write(K.transport, JSON.stringify(state.transport));
  emit('transport');
}

export function transportUnavailable() {
  state.transportAvailable = false;
  emit('transport');
}

export function recordExport() {
  state.lastExport = new Date().toISOString();
  if (state.rater) write(K.lastExport(state.rater), state.lastExport);
  emit('export');
}
