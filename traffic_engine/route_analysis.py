"""Pure route-geometry and OSM attribute analysis helpers."""

from collections import Counter, defaultdict
import math
from typing import Any


SUSPICIOUS_AUTO_USES = {
    "footway", "sidewalk", "steps", "cycleway", "mountain_bike", "parking_aisle"
}


def decode_polyline6(encoded: str) -> list[list[float]]:
    """Decode Valhalla precision-6 polyline to GeoJSON [lon, lat] points."""
    index = 0
    lat = 0
    lon = 0
    coordinates: list[list[float]] = []
    while index < len(encoded):
        values = []
        for _ in range(2):
            result = 0
            shift = 0
            while True:
                if index >= len(encoded):
                    raise ValueError("Unexpected end of encoded polyline")
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else (result >> 1)
            values.append(delta)
        lat += values[0]
        lon += values[1]
        coordinates.append([lon / 1_000_000, lat / 1_000_000])
    return coordinates


def haversine_m(a: list[float] | tuple[float, float], b: list[float] | tuple[float, float]) -> float:
    """Distance in meters between [lon, lat] pairs."""
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6_371_000 * 2 * math.asin(math.sqrt(min(1.0, h)))


def polyline_length_m(coords: list[list[float]]) -> float:
    return sum(haversine_m(a, b) for a, b in zip(coords, coords[1:]))


def project_coords(coords: list[list[float]]) -> list[tuple[float, float]]:
    """Local equirectangular projection suitable for city-scale diagnostics."""
    if not coords:
        return []
    lat0 = math.radians(sum(p[1] for p in coords) / len(coords))
    lon0 = math.radians(sum(p[0] for p in coords) / len(coords))
    radius = 6_371_000
    return [
        (radius * math.cos(lat0) * (math.radians(lon) - lon0), radius * (math.radians(lat) - math.radians(sum(p[1] for p in coords) / len(coords))))
        for lon, lat in coords
    ]


def self_intersection_details(coords: list[list[float]]) -> list[dict[str, Any]]:
    """Return proper non-adjacent segment crossings in approximate lon/lat."""
    pts = project_coords(coords)
    if len(pts) < 4:
        return []
    lat0_deg = sum(p[1] for p in coords) / len(coords)
    lon0_deg = sum(p[0] for p in coords) / len(coords)
    lat0 = math.radians(lat0_deg)
    radius = 6_371_000
    details: list[dict[str, Any]] = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        rx, ry = b[0] - a[0], b[1] - a[1]
        for j in range(i + 2, len(pts) - 1):
            c, d = pts[j], pts[j + 1]
            sx, sy = d[0] - c[0], d[1] - c[1]
            denom = rx * sy - ry * sx
            if abs(denom) < 1e-9:
                continue
            qpx, qpy = c[0] - a[0], c[1] - a[1]
            t = (qpx * sy - qpy * sx) / denom
            u = (qpx * ry - qpy * rx) / denom
            eps = 1e-7
            if eps < t < 1 - eps and eps < u < 1 - eps:
                x = a[0] + t * rx
                y = a[1] + t * ry
                lon = lon0_deg + math.degrees(x / (radius * max(math.cos(lat0), 1e-8)))
                lat = lat0_deg + math.degrees(y / radius)
                if any(haversine_m([lon, lat], [p["lon"], p["lat"]]) < 2.0 for p in details):
                    continue
                details.append({"lon": round(lon, 7), "lat": round(lat, 7), "segment_a": i, "segment_b": j})
    return details


def self_intersections(coords: list[list[float]]) -> int:
    """Count proper non-adjacent segment crossings (not ordinary shared vertices)."""
    return len(self_intersection_details(coords))


def _point_segment_distance(point, start, end) -> float:
    px, py = point
    ax, ay = start
    bx, by = end
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _sample_line(points: list[tuple[float, float]], spacing_m: float = 20.0) -> list[tuple[float, float]]:
    if len(points) < 2:
        return points[:]
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        dist = math.dist(a, b)
        steps = max(1, int(dist // spacing_m))
        for step in range(1, steps + 1):
            t = step / steps
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def overlap_ratio(coords_a: list[list[float]], coords_b: list[list[float]], tolerance_m: float = 18.0) -> float:
    """Approximate share of route A lying within tolerance of route B."""
    if len(coords_a) < 2 or len(coords_b) < 2:
        return 0.0
    # Project both lines using one shared origin/scale.
    all_coords = coords_a + coords_b
    xy = project_coords(all_coords)
    a_xy = xy[:len(coords_a)]
    b_xy = xy[len(coords_a):]
    samples = _sample_line(a_xy, 20.0)
    b_segments = list(zip(b_xy, b_xy[1:]))
    if not samples or not b_segments:
        return 0.0
    matched = 0
    for p in samples:
        if any(_point_segment_distance(p, s, e) <= tolerance_m for s, e in b_segments):
            matched += 1
    return matched / len(samples)


def summarize_attributes(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not payload:
        return {"available": False, "error": "No trace-attributes result."}
    edges = payload.get("edges", []) or []
    class_length: dict[str, float] = defaultdict(float)
    use_length: dict[str, float] = defaultdict(float)
    name_length: dict[str, float] = defaultdict(float)
    suspicious_length = 0.0
    unpaved_length = 0.0
    unnamed_length = 0.0
    edge_details = []
    for edge in edges:
        length = float(edge.get("length", 0) or 0)
        names = edge.get("names", []) or []
        road_class = edge.get("road_class", "unknown")
        use = edge.get("use", "unknown")
        class_length[road_class] += length
        use_length[use] += length
        if names:
            for name in names:
                name_length[str(name)] += length / len(names)
        else:
            unnamed_length += length
        if use in SUSPICIOUS_AUTO_USES:
            suspicious_length += length
        if edge.get("unpaved") or edge.get("surface") in {"dirt", "gravel", "path", "impassable"}:
            unpaved_length += length
        edge_details.append({
            "names": names,
            "length_km": round(length, 3),
            "valhalla_edge_speed_kmh": edge.get("speed"),
            "mapped_speed_limit_kmh": edge.get("speed_limit"),
            "road_class": road_class,
            "use": use,
            "surface": edge.get("surface"),
            "unpaved": edge.get("unpaved"),
            "toll": edge.get("toll"),
            "bridge": edge.get("bridge"),
            "tunnel": edge.get("tunnel"),
            "roundabout": edge.get("roundabout"),
            "lane_count": edge.get("lane_count"),
            "way_id": edge.get("way_id"),
            "begin_shape_index": edge.get("begin_shape_index"),
            "end_shape_index": edge.get("end_shape_index"),
        })
    total_length = sum(float(e.get("length", 0) or 0) for e in edges)
    nodes = payload.get("nodes", []) or []
    node_types = Counter(n.get("type", "unknown") for n in nodes)
    return {
        "available": True,
        "osm_changeset": payload.get("osm_changeset"),
        "edge_count": len(edges),
        "node_count": len(nodes),
        "total_edge_length_km": round(total_length, 3),
        "road_class_length_km": {k: round(v, 3) for k, v in sorted(class_length.items())},
        "road_use_length_km": {k: round(v, 3) for k, v in sorted(use_length.items())},
        "named_roads_length_km": {k: round(v, 3) for k, v in sorted(name_length.items())},
        "unnamed_edge_length_km": round(unnamed_length, 3),
        "suspicious_auto_use_length_km": round(suspicious_length, 3),
        "unpaved_length_km": round(unpaved_length, 3),
        "node_types": dict(node_types),
        "edges": edge_details,
    }


def analyze_route(route: dict[str, Any]) -> dict[str, Any]:
    coords = route.get("geometry", [])
    geom_length = polyline_length_m(coords) / 1000 if len(coords) > 1 else 0.0
    direct = haversine_m(coords[0], coords[-1]) / 1000 if len(coords) > 1 else 0.0
    ratio = geom_length / direct if direct > 0 else None
    flags = []
    crossing_points = self_intersection_details(coords)
    intersections = len(crossing_points)
    if intersections:
        flags.append({"code": "SELF_INTERSECTION", "severity": "review", "message": f"Route geometry has {intersections} proper self-crossing(s). Inspect the marked map locations; some may be valid grade-separated crossings."})
    if ratio is not None and ratio > 1.8:
        flags.append({"code": "LONG_DETOUR", "severity": "review", "message": f"Route is {ratio:.2f} times the straight-line distance. Confirm that the detour is intentional."})
    discrepancy = abs(geom_length - float(route.get("length_km", 0))) / max(float(route.get("length_km", 0)), 0.001)
    if discrepancy > 0.03:
        flags.append({"code": "GEOMETRY_LENGTH_MISMATCH", "severity": "warning", "message": f"Decoded geometry differs from Valhalla summary by {discrepancy:.1%}."})
    attrs = route.get("road_attributes", {})
    if attrs.get("available") and attrs.get("suspicious_auto_use_length_km", 0) > 0.10:
        flags.append({"code": "POTENTIAL_NON_DRIVING_EDGE", "severity": "review", "message": f"{attrs['suspicious_auto_use_length_km']:.2f} km is classified as footway, sidewalk, steps, cycleway, mountain-bike or parking-aisle use. Verify manually."})
    return {
        "geometry_length_km": round(geom_length, 3),
        "straight_line_km": round(direct, 3),
        "detour_ratio": round(ratio, 3) if ratio is not None else None,
        "self_intersections": intersections,
        "self_intersection_points": crossing_points,
        "geometry_summary_difference_pct": round(discrepancy * 100, 2),
        "flags": flags,
    }
