// Panel sections for a place: photo strip, info badges, About, and "Your rating".

import { el, toast } from './dom.js';
import { state, rate, addFlusher } from './state.js';
import { STATUSES } from './lib/ratings.js';
import { offbeatScore, fmtCount, PIN_MODE_LABELS } from './lib/scores.js';
import { openRaterModal } from './toolbar.js';

const ext = (href, text, cls = '') => el('a', { class: cls, href, target: '_blank', rel: 'noopener', text });
const dots = n => '●'.repeat(n) + '○'.repeat(5 - n);

export function photoStrip(place) {
  if (!place.photos?.length) return null;
  return el('div', { class: 'photos', tabindex: '0', 'aria-label': 'Photos' }, ...place.photos.map((p, i) => {
    const href = p.articleUrl || p.sourceUrl;
    return el('figure', { class: 'photo' + (i === 0 ? ' first' : '') },
      href
        ? el('a', { href, target: '_blank', rel: 'noopener', 'aria-label': p.caption || 'Photo' }, el('img', { src: p.src, alt: p.caption || '', loading: 'lazy' }))
        : el('img', { src: p.src, alt: p.caption || '', loading: 'lazy' }),
      p.credit && (p.sourceUrl
        ? ext(p.sourceUrl, p.credit, 'credit')
        : el('span', { class: 'credit', text: p.credit })));
  }));
}

export function badges(place) {
  const bench = state.benchmark?.places[place.id];
  const out = [];
  const jgUrl = bench?.url || place.japanGuideUrl;
  if (bench) {
    const label = `Japan Guide ${bench.score.toFixed(1)}` + (bench.reviews != null ? ` (${fmtCount(bench.reviews)})` : '') + ' ↗';
    out.push(jgUrl ? ext(jgUrl, label, 'pill link') : el('span', { class: 'pill', text: label }));
  } else if (place.japanGuideUrl) out.push(ext(place.japanGuideUrl, 'Japan Guide ↗', 'pill link'));
  const off = offbeatScore(place, bench);
  if (off != null) out.push(el('span', {
    class: 'pill', title: bench ? 'From Japan Guide reviews (weighted 3×) and Wikipedia readership' : 'From English Wikipedia readership',
    text: `Off the beaten path ${dots(off)}`,
  }));
  if (place.access) {
    const hub = place.accessHub;
    const hubName = hub && (hub.kind === 'shinkansen' ? hub.name.replace(/ Station$/, '') + ' Stn' : hub.name);
    const where = hub ? ` · ${hub.km} km to ${hubName}` : '';
    out.push(el('span', { class: 'pill', text: `Access ${dots(place.access)}${where}` }));
  }
  if (place.wiki?.url) out.push(ext(place.wiki.url, 'Wikipedia ↗', 'pill link'));
  return out.length ? el('div', { class: 'badges' }, ...out) : null;
}

export function about(place) {
  const w = place.wiki;
  if (!w || (!w.description && !w.extract)) return null;
  const text = el('p', { class: 'extract clamped', text: w.extract || '' });
  const more = w.extract && w.extract.length > 150 && el('button', { type: 'button', class: 'linkbtn', text: 'More', 'aria-expanded': 'false',
    onclick: e => {
      const open = text.classList.toggle('clamped') === false;
      e.target.textContent = open ? 'Less' : 'More';
      e.target.setAttribute('aria-expanded', String(open));
    } });
  return el('section', { class: 'about' }, w.description && el('div', { class: 'desc', text: w.description }), w.extract && text, more);
}

const STATUS_LABELS = { new: 'New', watched: 'Watched', wantToGo: 'Want to go', skip: 'Skip' };

function starRow(field, label, big, get, commit) {
  const btns = [1, 2, 3, 4, 5].map(n => el('button', {
    type: 'button', class: 'star', 'aria-label': `${n} star${n > 1 ? 's' : ''}`, text: '★',
    onclick: () => commit({ [field]: get()[field] === n ? null : n }),
  }));
  const sync = () => btns.forEach((b, i) => {
    const v = get()[field], on = v != null && i < v;
    b.classList.toggle('on', on);
    b.setAttribute('aria-pressed', String(v === i + 1));
  });
  const node = el('div', { class: 'starrow' + (big ? ' big' : '') },
    !big && el('span', { class: 'rlabel', text: label }), el('div', { class: 'stars', role: 'group', 'aria-label': label }, ...btns));
  return { node, sync };
}

export function ratingSection(place) {
  const sec = el('section', { class: 'rating' });
  if (!state.rater) {
    sec.append(el('h3', { text: 'Your rating' }),
      el('button', { type: 'button', class: 'btn', text: 'Choose who’s rating', onclick: openRaterModal }));
    return sec;
  }
  const empty = { overall: null, food: null, scenery: null, status: 'new', notes: '' };
  const get = () => state.ratings[place.id] ?? empty;
  const saved = el('span', { class: 'saved', text: 'Saved' });
  let savedTimer;
  const commit = patch => {
    rate(place.id, patch);
    syncAll();
    if (patch.overall && state.pinMode !== 'mine') {
      toast(`Rating saved. Pins are coloured by “${PIN_MODE_LABELS[state.pinMode]}” — pick “My rating” in the menu to see your scores.`);
    }
    saved.classList.add('show');
    clearTimeout(savedTimer);
    savedTimer = setTimeout(() => saved.classList.remove('show'), 1500);
  };
  const overall = starRow('overall', 'Overall', true, get, commit);
  const food = starRow('food', 'Food', false, get, commit);
  const scenery = starRow('scenery', 'Scenery', false, get, commit);
  const statusBtns = STATUSES.map(s => el('button', { type: 'button', class: 'seg', text: STATUS_LABELS[s], onclick: () => commit({ status: s }) }));
  const notes = el('textarea', { class: 'notes', rows: '3', placeholder: 'Notes', 'aria-label': 'Notes' });
  notes.value = get().notes;
  let timer = null;
  const saveNotes = () => {
    clearTimeout(timer);
    timer = null;
    if (notes.value !== get().notes) commit({ notes: notes.value });
  };
  notes.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(saveNotes, 400); });
  notes.addEventListener('blur', saveNotes);
  const removeFlusher = addFlusher(() => { if (timer) saveNotes(); });
  // The flusher must go away with this section; the section is removed when the panel re-renders.
  sec.dispose = removeFlusher;

  function syncAll() {
    overall.sync(); food.sync(); scenery.sync();
    statusBtns.forEach((b, i) => { b.setAttribute('aria-pressed', String(get().status === STATUSES[i])); b.classList.toggle('on', get().status === STATUSES[i]); });
  }
  sec.append(
    el('h3', {}, `${state.rater}’s rating`, saved),
    overall.node,
    el('div', { class: 'segs', role: 'group', 'aria-label': 'Status' }, ...statusBtns),
    food.node, scenery.node, notes);
  syncAll();
  return sec;
}
