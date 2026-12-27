// Pure helper for the vector basemap style.

/** Copies a MapLibre style with every name label in English (then romaji, then the local name). */
export function englishStyle(style) {
  const label = ['coalesce', ['get', 'name:en'], ['get', 'name:latin'], ['get', 'name']];
  return {
    ...style,
    layers: style.layers.map(l => {
      const text = l.layout?.['text-field'];
      // Leave non-name labels (road numbers, house numbers) alone.
      return text && JSON.stringify(text).includes('name') ? { ...l, layout: { ...l.layout, 'text-field': label } } : l;
    }),
  };
}

/** Transport lines drawn over the map, in drawing order (data/transport.geojson, pipeline/overlays.py). */
export const TRANSPORT = {
  rail: { label: 'Other trains', color: '#3f3f46', minzoom: 7, width: [7, 0.9, 10, 1.6, 14, 2.4], dash: [3, 2] },
  expressway: { label: 'Expressways', color: '#0284c7', minzoom: 5, width: [5, 0.7, 8, 1.6, 14, 4] },
  shinkansen: { label: 'Shinkansen', color: '#4338ca', minzoom: 5, width: [5, 1.3, 8, 2.4, 14, 4.5] },
};
export const transportLayerIds = kind => (kind === 'shinkansen' ? ['oku-shinkansen', 'oku-shinkansen-name'] : [`oku-${kind}`]);
const visibility = on => (on ? 'visible' : 'none');

/** Copies a style with the transport lines added beneath its labels. `shown` is {kind: boolean}. */
export function withTransport(style, dataUrl, shown) {
  const lines = Object.entries(TRANSPORT).map(([kind, t]) => ({
    id: `oku-${kind}`, type: 'line', source: 'oku-transport', minzoom: t.minzoom, filter: ['==', ['get', 'kind'], kind],
    layout: { visibility: visibility(shown[kind]), 'line-join': 'round', 'line-cap': t.dash ? 'butt' : 'round' },
    paint: { 'line-color': t.color, 'line-opacity': 0.85, 'line-width': ['interpolate', ['linear'], ['zoom'], ...t.width],
      ...(t.dash && { 'line-dasharray': t.dash }) },
  }));
  const names = {
    id: 'oku-shinkansen-name', type: 'symbol', source: 'oku-transport', minzoom: 7, filter: ['==', ['get', 'kind'], 'shinkansen'],
    layout: { visibility: visibility(shown.shinkansen), 'symbol-placement': 'line', 'symbol-spacing': 350,
      'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 11 },
    paint: { 'text-color': TRANSPORT.shinkansen.color, 'text-halo-color': '#fff', 'text-halo-width': 1.5 },
  };
  const firstLabel = style.layers.findIndex(l => l.type === 'symbol');
  const at = firstLabel < 0 ? style.layers.length : firstLabel;
  return {
    ...style,
    sources: { ...style.sources, 'oku-transport': { type: 'geojson', data: dataUrl } },
    layers: [...style.layers.slice(0, at), ...lines, ...style.layers.slice(at), names],
  };
}
