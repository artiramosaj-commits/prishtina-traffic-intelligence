-- DESTRUCTIVE SOURCE-REIMPORT reset. This is used only when the raw OSM source
-- tables are absent or the user explicitly requests -ForceSourceImport.
-- It removes all graph, traffic observations, historical profiles and reports.
CREATE EXTENSION IF NOT EXISTS postgis;
DROP VIEW IF EXISTS public.road_network_summary;
DROP TABLE IF EXISTS public.incident_confirmations CASCADE;
DROP TABLE IF EXISTS public.incident_reports CASCADE;
DROP TABLE IF EXISTS public.traffic_observations CASCADE;
DROP TABLE IF EXISTS public.historical_segment_profiles CASCADE;
DROP TABLE IF EXISTS public.traffic_control_points CASCADE;
DROP TABLE IF EXISTS public.road_segments CASCADE;
DROP TABLE IF EXISTS public.road_nodes CASCADE;
DROP TABLE IF EXISTS public.road_ways CASCADE;
DROP TABLE IF EXISTS public.traffic_control_nodes CASCADE;
