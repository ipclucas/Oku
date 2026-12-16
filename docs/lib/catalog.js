// Read-only view over data/catalog.json (contract: CLAUDE.md) plus the pin rules from DECISIONS.md.
// Pure: no DOM, no fetch — the page loads the JSON and hands it to `new CatalogStore(json)`.

import { haversineMeters } from './geo.js';

export const SUPPORTED_SCHEMA_VERSION = 1;

/** How a region place's pin is positioned (DECISIONS.md "Region pin position"). */
export const ANCHOR_RULES = ['medoid', 'centroid', 'first', 'regionPlace'];

/**
 * Pin position for a region place. Precedence: override → (fewer than 2 members: the region's own
 * coordinate) → rule. medoid = the member with the smallest summed distance to the others; ties go
 * to the earliest member.
 */
export function regionAnchor(rule, override, members, regionCoord) {
  if (override) return override;
  if (members.length < 2) return regionCoord;
  switch (rule) {
    case 'centroid':
      return {
        lat: members.reduce((s, m) => s + m.lat, 0) / members.length,
        lon: members.reduce((s, m) => s + m.lon, 0) / members.length,
      };
    case 'first':
      return members[0];
    case 'regionPlace':
      return regionCoord;
    case 'medoid':
    default: {
      let best = members[0], bestSum = Infinity;
      for (const m of members) {
        const sum = members.reduce((s, o) => s + haversineMeters(m, o), 0);
        if (sum < bestSum) { best = m; bestSum = sum; }
      }
      return best;
    }
  }
}

export class CatalogError extends Error {}

/** Throws CatalogError unless the JSON is a catalog this app understands. */
export function checkCatalog(json) {
  if (!json || typeof json !== 'object') throw new CatalogError('catalog.json is not an object');
  if (json.schemaVersion !== SUPPORTED_SCHEMA_VERSION) {
    throw new CatalogError(`catalog schemaVersion ${json.schemaVersion} is not supported (expected ${SUPPORTED_SCHEMA_VERSION})`);
  }
  return json;
}

export const isRegionalKind = kind => kind === 'prefecture' || kind === 'region';

/** English title when available (the headline), otherwise the original. */
export const displayTitle = video => video.titleEn || video.title;
/** The original title, only when it differs from displayTitle. */
export const originalTitle = video => (video.titleEn ? video.title : null);

export class CatalogStore {
  constructor(json, { anchorRule = 'medoid' } = {}) {
    this.catalog = checkCatalog(json);
    this.anchorRule = anchorRule;
    this.placesById = new Map(json.places.map(p => [p.id, p]));
    this.channelsById = new Map(json.channels.map(c => [c.id, c]));
    // Catalog (file) order is kept in these lists: "first anchor override" and "first-seen member" use it.
    this.spotVideosByPlace = new Map();   // spot/multi/route videos listing the place
    this.regionVideosByRegion = new Map(); // region videos using the place as regionId
    const push = (map, key, v) => (map.get(key) ?? map.set(key, []).get(key)).push(v);
    for (const v of json.videos) {
      if (v.scope === 'region') {
        if (v.regionId) push(this.regionVideosByRegion, v.regionId, v);
      } else {
        for (const id of new Set(v.placeIds)) push(this.spotVideosByPlace, id, v);
      }
    }
  }

  place(id) { return this.placesById.get(id); }
  channel(id) { return this.channelsById.get(id); }

  /** Places that get a pin; region members get no pin through a region video. Catalog order. */
  get pinnedPlaces() {
    return this.catalog.places.filter(p => this.spotVideosByPlace.has(p.id) || this.regionVideosByRegion.has(p.id));
  }

  /** Every video shown under a place's pin, newest first (ties by id for stability). */
  videosForPlace(id) {
    const all = [...(this.spotVideosByPlace.get(id) ?? []), ...(this.regionVideosByRegion.get(id) ?? [])];
    return all.sort((a, b) => (a.publishedAt === b.publishedAt ? (a.id < b.id ? -1 : 1) : a.publishedAt < b.publishedAt ? 1 : -1));
  }

  /** The video's placeIds resolved in order; unknown ids are skipped. */
  memberPlaces(video) {
    return video.placeIds.map(id => this.placesById.get(id)).filter(Boolean);
  }

  /** Where the place's pin goes: its own coordinate, or the anchor rule for a region place. */
  pinCoordinate(place) {
    const regionVideos = this.regionVideosByRegion.get(place.id);
    if (!regionVideos?.length) return { lat: place.lat, lon: place.lon };
    const withAnchor = regionVideos.find(v => Array.isArray(v.anchor) && v.anchor.length === 2);
    const override = withAnchor ? { lat: withAnchor.anchor[0], lon: withAnchor.anchor[1] } : null;
    const seen = new Set(), members = [];
    for (const v of regionVideos) {
      for (const m of this.memberPlaces(v)) {
        if (!seen.has(m.id)) { seen.add(m.id); members.push({ lat: m.lat, lon: m.lon }); }
      }
    }
    return regionAnchor(this.anchorRule, override, members, { lat: place.lat, lon: place.lon });
  }

  /**
   * Shapes to draw while a place is selected, one per multi-place video under it:
   * route → ordered line, multi → dashed line, region → circle around the pin covering its members.
   * Spot videos draw nothing. Returns [{videoId, style, points, radiusM?}].
   */
  extentsForPlace(id) {
    const place = this.place(id);
    if (!place) return [];
    return this.videosForPlace(id).flatMap(v => {
      const points = this.memberPlaces(v).map(p => ({ lat: p.lat, lon: p.lon }));
      if (v.scope === 'route' || v.scope === 'multi') {
        return points.length >= 2 ? [{ videoId: v.id, style: v.scope, points }] : [];
      }
      if (v.scope === 'region') {
        const center = this.pinCoordinate(place);
        const farthest = Math.max(0, ...points.map(p => haversineMeters(center, p)));
        return [{ videoId: v.id, style: 'region', points: [center, ...points], radiusM: Math.max(25_000, farthest + 10_000) }];
      }
      return [];
    });
  }

  /** "Route · 3 places", "Region · Noto Peninsula", "Spot". */
  scopeCaption(video) {
    switch (video.scope) {
      case 'route': return `Route · ${video.placeIds.length} places`;
      case 'multi': return `${video.placeIds.length} places`;
      case 'region': return `Region · ${this.place(video.regionId)?.name ?? 'area'}`;
      default: return 'Spot';
    }
  }
}
