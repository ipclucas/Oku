import { CatalogStore, displayTitle, originalTitle } from './lib/catalog.js';
import { mountPlayer, destroyPlayer } from './player.js';
import { $, el } from './dom.js';
import { state, loadState, onChange, flush, watched, transportUnavailable } from './state.js';
import { pinStyle, clusterMix } from './lib/scores.js';
import { englishStyle, withTransport, transportLayerIds } from './lib/basemap.js';
import { initToolbar, closeTopOverlay } from './toolbar.js';
import { photoStrip, badges, about, ratingSection } from './place-info.js';

loadState();
const panel = $('panel'), body = $('panel-body'), map = L.map('map', {
  minZoom: 5, maxZoom: 18, zoomControl: true,
  maxBounds: [[20, 118], [50, 156]], maxBoundsViscosity: 0.8,
});
addBasemap();
map.setView([36.5, 138], 5);

let gl = null, glLoaded = false;   // the MapLibre map inside Leaflet (null on the backup map)
let store, group, markers = new Map(), extentLayer = L.layerGroup().addTo(map);
let selectedId = null, selectedVideoId = null;

/** Shows or hides the train and expressway lines to match the menu. */
function syncTransport() {
  if (!glLoaded) return;   // the style was built with the right visibility; changes since then apply on load
  for (const [kind, on] of Object.entries(state.transport)) {
    for (const id of transportLayerIds(kind)) gl.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
  }
}

/** English-labelled OpenFreeMap; if it can't load (service down, no WebGL), the Japanese GSI map. */
async function addBasemap() {
  try {
    const res = await fetch('https://tiles.openfreemap.org/styles/bright');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = new URL('data/transport.geojson', document.baseURI).href;
    const layer = L.maplibreGL({ style: withTransport(englishStyle(await res.json()), data, state.transport) }).addTo(map);
    gl = layer.getMaplibreMap();
    gl.once('load', () => { glLoaded = true; syncTransport(); });
    map.attributionControl.addAttribution('<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> '
      + '<a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">© OpenMapTiles</a> '
      + 'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> | Rail, expressways: '
      + '<a href="https://nlftp.mlit.go.jp/ksj/" target="_blank" rel="noopener">MLIT 国土数値情報</a> (simplified)');
  } catch (e) {
    console.warn('English map unavailable, using GSI tiles:', e);
    transportUnavailable();   // GSI tiles already show railways and expressways
    L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png', {
      minZoom: 5, maxZoom: 18,
      attribution: '<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank" rel="noopener">地理院タイル</a>',
    }).addTo(map);
  }
}

let ratingSec = null;   // the open "Your rating" section (disposed when the panel re-renders)

// ---- DOM helpers ----
function showMessage(text) { const m = $('message'); m.textContent = text; m.hidden = false; }

const fmtDuration = s => {
  if (s == null) return null;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
};
const watchUrl = id => `https://www.youtube.com/watch?v=${encodeURIComponent(id)}`;
const thumbUrl = id => `https://i.ytimg.com/vi/${encodeURIComponent(id)}/mqdefault.jpg`;

// ---- pins ----
function styleFor(place) {
  return pinStyle(state.pinMode, place, state.ratings[place.id], state.benchmark?.places[place.id]);
}

function pinIcon(place, selected) {
  const st = styleFor(place), size = 32;
  const dot = el('i');
  if (st.color) dot.style.background = st.color;
  const cls = ['pin', st.hollow && 'hollow', st.faded && 'faded', selected && 'selected'].filter(Boolean).join(' ');
  return L.divIcon({ className: cls, html: el('span', {}, dot, st.glyph && el('b', { class: 'glyph', text: st.glyph })), iconSize: [size, size] });
}

const LEVEL_TEXT = { mine: l => `★${l}`, jg: l => `JG ${l}/5`, offbeat: l => `off-beat ${l}/5`, access: l => `access ${l}/5` };
/** Scored pins sit above unscored ones where they overlap. */
const zOffset = level => (level ? 1000 : 0);
function refreshPin(id, { clusters = true } = {}) {
  const place = store.place(id), m = markers.get(id);
  if (!place || !m) return;
  m.setIcon(pinIcon(place, id === selectedId));
  const level = styleFor(place).level;
  m.setZIndexOffset(zOffset(level));
  m.setTooltipContent(level ? `${place.name} · ${LEVEL_TEXT[state.pinMode](level)}` : place.name);
  if (clusters) group.refreshClusters(m);
}
function refreshAllPins() {
  for (const id of markers.keys()) refreshPin(id, { clusters: false });
  group.refreshClusters();
}

/** A ring showing the mix of scores inside, so a cluster still says "liked" or "didn't". */
function clusterIcon(cluster) {
  const levels = cluster.getAllChildMarkers().map(m => styleFor(m.place).level), n = levels.length;
  const stops = clusterMix(levels).map(s => `${s.color} ${s.from * 100}% ${s.to * 100}%`).join(', ');
  const size = n < 5 ? 24 : n < 15 ? 30 : 36;
  const ring = el('div', {}, el('span', { text: String(n) }));
  ring.style.background = `conic-gradient(${stops})`;
  return L.divIcon({ className: 'cluster', html: ring, iconSize: [size, size] });
}

// Zoomed far out, pins are drawn smaller (style.css .far) so more of them fit side by side.
const FAR_ZOOM = 6;
const syncFar = () => map.getContainer().classList.toggle('far', map.getZoom() <= FAR_ZOOM);

function buildMap() {
  group = L.markerClusterGroup({
    spiderfyOnMaxZoom: true, zoomToBoundsOnClick: true, showCoverageOnHover: false,
    maxClusterRadius: 5,   // px: merge only pins that would mostly cover each other
    iconCreateFunction: clusterIcon,
  });
  map.on('zoomend', syncFar);
  const latlngs = [];
  for (const place of store.pinnedPlaces) {
    const { lat, lon } = store.pinCoordinate(place);
    latlngs.push([lat, lon]);
    const m = L.marker([lat, lon], { icon: pinIcon(place, false), keyboard: true, title: place.name, zIndexOffset: zOffset(styleFor(place).level) });
    m.place = place;
    m.bindTooltip(place.name, { direction: 'top', offset: [0, -12] });
    m.on('click', () => selectPlace(place.id));
    markers.set(place.id, m);
    group.addLayer(m);
  }
  map.addLayer(group);
  if (latlngs.length) map.fitBounds(latlngs, { padding: [40, 40] });
  syncFar();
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

function setHighlight(id) { refreshPin(id); }

function clearSelection() {
  destroyPlayer();
  disposeRating();
  const old = selectedId;
  selectedId = selectedVideoId = null;
  if (old) refreshPin(old);
  extentLayer.clearLayers();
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

function disposeRating() { flush(); ratingSec?.dispose?.(); ratingSec = null; }

function selectPlace(id, { videoId = null } = {}) {
  const place = store.place(id);
  if (!place) return closePanel();
  if (selectedId !== id) {
    clearSelection();
    selectedId = id;
    setHighlight(id);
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
  disposeRating();
  selectedVideoId = null;
  syncHash();
  const strip = photoStrip(place);
  const head = el('div', { class: 'head' },
    el('h2', { text: place.name }),
    el('div', { class: 'sub', text: [place.prefecture, place.kind].filter(Boolean).join(' · ') }));
  ratingSec = ratingSection(place);
  const list = el('div');
  const videos = store.videosForPlace(place.id);
  if (!videos.length) list.append(el('p', { class: 'empty', text: 'No videos.' }));
  for (const v of videos) list.append(videoRow(v, place));
  body.classList.toggle('has-photos', !!strip);
  body.replaceChildren(strip, head, badges(place), about(place), ratingSec, el('h3', { text: 'Videos' }), list);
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
  disposeRating();
  body.classList.remove('has-photos');
  if (watched(selectedId)) refreshPin(selectedId);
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
// Clicking empty map deselects. Wait a moment so a double-click (zoom in) keeps the selection.
let deselectTimer;
map.on('click', () => {
  clearTimeout(deselectTimer);
  const id = selectedId;
  deselectTimer = setTimeout(() => { if (id && id === selectedId) closePanel(); }, 250);
});
map.on('dblclick', () => clearTimeout(deselectTimer));
$('handle').addEventListener('click', () => panel.classList.toggle('tall'));
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (closeTopOverlay()) return;
  if (document.activeElement?.tagName === 'TEXTAREA') { document.activeElement.blur(); return; }
  if (!panel.hidden) closePanel();
});

onChange(type => {
  if (type === 'transport') return syncTransport();
  if (!store) return;
  refreshAllPins();
  // Rater/benchmark/import change what the panel shows; edits made in the panel itself do not re-render it.
  if (['rater', 'benchmark', 'import'].includes(type) && selectedId && !selectedVideoId) renderPlace(store.place(selectedId));
});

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
  initToolbar({ hasPlace: id => !!store.place(id) });
  applyHash();
} catch (e) {
  showMessage(`Could not load the catalog: ${e.message}`);
}
