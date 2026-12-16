// Small geometry helpers. Points are {lat, lon} in degrees.

const EARTH_RADIUS_M = 6_371_000;
const rad = d => (d * Math.PI) / 180;

/** Great-circle distance in meters. */
export function haversineMeters(a, b) {
  const dLat = rad(b.lat - a.lat);
  const dLon = rad(b.lon - a.lon);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(h));
}
