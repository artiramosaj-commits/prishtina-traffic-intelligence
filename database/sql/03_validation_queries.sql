\echo '=== ROAD NETWORK SUMMARY ==='
TABLE public.road_network_summary;

\echo '=== DIRECTED SEGMENTS BY ROAD CLASS ==='
SELECT highway, count(*) AS directed_segments,
       count(DISTINCT physical_segment_key) AS physical_segments,
       round(sum(length_m)/1000.0,2) AS directed_km
FROM public.road_segments
GROUP BY highway ORDER BY directed_segments DESC;

\echo '=== ONEWAY-ONLY PHYSICAL SEGMENTS ==='
SELECT highway, oneway, junction, count(*) AS one_way_segments
FROM public.road_segments s
WHERE NOT EXISTS (
  SELECT 1 FROM public.road_segments r
  WHERE r.physical_segment_key=s.physical_segment_key AND r.direction<>s.direction
)
GROUP BY highway,oneway,junction
ORDER BY one_way_segments DESC LIMIT 20;

\echo '=== TRAFFIC CONTROL MAPPING COVERAGE ==='
SELECT feature_type,count(*) AS mapped_features,
       count(nearest_road_node_id) AS attached_to_road_node,
       count(*)-count(nearest_road_node_id) AS not_attached
FROM public.traffic_control_points GROUP BY feature_type ORDER BY feature_type;

\echo '=== BASELINE SPEED METADATA COVERAGE ==='
SELECT count(*) AS directed_segments,
       count(speed_limit_kph) AS with_explicit_maxspeed,
       round(100.0*count(speed_limit_kph)/nullif(count(*),0),1) AS maxspeed_tag_coverage_pct
FROM public.road_segments;

\echo '=== TOPOLOGY SANITY ==='
SELECT count(*) AS segments_with_missing_start_node
FROM public.road_segments s LEFT JOIN public.road_nodes n ON n.node_id=s.start_node_id
WHERE n.node_id IS NULL;
SELECT count(*) AS segments_with_missing_end_node
FROM public.road_segments s LEFT JOIN public.road_nodes n ON n.node_id=s.end_node_id
WHERE n.node_id IS NULL;
