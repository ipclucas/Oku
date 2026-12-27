// Scores shown on badges and used to colour pins. Pure logic.
//
// Off the beaten path: the catalog's score comes from Wikipedia pageviews only. Once the private Japan
// Guide benchmark is imported, its review count (how many visitors bothered to review the place) is the
// better popularity signal, so it gets 3x the weight (DECISIONS.md "Computed place info").
// Thresholds are fixed constants — committing them reveals nothing about Japan Guide's data.

export const JG_REVIEW_THRESHOLDS = [[1000, 1], [400, 2], [150, 3], [50, 4]];   // [min reviews, score]; fewer = 5
export const JG_OFFBEAT_WEIGHT = 3;   // vs. 1 for the Wikipedia score

export function offbeatFromReviews(reviews) {
  for (const [min, score] of JG_REVIEW_THRESHOLDS) if (reviews >= min) return score;
  return 5;
}

/** 1–5, or null if unknown. `bench` is the benchmark entry for this place ({score, reviews}) or null. */
export function offbeatScore(place, bench) {
  const wiki = place.offbeat || null;
  if (!bench || bench.reviews == null) return wiki;
  const jg = offbeatFromReviews(bench.reviews);
  if (wiki == null) return jg;
  return Math.round((JG_OFFBEAT_WEIGHT * jg + wiki) / (JG_OFFBEAT_WEIGHT + 1));
}

// ---- pin colours ----
export const PIN_MODES = ['mine', 'jg', 'offbeat', 'access'];
export const PIN_MODE_LABELS = { mine: 'My rating', jg: 'Japan Guide', offbeat: 'Off the beaten path', access: 'Access' };

// Sequential low→high, readable on the pale GSI tiles and in both colour schemes.
export const LEVEL_COLORS = ['#d7301f', '#f28e2b', '#e9c46a', '#8cc152', '#1a9850'];
export const STATUS_GLYPHS = { watched: '👁', wantToGo: '★', skip: '✕' };

/** Japan Guide scores cluster between ~3 and ~5; spread them over five steps. */
export function jgLevel(score) {
  if (score == null) return null;
  return score >= 4.3 ? 5 : score >= 4.0 ? 4 : score >= 3.8 ? 3 : score >= 3.5 ? 2 : 1;
}

/**
 * How to draw a place's pin.
 * Returns {level: 1–5|null, color: string|null, hollow, glyph: string|null, faded}.
 * `rating` is my rating for the place (or undefined), `bench` its benchmark entry (or undefined).
 */
export function pinStyle(mode, place, rating, bench) {
  let level = null;
  if (mode === 'mine') level = rating?.overall ?? null;
  else if (mode === 'jg') level = jgLevel(bench?.score);
  else if (mode === 'offbeat') level = offbeatScore(place, bench);
  else if (mode === 'access') level = place.access || null;
  const status = rating?.status ?? 'new';
  return {
    level,
    color: level ? LEVEL_COLORS[level - 1] : null,
    hollow: level == null,
    glyph: STATUS_GLYPHS[status] ?? null,
    faded: status === 'skip',
  };
}

export const NO_SCORE_COLOR = '#c4c4c4';

/**
 * Colour mix of a cluster: how many of its places are at each level, best first, unscored last.
 * `levels` holds 1-5 or null per place. Returns [{color, from, to}] with from/to as fractions of 1.
 */
export function clusterMix(levels) {
  const out = [];
  let done = 0;
  for (const level of [5, 4, 3, 2, 1, null]) {
    const n = levels.filter(l => (l ?? null) === level).length;
    if (!n) continue;
    out.push({ color: level ? LEVEL_COLORS[level - 1] : NO_SCORE_COLOR, from: done / levels.length, to: (done + n) / levels.length });
    done += n;
  }
  return out;
}

/** "2.3k" style review counts. */
export function fmtCount(n) {
  if (n == null) return '';
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 10_000 ? 0 : 1).replace(/\.0$/, '')}k` : String(n);
}
