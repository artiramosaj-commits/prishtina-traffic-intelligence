#!/bin/sh
set -eu

: "${PGHOST:?PGHOST is required}"
: "${PGPORT:?PGPORT is required}"
: "${PGDATABASE:?PGDATABASE is required}"
: "${PGUSER:?PGUSER is required}"
: "${PGPASSWORD:?PGPASSWORD is required}"

PBF=/data/kosovo-latest.osm.pbf
if [ ! -s "$PBF" ]; then
  echo "ERROR: $PBF is missing. Run scripts/download-kosovo-osm.ps1 first."
  exit 2
fi

export PGPASSWORD
CACHE_MB=${OSM2PGSQL_CACHE_MB:-1024}
PROCESSES=${OSM2PGSQL_PROCESSES:-2}

echo "Waiting for PostGIS at ${PGHOST}:${PGPORT}..."
until pg_isready -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1; do
  sleep 2
done

echo "Importing raw Kosovo OSM source tables (road_ways and traffic_control_nodes)..."
echo "osm2pgsql cache: ${CACHE_MB} MB; processes: ${PROCESSES}"
osm2pgsql \
  --create \
  --slim \
  --drop \
  --output=flex \
  --style=/config/roads.lua \
  --database="$PGDATABASE" \
  --host="$PGHOST" \
  --port="$PGPORT" \
  --username="$PGUSER" \
  --cache="$CACHE_MB" \
  --number-processes="$PROCESSES" \
  "$PBF"

echo "Raw OSM source import completed. The derived Prishtina graph is built separately."
