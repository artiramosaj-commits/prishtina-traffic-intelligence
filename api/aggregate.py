"""Build five-minute traffic snapshots from recent, quality-filtered probes."""
from __future__ import annotations

from api.database import connect

AGGREGATE_SQL = r"""
WITH per_contributor AS (
    SELECT
        segment_id,
        contributor_token,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY speed_kph::double precision) AS contributor_median_speed,
        count(*)::integer AS sample_count,
        max(observed_at) AS latest_observed_at
    FROM public.traffic_observations
    WHERE observed_at >= now() - interval '5 minutes'
      AND observed_at <= now() + interval '60 seconds'
      AND gps_accuracy_m <= 50
    GROUP BY segment_id, contributor_token
), segment_base AS (
    SELECT
        segment_id,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY contributor_median_speed) AS median_speed,
        count(*)::integer AS contributor_count,
        sum(sample_count)::integer AS accepted_observation_count,
        max(latest_observed_at) AS latest_observed_at
    FROM per_contributor
    GROUP BY segment_id
), with_mad AS (
    SELECT
        b.*,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(p.contributor_median_speed - b.median_speed)) AS mad
    FROM segment_base b
    JOIN per_contributor p USING (segment_id)
    GROUP BY b.segment_id, b.median_speed, b.contributor_count,
             b.accepted_observation_count, b.latest_observed_at
), scored AS (
    SELECT
        m.*,
        s.baseline_speed_kph,
        GREATEST(0.0, LEAST(1.0,
            0.50 * LEAST(m.contributor_count / 5.0, 1.0)
          + 0.30 * GREATEST(0.0, 1.0 - EXTRACT(EPOCH FROM (now() - m.latest_observed_at)) / 900.0)
          + 0.20 * GREATEST(0.0, 1.0 - m.mad / GREATEST(m.median_speed, 5.0))
        )) AS raw_confidence,
        CASE m.contributor_count
          WHEN 1 THEN 0.35 WHEN 2 THEN 0.55 WHEN 3 THEN 0.70 WHEN 4 THEN 0.85
          ELSE 1.0 END AS confidence_cap
    FROM with_mad m
    JOIN public.road_segments s ON s.segment_id=m.segment_id
)
INSERT INTO public.traffic_snapshots (
    segment_id, window_started_at, median_speed_kph, contributor_count,
    accepted_observation_count, latest_observed_at, median_absolute_deviation_kph,
    confidence, traffic_state, generated_at
)
SELECT
    segment_id,
    date_trunc('minute', now()),
    median_speed::numeric(6,2),
    contributor_count,
    accepted_observation_count,
    latest_observed_at,
    mad::numeric(6,2),
    LEAST(raw_confidence, confidence_cap)::numeric(4,3),
    CASE
      WHEN median_speed / baseline_speed_kph < 0.35 THEN 'heavy'
      WHEN median_speed / baseline_speed_kph < 0.65 THEN 'slow'
      WHEN median_speed / baseline_speed_kph < 0.85 THEN 'moderate'
      ELSE 'free_flow'
    END,
    now()
FROM scored
ON CONFLICT (segment_id, window_started_at) DO UPDATE SET
    median_speed_kph=EXCLUDED.median_speed_kph,
    contributor_count=EXCLUDED.contributor_count,
    accepted_observation_count=EXCLUDED.accepted_observation_count,
    latest_observed_at=EXCLUDED.latest_observed_at,
    median_absolute_deviation_kph=EXCLUDED.median_absolute_deviation_kph,
    confidence=EXCLUDED.confidence,
    traffic_state=EXCLUDED.traffic_state,
    generated_at=EXCLUDED.generated_at;
"""


def main() -> int:
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(AGGREGATE_SQL)
            count = cursor.rowcount
    if count == 0:
        print("No eligible observations were found in the last five minutes.")
        print("No traffic snapshots were created or updated.")
    else:
        print(f"Traffic aggregation completed. Snapshot rows inserted/updated: {count}")
    print("Only persisted observations in the last five minutes were used; no synthetic data was generated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
