-- Additive migration for first-pass GPS map matching and observation ingestion.
-- Safe to re-run. This migration does not delete road graph or existing observations.

ALTER TABLE public.traffic_observations
    ADD COLUMN IF NOT EXISTS client_sample_id uuid,
    ADD COLUMN IF NOT EXISTS match_distance_m numeric(7,2),
    ADD COLUMN IF NOT EXISTS match_confidence numeric(4,3),
    ADD COLUMN IF NOT EXISTS heading_delta_deg numeric(6,2);

DO $constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'traffic_observations_match_distance_check'
          AND conrelid = 'public.traffic_observations'::regclass
    ) THEN
        ALTER TABLE public.traffic_observations
            ADD CONSTRAINT traffic_observations_match_distance_check
            CHECK (match_distance_m IS NULL OR match_distance_m >= 0);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'traffic_observations_match_confidence_check'
          AND conrelid = 'public.traffic_observations'::regclass
    ) THEN
        ALTER TABLE public.traffic_observations
            ADD CONSTRAINT traffic_observations_match_confidence_check
            CHECK (match_confidence IS NULL OR match_confidence BETWEEN 0 AND 1);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'traffic_observations_heading_delta_check'
          AND conrelid = 'public.traffic_observations'::regclass
    ) THEN
        ALTER TABLE public.traffic_observations
            ADD CONSTRAINT traffic_observations_heading_delta_check
            CHECK (heading_delta_deg IS NULL OR heading_delta_deg BETWEEN 0 AND 180);
    END IF;
END
$constraints$;

CREATE UNIQUE INDEX IF NOT EXISTS traffic_observations_client_sample_uidx
    ON public.traffic_observations (client_sample_id)
    WHERE client_sample_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS traffic_observations_contributor_time_idx
    ON public.traffic_observations (contributor_token, observed_at DESC);

-- Match query uses ST_DWithin(geom::geography,...), so index the same expression.
CREATE INDEX IF NOT EXISTS road_segments_geography_gix
    ON public.road_segments USING gist ((geom::geography));

CREATE TABLE IF NOT EXISTS public.traffic_snapshots (
    segment_id text NOT NULL REFERENCES public.road_segments(segment_id) ON DELETE CASCADE,
    window_started_at timestamptz NOT NULL,
    median_speed_kph numeric(6,2) NOT NULL CHECK (median_speed_kph >= 0),
    contributor_count integer NOT NULL CHECK (contributor_count >= 1),
    accepted_observation_count integer NOT NULL CHECK (accepted_observation_count >= contributor_count),
    latest_observed_at timestamptz NOT NULL,
    median_absolute_deviation_kph numeric(6,2) NOT NULL CHECK (median_absolute_deviation_kph >= 0),
    confidence numeric(4,3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    traffic_state text NOT NULL CHECK (traffic_state IN ('heavy','slow','moderate','free_flow')),
    generated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (segment_id, window_started_at)
);

CREATE INDEX IF NOT EXISTS traffic_snapshots_generated_idx
    ON public.traffic_snapshots (generated_at DESC);

COMMENT ON TABLE public.traffic_snapshots IS
'Five-minute per-segment traffic rollups. Empty until real trip-scoped observations are received and the aggregation command is run.';
COMMENT ON COLUMN public.traffic_observations.client_sample_id IS
'Client-generated UUID used for idempotent retries; contains no device identity.';
COMMENT ON COLUMN public.traffic_observations.match_confidence IS
'Confidence of first-pass nearest-directed-segment match, not confidence that the speed represents all traffic.';
