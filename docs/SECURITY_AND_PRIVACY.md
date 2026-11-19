# Security and privacy notes

This repository is for local development and evaluation. It is not a production deployment.

## Credentials

- `.env` is local-only and ignored by Git; `.env.example` contains empty placeholders.
- The API requires a 32-character API key and a 32-character HMAC secret at startup.
- The mobile collector should receive only `MOBILE_INGEST_KEY`, which is scoped to observation-batch ingestion. It should not receive the full API key.
- Rotate all development keys after sharing a device, local network, or `.env` file.

## GPS data

The mobile collector asks for foreground location permission and records only while a user starts a trip. GPS coordinates are sent to the API for map matching. The observation table stores a matched road segment and sample measurements rather than raw coordinates; contributor and trip values are pseudonymized with HMAC-derived tokens.

Do not commit `.env`, local PostGIS volumes, downloaded map extracts, real trip traces, or route/audit output. The API can still process sensitive location data in memory, so use only consented development trips and trusted devices.

## Network exposure

- The default API and PostGIS host ports bind to loopback.
- The optional `mobile-lan` listener binds to the host network so a phone can reach it. It uses HTTP and a shared scoped key; use it only on a trusted private Wi-Fi.
- This project does not configure TLS, rate limiting, production identity management, or operational monitoring. Do not expose it to the public internet.

## Database operations

The OSM preparation and graph-build SQL scripts can drop and rebuild project tables. Use a disposable development database or take a backup before re-importing/rebuilding. The repository's Compose volume is project-scoped by default and does not hardcode the previous machine-specific volume name.
