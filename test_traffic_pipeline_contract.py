import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class TrafficPipelineSmokeContractTests(unittest.TestCase):
    def test_smoke_test_runs_real_aggregation_sql(self):
        source = (ROOT / "api/pipeline_smoke_test.py").read_text(encoding="utf-8")
        self.assertIn("from api.aggregate import AGGREGATE_SQL", source)
        self.assertIn("cursor.execute(AGGREGATE_SQL)", source)

    def test_smoke_test_explicitly_rolls_back_synthetic_fixture(self):
        source = (ROOT / "api/pipeline_smoke_test.py").read_text(encoding="utf-8")
        self.assertIn("conn.rollback()", source)
        self.assertIn('"persisted": False', source)
        self.assertIn("rollback_verified", source)
        self.assertIn("synthetic_transactional_smoke_test", source)

    def test_powershell_runner_invokes_smoke_test_in_api_container(self):
        source = (ROOT / "scripts/test-traffic-pipeline.ps1").read_text(encoding="utf-8")
        self.assertIn("docker compose exec -T api python -m api.pipeline_smoke_test", source)
        self.assertIn("rolls back all changes", source)

    def test_traffic_data_check_uses_valid_query_string(self):
        source = (ROOT / "scripts/check-traffic-data.ps1").read_text(encoding="utf-8")
        self.assertIn("west=21.08&south=42.58&east=21.27&north=42.74", source)
        self.assertNotIn("& south=", source)


if __name__ == "__main__":
    unittest.main()
