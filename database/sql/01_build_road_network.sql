\timing on
\echo '=== ROAD GRAPH BUILD: transactional rebuild of derived Prishtina network ==='
BEGIN;
SET LOCAL work_mem = '128MB';
SET LOCAL maintenance_work_mem = '384MB';
SET LOCAL statement_timeout = 0;
CREATE EXTENSION IF NOT EXISTS postgis;

-- Rebuild only derived tables. Keep the raw osm2pgsql source tables intact so
-- a slow/failed graph build can be retried without downloading/reimporting PBF.
DROP VIEW IF EXISTS public.road_network_summary;
DROP TABLE IF EXISTS public.incident_confirmations CASCADE;
DROP TABLE IF EXISTS public.incident_reports CASCADE;
DROP TABLE IF EXISTS public.traffic_observations CASCADE;
DROP TABLE IF EXISTS public.historical_segment_profiles CASCADE;
DROP TABLE IF EXISTS public.traffic_control_points CASCADE;
DROP TABLE IF EXISTS public.road_segments CASCADE;
DROP TABLE IF EXISTS public.road_nodes CASCADE;

-- This first release deliberately builds the traffic graph for Prishtina plus
-- a surrounding buffer. The source OSM tables still contain the Kosovo extract.
-- Adjust this envelope to expand the traffic-data area when ready.
CREATE TEMP TABLE import_area AS
SELECT ST_MakeEnvelope(21.08, 42.58, 21.27, 42.74, 4326)::geometry(Polygon,4326) AS geom;

DO $source_contract$
BEGIN
    IF to_regclass('public.road_ways') IS NULL OR to_regclass('public.traffic_control_nodes') IS NULL THEN
        RAISE EXCEPTION 'OSM source tables are missing. Run the source OSM import first.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.road_ways LIMIT 1) THEN
        RAISE EXCEPTION 'public.road_ways is empty; source import did not complete.';
    END IF;
END
$source_contract$;

\echo 'Step 1/9: selecting routable road ways in the Prishtina development area...'
CREATE TEMP TABLE candidate_ways ON COMMIT DROP AS
SELECT
    rw.way_id::bigint AS osm_id,
    rw.tags,
    rw.geom::geometry(LineString,4326) AS geom,
    lower(coalesce(rw.tags->>'oneway','')) AS oneway_tag,
    lower(coalesce(rw.tags->>'junction','')) AS junction_tag,
    lower(coalesce(rw.tags->>'highway','')) AS highway_tag,
    coalesce(nullif(rw.tags->>'layer',''), '0') AS layer_tag
FROM public.road_ways rw
CROSS JOIN import_area a
WHERE rw.tags->>'highway' IN (
    'motorway','motorway_link','trunk','trunk_link','primary','primary_link',
    'secondary','secondary_link','tertiary','tertiary_link','unclassified',
    'residential','living_street','service','road','track'
)
  AND rw.geom && a.geom
  AND lower(coalesce(rw.tags->>'motorcar', rw.tags->>'motor_vehicle', rw.tags->>'vehicle', rw.tags->>'access', 'yes'))
      NOT IN ('no','private')
  AND GeometryType(rw.geom) = 'LINESTRING';
CREATE UNIQUE INDEX candidate_ways_osm_uidx ON candidate_ways(osm_id);
CREATE INDEX candidate_ways_geom_gix ON candidate_ways USING gist(geom);
ANALYZE candidate_ways;

DO $candidate_check$
DECLARE n bigint;
BEGIN
    SELECT count(*) INTO n FROM candidate_ways;
    RAISE NOTICE 'Candidate Prishtina road ways: %', n;
    IF n = 0 THEN RAISE EXCEPTION 'No road ways found in the configured Prishtina bounding box.'; END IF;
END
$candidate_check$;

\echo 'Step 2/9: extracting OSM road vertices and identifying shared junction vertices...'
CREATE TEMP TABLE way_vertices ON COMMIT DROP AS
SELECT
    w.osm_id,
    w.layer_tag,
    dp.path[1]::integer AS vertex_index,
    ST_SnapToGrid(dp.geom, 0.0000001)::geometry(Point,4326) AS point_geom,
    encode(ST_AsEWKB(ST_SnapToGrid(dp.geom, 0.0000001)), 'hex') AS point_key
FROM candidate_ways w
CROSS JOIN LATERAL ST_DumpPoints(w.geom) AS dp;
CREATE INDEX way_vertices_point_layer_idx ON way_vertices(point_key, layer_tag);
CREATE INDEX way_vertices_osm_idx ON way_vertices(osm_id);
ANALYZE way_vertices;

CREATE TEMP TABLE shared_vertex_keys ON COMMIT DROP AS
SELECT point_key, layer_tag
FROM way_vertices
GROUP BY point_key, layer_tag
HAVING count(DISTINCT osm_id) > 1;
CREATE UNIQUE INDEX shared_vertex_keys_uidx ON shared_vertex_keys(point_key, layer_tag);
ANALYZE shared_vertex_keys;

\echo 'Step 3/9: collecting way endpoints, shared junctions and mapped traffic-control split points...'
CREATE TEMP TABLE split_fractions (
    osm_id bigint NOT NULL,
    fraction double precision NOT NULL
) ON COMMIT DROP;
INSERT INTO split_fractions(osm_id, fraction)
SELECT osm_id, 0.0 FROM candidate_ways
UNION ALL
SELECT osm_id, 1.0 FROM candidate_ways;

-- Shared vertices are joined through a compact indexed coordinate key. This
-- avoids the previous all-roads-versus-all-junctions spatial join.
INSERT INTO split_fractions(osm_id, fraction)
SELECT wv.osm_id, ST_LineLocatePoint(c.geom, wv.point_geom)
FROM shared_vertex_keys j
JOIN way_vertices wv ON wv.point_key = j.point_key AND wv.layer_tag = j.layer_tag
JOIN candidate_ways c ON c.osm_id = wv.osm_id;

-- The candidate-way GiST index limits nearby-road checks for mapped controls.
INSERT INTO split_fractions(osm_id, fraction)
SELECT c.osm_id, ST_LineLocatePoint(c.geom, p.geom)
FROM public.traffic_control_nodes p
CROSS JOIN import_area a
JOIN LATERAL (
    SELECT cw.osm_id, cw.geom
    FROM candidate_ways cw
    WHERE cw.geom && ST_Expand(p.geom, 0.00005)
      AND ST_DWithin(cw.geom::geography, p.geom::geography, 2.0)
) c ON true
WHERE p.geom && a.geom;

CREATE TEMP TABLE unique_split_fractions ON COMMIT DROP AS
SELECT osm_id, round(fraction::numeric, 10)::double precision AS fraction
FROM split_fractions
WHERE fraction >= 0 AND fraction <= 1
GROUP BY osm_id, round(fraction::numeric, 10);
CREATE INDEX unique_split_fractions_way_idx ON unique_split_fractions(osm_id, fraction);
ANALYZE unique_split_fractions;

\echo 'Step 4/9: splitting roads while preserving curved geometry...'
CREATE TEMP TABLE physical_segments ON COMMIT DROP AS
WITH ordered AS (
    SELECT
        c.osm_id, c.tags, c.geom, c.highway_tag, c.oneway_tag, c.junction_tag, c.layer_tag,
        s.fraction,
        lead(s.fraction) OVER (PARTITION BY c.osm_id ORDER BY s.fraction) AS next_fraction
    FROM candidate_ways c
    JOIN unique_split_fractions s ON s.osm_id = c.osm_id
), sliced AS (
    SELECT
        osm_id, tags, highway_tag, oneway_tag, junction_tag, layer_tag,
        row_number() OVER (PARTITION BY osm_id ORDER BY fraction)::integer AS segment_index,
        ST_LineSubstring(geom, fraction, next_fraction)::geometry(LineString,4326) AS segment_geom
    FROM ordered
    WHERE next_fraction IS NOT NULL
      AND next_fraction - fraction > 0.000000001
)
SELECT
    osm_id, tags, highway_tag, oneway_tag, junction_tag, layer_tag,
    segment_index,
    concat_ws(':', osm_id::text, segment_index::text, layer_tag) AS physical_segment_key,
    CASE
        WHEN oneway_tag IN ('yes','1','true') THEN 'forward'
        WHEN oneway_tag IN ('-1','reverse') THEN 'reverse'
        WHEN oneway_tag IN ('no','0','false') THEN 'both'
        WHEN junction_tag = 'roundabout' OR highway_tag IN ('motorway','motorway_link') THEN 'forward'
        ELSE 'both'
    END AS direction_mode,
    segment_geom AS geom,
    ST_Length(segment_geom::geography) AS length_m
FROM sliced
WHERE segment_geom IS NOT NULL AND ST_Length(segment_geom::geography) >= 0.5;
CREATE UNIQUE INDEX physical_segments_key_uidx ON physical_segments(physical_segment_key);
ANALYZE physical_segments;

\echo 'Step 5/9: generating forward and reverse directed road edges...'
CREATE TEMP TABLE staged_road_segments ON COMMIT DROP AS
WITH directed AS (
    SELECT p.*, 'F'::char(1) AS direction, p.geom AS directed_geom
    FROM physical_segments p
    WHERE p.direction_mode IN ('forward','both')
    UNION ALL
    SELECT p.*, 'R'::char(1) AS direction, ST_Reverse(p.geom)::geometry(LineString,4326) AS directed_geom
    FROM physical_segments p
    WHERE p.direction_mode IN ('reverse','both')
), endpoints AS (
    SELECT
        d.*,
        ST_SnapToGrid(ST_StartPoint(d.directed_geom),0.0000001)::geometry(Point,4326) AS start_point,
        ST_SnapToGrid(ST_EndPoint(d.directed_geom),0.0000001)::geometry(Point,4326) AS end_point
    FROM directed d
), speeds AS (
    SELECT e.*,
        (regexp_match(coalesce(e.tags->>'maxspeed',''), '([0-9]+([.][0-9]+)?)')) AS speed_match
    FROM endpoints e
), enriched AS (
    SELECT s.*,
        CASE
            WHEN speed_match IS NULL THEN NULL
            WHEN lower(coalesce(tags->>'maxspeed','')) LIKE '%mph%' THEN (speed_match[1])::numeric * 1.60934
            ELSE (speed_match[1])::numeric
        END AS speed_limit_kph
    FROM speeds s
)
SELECT
    md5(concat_ws('|',osm_id::text,segment_index::text,direction::text,layer_tag,
        encode(ST_AsEWKB(start_point),'hex'),encode(ST_AsEWKB(end_point),'hex'))) AS segment_id,
    osm_id,
    segment_index,
    physical_segment_key,
    direction,
    coalesce(nullif(tags->>'name:en',''),nullif(tags->>'name','')) AS name,
    highway_tag AS highway,
    tags->>'service' AS road_use,
    tags->>'oneway' AS oneway,
    tags->>'access' AS access,
    tags->>'motor_vehicle' AS motor_vehicle,
    tags->>'motorcar' AS motorcar,
    tags->>'maxspeed' AS maxspeed_raw,
    speed_limit_kph,
    CASE
        WHEN speed_limit_kph IS NOT NULL THEN GREATEST(5,speed_limit_kph*0.75)
        WHEN highway_tag='motorway' THEN 85
        WHEN highway_tag='motorway_link' THEN 45
        WHEN highway_tag='trunk' THEN 70
        WHEN highway_tag='trunk_link' THEN 40
        WHEN highway_tag='primary' THEN 50
        WHEN highway_tag='primary_link' THEN 35
        WHEN highway_tag='secondary' THEN 40
        WHEN highway_tag='secondary_link' THEN 30
        WHEN highway_tag='tertiary' THEN 35
        WHEN highway_tag='tertiary_link' THEN 25
        WHEN highway_tag='residential' THEN 25
        WHEN highway_tag='living_street' THEN 10
        WHEN highway_tag='service' THEN 15
        WHEN highway_tag='track' THEN 15
        ELSE 30
    END::numeric(6,2) AS baseline_speed_kph,
    tags->>'lanes' AS lanes,
    tags->>'surface' AS surface,
    tags->>'smoothness' AS smoothness,
    tags->>'bridge' AS bridge,
    tags->>'tunnel' AS tunnel,
    tags->>'junction' AS junction,
    layer_tag,
    start_point,
    end_point,
    ST_Length(directed_geom::geography) AS length_m,
    directed_geom AS geom
FROM enriched
WHERE ST_Length(directed_geom::geography) >= 0.5;
ANALYZE staged_road_segments;

\echo 'Step 6/9: creating road nodes and inserting directed segments...'
CREATE TABLE public.road_nodes (
    node_id text PRIMARY KEY,
    layer_tag text NOT NULL,
    geom geometry(Point,4326) NOT NULL,
    connected_physical_edges integer NOT NULL,
    is_intersection boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.road_segments (
    segment_id text PRIMARY KEY,
    osm_way_id bigint NOT NULL,
    way_segment_index integer NOT NULL,
    physical_segment_key text NOT NULL,
    direction char(1) NOT NULL CHECK(direction IN ('F','R')),
    name text,
    highway text NOT NULL,
    road_use text,
    oneway text,
    access text,
    motor_vehicle text,
    motorcar text,
    maxspeed_raw text,
    speed_limit_kph numeric(6,2),
    baseline_speed_kph numeric(6,2) NOT NULL CHECK(baseline_speed_kph > 0),
    lanes text,
    surface text,
    smoothness text,
    bridge text,
    tunnel text,
    junction text,
    layer_tag text NOT NULL,
    start_node_id text NOT NULL REFERENCES public.road_nodes(node_id),
    end_node_id text NOT NULL REFERENCES public.road_nodes(node_id),
    length_m numeric(12,2) NOT NULL CHECK(length_m > 0),
    geom geometry(LineString,4326) NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT now()
);

CREATE TEMP TABLE endpoint_nodes ON COMMIT DROP AS
WITH endpoints AS (
    SELECT physical_segment_key, layer_tag, start_point AS point_geom
    FROM staged_road_segments
    UNION ALL
    SELECT physical_segment_key, layer_tag, end_point AS point_geom
    FROM staged_road_segments
), keyed AS (
    SELECT encode(ST_AsEWKB(point_geom),'hex') AS point_key, layer_tag, physical_segment_key, point_geom
    FROM endpoints
)
SELECT
    point_key,
    layer_tag,
    md5(point_key || '|' || layer_tag) AS node_id,
    ST_GeomFromEWKB(decode(point_key,'hex'))::geometry(Point,4326) AS geom,
    count(DISTINCT physical_segment_key)::integer AS physical_degree
FROM keyed
GROUP BY point_key, layer_tag;

INSERT INTO public.road_nodes(node_id,layer_tag,geom,connected_physical_edges,is_intersection)
SELECT node_id,layer_tag,geom,physical_degree,physical_degree >= 3
FROM endpoint_nodes;

INSERT INTO public.road_segments(
    segment_id,osm_way_id,way_segment_index,physical_segment_key,direction,
    name,highway,road_use,oneway,access,motor_vehicle,motorcar,maxspeed_raw,
    speed_limit_kph,baseline_speed_kph,lanes,surface,smoothness,bridge,tunnel,
    junction,layer_tag,start_node_id,end_node_id,length_m,geom
)
SELECT
    s.segment_id,s.osm_id,s.segment_index,s.physical_segment_key,s.direction,
    s.name,s.highway,s.road_use,s.oneway,s.access,s.motor_vehicle,s.motorcar,s.maxspeed_raw,
    s.speed_limit_kph,s.baseline_speed_kph,s.lanes,s.surface,s.smoothness,s.bridge,s.tunnel,
    s.junction,s.layer_tag,
    md5(encode(ST_AsEWKB(s.start_point),'hex') || '|' || s.layer_tag),
    md5(encode(ST_AsEWKB(s.end_point),'hex') || '|' || s.layer_tag),
    s.length_m,s.geom
FROM staged_road_segments s;

\echo 'Step 7/9: adding spatial and lookup indexes after bulk insert...'
CREATE INDEX road_nodes_geom_gix ON public.road_nodes USING gist(geom);
CREATE INDEX road_nodes_intersection_idx ON public.road_nodes(is_intersection) WHERE is_intersection;
CREATE INDEX road_segments_geom_gix ON public.road_segments USING gist(geom);
CREATE INDEX road_segments_start_node_idx ON public.road_segments(start_node_id);
CREATE INDEX road_segments_end_node_idx ON public.road_segments(end_node_id);
CREATE INDEX road_segments_highway_idx ON public.road_segments(highway);
CREATE INDEX road_segments_osm_way_idx ON public.road_segments(osm_way_id);
CREATE INDEX road_segments_physical_key_idx ON public.road_segments(physical_segment_key);
ANALYZE public.road_nodes;
ANALYZE public.road_segments;

\echo 'Step 8/9: creating traffic-control points and linking nearby road nodes...'
CREATE TABLE public.traffic_control_points (
    osm_node_id bigint PRIMARY KEY,
    feature_type text NOT NULL CHECK(feature_type IN ('traffic_signal','pedestrian_crossing','traffic_calming')),
    crossing_type text,
    crossing_signals text,
    tactile_paving text,
    nearest_road_node_id text REFERENCES public.road_nodes(node_id),
    tags jsonb NOT NULL,
    geom geometry(Point,4326) NOT NULL
);
INSERT INTO public.traffic_control_points(
    osm_node_id,feature_type,crossing_type,crossing_signals,tactile_paving,
    nearest_road_node_id,tags,geom
)
SELECT p.node_id,
    CASE WHEN p.tags->>'highway'='traffic_signals' THEN 'traffic_signal'
         WHEN p.tags->>'highway'='crossing' OR p.tags ? 'crossing' THEN 'pedestrian_crossing'
         ELSE 'traffic_calming' END,
    p.tags->>'crossing',p.tags->>'crossing:signals',p.tags->>'tactile_paving',
    nearest.node_id,p.tags,p.geom::geometry(Point,4326)
FROM public.traffic_control_nodes p
CROSS JOIN import_area a
LEFT JOIN LATERAL (
    SELECT n.node_id
    FROM public.road_nodes n
    WHERE n.geom && ST_Expand(p.geom,0.00025)
      AND ST_DWithin(n.geom::geography,p.geom::geography,20)
    ORDER BY n.geom <-> p.geom
    LIMIT 1
) nearest ON true
WHERE p.geom && a.geom;
CREATE INDEX traffic_control_points_geom_gix ON public.traffic_control_points USING gist(geom);
ANALYZE public.traffic_control_points;

\echo 'Step 9/9: generating summary view and committing the road graph...'
CREATE OR REPLACE VIEW public.road_network_summary AS
WITH physical AS (
    SELECT physical_segment_key,max(length_m) AS length_m
    FROM public.road_segments GROUP BY physical_segment_key
)
SELECT
    (SELECT count(*) FROM public.road_nodes) AS node_count,
    (SELECT count(*) FROM public.road_nodes WHERE is_intersection) AS intersection_count,
    (SELECT count(*) FROM physical) AS physical_segment_count,
    (SELECT round(sum(length_m)/1000.0,2) FROM physical) AS physical_road_km,
    count(*) AS directed_segment_count,
    count(DISTINCT osm_way_id) AS osm_way_count,
    round(sum(length_m)/1000.0,2) AS directed_road_km,
    count(*) FILTER(WHERE direction='F') AS forward_segment_count,
    count(*) FILTER(WHERE direction='R') AS reverse_segment_count,
    count(*) FILTER(WHERE speed_limit_kph IS NOT NULL) AS segments_with_mapped_speed_limit,
    count(*) FILTER(WHERE name IS NOT NULL) AS segments_with_name
FROM public.road_segments;

COMMIT;
\echo '=== ROAD GRAPH BUILD COMMITTED ==='
