# Changelog

## 0.6.2

- Align the root release marker, FastAPI metadata, and mobile app badge with the Expo app version.
- Keep the mobile collector aligned with the Expo SDK 58 configuration.
- Require local API, database, and HMAC secrets from the environment; remove development secret fallbacks.
- Give this Compose project its own database volume by default instead of reusing a machine-specific volume name.

## 0.6.0

- Add an Expo / React Native foreground-only GPS collector with explicit trip consent and Start/Stop controls.
- Store API settings and contributor identity with Expo SecureStore.
- Validate GPS accuracy and sample timing, derive short-term course, batch uploads, and retry transient failures in memory.
- Add a scoped mobile ingest key for the observation batch endpoint.
- Add API and geolocation utility tests.

## 0.5.0

- Add a transactional end-to-end traffic pipeline smoke test that rolls back its synthetic observation.
