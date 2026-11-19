# Architecture

The project has three connected parts: an OpenStreetMap-derived PostGIS graph, a FastAPI service, and an optional foreground mobile collector. A separate Python module prototypes traffic aggregation and ETA calculations.

```mermaid
flowchart LR
    OSM[OpenStreetMap extract] --> Import[osm2pgsql importer]
    Import --> Raw[(Raw road tables)]
    Raw --> SQL[SQL graph builder]
    SQL --> Graph[(PostGIS directed road graph)]

    Phone[Expo collector<br/>foreground only] -->|GPS sample + scoped key| API[FastAPI]
    API -->|map match| Graph
    API -->|matched segment + pseudonyms| Observations[(Traffic observations)]
    Observations --> Aggregate[SQL aggregation]
    Aggregate --> Snapshots[(Traffic snapshots)]
    Snapshots -. prototype calculations .-> Engine[traffic_engine Python module]

    Valhalla[Optional Valhalla service]
```

## API paths

- `POST /v1/map-match` matches a probe against directed road segments and requires the full local API key.
- `POST /v1/observations/batch` validates and map-matches samples; it accepts a scoped mobile ingest key or the full key for local scripts.
- `GET /v1/diagnostics/status` returns operational counts without GPS coordinates.
- `GET /v1/traffic/segments` returns segment traffic estimates from stored observations.
- `GET /health` reports API/database health.

## Data flow

The API uses PostGIS spatial matching and heading checks to select a directed segment. It persists the segment identifier and observation quality/speed fields, together with HMAC-derived daily contributor and trip tokens. Raw coordinates are used for matching and are not written into the observation table.

The SQL aggregation path computes segment statistics from persisted observations. `traffic_engine/engine.py` contains a separate pure Python aggregation and ETA prototype; it is not currently called by a route-planning API endpoint.

## External components

- `osm2pgsql` imports the OSM extract into raw PostGIS tables.
- SQL scripts construct the directed road graph and observation schema.
- Valhalla is configured as a separate optional Compose service. The FastAPI endpoints described above do not call it.
- The mobile app communicates with the FastAPI listener on the same trusted development network.
