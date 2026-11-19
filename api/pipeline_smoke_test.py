"""Run an end-to-end observation -> traffic snapshot test and roll it back.

This intentionally uses a synthetic fixture at a known mapped road near
Mother Teresa Square. It writes an observation and aggregation snapshot only
inside one PostgreSQL transaction, verifies the results, then rolls the entire
transaction back. It must never be described as live traffic or real GPS data.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from uuid import uuid4

from api.aggregate import AGGREGATE_SQL
from api.database import connect
from api.main import match_probe
from api.schemas import ProbeInput
from api.security import derive_daily_contributor_token, derive_trip_token


SAMPLE_LATITUDE = 42.662599
SAMPLE_LONGITUDE = 21.163441
SAMPLE_HEADING_DEG = 133.2
SAMPLE_SPEED_KPH = 12.3
SAMPLE_ACCURACY_M = 8.0


def read_counts() -> tuple[int, int]:
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT (SELECT count(*) FROM public.traffic_observations), "
                "(SELECT count(*) FROM public.traffic_snapshots)"
            )
            row = cursor.fetchone()
    return int(row[0]), int(row[1])


def run() -> dict:
    secret = os.getenv("CONTRIBUTOR_HMAC_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("CONTRIBUTOR_HMAC_SECRET must be at least 32 characters")

    before_counts = read_counts()
    sample_id = uuid4()
    trip_token_raw = f"pipeline-smoke-trip-{uuid4().hex}"
    contributor_raw = f"pipeline-smoke-contributor-{uuid4().hex}"
    observed_at = datetime.now(timezone.utc)
    probe = ProbeInput(
        sample_id=sample_id,
        latitude=SAMPLE_LATITUDE,
        longitude=SAMPLE_LONGITUDE,
        speed_kph=SAMPLE_SPEED_KPH,
        observed_at=observed_at,
        gps_accuracy_m=SAMPLE_ACCURACY_M,
        heading_deg=SAMPLE_HEADING_DEG,
    )

    conn = connect()
    report: dict = {"mode": "synthetic_transactional_smoke_test", "persisted": False}
    try:
        decision, _radius = match_probe(conn, probe)
        if not decision.matched:
            raise RuntimeError(f"Synthetic fixture did not match a road: {decision.reason}")
        if decision.direction_assessment != "aligned":
            raise RuntimeError(
                "Synthetic fixture direction was not aligned: "
                f"{decision.direction_assessment} ({decision.heading_difference_deg} deg)"
            )

        daily_contributor = derive_daily_contributor_token(
            contributor_raw, secret, observed_at.date()
        )
        trip_pseudonym = derive_trip_token(trip_token_raw, secret)
        with conn.cursor() as cursor:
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
                    str(sample_id), decision.segment_id, observed_at,
                    SAMPLE_SPEED_KPH, SAMPLE_ACCURACY_M, SAMPLE_HEADING_DEG,
                    daily_contributor, trip_pseudonym, decision.distance_m,
                    decision.match_confidence, decision.heading_difference_deg,
                ),
            )
            inserted = cursor.fetchone()
            if inserted is None:
                raise RuntimeError("Synthetic sample unexpectedly conflicted with an existing sample")
            observation_id = int(inserted[0])

            cursor.execute(AGGREGATE_SQL)
            snapshot_rows_affected = int(cursor.rowcount)

            cursor.execute(
                """
                SELECT median_speed_kph, contributor_count,
                       accepted_observation_count, confidence, traffic_state,
                       latest_observed_at
                FROM public.traffic_snapshots
                WHERE segment_id = %s
                  AND generated_at >= now() - interval '2 minutes'
                  AND latest_observed_at >= %s - interval '2 seconds'
                ORDER BY generated_at DESC
                LIMIT 1
                """,
                (decision.segment_id, observed_at),
            )
            snapshot = cursor.fetchone()
            if snapshot is None:
                raise RuntimeError("Aggregation SQL did not create a recent snapshot for the test sample")

            report.update(
                {
                    "matched": True,
                    "segment_id": decision.segment_id,
                    "road_name": decision.road_name,
                    "direction": decision.direction,
                    "match_distance_m": decision.distance_m,
                    "match_confidence": decision.match_confidence,
                    "direction_assessment": decision.direction_assessment,
                    "temporary_observation_id": observation_id,
                    "snapshot_rows_inserted_or_updated": snapshot_rows_affected,
                    "snapshot": {
                        "median_speed_kph": float(snapshot[0]),
                        "contributor_count": int(snapshot[1]),
                        "accepted_observation_count": int(snapshot[2]),
                        "confidence": float(snapshot[3]),
                        "traffic_state": str(snapshot[4]),
                        "latest_observed_at": snapshot[5].isoformat(),
                    },
                }
            )
        # Explicit rollback: neither the synthetic observation nor snapshot survives.
        conn.rollback()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    after_counts = read_counts()
    report["database_counts_before"] = {
        "traffic_observations": before_counts[0],
        "traffic_snapshots": before_counts[1],
    }
    report["database_counts_after"] = {
        "traffic_observations": after_counts[0],
        "traffic_snapshots": after_counts[1],
    }
    report["rollback_verified"] = before_counts == after_counts
    report["persisted"] = False
    if before_counts != after_counts:
        raise RuntimeError(
            "Rollback verification failed: database row counts changed from "
            f"{before_counts} to {after_counts}"
        )
    return report


def main() -> int:
    report = run()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("PASS: observation INSERT, traffic aggregation and snapshot read succeeded inside a transaction.")
    print("PASS: the transaction was rolled back; no synthetic observations or snapshots were retained.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
