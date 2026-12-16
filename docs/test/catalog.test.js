import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { CatalogStore, CatalogError, checkCatalog, regionAnchor, displayTitle, originalTitle } from '../lib/catalog.js';
import { haversineMeters } from '../lib/geo.js';

const sample = () => JSON.parse(readFileSync(new URL('./fixtures/sample_catalog.json', import.meta.url)));
const store = (opts) => new CatalogStore(sample(), opts);
const near = (a, b) => Math.abs(a.lat - b.lat) < 1e-9 && Math.abs(a.lon - b.lon) < 1e-9;

test('rejects an unsupported schema version', () => {
  assert.throws(() => checkCatalog({ ...sample(), schemaVersion: 2 }), CatalogError);
  assert.doesNotThrow(() => checkCatalog(sample()));
});

test('the real catalog loads', () => {
  const real = JSON.parse(readFileSync(new URL('../data/catalog.json', import.meta.url)));
  const s = new CatalogStore(real);
  assert.ok(s.pinnedPlaces.length > 0);
});

test('pinned places skip region members', () => {
  const ids = store().pinnedPlaces.map(p => p.id);
  assert.equal(ids.length, 16);
  for (const member of ['sample:nanao', 'sample:wajima', 'sample:suzu']) assert.ok(!ids.includes(member));
  assert.ok(ids.includes('sample:noto') && ids.includes('sample:kochi-pref'));
});

test('videos for a place are newest first', () => {
  assert.deepEqual(store().videosForPlace('sample:onomichi').map(v => v.id), ['SAMPLE00013', 'SAMPLE00002', 'SAMPLE00001']);
});

test('region videos are listed under the region, not its members', () => {
  const s = store();
  assert.deepEqual(s.videosForPlace('sample:noto').map(v => v.id), ['SAMPLE00011']);
  assert.deepEqual(s.videosForPlace('sample:wajima'), []);
});

test('member places keep video order', () => {
  const s = store();
  const route = s.catalog.videos.find(v => v.id === 'SAMPLE00002');
  assert.deepEqual(s.memberPlaces(route).map(p => p.id), ['sample:onomichi', 'sample:omishima', 'sample:imabari']);
});

test('regionAnchor: medoid picks the middle point, override wins, <2 members falls back', () => {
  const a = { lat: 35, lon: 135 }, b = { lat: 35, lon: 136 }, c = { lat: 35, lon: 137.2 };
  const region = { lat: 1, lon: 1 }, override = { lat: 2, lon: 2 };
  assert.deepEqual(regionAnchor('medoid', null, [a, b, c], region), b);
  assert.deepEqual(regionAnchor('medoid', override, [a, b, c], region), override);
  assert.deepEqual(regionAnchor('medoid', null, [a], region), region);
  assert.deepEqual(regionAnchor('medoid', null, [], region), region);
  assert.deepEqual(regionAnchor('first', null, [c, a], region), c);
  assert.deepEqual(regionAnchor('regionPlace', null, [a, b], region), region);
  const cen = regionAnchor('centroid', null, [a, c], region);
  assert.ok(near(cen, { lat: 35, lon: 136.1 }));
});

test('region pin sits on Wajima under medoid, and follows the rule when it changes', () => {
  const s = store();
  const noto = s.place('sample:noto'), wajima = s.place('sample:wajima');
  assert.ok(near(s.pinCoordinate(noto), wajima));
  s.anchorRule = 'regionPlace';
  assert.ok(near(s.pinCoordinate(noto), noto));
  // a non-region place always uses its own coordinate
  assert.ok(near(s.pinCoordinate(s.place('sample:onomichi')), s.place('sample:onomichi')));
});

test('a video anchor override positions the region pin', () => {
  const json = sample();
  json.videos.find(v => v.id === 'SAMPLE00011').anchor = [37.1, 136.8];
  const s = new CatalogStore(json);
  assert.ok(near(s.pinCoordinate(s.place('sample:noto')), { lat: 37.1, lon: 136.8 }));
});

test('extents: route and multi lines, region circle covering its members, nothing for spots', () => {
  const s = store();
  const onomichi = s.extentsForPlace('sample:onomichi');
  assert.deepEqual(onomichi.map(e => [e.videoId, e.style, e.points.length]), [['SAMPLE00002', 'route', 3]]);
  assert.equal(s.extentsForPlace('sample:kanazawa')[0].style, 'multi');
  const [region] = s.extentsForPlace('sample:noto');
  assert.equal(region.style, 'region');
  const center = region.points[0];
  for (const m of region.points.slice(1)) assert.ok(haversineMeters(center, m) < region.radiusM);
  assert.deepEqual(s.extentsForPlace('sample:kinosaki'), []);
  // a region with no members still gets the minimum circle
  assert.equal(s.extentsForPlace('sample:kochi-pref')[0].radiusM, 25_000);
});

test('titles: English headline with the original as secondary', () => {
  const s = store();
  const translated = s.catalog.videos.find(v => v.id === 'SAMPLE00001');
  assert.equal(displayTitle(translated), "Onomichi: Japan's Slope Town");
  assert.equal(originalTitle(translated), '尾道：坂の町');
  const plain = s.catalog.videos.find(v => v.id === 'SAMPLE00004');
  assert.equal(displayTitle(plain), 'Naoshima Art Island');
  assert.equal(originalTitle(plain), null);
});

test('scope captions', () => {
  const s = store();
  const cap = id => s.scopeCaption(s.catalog.videos.find(v => v.id === id));
  assert.equal(cap('SAMPLE00002'), 'Route · 3 places');
  assert.equal(cap('SAMPLE00005'), '3 places');
  assert.equal(cap('SAMPLE00011'), 'Region · Noto Peninsula');
  assert.equal(cap('SAMPLE00001'), 'Spot');
});
