from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


# The geography expression matches the GiST expression index created by
# database/sql/04_gps_ingestion.sql. Candidate geometries are directed edges,
# so their local bearing distinguishes travel direction on divided/two-way roads.
MATCH_SQL = r"""
WITH input AS (
    SELECT
        ST_SetSRID(ST_MakePoint(%s, %s), 4326) AS point_geom,
        ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography AS point_geog,
        %s::double precision AS requested_heading,
        %s::double precision AS radius_m
), nearby AS (
    SELECT
        s.segment_id,
        s.osm_way_id,
        s.name,
        s.highway,
        s.road_use,
        s.direction,
        s.baseline_speed_kph,
        s.length_m,
        s.geom,
        ST_Distance(s.geom::geography, i.point_geog) AS distance_m,
        ST_LineLocatePoint(s.geom, i.point_geom) AS fraction,
        i.requested_heading,
        i.radius_m
    FROM public.road_segments AS s
    CROSS JOIN input AS i
    WHERE ST_DWithin(s.geom::geography, i.point_geog, i.radius_m)
), tangent AS (
    SELECT
        n.*,
        ST_LineInterpolatePoint(n.geom, GREATEST(0.0, n.fraction - 0.005)) AS p1,
        ST_LineInterpolatePoint(n.geom, LEAST(1.0, n.fraction + 0.005)) AS p2
    FROM nearby AS n
), bearings AS (
    SELECT
        t.*,
        CASE
            WHEN ST_Equals(t.p1, t.p2) THEN NULL
            ELSE degrees(ST_Azimuth(t.p1::geography, t.p2::geography))
        END AS segment_bearing_deg
    FROM tangent AS t
), scored AS (
    SELECT
        b.*,
        CASE
            WHEN b.requested_heading IS NULL OR b.segment_bearing_deg IS NULL THEN NULL
            ELSE LEAST(
                abs(b.segment_bearing_deg - b.requested_heading),
                360.0 - abs(b.segment_bearing_deg - b.requested_heading)
            )
        END AS heading_difference_deg
    FROM bearings AS b
)
SELECT
    segment_id,
    osm_way_id,
    name,
    highway,
    road_use,
    direction,
    baseline_speed_kph,
    length_m,
    distance_m,
    segment_bearing_deg,
    heading_difference_deg,
    radius_m
FROM scored
ORDER BY distance_m + COALESCE(heading_difference_deg * 0.20, 0.0), distance_m
LIMIT 1;
"""


@dataclass(frozen=True)
class MatchDecision:
    matched: bool
    reason: Optional[str]
    segment_id: Optional[str] = None
    osm_way_id: Optional[int] = None
    road_name: Optional[str] = None
    highway: Optional[str] = None
    road_use: Optional[str] = None
    direction: Optional[str] = None
    distance_m: Optional[float] = None
    segment_bearing_deg: Optional[float] = None
    heading_difference_deg: Optional[float] = None
    match_confidence: Optional[float] = None
    direction_assessment: str = "not_checked"
    direction_confidence: Optional[float] = None


def matching_radius_m(gps_accuracy_m: float) -> float:
    """Use an accuracy-aware radius bounded to avoid huge candidate searches."""
    return min(80.0, max(20.0, float(gps_accuracy_m) * 2.0))


def calculate_match_confidence(
    distance_m: float,
    radius_m: float,
    heading_difference_deg: Optional[float],
) -> float:
    if radius_m <= 0:
        raise ValueError("radius_m must be positive")
    distance_score = max(0.0, min(1.0, 1.0 - distance_m / radius_m))
    if heading_difference_deg is None:
        confidence = 0.85 * distance_score
    else:
        heading_score = max(0.0, min(1.0, 1.0 - heading_difference_deg / 120.0))
        confidence = 0.75 * distance_score + 0.25 * heading_score
    return round(max(0.0, min(1.0, confidence)), 4)


def row_to_decision(row: Any) -> MatchDecision:
    if row is None:
        return MatchDecision(matched=False, reason="no_road_within_search_radius")

    distance = float(row[8])
    bearing = None if row[9] is None else float(row[9])
    heading_delta = None if row[10] is None else float(row[10])
    radius = float(row[11])
    confidence = calculate_match_confidence(distance, radius, heading_delta)
    if heading_delta is None:
        direction_assessment = "not_checked"
        direction_confidence = None
    else:
        direction_confidence = round(max(0.0, min(1.0, 1.0 - heading_delta / 90.0)), 4)
        if heading_delta <= 30.0:
            direction_assessment = "aligned"
        elif heading_delta <= 60.0:
            direction_assessment = "uncertain"
        elif heading_delta <= 90.0:
            direction_assessment = "weak"
        else:
            direction_assessment = "opposite_or_unreliable"
    if confidence < 0.20:
        return MatchDecision(
            matched=False,
            reason="match_confidence_too_low",
            distance_m=round(distance, 2),
            segment_bearing_deg=None if bearing is None else round(bearing, 1),
            heading_difference_deg=None if heading_delta is None else round(heading_delta, 1),
            match_confidence=confidence,
            direction_assessment=direction_assessment,
            direction_confidence=direction_confidence,
        )

    return MatchDecision(
        matched=True,
        reason=None,
        segment_id=str(row[0]),
        osm_way_id=int(row[1]),
        road_name=row[2],
        highway=row[3],
        road_use=row[4],
        direction=str(row[5]),
        distance_m=round(distance, 2),
        segment_bearing_deg=None if bearing is None else round(bearing, 1),
        heading_difference_deg=None if heading_delta is None else round(heading_delta, 1),
        match_confidence=confidence,
        direction_assessment=direction_assessment,
        direction_confidence=direction_confidence,
    )

