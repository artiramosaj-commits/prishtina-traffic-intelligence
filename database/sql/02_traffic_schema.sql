-- Tables for the next traffic-intelligence stage. No live observations are
-- inserted by this import; these tables are deliberately empty at first.

CREATE TABLE public.traffic_observations (
    observation_id bigserial PRIMARY KEY,
    segment_id text NOT NULL REFERENCES public.road_segments(segment_id) ON DELETE CASCADE,
    observed_at timestamptz NOT NULL,
    speed_kph numeric(6,2) NOT NULL CHECK (speed_kph >= 0 AND speed_kph <= 220),
    gps_accuracy_m numeric(7,2) CHECK (gps_accuracy_m IS NULL OR (gps_accuracy_m >= 0 AND gps_accuracy_m <= 1000)),
    heading_deg numeric(6,2) CHECK (heading_deg IS NULL OR (heading_deg >= 0 AND heading_deg < 360)),
    contributor_token text NOT NULL,
    trip_token text,
    received_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX traffic_observations_segment_time_idx
    ON public.traffic_observations (segment_id, observed_at DESC);
CREATE INDEX traffic_observations_time_idx
    ON public.traffic_observations (observed_at DESC);

CREATE TABLE public.historical_segment_profiles (
    segment_id text NOT NULL REFERENCES public.road_segments(segment_id) ON DELETE CASCADE,
    day_of_week smallint NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    quarter_hour_bucket smallint NOT NULL CHECK (quarter_hour_bucket BETWEEN 0 AND 95),
    sample_count integer NOT NULL DEFAULT 0 CHECK (sample_count >= 0),
    median_speed_kph numeric(6,2) CHECK (median_speed_kph IS NULL OR median_speed_kph >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (segment_id, day_of_week, quarter_hour_bucket)
);

CREATE TABLE public.incident_reports (
    incident_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    segment_id text REFERENCES public.road_segments(segment_id) ON DELETE SET NULL,
    incident_type text NOT NULL CHECK (incident_type IN (
        'accident', 'road_closure', 'construction', 'obstacle',
        'traffic_signal_failure', 'pedestrian_delay', 'other'
    )),
    status text NOT NULL DEFAULT 'reported' CHECK (status IN ('reported', 'confirmed', 'rejected', 'expired')),
    description text,
    confidence numeric(4,3) NOT NULL DEFAULT 0.250 CHECK (confidence BETWEEN 0 AND 1),
    reporter_token text NOT NULL,
    location geometry(Point, 4326) NOT NULL,
    reported_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);

CREATE INDEX incident_reports_location_gix ON public.incident_reports USING gist (location);
CREATE INDEX incident_reports_status_expiry_idx ON public.incident_reports (status, expires_at);

CREATE TABLE public.incident_confirmations (
    incident_id uuid NOT NULL REFERENCES public.incident_reports(incident_id) ON DELETE CASCADE,
    contributor_token text NOT NULL,
    confirms boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (incident_id, contributor_token)
);

COMMENT ON COLUMN public.traffic_observations.contributor_token IS
'Use a rotating pseudonymous token (for example, HMAC(device secret, UTC date)); never store a raw device ID or account identifier here.';
COMMENT ON COLUMN public.road_segments.baseline_speed_kph IS
'Heuristic initial baseline derived from OSM maxspeed (if mapped) or highway class; it is not measured live or historical traffic.';
COMMENT ON TABLE public.traffic_observations IS
'Empty until the mobile GPS collection stage. Store only trip-scoped, quality-filtered road observations.';
