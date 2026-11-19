import unittest
from datetime import datetime, timedelta, timezone

from traffic_engine.engine import (
    FilterConfig,
    Observation,
    aggregate_observations,
    classify_traffic,
    estimate_route,
    predict_segment_speed,
)


class TrafficEngineTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 16, 18, 0, tzinfo=timezone.utc)

    def obs(self, speed, contributor, seconds_ago=30, accuracy=8, segment="s1"):
        return Observation(
            segment_id=segment,
            speed_kph=speed,
            observed_at=self.now - timedelta(seconds=seconds_ago),
            contributor_token=contributor,
            gps_accuracy_m=accuracy,
        )

    def test_aggregates_median_of_independent_contributors(self):
        result = aggregate_observations(
            "s1", [self.obs(12, "a"), self.obs(14, "b"), self.obs(10, "c")],
            now=self.now, baseline_speed_kph=40,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.median_speed_kph, 12)
        self.assertEqual(result.contributor_count, 3)
        self.assertEqual(result.traffic_state, "heavy")

    def test_one_driver_cannot_dominate_with_many_pings(self):
        samples = [self.obs(5, "spam") for _ in range(30)]
        samples += [self.obs(30, "b"), self.obs(32, "c")]
        result = aggregate_observations("s1", samples, now=self.now, baseline_speed_kph=40)
        self.assertIsNotNone(result)
        self.assertEqual(result.contributor_count, 3)
        self.assertEqual(result.median_speed_kph, 30)
        self.assertEqual(result.accepted_observation_count, 32)

    def test_stale_and_inaccurate_observations_are_filtered(self):
        samples = [
            self.obs(12, "stale", seconds_ago=1200),
            self.obs(12, "bad-gps", accuracy=90),
        ]
        self.assertIsNone(aggregate_observations("s1", samples, now=self.now))

    def test_future_and_implausible_speed_are_filtered(self):
        samples = [
            Observation("s1", 20, self.now + timedelta(minutes=5), "future", 5),
            self.obs(250, "fast"),
        ]
        self.assertIsNone(aggregate_observations("s1", samples, now=self.now))

    def test_other_segments_are_ignored(self):
        result = aggregate_observations("s1", [self.obs(20, "a", segment="s2")], now=self.now)
        self.assertIsNone(result)

    def test_single_contributor_confidence_is_capped(self):
        result = aggregate_observations("s1", [self.obs(20, "a")], now=self.now)
        self.assertIsNotNone(result)
        self.assertLessEqual(result.confidence, 0.35)

    def test_classification_uses_baseline_ratio(self):
        self.assertEqual(classify_traffic(10, 40), "heavy")
        self.assertEqual(classify_traffic(20, 40), "slow")
        self.assertEqual(classify_traffic(30, 40), "moderate")
        self.assertEqual(classify_traffic(38, 40), "free_flow")

    def test_prediction_blends_live_and_reference(self):
        aggregate = aggregate_observations(
            "s1", [self.obs(10, "a"), self.obs(12, "b"), self.obs(11, "c")],
            now=self.now,
        )
        speed, weight = predict_segment_speed(
            baseline_speed_kph=40, historical_speed_kph=30, live_aggregate=aggregate
        )
        self.assertGreaterEqual(speed, 10)
        self.assertLess(speed, 30)
        self.assertGreater(weight, 0)

    def test_route_eta_includes_delays(self):
        route = estimate_route([
            {"segment_id": "s1", "length_m": 1000, "baseline_speed_kph": 60, "intersection_delay_s": 30},
            {"segment_id": "s2", "length_m": 500, "baseline_speed_kph": 30, "incident_delay_s": 60},
        ])
        self.assertAlmostEqual(route.total_distance_km, 1.5)
        # 1 km at 60 km/h = 60 s; 0.5 km at 30 km/h = 60 s; plus 90 s.
        self.assertAlmostEqual(route.eta_seconds, 210)
        self.assertGreaterEqual(route.confidence, 0)

    def test_naive_timestamps_are_rejected(self):
        sample = Observation("s1", 20, datetime(2026, 11, 16, 18, 0), "a", 5)
        with self.assertRaises(ValueError):
            aggregate_observations("s1", [sample], now=self.now)


if __name__ == "__main__":
    unittest.main()
