import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

# Isolate API tests from development and production credentials.
os.environ["API_KEY"] = "unit-test-only-api-key-0123456789abcdef"
os.environ["CONTRIBUTOR_HMAC_SECRET"] = "unit-test-only-hmac-secret-do-not-use-outside-tests"

from api import main

API_KEY = "unit-test-only-api-key-0123456789abcdef"
MATCH_ROW = (
    "segment-test", 123456, "Test Road", "residential", None, "F",
    25.0, 120.0, 3.0, 180.0, 2.0, 30.0,
)


class FakeCursor:
    def __init__(self):
        self.pending = None
        self.last_sql = ""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self.last_sql = sql
        if "WITH input AS" in sql:
            self.pending = MATCH_ROW
        elif "INSERT INTO public.traffic_observations" in sql:
            self.pending = (101,)
        elif "SELECT count(*) FROM public.road_nodes" in sql:
            self.pending = (17300, 35974, 0, 0, 0, None, None)
        else:
            self.pending = None

    def fetchone(self):
        return self.pending


class FakeConnection:
    def __init__(self):
        self.fake_cursor = FakeCursor()
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def cursor(self):
        return self.fake_cursor

    def rollback(self):
        self.rolled_back = True


class ApiRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.connection = FakeConnection()
        self.patch_connect = patch.object(main, "connect", return_value=self.connection)
        self.patch_connect.start()
        self.addCleanup(self.patch_connect.stop)
        self.patch_ingest_key = patch.object(main, "MOBILE_INGEST_KEY", "mobile-ingest-test-key-0123456789abcdef")
        self.patch_ingest_key.start()
        self.addCleanup(self.patch_ingest_key.stop)

    def test_api_key_is_required(self):
        response = self.client.post("/v1/map-match", json={"probe": {
            "latitude": 42.66,
            "longitude": 21.16,
            "speed_kph": 10,
            "observed_at": datetime.now(timezone.utc).isoformat(),
        }})
        self.assertEqual(response.status_code, 401)

    def test_map_match_returns_directed_segment(self):
        response = self.client.post(
            "/v1/map-match",
            headers={"X-API-Key": API_KEY},
            json={"probe": {
                "latitude": 42.66,
                "longitude": 21.16,
                "speed_kph": 10,
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "gps_accuracy_m": 10,
                "heading_deg": 180,
            }},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["matched"])
        self.assertEqual(body["segment_id"], "segment-test")
        self.assertEqual(body["direction"], "F")

    def test_observation_batch_stores_match_and_returns_no_coordinates(self):
        response = self.client.post(
            "/v1/observations/batch",
            headers={"X-API-Key": API_KEY, "X-Contributor-Token": "opaque-random-client-token-001"},
            json={
                "trip_token": "opaque-trip-token-00000001",
                "samples": [{
                    "latitude": 42.66,
                    "longitude": 21.16,
                    "speed_kph": 12,
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "gps_accuracy_m": 10,
                    "heading_deg": 180,
                }],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["counts"]["stored"], 1)
        self.assertEqual(body["results"][0]["status"], "stored")
        self.assertNotIn("latitude", body["results"][0])
        self.assertNotIn("longitude", body["results"][0])

    def test_observation_batch_dry_run_executes_insert_then_rolls_back(self):
        response = self.client.post(
            "/v1/observations/batch",
            headers={"X-API-Key": API_KEY, "X-Contributor-Token": "opaque-random-client-token-002"},
            json={
                "trip_token": "opaque-trip-token-00000002",
                "dry_run": True,
                "samples": [{
                    "latitude": 42.66,
                    "longitude": 21.16,
                    "speed_kph": 12,
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "gps_accuracy_m": 10,
                    "heading_deg": 180,
                }],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["counts"]["would_store"], 1)
        self.assertEqual(body["counts"]["stored"], 0)
        self.assertTrue(body["dry_run"])
        self.assertFalse(body["persisted"])
        self.assertTrue(self.connection.rolled_back)


    def test_scoped_mobile_ingest_key_can_submit_observations(self):
        response = self.client.post(
            "/v1/observations/batch",
            headers={
                "X-Ingest-Key": "mobile-ingest-test-key-0123456789abcdef",
                "X-Contributor-Token": "opaque-random-client-token-004",
            },
            json={
                "trip_token": "opaque-trip-token-00000004",
                "samples": [{
                    "latitude": 42.66,
                    "longitude": 21.16,
                    "speed_kph": 12,
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "gps_accuracy_m": 10,
                    "heading_deg": 180,
                }],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["counts"]["stored"], 1)

    def test_scoped_mobile_ingest_key_cannot_read_admin_diagnostics(self):
        response = self.client.get(
            "/v1/diagnostics/status",
            headers={"X-Ingest-Key": "mobile-ingest-test-key-0123456789abcdef"},
        )
        self.assertEqual(response.status_code, 401)

    def test_observation_batch_rejects_missing_both_keys(self):
        response = self.client.post(
            "/v1/observations/batch",
            headers={"X-Contributor-Token": "opaque-random-client-token-005"},
            json={
                "trip_token": "opaque-trip-token-00000005",
                "samples": [{
                    "latitude": 42.66,
                    "longitude": 21.16,
                    "speed_kph": 12,
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "gps_accuracy_m": 10,
                    "heading_deg": 180,
                }],
            },
        )
        self.assertEqual(response.status_code, 401)

    def test_batch_rejects_missing_heading_for_directional_traffic(self):
        response = self.client.post(
            "/v1/observations/batch",
            headers={"X-API-Key": API_KEY, "X-Contributor-Token": "opaque-random-client-token-003"},
            json={
                "trip_token": "opaque-trip-token-00000003",
                "samples": [{
                    "latitude": 42.66,
                    "longitude": 21.16,
                    "speed_kph": 12,
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "gps_accuracy_m": 10,
                }],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["counts"]["rejected"], 1)
        self.assertEqual(body["results"][0]["reason"], "heading_required_for_directional_traffic")

    def test_diagnostics_status_reports_counts_without_coordinates(self):
        response = self.client.get("/v1/diagnostics/status", headers={"X-API-Key": API_KEY})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["road_nodes"], 17300)
        self.assertEqual(body["directed_road_segments"], 35974)
        self.assertEqual(body["traffic_observations"], 0)
        self.assertFalse(body["live_traffic_available"])

    def test_json_response_declares_utf8_charset(self):
        response = self.client.get("/v1/diagnostics/status")
        self.assertEqual(response.status_code, 401)
        self.assertIn("charset=utf-8", response.headers.get("content-type", "").lower())


if __name__ == "__main__":
    unittest.main()
