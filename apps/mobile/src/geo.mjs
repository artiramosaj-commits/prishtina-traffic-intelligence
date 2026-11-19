const EARTH_RADIUS_M = 6371008.8;

export function normalizeHeading(degrees) {
  if (!Number.isFinite(degrees)) return null;
  return ((degrees % 360) + 360) % 360;
}

export function distanceMeters(a, b) {
  const toRad = (value) => (value * Math.PI) / 180;
  const lat1 = toRad(a.latitude);
  const lat2 = toRad(b.latitude);
  const dLat = lat2 - lat1;
  const dLon = toRad(b.longitude - a.longitude);
  const h = Math.sin(dLat / 2) ** 2
    + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function bearingDegrees(a, b) {
  const toRad = (value) => (value * Math.PI) / 180;
  const toDeg = (value) => (value * 180) / Math.PI;
  const lat1 = toRad(a.latitude);
  const lat2 = toRad(b.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const y = Math.sin(dLon) * Math.cos(lat2);
  const x = Math.cos(lat1) * Math.sin(lat2)
    - Math.sin(lat1) * Math.cos(lat2) * Math.cos(dLon);
  return normalizeHeading(toDeg(Math.atan2(y, x)));
}

export function deriveSpeedKph(previous, current) {
  if (!previous || !current || current.timestamp <= previous.timestamp) return null;
  const seconds = (current.timestamp - previous.timestamp) / 1000;
  if (seconds <= 0 || seconds > 120) return null;
  return (distanceMeters(previous.coords, current.coords) / seconds) * 3.6;
}

export function shouldAcceptAccuracy(accuracyM) {
  return Number.isFinite(accuracyM) && accuracyM >= 0 && accuracyM <= 50;
}
