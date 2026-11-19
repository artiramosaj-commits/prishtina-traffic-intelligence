# Local data setup

## Create local secrets

Copy `.env.example` to `.env`. Generate four independent secret values and fill the blank entries:

```powershell
openssl rand -hex 32
```

Run the command once for each of `POSTGRES_PASSWORD`, `API_KEY`, `MOBILE_INGEST_KEY`, and `CONTRIBUTOR_HMAC_SECRET`. Keep `.env` local; it is ignored by Git. The API refuses to start with a missing or short API key or HMAC secret, and Compose requires the Postgres and mobile ingest keys.

## Build the road graph

`scripts/import-road-network.ps1` downloads an OSM extract when needed, imports the raw road tables, and builds the local directed graph. The importer requires Docker and a working local PostGIS container. The PBF file is stored under `data/osm/` and is excluded from Git.

The SQL preparation and graph-build scripts drop and recreate project tables. They are appropriate for a new development volume. Back up data before a deliberate re-import or rebuild. The prepared Compose file uses a project-scoped volume name so it will not automatically reuse a volume from another checkout.

## Start the API

After the graph import, run:

```powershell
.\scripts\start-api.ps1
```

The helper applies the GPS-ingestion migration, starts the API and its PostGIS dependency, then checks `/health`. API documentation is available at `http://127.0.0.1:8080/docs` by default.

## Start the mobile listener

The optional `mobile-lan` Compose profile exposes a second API listener to devices on the local network. The helper creates a random scoped ingest key if the `.env` entry is missing or too short. Use it only on a trusted private Wi-Fi, keep the key private, and rotate it after a test. Do not expose this listener through a firewall rule, port forward, or public host.

## Data included in the repository

Only application code, schema/build SQL, and synthetic code-level tests are included. Local database volumes, downloaded map extracts, route fixture files, geometry review outputs, and GPS traces are excluded.
