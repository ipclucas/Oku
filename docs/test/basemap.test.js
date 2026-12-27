import { test } from 'node:test';
import assert from 'node:assert/strict';
import { englishStyle } from '../lib/basemap.js';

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
