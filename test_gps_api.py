import unittest
from datetime import date, datetime, timezone

from pydantic import ValidationError

from api.matching import calculate_match_confidence, matching_radius_m, row_to_decision
from api.schemas import MapMatchRequest, ObservationBatchRequest
from api.security import derive_daily_contributor_token, derive_trip_token


class GpsApiCoreTests(unittest.TestCase):
    def test_matching_radius_is_bounded(self):
        self.assertEqual(matching_radius_m(5), 20.0)
        self.assertEqual(matching_radius_m(25), 50.0)
        self.assertEqual(matching_radius_m(100), 80.0)

    def test_match_confidence_drops_with_distance(self):
        close = calculate_match_confidence(2, 30, 5)
        far = calculate_match_confidence(25, 30, 5)
        self.assertGreater(close, far)
        self.assertGreaterEqual(far, 0)
        self.assertLessEqual(close, 1)

    def test_match_confidence_without_heading_is_lower_information(self):
        with_heading = calculate_match_confidence(5, 30, 10)
        without_heading = calculate_match_confidence(5, 30, None)
        self.assertNotEqual(with_heading, without_heading)

    def test_row_to_decision_unmatched_when_no_candidate(self):
        result = row_to_decision(None)
        self.assertFalse(result.matched)
        self.assertEqual(result.reason, "no_road_within_search_radius")

    def test_row_to_decision_maps_database_fields(self):
        row = (
            "segment-1", 12345, "Test Street", "residential", None, "F",
            25.0, 80.0, 3.0, 180.0, 2.0, 20.0,
        )
        result = row_to_decision(row)
        self.assertTrue(result.matched)
        self.assertEqual(result.segment_id, "segment-1")
        self.assertEqual(result.direction, "F")
        self.assertEqual(result.road_name, "Test Street")

    def test_match_is_rejected_when_confidence_is_too_low(self):
        row = (
            "segment-1", 12345, "Test Street", "residential", None, "F",
            25.0, 80.0, 19.9, 180.0, 115.0, 20.0,
        )
        result = row_to_decision(row)
        self.assertFalse(result.matched)
        self.assertEqual(result.reason, "match_confidence_too_low")

    def test_daily_contributor_pseudonym_rotates(self):
        secret = "s" * 40
        first = derive_daily_contributor_token("opaque-client-token", secret, date(2026, 11, 17))
        same_day = derive_daily_contributor_token("opaque-client-token", secret, date(2026, 11, 17))
        next_day = derive_daily_contributor_token("opaque-client-token", secret, date(2026, 11, 18))
        self.assertEqual(first, same_day)
        self.assertNotEqual(first, next_day)
        self.assertNotIn("opaque-client-token", first)

    def test_trip_pseudonym_is_repeatable_for_trip(self):
        secret = "s" * 40
        self.assertEqual(derive_trip_token("trip-opaque-123456", secret), derive_trip_token("trip-opaque-123456", secret))
        self.assertNotEqual(derive_trip_token("trip-opaque-123456", secret), derive_trip_token("trip-opaque-654321", secret))

    def test_secret_must_be_long_enough(self):
        with self.assertRaises(ValueError):
            derive_trip_token("trip-opaque-123456", "short")

    def test_map_match_requires_timezone_aware_timestamp(self):
        payload = {"probe": {
            "latitude": 42.66, "longitude": 21.16, "speed_kph": 20,
            "observed_at": "2026-11-17T12:00:00", "gps_accuracy_m": 8,
        }}
        with self.assertRaises(ValidationError):
            MapMatchRequest.model_validate(payload)

    def test_batch_limit_is_50(self):
        sample = {
            "latitude": 42.66, "longitude": 21.16, "speed_kph": 20,
            "observed_at": datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc).isoformat(),
        }
        payload = {"trip_token": "trip-token-opaque-0001", "samples": [sample] * 51}
        with self.assertRaises(ValidationError):
            ObservationBatchRequest.model_validate(payload)

    def test_extra_payload_fields_are_rejected(self):
        payload = {"probe": {
            "latitude": 42.66, "longitude": 21.16, "speed_kph": 20,
            "observed_at": "2026-11-17T12:00:00Z", "gps_accuracy_m": 8,
            "raw_device_id": "must-not-be-accepted",
        }}
        with self.assertRaises(ValidationError):
            MapMatchRequest.model_validate(payload)

    def test_direction_assessment_flags_uncertain_heading(self):
        row = (
            "segment-1", 12345, "Test Street", "residential", None, "R",
            25.0, 80.0, 0.03, 133.2, 46.8, 40.0,
        )
        result = row_to_decision(row)
        self.assertTrue(result.matched)
        self.assertEqual(result.direction_assessment, "uncertain")
        self.assertLess(result.direction_confidence, 0.5)

    def test_direction_assessment_is_not_checked_without_heading(self):
        row = (
            "segment-1", 12345, "Test Street", "residential", None, "R",
            25.0, 80.0, 0.03, 133.2, None, 40.0,
        )
        result = row_to_decision(row)
        self.assertTrue(result.matched)
        self.assertEqual(result.direction_assessment, "not_checked")
        self.assertIsNone(result.direction_confidence)


if __name__ == "__main__":
    unittest.main()
