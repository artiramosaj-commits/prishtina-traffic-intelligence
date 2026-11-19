from __future__ import annotations

import hmac
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from api.database import connect
from api.matching import MATCH_SQL, MatchDecision, matching_radius_m, row_to_decision
from api.schemas import MapMatchRequest, ObservationBatchRequest, ProbeInput
from api.security import derive_daily_contributor_token, derive_trip_token

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("prishtina-traffic-api")

API_KEY = os.getenv("API_KEY", "")
MOBILE_INGEST_KEY = os.getenv("MOBILE_INGEST_KEY", "")
HMAC_SECRET = os.getenv("CONTRIBUTOR_HMAC_SECRET", "")
MAX_SAMPLE_AGE_SECONDS = int(os.getenv("MAX_SAMPLE_AGE_SECONDS", "600"))
MAX_FUTURE_SECONDS = int(os.getenv("MAX_FUTURE_SECONDS", "60"))
MAX_DIRECTION_HEADING_DELTA_DEG = float(os.getenv("MAX_DIRECTION_HEADING_DELTA_DEG", "90"))
MIN_MATCH_CONFIDENCE = float(os.getenv("MIN_MATCH_CONFIDENCE", "0.20"))

if len(API_KEY) < 32:
    raise RuntimeError("API_KEY must be set to at least 32 characters")
if MOBILE_INGEST_KEY and len(MOBILE_INGEST_KEY) < 32:
    raise RuntimeError("MOBILE_INGEST_KEY must be at least 32 characters when set")
if len(HMAC_SECRET) < 32:
    raise RuntimeError("CONTRIBUTOR_HMAC_SECRET must be at least 32 characters")

app = FastAPI(
    title="Prishtina Traffic Intelligence API",
    version="0.6.2",
    description=(
        "Development API for first-pass GPS-to-directed-road matching and "
        "trip-scoped traffic observation ingestion. Mobile clients use a scoped ingest key. This is not a live traffic feed."
    ),
)

origins = [value.strip() for value in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",") if value.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key", "X-Ingest-Key", "X-Contributor-Token"],
)


@app.middleware("http")
async def ensure_json_utf8(request, call_next):
    """Make the UTF-8 JSON charset explicit for clients such as Windows PowerShell 5.1."""
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type.startswith("application/json") and "charset=" not in content_type.lower():
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response


def require_api_key(x_api_key: str = Header(default="", alias="X-API-Key")) -> None:
    if not API_KEY or not hmac.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def require_observation_ingest_key(
    x_ingest_key: str = Header(default="", alias="X-Ingest-Key"),
    x_api_key: str = Header(default="", alias="X-API-Key"),
) -> None:
    """Allow either the full local API key (legacy scripts) or a scoped ingest key.

    The mobile collector should receive only MOBILE_INGEST_KEY. It is accepted
    solely by the observation-batch endpoint and does not unlock diagnostics,
    map matching, or traffic-read endpoints.
    """
    valid_ingest = bool(MOBILE_INGEST_KEY) and hmac.compare_digest(x_ingest_key, MOBILE_INGEST_KEY)
    valid_legacy = bool(API_KEY) and hmac.compare_digest(x_api_key, API_KEY)
    if not (valid_ingest or valid_legacy):
        raise HTTPException(status_code=401, detail="Invalid or missing observation ingest key")


def match_probe(conn, probe: ProbeInput) -> tuple[MatchDecision, float]:
    radius = matching_radius_m(probe.gps_accuracy_m)
    with conn.cursor() as cursor:
        cursor.execute(
            MATCH_SQL,
            (
                probe.longitude, probe.latitude,
                probe.longitude, probe.latitude,
                probe.heading_deg, radius,
            ),
        )
        row = cursor.fetchone()
    return row_to_decision(row), radius


def validate_sample_time(probe: ProbeInput, now: datetime) -> Optional[str]:
    age = (now - probe.observed_at.astimezone(timezone.utc)).total_seconds()
    if age < -MAX_FUTURE_SECONDS:
        return "timestamp_too_far_in_future"
    if age > MAX_SAMPLE_AGE_SECONDS:
        return "sample_too_old"
    if probe.gps_accuracy_m > 50:
        return "gps_accuracy_too_low"
    return None


@app.get("/health")
def health():
    try:
        with connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT current_database(), current_user")
                database, db_user = cursor.fetchone()
        return {"status": "ok", "database": "connected", "database_name": database, "database_user": db_user}
    except Exception as exc:  # do not expose connection strings/passwords
        logger.exception("Health check database connection failed")
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.post("/v1/map-match", dependencies=[Depends(require_api_key)])
def map_match(request: MapMatchRequest):
    probe = request.probe
    reason = validate_sample_time(probe, datetime.now(timezone.utc))
    if reason:
        return {"matched": False, "reason": reason}
    try:
        with connect() as conn:
            decision, _radius = match_probe(conn, probe)
        return decision.__dict__
    except Exception as exc:
        logger.exception("Map matching query failed")
        raise HTTPException(status_code=503, detail="Map matching temporarily unavailable") from exc


@app.post("/v1/observations/batch", dependencies=[Depends(require_observation_ingest_key)])
def ingest_observations(
    request: ObservationBatchRequest,
    x_contributor_token: str = Header(default="", alias="X-Contributor-Token"),
):
    if len(x_contributor_token) < 16 or len(x_contributor_token) > 128:
        raise HTTPException(status_code=400, detail="X-Contributor-Token must be an opaque random token (16-128 characters)")

    now = datetime.now(timezone.utc)
    daily_contributor = derive_daily_contributor_token(
        x_contributor_token, HMAC_SECRET, now.date()
    )
    trip_pseudonym = derive_trip_token(request.trip_token, HMAC_SECRET)

    counts = {"received": len(request.samples), "stored": 0, "would_store": 0, "unmatched": 0, "rejected": 0, "duplicates": 0}
    results = []
    try:
        with connect() as conn:
            with conn.cursor() as cursor:
                for probe in request.samples:
                    reason = validate_sample_time(probe, now)
                    if reason:
                        counts["rejected"] += 1
                        results.append({"sample_id": str(probe.sample_id), "status": "rejected", "reason": reason})
                        continue

                    # A directed road edge cannot be selected safely without a
                    # course/heading. Sequence-based inference will be added later.
                    if probe.heading_deg is None:
                        counts["rejected"] += 1
                        results.append({"sample_id": str(probe.sample_id), "status": "rejected", "reason": "heading_required_for_directional_traffic"})
                        continue

                    decision, _radius = match_probe(conn, probe)
                    if (not decision.matched
                            or (decision.match_confidence or 0.0) < MIN_MATCH_CONFIDENCE
                            or (decision.heading_difference_deg is not None
                                and decision.heading_difference_deg > MAX_DIRECTION_HEADING_DELTA_DEG)):
                        counts["unmatched"] += 1
                        results.append({
                            "sample_id": str(probe.sample_id),
                            "status": "unmatched",
                            "reason": ("heading_mismatch_for_directed_segment"
                                       if decision.matched and decision.heading_difference_deg is not None
                                       and decision.heading_difference_deg > MAX_DIRECTION_HEADING_DELTA_DEG
                                       else decision.reason or "match_confidence_too_low"),
                            "distance_m": decision.distance_m,
                            "match_confidence": decision.match_confidence,
                        })
                        continue

                    cursor.execute(
                        """
                        INSERT INTO public.traffic_observations (
                            client_sample_id, segment_id, observed_at, speed_kph,
                            gps_accuracy_m, heading_deg, contributor_token, trip_token,
                            match_distance_m, match_confidence, heading_delta_deg
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (client_sample_id) WHERE client_sample_id IS NOT NULL DO NOTHING
                        RETURNING observation_id
                        """,
                        (
                            str(probe.sample_id), decision.segment_id, probe.observed_at,
                            probe.speed_kph, probe.gps_accuracy_m, probe.heading_deg,
                            daily_contributor, trip_pseudonym, decision.distance_m,
                            decision.match_confidence, decision.heading_difference_deg,
                        ),
                    )
                    inserted = cursor.fetchone()
                    if inserted:
                        if request.dry_run:
                            counts["would_store"] += 1
                            result_status = "would_store"
                        else:
                            counts["stored"] += 1
                            result_status = "stored"
                        results.append({
                            "sample_id": str(probe.sample_id),
                            "status": result_status,
                            "segment_id": decision.segment_id,
                            "road_name": decision.road_name,
                            "highway": decision.highway,
                            "direction": decision.direction,
                            "match_confidence": decision.match_confidence,
                            "direction_assessment": decision.direction_assessment,
                            "direction_confidence": decision.direction_confidence,
                            "heading_difference_deg": decision.heading_difference_deg,
                            "distance_m": decision.distance_m,
                        })
                    else:
                        counts["duplicates"] += 1
                        results.append({"sample_id": str(probe.sample_id), "status": "duplicate"})
            if request.dry_run:
                # All matching and INSERT constraints were exercised, but no
                # test observation is retained in the database.
                conn.rollback()
        return {
            "counts": counts,
            "results": results,
            "dry_run": request.dry_run,
            "persisted": not request.dry_run and counts["stored"] > 0,
            "note": ("Dry run: INSERT statements were executed and rolled back; no observations were persisted."
                     if request.dry_run else
                     "Stored GPS-derived observations; these are not yet aggregated live traffic."),
        }
    except Exception as exc:
        logger.exception("Observation batch ingestion failed")
        raise HTTPException(status_code=503, detail="Observation ingestion temporarily unavailable") from exc


@app.get("/v1/diagnostics/status", dependencies=[Depends(require_api_key)])
def diagnostics_status():
    """Return operational counts without exposing GPS coordinates or secrets."""
    sql = """
    SELECT
        (SELECT count(*) FROM public.road_nodes),
        (SELECT count(*) FROM public.road_segments),
        (SELECT count(*) FROM public.traffic_observations),
        (SELECT count(*) FROM public.traffic_snapshots),
        (SELECT count(*) FROM public.traffic_snapshots WHERE generated_at >= now() - interval '15 minutes'),
        (SELECT max(observed_at) FROM public.traffic_observations),
        (SELECT max(generated_at) FROM public.traffic_snapshots)
    """
    try:
        with connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(sql)
                row = cursor.fetchone()
        latest_observation = row[5].isoformat() if row[5] else None
        latest_snapshot = row[6].isoformat() if row[6] else None
        return {
            "database": "connected",
            "road_nodes": int(row[0]),
            "directed_road_segments": int(row[1]),
            "traffic_observations": int(row[2]),
            "traffic_snapshots": int(row[3]),
            "recent_traffic_snapshots_15m": int(row[4]),
            "latest_observation_at": latest_observation,
            "latest_snapshot_generated_at": latest_snapshot,
            "live_traffic_available": int(row[4]) > 0,
            "note": "Road counts are real database records. Traffic counts remain zero until observations are deliberately submitted and aggregated."
        }
    except Exception as exc:
        logger.exception("Diagnostics status query failed")
        raise HTTPException(status_code=503, detail="Diagnostics temporarily unavailable") from exc


@app.get("/v1/traffic/segments", dependencies=[Depends(require_api_key)])
def get_traffic_segments(
    west: float = Query(ge=-180, le=180),
    south: float = Query(ge=-90, le=90),
    east: float = Query(ge=-180, le=180),
    north: float = Query(ge=-90, le=90),
    limit: int = Query(default=1500, ge=1, le=5000),
):
    if west >= east or south >= north:
        raise HTTPException(status_code=422, detail="Invalid bounding box")
    sql = """
    WITH latest AS (
        SELECT DISTINCT ON (segment_id)
            segment_id, window_started_at, median_speed_kph, contributor_count,
            accepted_observation_count, latest_observed_at, median_absolute_deviation_kph,
            confidence, traffic_state, generated_at
        FROM public.traffic_snapshots
        WHERE generated_at >= now() - interval '15 minutes'
          AND latest_observed_at >= now() - interval '7 minutes'
        ORDER BY segment_id, generated_at DESC
    )
    SELECT l.segment_id, l.median_speed_kph, l.contributor_count,
           l.accepted_observation_count, l.latest_observed_at, l.confidence,
           l.traffic_state, ST_AsGeoJSON(s.geom)::json
    FROM latest l
    JOIN public.road_segments s ON s.segment_id=l.segment_id
    WHERE s.geom && ST_MakeEnvelope(%s,%s,%s,%s,4326)
    ORDER BY l.confidence DESC
    LIMIT %s
    """
    try:
        with connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(sql, (west, south, east, north, limit))
                rows = cursor.fetchall()
        features = []
        for row in rows:
            geometry = row[7]
            if isinstance(geometry, str):
                geometry = json.loads(geometry)
            features.append({
                "type": "Feature",
                "geometry": geometry,
                "properties": {
                    "segment_id": row[0],
                    "median_speed_kph": float(row[1]),
                    "contributor_count": row[2],
                    "sample_count": row[3],
                    "latest_observed_at": row[4].isoformat(),
                    "confidence": float(row[5]),
                    "traffic_state": row[6],
                },
            })
        return {"type": "FeatureCollection", "features": features, "count": len(features), "note": "Empty features means no recent aggregate exists for this area."}
    except Exception as exc:
        logger.exception("Traffic segment query failed")
        raise HTTPException(status_code=503, detail="Traffic data temporarily unavailable") from exc

