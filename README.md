# Prishtina Traffic Intelligence

**Geospatial traffic-data engineering prototype**

Prishtina Traffic Intelligence combines an OpenStreetMap road network, a PostGIS road graph, a FastAPI service, and a foreground mobile collector. It accepts voluntary GPS samples, matches them to road segments, and aggregates observations into segment-level traffic data.

## Data flow

1. `osm2pgsql` imports an OpenStreetMap extract into PostgreSQL/PostGIS.
2. SQL scripts build a directed road graph from the imported road tables.
3. The Expo mobile app collects GPS samples during a user-started foreground trip and sends them to the API.
4. FastAPI validates samples and uses PostGIS map matching to select a directed road segment.
5. The API stores the matched segment with speed and quality fields and pseudonymous trip and contributor tokens. Raw coordinates are used for matching but are not written to the observation row.
6. SQL aggregation produces segment traffic summaries. A separate Python module contains experimental aggregation and ETA calculations.

The API includes health, diagnostic, ingestion, map-matching, and segment-traffic endpoints. Valhalla is available as an optional local service; the API does not currently call it or expose full route planning.

## Implemented parts

- OSM import and PostGIS road-graph build scripts.
- Foreground GPS collection with explicit Start and Stop controls.
- Input validation, map matching, observation quality checks, and contributor-balanced aggregation.
- Segment-level traffic states and estimates based on collected observations.
- Docker Compose and PowerShell helpers for local services.

## Run locally

You’ll need Docker Compose, PowerShell on Windows for the helper scripts, and OpenSSL or another secure random generator.

1. Copy `.env.example` to `.env`.
2. Generate separate random values for `POSTGRES_PASSWORD`, `API_KEY`, `MOBILE_INGEST_KEY`, and `CONTRIBUTOR_HMAC_SECRET`. For example, use `openssl rand -hex 32` for each value.
3. Import the road network and start the API:

   ```powershell
   scripts/import-road-network.ps1
   scripts/start-api.ps1
   ```

The API docs are available at <http://127.0.0.1:8080/docs>. The first road import downloads data. The import and graph-build scripts recreate project tables, so use a fresh local database or back up data before rerunning them.

To run the mobile collector, start the mobile API listener on a trusted private LAN. From `apps/mobile`, run:

```sh
npm ci
npm start
```

Use the computer’s private LAN address in the app. Do not expose the mobile listener to the public internet.

## Checks

Create a Python virtual environment and install `api/requirements-dev.txt` before running the Python suite. In the portfolio review, 70 Python tests and 5 mobile geolocation tests passed; the TypeScript check and Docker Compose configuration also passed.

```sh
python -m unittest discover -v
cd apps/mobile
npm run test:geo
npm run typecheck
```

The traffic labels and ETA values are heuristic estimates. A physical-device trip, live PostGIS import, and citywide traffic accuracy have not been verified. A practical next step is to validate the mobile collection flow and compare segment estimates against trusted observations before expanding the routing features. See [Development](docs/DEVELOPMENT.md) and [Security and privacy](docs/SECURITY_AND_PRIVACY.md).

## Technologies

| Technology | Role |
| --- | --- |
| Python, FastAPI, Pydantic | API endpoints, validation, and experimental traffic calculations |
| PostgreSQL, PostGIS, SQL | Road graph, spatial map matching, observations, and aggregation |
| OpenStreetMap, `osm2pgsql` | Road-network source and import |
| Expo, React Native, TypeScript | Foreground mobile collector |
| Docker Compose | Local API, database, and optional services |

See [Architecture](docs/ARCHITECTURE.md) and [Data setup](docs/DATA_SETUP.md) for the detailed design and import steps.

