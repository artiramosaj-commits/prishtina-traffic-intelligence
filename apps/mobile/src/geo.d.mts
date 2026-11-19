export function normalizeHeading(degrees: number): number | null;
export function distanceMeters(
  a: { latitude: number; longitude: number },
  b: { latitude: number; longitude: number },
): number;
export function bearingDegrees(
  a: { latitude: number; longitude: number },
  b: { latitude: number; longitude: number },
): number | null;
export function deriveSpeedKph(
  previous: { timestamp: number; coords: { latitude: number; longitude: number } } | null,
  current: { timestamp: number; coords: { latitude: number; longitude: number } },
): number | null;
export function shouldAcceptAccuracy(accuracyM: number | null | undefined): boolean;
