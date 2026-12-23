# Prishtina Traffic Intelligence

**Status: proof of concept**

I built this project to explore a question: could GPS samples from trips people choose to record be matched to local roads and used for simple traffic summaries?

It is an experiment with geospatial data and a mobile collector. It is not a live traffic service for Prishtina and it does not offer full route planning.

## How the parts fit together

1. An OpenStreetMap road extract is imported into PostgreSQL with PostGIS and turned into a directed road graph.
2. The Expo mobile app collects GPS samples only while someone has started a trip in the foreground.
3. The FastAPI service receives samples, checks them, and matches them to road segments.
4. A Python traffic module combines matched observations into segment summaries. Its traffic labels and ETA values are heuristic estimates, not validated predictions.
5. The API exposes health, ingestion, matching, diagnostic, and segment endpoints. There is no complete route-planning endpoint.

Valhalla is included as an optional local service for routing experiments. The current API does not provide a full user-facing route planner.

## What I’ve built

- A Python API with FastAPI, Pydantic, and Psycopg.
- SQL scripts for loading OpenStreetMap roads and building the PostGIS road graph.
- A small Expo and React Native collector with explicit Start and Stop controls.
- Observation validation, contributor-balanced aggregation, freshness and accuracy checks, and basic traffic-state classification.
- Docker Compose and PowerShell scripts for the local services.

## Location data

The phone sends GPS coordinates to the API so they can be matched to the road graph. The stored observation row keeps the matched segment, speed and quality fields, plus pseudonymous trip and contributor tokens; it does not keep the raw latitude and longitude in that row.

The collector runs in the foreground and does not track in the background. A real phone trip has not been verified. Read [Security and privacy](docs/SECURITY_AND_PRIVACY.md) before using the optional mobile listener. Keep it on a trusted private Wi-Fi; do not expose it to the public internet.

## Run locally

You’ll need Docker Compose, PowerShell on Windows for the helper scripts, and OpenSSL or another secure random generator.

1. Copy .env.example to .env.
2. Generate separate random values for POSTGRES_PASSWORD, API_KEY, MOBILE_INGEST_KEY, and CONTRIBUTOR_HMAC_SECRET. For example, use openssl rand -hex 32 for each value.
3. Run the road import script once.
4. Start the API.

    scripts/import-road-network.ps1
    scripts/start-api.ps1

The API docs are then available at http://127.0.0.1:8080/docs. The first road import downloads data and may take a while. The import and graph-build SQL scripts recreate project tables, so use a fresh local database or back up data before rerunning them.

To run the phone collector, start the mobile API listener on a trusted private LAN. Then run npm ci and npm start from apps/mobile. Use the computer’s private address in the app.

## Checks

The existing checks cover API and SQL contracts, aggregation logic, and mobile geolocation helpers. For the Python commands below, create a virtual environment and install api/requirements-dev.txt first. During preparation of this repository, 70 Python tests and 5 mobile geometry tests passed; the TypeScript check and Docker Compose configuration also passed.

    python -m unittest discover -v
    cd apps/mobile
    npm run test:geo
    npm run typecheck

These checks do not verify a physical-device trip or a production database deployment. See [Development](docs/DEVELOPMENT.md) for more detail.

## Technologies

- Python and FastAPI run the API and traffic calculations.
- PostgreSQL and PostGIS store the local road network and matched observations.
- OpenStreetMap supplies road data.
- Expo, React Native, and TypeScript power the foreground collector.
- Docker Compose runs the local services; Valhalla is optional.

The mobile collector package is at version 0.6.2, aligned with Expo SDK 58. This is project version information, not a published release history.

See [Architecture](docs/ARCHITECTURE.md) and [Data setup](docs/DATA_SETUP.md) for more detail.