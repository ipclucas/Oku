import { CatalogStore, isRegionalKind, displayTitle, originalTitle } from './lib/catalog.js';
import { mountPlayer, destroyPlayer } from './player.js';

const $ = id => document.getElementById(id);
const panel = $('panel'), body = $('panel-body'), map = L.map('map', {
  minZoom: 5, maxZoom: 18, zoomControl: true,
  maxBounds: [[20, 118], [50, 156]], maxBoundsViscosity: 0.8,
});
L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png', {
  minZoom: 5, maxZoom: 18,
  attribution: '<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank" rel="noopener">地理院タイル</a>',
}).addTo(map);
map.setView([36.5, 138], 5);

let store, group, markers = new Map(), extentLayer = L.layerGroup().addTo(map);
let selectedId = null, selectedVideoId = null;

// ---- DOM helpers ----
function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  e.append(...kids.filter(Boolean));
  return e;
}
function showMessage(text) { const m = $('message'); m.textContent = text; m.hidden = false; }

const fmtDuration = s => {
  if (s == null) return null;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
};
const watchUrl = id => `https://www.youtube.com/watch?v=${encodeURIComponent(id)}`;
const thumbUrl = id => `https://i.ytimg.com/vi/${encodeURIComponent(id)}/mqdefault.jpg`;

// ---- pins ----
function pinIcon(place, selected) {
  const kind = isRegionalKind(place.kind) ? 'pin-ring' : 'pin-dot';
  const size = isRegionalKind(place.kind) ? 36 : 32;
  return L.divIcon({ className: `pin ${kind}${selected ? ' selected' : ''}`, html: '<i></i>', iconSize: [size, size] });
}

function buildMap() {
  group = L.markerClusterGroup({
    spiderfyOnMaxZoom: true, zoomToBoundsOnClick: true, showCoverageOnHover: false, maxClusterRadius: 45,
    iconCreateFunction: c => {
      const n = c.getChildCount(), size = n < 10 ? 34 : n < 30 ? 42 : 50;
      return L.divIcon({ className: 'cluster', html: `<div>${n}</div>`, iconSize: [size, size] });
    },
  });
  const latlngs = [];
  for (const place of store.pinnedPlaces) {
    const { lat, lon } = store.pinCoordinate(place);
    latlngs.push([lat, lon]);
    const m = L.marker([lat, lon], { icon: pinIcon(place, false), keyboard: true, title: place.name });
    m.bindTooltip(place.name, { direction: 'top', offset: [0, -12] });
    m.on('click', () => selectPlace(place.id));
    markers.set(place.id, m);
    group.addLayer(m);
  }
  map.addLayer(group);
  if (latlngs.length) map.fitBounds(latlngs, { padding: [40, 40] });
}

// ---- selection ----
function drawExtents(id) {
  extentLayer.clearLayers();
  for (const ex of store.extentsForPlace(id)) {
    const pts = ex.points.map(p => [p.lat, p.lon]);
    if (ex.style === 'route') L.polyline(pts, { color: '#f97316', weight: 3 }).addTo(extentLayer);
    else if (ex.style === 'multi') L.polyline(pts, { color: '#f97316', weight: 3, dashArray: '8 8' }).addTo(extentLayer);
    else L.circle(pts[0], { radius: ex.radiusM, color: '#7e3ff2', weight: 2, dashArray: '6 6', fillColor: '#7e3ff2', fillOpacity: 0.08 }).addTo(extentLayer);
  }
}

function setHighlight(id, on) {
  const place = store.place(id), m = markers.get(id);
  if (place && m) m.setIcon(pinIcon(place, on));
}

function clearSelection() {
  destroyPlayer();
  if (selectedId) setHighlight(selectedId, false);
  extentLayer.clearLayers();
  selectedId = selectedVideoId = null;
}

/** Pan just enough that the point sits in the part of the map the panel doesn't cover. */
function revealBesidePanel(latlng) {
  const size = map.getSize(), r = panel.getBoundingClientRect();
  const wide = matchMedia('(min-width: 768px)').matches;
  const free = wide ? L.bounds([0, 0], [size.x - r.width, size.y]) : L.bounds([0, 0], [size.x, size.y - r.height]);
  const margin = 48, p = map.latLngToContainerPoint(latlng);
  const inner = L.bounds(free.min.add([margin, margin]), free.max.subtract([margin, margin]));
  if (!inner.contains(p)) map.panBy(p.subtract(free.getCenter()));
}

/** Shows the place's pin: opens its cluster if needed, then keeps it clear of the panel. */
function revealPlace(place) {
  const c = store.pinCoordinate(place), ll = L.latLng(c.lat, c.lon), m = markers.get(place.id);
  if (m && group.getVisibleParent(m) !== m) group.zoomToShowLayer(m, () => revealBesidePanel(ll));
  else revealBesidePanel(ll);
}

function selectPlace(id, { videoId = null } = {}) {
  const place = store.place(id);
  if (!place) return closePanel();
  if (selectedId !== id) {
    clearSelection();
    selectedId = id;
    setHighlight(id, true);
    drawExtents(id);
  } else destroyPlayer();
  selectedVideoId = null;
  panel.hidden = false;
  revealPlace(place);
  const video = videoId && store.videosForPlace(id).find(v => v.id === videoId);
  if (video) showVideo(video); else renderPlace(place);
}

function closePanel() {
  clearSelection();
  panel.hidden = true;
  panel.classList.remove('tall');
  body.replaceChildren();
  syncHash();
}

function syncHash() {
  let h = '';
  if (selectedId) h = `#place=${encodeURIComponent(selectedId)}` + (selectedVideoId ? `&video=${encodeURIComponent(selectedVideoId)}` : '');
  history.replaceState(null, '', h || location.pathname + location.search);
}

// ---- panel views ----
function renderPlace(place) {
  destroyPlayer();
  selectedVideoId = null;
  syncHash();
  const sub = place.prefecture ?? '';
  const head = el('div', { class: 'head' },
    el('h2', { text: place.name }),
    el('div', { class: 'sub' }, sub, el('span', { class: 'badge', text: place.kind })));
  const list = el('div');
  const videos = store.videosForPlace(place.id);
  if (!videos.length) list.append(el('p', { class: 'empty', text: 'No videos.' }));
  for (const v of videos) list.append(videoRow(v, place));
  body.replaceChildren(head, el('section', { id: 'rating-slot' }), el('h3', { text: 'Videos' }), list);
  body.scrollTop = 0;
}

function videoRow(v, place) {
  const orig = originalTitle(v);
  const meta = [fmtDuration(v.durationSec), store.channel(v.channelId)?.title, v.publishedAt?.slice(0, 7)].filter(Boolean).join(' · ');
  const chips = store.memberPlaces(v).filter(p => p.id !== place.id).map(p =>
    el('button', { class: 'chip', type: 'button', text: p.name, onclick: () => selectPlace(p.id) }));
  return el('div', { class: 'video' },
    el('img', { class: 'thumb', src: thumbUrl(v.id), alt: '', loading: 'lazy' }),
    el('div', { class: 'info' },
      el('button', { class: 'video-main', type: 'button', onclick: () => showVideo(v) },
        el('div', { class: 'vtitle', text: displayTitle(v) }),
        orig && el('div', { class: 'orig', text: orig }),
        el('div', { class: 'meta', text: meta }),
        el('div', { class: 'scope', text: store.scopeCaption(v) })),
      chips.length && el('div', { class: 'chips' }, ...chips)));
}

function showVideo(v) {
  selectedVideoId = v.id;
  syncHash();
  const place = store.place(selectedId);
  const orig = originalTitle(v);
  const host = el('div', { class: 'player' });
  const link = el('a', { class: 'btn', href: watchUrl(v.id), target: '_blank', rel: 'noopener', text: 'Open in YouTube ↗' });
  const fallback = reason => {
    destroyPlayer();
    link.remove();   // the fallback card has its own button
    host.replaceWith(el('div', { class: 'fallback' },
      el('img', { src: thumbUrl(v.id), alt: '' }),
      el('p', { text: reason }),
      el('a', { class: 'btn', href: watchUrl(v.id), target: '_blank', rel: 'noopener', text: 'Open in YouTube ↗' })));
  };
  const channel = store.channel(v.channelId)?.title;
  body.replaceChildren(
    el('button', { class: 'back', type: 'button', text: '← ' + (place?.name ?? 'Back'), onclick: () => place && renderPlace(place) }),
    host,
    el('div', { class: 'ptitle', text: displayTitle(v) }),
    orig && el('div', { class: 'ptitle-orig', text: orig }),
    el('div', { class: 'pmeta', text: [channel, fmtDuration(v.durationSec)].filter(Boolean).join(' · ') }),
    link);
  body.scrollTop = 0;
  if (v.embeddable === false) fallback('The uploader has disabled embedding for this video, so it can only be watched on YouTube.');
  else mountPlayer(host, v.id, () => fallback("This video couldn't be played here (it may be restricted or unavailable). Watch it on YouTube instead."));
}

// ---- wiring ----
$('close').addEventListener('click', closePanel);
$('handle').addEventListener('click', () => panel.classList.toggle('tall'));
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !panel.hidden) closePanel(); });

function applyHash() {
  const params = new URLSearchParams(location.hash.slice(1));
  const id = params.get('place');
  if (!id) { if (selectedId) closePanel(); return; }
  if (id === selectedId && (params.get('video') ?? null) === selectedVideoId) return;
  selectPlace(id, { videoId: params.get('video') });
}
window.addEventListener('hashchange', applyHash);

try {
  // no-cache = revalidate each load (a cheap 304), so a freshly pushed catalog shows up right away.
  const res = await fetch('data/catalog.json', { cache: 'no-cache' });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  store = new CatalogStore(await res.json());
  buildMap();
  applyHash();
} catch (e) {
  showMessage(`Could not load the catalog: ${e.message}`);
}
