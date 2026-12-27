import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { englishStyle, withTransport, TRANSPORT } from '../lib/basemap.js';

test('englishStyle rewrites name labels only and leaves the input alone', () => {
  const style = { version: 8, layers: [
    { id: 'bg', type: 'background' },
    { id: 'city', layout: { 'text-field': ['concat', ['get', 'name:latin'], '\n', ['get', 'name:nonlatin']], 'text-size': 12 } },
    { id: 'shield', layout: { 'text-field': ['get', 'ref'] } },
  ] };
  const before = structuredClone(style), out = englishStyle(style);
  assert.deepEqual(out.layers[1].layout, { 'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name:latin'], ['get', 'name']], 'text-size': 12 });
  assert.deepEqual(out.layers[2], style.layers[2]);
  assert.deepEqual(out.layers[0], style.layers[0]);
  assert.deepEqual(style, before);
});

test('withTransport draws lines under the labels and respects what is switched off', () => {
  const style = { version: 8, sources: { a: {} }, layers: [{ id: 'bg', type: 'background' }, { id: 'road', type: 'line' }, { id: 'city', type: 'symbol' }] };
  const out = withTransport(style, 'x.geojson', { shinkansen: true, expressway: false, rail: true });
  assert.deepEqual(out.layers.map(l => l.id), ['bg', 'road', 'oku-rail', 'oku-expressway', 'oku-shinkansen', 'city', 'oku-shinkansen-name']);
  const vis = id => out.layers.find(l => l.id === id).layout.visibility;
  assert.deepEqual(['oku-rail', 'oku-expressway', 'oku-shinkansen', 'oku-shinkansen-name'].map(vis), ['visible', 'none', 'visible', 'visible']);
  assert.equal(out.sources['oku-transport'].data, 'x.geojson');
  assert.equal(style.layers.length, 3);
});

test('the transport file has every kind the app draws', () => {
  const fc = JSON.parse(readFileSync(new URL('../data/transport.geojson', import.meta.url)));
  assert.deepEqual([...new Set(fc.features.map(f => f.properties.kind))].sort(), Object.keys(TRANSPORT).sort());
  assert.equal(fc.features.filter(f => f.properties.kind === 'shinkansen' && f.properties.name).length, 8);
});
