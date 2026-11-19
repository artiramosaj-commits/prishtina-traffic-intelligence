# Prishtina Traffic Intelligence POC

**Version 0.6.2** is a geospatial traffic-data prototype for Prishtina. It combines a FastAPI ingestion and map-matching service, a PostGIS road graph built from OpenStreetMap data, a foreground-only Expo GPS collector, and a Python traffic aggregation/ETA prototype.

This is a proof of concept, not a live citywide traffic service. Map-matched observations need to be collected and reviewed before they can support reliable traffic reports or route estimates.

## What is included

- **FastAPI:** health, directed road map matching, batched observation ingestion, diagnostics, and traffic-segment endpoints.
- **PostGIS:** SQL scripts for importing OpenStreetMap roads and constructing a directed road graph.
- **Expo mobile collector:** explicit trip consent, foreground Start/Stop controls, accuracy checks, batching, a memory-only retry queue, and secure storage for API settings.
- **Traffic engine:** contributor-balanced aggregation, freshness and accuracy filtering, confidence estimates, traffic-state classification, and heuristic segment ETA calculations.
- **Local services:** Docker Compose definitions for PostGIS, the API, optional Valhalla, and the OSM importer.

The traffic engine is a prototype library; the API does not expose a complete route-planning endpoint. The collector does not track in the background.

## Data and privacy

The mobile app sends GPS samples to the API for road matching. The ingestion path stores the matched directed road segment, speed and quality fields, plus daily and per-trip pseudonymous tokens; it does not store the raw latitude and longitude in the observation row. A real device trip has not been verified for this prepared copy.

The repository excludes the local `.env`, database volume, downloaded OSM files, route fixtures, geometry audit outputs, and Expo device state. Do not commit real GPS traces or credentials.

See [Security and privacy](docs/SECURITY_AND_PRIVACY.md) before enabling the optional mobile LAN listener. The default API and PostGIS ports bind to loopback; the mobile profile listens on the local network and is intended only for a trusted private Wi-Fi.

## Local setup

Requirements: Docker with Compose, PowerShell on Windows for the helper scripts, and OpenSSL or another cryptographically secure generator for local secrets.

1. Copy `.env.example` to `.env`.
2. Generate separate random values for `POSTGRES_PASSWORD`, `API_KEY`, `MOBILE_INGEST_KEY`, and `CONTRIBUTOR_HMAC_SECRET`. `openssl rand -hex 32` produces a suitable value for each; the HMAC secret must contain at least 32 characters.
3. Run `scripts/import-road-network.ps1` once to obtain the OSM extract and create the local road graph.
4. Run `scripts/start-api.ps1` to apply the additive ingestion migration and start the API.
5. Open [http://127.0.0.1:8080/docs](http://127.0.0.1:8080/docs) for the API documentation.

The first OSM import can take time and downloads source data. The Compose database volume is project-scoped by default, so this copy does not attach to a machine-specific volume from another checkout. The import and graph-build SQL scripts rebuild project tables; keep a database backup before deliberately rerunning them against a database with data.

To prepare the optional foreground collector, start the API listener for a trusted private LAN with `scripts/start-mobile-api.ps1`, then run `npm ci` and `npm start` from `apps/mobile`. Use the PC's private address in the app and keep the phone and PC on the same trusted Wi-Fi. Do not port-forward or expose the listener to the public internet.

## Checks

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r api/requirements-dev.txt
python -m unittest discover -v
cd apps/mobile
npm ci
npm run test:geo
npm run typecheck
```

These checks cover API contracts, SQL/build contracts, traffic aggregation, and mobile geolocation helpers. They do not verify a physical-device GPS trip or production PostGIS deployment. See [Development](docs/DEVELOPMENT.md) for the actual results from this portfolio preparation.

## Technology

- Python, FastAPI, Pydantic, Psycopg
- PostgreSQL, PostGIS, SQL, osm2pgsql
- Expo SDK 58, React Native, TypeScript
- Docker Compose and PowerShell
- OpenStreetMap data; optional Valhalla service

## Versioning and documentation

`VERSION`, FastAPI metadata, and the mobile app badge are aligned at `0.6.2`. Project architecture and operational boundaries are documented in [Architecture](docs/ARCHITECTURE.md), [Data setup](docs/DATA_SETUP.md), and [Security and privacy](docs/SECURITY_AND_PRIVACY.md).

No screenshot is included because this version's main interface is a native mobile collector that was not run on a physical device during this review.
