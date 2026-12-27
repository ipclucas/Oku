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
