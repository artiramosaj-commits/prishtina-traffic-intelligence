import test from 'node:test';
import assert from 'node:assert/strict';
import { bearingDegrees, deriveSpeedKph, distanceMeters, normalizeHeading, shouldAcceptAccuracy } from './geo.mjs';

test('normalizes headings into [0, 360)', () => {
  assert.equal(normalizeHeading(-10), 350);
  assert.equal(normalizeHeading(370), 10);
  assert.equal(normalizeHeading(Number.NaN), null);
});

test('bearing from south to north is approximately zero degrees', () => {
  const bearing = bearingDegrees({ latitude: 42.65, longitude: 21.16 }, { latitude: 42.66, longitude: 21.16 });
  assert.ok(bearing < 1 || bearing > 359);
});

test('distance is positive and realistic for a short coordinate delta', () => {
  const distance = distanceMeters({ latitude: 42.65, longitude: 21.16 }, { latitude: 42.651, longitude: 21.16 });
  assert.ok(distance > 100 && distance < 120);
});

test('derives speed from consecutive fixes', () => {
  const previous = { timestamp: 1000, coords: { latitude: 42.65, longitude: 21.16 } };
  const current = { timestamp: 11000, coords: { latitude: 42.651, longitude: 21.16 } };
  const speed = deriveSpeedKph(previous, current);
  assert.ok(speed > 36 && speed < 43);
});

test('rejects poor accuracy and accepts good accuracy', () => {
  assert.equal(shouldAcceptAccuracy(12), true);
  assert.equal(shouldAcceptAccuracy(90), false);
  assert.equal(shouldAcceptAccuracy(null), false);
});
