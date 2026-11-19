import unittest

from traffic_engine.route_analysis import (
    analyze_route,
    decode_polyline6,
    haversine_m,
    overlap_ratio,
    polyline_length_m,
    self_intersection_details,
    self_intersections,
    summarize_attributes,
)


class RouteAnalysisTests(unittest.TestCase):
    def test_decode_known_polyline6_start(self):
        # Two decoded points from a small, known precision-6 line.
        coords = decode_polyline6("w}{jpAohujg@SS")
        self.assertEqual(len(coords), 2)
        self.assertAlmostEqual(coords[0][0], 21.16316, places=5)
        self.assertAlmostEqual(coords[0][1], 42.66238, places=5)
        self.assertAlmostEqual(coords[1][0], 21.16317, places=5)
        self.assertAlmostEqual(coords[1][1], 42.66239, places=5)

    def test_haversine_same_point_is_zero(self):
        self.assertAlmostEqual(haversine_m([21.16, 42.66], [21.16, 42.66]), 0.0, places=6)

    def test_polyline_length_exceeds_straight_line_for_bend(self):
        line = [[21.0, 42.0], [21.001, 42.001], [21.002, 42.0]]
        self.assertGreater(polyline_length_m(line), haversine_m(line[0], line[-1]))

    def test_crossing_line_is_flagged(self):
        crossing = [[21.0, 42.0], [21.002, 42.002], [21.0, 42.002], [21.002, 42.0]]
        self.assertGreaterEqual(self_intersections(crossing), 1)

    def test_crossing_details_include_coordinate_and_segment_indices(self):
        crossing = [[21.0, 42.0], [21.002, 42.002], [21.0, 42.002], [21.002, 42.0]]
        details = self_intersection_details(crossing)
        self.assertGreaterEqual(len(details), 1)
        self.assertIn("lon", details[0])
        self.assertIn("lat", details[0])
        self.assertIn("segment_a", details[0])
        self.assertIn("segment_b", details[0])

    def test_non_crossing_line_is_not_flagged(self):
        straight = [[21.0, 42.0], [21.001, 42.0], [21.002, 42.0]]
        self.assertEqual(self_intersections(straight), 0)

    def test_identical_routes_have_high_overlap(self):
        line = [[21.0, 42.0], [21.001, 42.001], [21.002, 42.0]]
        self.assertGreater(overlap_ratio(line, line), 0.99)

    def test_analysis_emits_self_intersection_flag(self):
        route = {
            "geometry": [[21.0, 42.0], [21.002, 42.002], [21.0, 42.002], [21.002, 42.0]],
            "length_km": 1.0,
            "road_attributes": {"available": False},
        }
        analysis = analyze_route(route)
        self.assertTrue(any(f["code"] == "SELF_INTERSECTION" for f in analysis["flags"]))

    def test_summarize_attributes_counts_road_types(self):
        result = summarize_attributes({
            "osm_changeset": "test-build",
            "edges": [
                {"length": 0.4, "road_class": "primary", "use": "road", "names": ["Main Road"], "speed": 40},
                {"length": 0.1, "road_class": "service_other", "use": "footway", "names": [], "surface": "path"},
            ],
            "nodes": [{"type": "street_intersection"}],
        })
        self.assertTrue(result["available"])
        self.assertEqual(result["edge_count"], 2)
        self.assertAlmostEqual(result["road_class_length_km"]["primary"], 0.4)
        self.assertAlmostEqual(result["suspicious_auto_use_length_km"], 0.1)
        self.assertEqual(result["node_types"]["street_intersection"], 1)


if __name__ == "__main__":
    unittest.main()
