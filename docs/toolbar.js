// Map toolbar (person menu, pin mode, export/import), "Who's rating?" modal, backup nag, legend.

import { el, $, toast } from './dom.js';
import { state, onChange, setRater, saveRatings, saveBenchmark, setPinMode, setTransport, recordExport, flush } from './state.js';
import { buildExport, exportFilename, parseImport, mergeRatings, orphanIds, exportIsStale, RatingsFileError } from './lib/ratings.js';
import { TRANSPORT } from './lib/basemap.js';
import { PIN_MODES, PIN_MODE_LABELS, LEVEL_COLORS, STATUS_GLYPHS } from './lib/scores.js';

let hasPlace = () => true;
let menuEl = null, modalEl = null, nagDismissed = false;
const bar = $('toolbar');

// ---- overlays: Escape / outside click ----
/** Closes the topmost open modal or menu; returns true if something was closed. */
export function closeTopOverlay() {
  if (modalEl) { closeModal(); return true; }
  if (menuEl) { closeMenu(); return true; }
  return false;
}

document.addEventListener('pointerdown', e => {
  if (menuEl && !bar.contains(e.target)) closeMenu();
});

// ---- who's rating modal ----
export function openRaterModal() {
  closeMenu();
  closeModal();
  const input = el('input', { type: 'text', maxlength: '40', placeholder: 'Your name', autocomplete: 'off', 'aria-label': 'Your name' });
  const go = name => { closeModal(true); setRater(name); };
  const form = el('form', { class: 'modal-card', onsubmit: e => { e.preventDefault(); if (input.value.trim()) go(input.value); } },
    el('h2', { text: "Who's rating?" }),
    el('p', { class: 'muted', text: 'Ratings are saved in this browser under this name. Each person rates in their own browser and shares a file.' }),
    state.raters.length && el('div', { class: 'chips' }, ...state.raters.map(n =>
      el('button', { type: 'button', class: 'chip', text: n, onclick: () => go(n) }))),
    input,
    el('div', { class: 'modal-actions' },
      el('button', { type: 'button', class: 'btn ghost', text: 'Later', onclick: () => closeModal() }),
      el('button', { type: 'submit', class: 'btn', text: 'Start' })));
  modalEl = el('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': "Who's rating?" }, form);
  document.body.append(modalEl);
  input.focus();
}

function closeModal(chosen = false) {
  if (!modalEl) return;
  modalEl.remove();
  modalEl = null;
  if (!chosen && !state.rater) { state.laterChosen = true; render(); }
}

// ---- menu ----
function closeMenu() { menuEl?.remove(); menuEl = null; $('who').setAttribute('aria-expanded', 'false'); }

function toggleMenu() {
  if (menuEl) return closeMenu();
  menuEl = el('div', { class: 'menu', role: 'menu' });
  bar.append(menuEl);
  $('who').setAttribute('aria-expanded', 'true');
  renderMenu();
}

const lineSwatch = t => el('i', { class: 'line-sw',
  style: t.dash ? `background-image:repeating-linear-gradient(90deg, ${t.color} 0 5px, transparent 5px 8px)` : `background-color:${t.color}` });

function renderMenu() {
  if (!menuEl) return;
  const n = Object.keys(state.ratings).length;
  const orphans = orphanIds(state.ratings, hasPlace).length;
  const modes = PIN_MODES.map(m => {
    const disabled = m === 'jg' && !state.benchmark;
    const input = el('input', { type: 'radio', name: 'pinmode', value: m, checked: state.pinMode === m, disabled,
      onchange: () => setPinMode(m) });
    return el('label', { class: 'radio' + (disabled ? ' off' : '') }, input,
      el('span', {}, PIN_MODE_LABELS[m], disabled && el('small', { text: ' — import the benchmark file' })));
  });
  const lines = Object.entries(TRANSPORT).reverse().map(([kind, t]) => el('label', { class: 'radio' + (state.transportAvailable ? '' : ' off') },
    el('input', { type: 'checkbox', name: `line-${kind}`, checked: state.transport[kind], disabled: !state.transportAvailable,
      onchange: e => setTransport(kind, e.target.checked) }),
    lineSwatch(t), el('span', { text: t.label })));
  menuEl.replaceChildren(
    el('button', { type: 'button', class: 'mitem', text: 'Switch person…', onclick: openRaterModal }),
    el('div', { class: 'mgroup' }, el('div', { class: 'mlabel', text: 'Colour pins by' }), ...modes),
    el('div', { class: 'mgroup' }, el('div', { class: 'mlabel', text: 'Show lines' }), ...lines),
    el('button', { type: 'button', class: 'mitem', text: 'Export my ratings', disabled: !state.rater, onclick: exportRatings }),
    el('button', { type: 'button', class: 'mitem', text: 'Import file…', onclick: () => $('import-file').click() }),
    el('div', { class: 'mcount' },
      el('div', { text: `${n} place${n === 1 ? '' : 's'} rated` }),
      orphans > 0 && el('div', { text: `${orphans} rating${orphans === 1 ? '' : 's'} for places no longer on the map (kept)` })));
}

// ---- export / import ----
function exportRatings() {
  if (!state.rater) return openRaterModal();
  flush();
  const now = new Date().toISOString();
  const json = JSON.stringify(buildExport(state.rater, state.ratings, now), null, 2);
  const url = URL.createObjectURL(new Blob([json], { type: 'application/json' }));
  const a = el('a', { href: url, download: exportFilename(state.rater, now) });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  recordExport();
  toast(`Exported ${Object.keys(state.ratings).length} ratings`);
}

async function importFile(file) {
  try {
    const parsed = parseImport(JSON.parse(await file.text()));
    if (parsed.kind === 'benchmark') {
      saveBenchmark(parsed);
      toast(`Japan Guide scores loaded for ${Object.keys(parsed.places).length} places`);
      return;
    }
    if (!state.rater) { toast("Choose who's rating first, then import again."); openRaterModal(); return; }
    if (parsed.rater && parsed.rater.toLowerCase() !== state.rater.toLowerCase() &&
        !confirm(`This file has ${parsed.rater}'s ratings. Merge them into ${state.rater}'s? (Side-by-side comparison comes later.)`)) return;
    const { ratings, added, updated, kept } = mergeRatings(state.ratings, parsed.ratings);
    saveRatings(ratings, 'import');
    toast(`Imported: ${added} added, ${updated} updated, ${kept} kept (yours were newer)`);
  } catch (e) {
    toast(e instanceof RatingsFileError ? e.message : e instanceof SyntaxError ? 'That file is not valid JSON.' : `Import failed: ${e.message}`);
  }
}

// ---- toolbar, nag, warning ----
function render() {
  $('who').textContent = (state.rater ?? "Who's rating?") + ' ▾';
  $('warn').hidden = state.storageOk;
  const stale = state.rater && exportIsStale(state.ratings, state.lastExport, new Date().toISOString());
  $('nag').hidden = nagDismissed || !stale;
  renderMenu();
  renderLegend();
}

// ---- legend ----
const LEGEND_ENDS = {
  mine: ['1★', '5★'], jg: ['<3.5', '4.3+'], offbeat: ['touristy', 'off-beat'], access: ['far', 'easy'],
};
function renderLegend() {
  const [lo, hi] = LEGEND_ENDS[state.pinMode];
  const shown = state.transportAvailable ? Object.entries(TRANSPORT).reverse().filter(([kind]) => state.transport[kind]) : [];
  $('legend').replaceChildren(
    el('div', { class: 'lg-title', text: `Colour: ${PIN_MODE_LABELS[state.pinMode]}` }),
    el('div', { class: 'lg-row' }, el('span', { text: lo }),
      ...LEVEL_COLORS.map(c => el('i', { class: 'sw', style: `background:${c}` })), el('span', { text: hi }),
      el('i', { class: 'sw hollow' }), el('span', { text: 'no score' })),
    el('div', { class: 'lg-glyphs', text: `${STATUS_GLYPHS.watched} watched  ${STATUS_GLYPHS.wantToGo} want to go  ${STATUS_GLYPHS.skip} skip` }),
    ...(shown.length ? [el('div', { class: 'lg-row lg-lines' }, ...shown.flatMap(([, t]) => [lineSwatch(t), el('span', { text: t.label })]))] : []));
}

export function initToolbar({ hasPlace: hp }) {
  hasPlace = hp;
  $('who').addEventListener('click', () => toggleMenu());
  $('nag-export').addEventListener('click', exportRatings);
  $('nag-dismiss').addEventListener('click', () => { nagDismissed = true; render(); });
  $('import-file').addEventListener('change', e => {
    const f = e.target.files[0];
    e.target.value = '';
    closeMenu();
    if (f) importFile(f);
  });
  onChange(() => render());
  render();
  if (!state.rater) openRaterModal();
}
