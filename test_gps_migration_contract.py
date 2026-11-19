import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class GpsMigrationContractTests(unittest.TestCase):
    def test_migration_is_additive_and_has_no_destructive_drop(self):
        sql = (ROOT / "database/sql/04_gps_ingestion.sql").read_text(encoding="utf-8").lower()
        self.assertIn("add column if not exists client_sample_id", sql)
        self.assertIn("create table if not exists public.traffic_snapshots", sql)
        self.assertNotIn("drop table", sql)
        self.assertNotIn("truncate", sql)

    def test_map_match_sql_uses_directed_geography_and_index_expression(self):
        sql = (ROOT / "api/matching.py").read_text(encoding="utf-8")
        migration = (ROOT / "database/sql/04_gps_ingestion.sql").read_text(encoding="utf-8")
        self.assertIn("ST_DWithin(s.geom::geography", sql)
        self.assertIn("ST_Azimuth", sql)
        self.assertIn("road_segments_geography_gix", migration)

    def test_compose_exposes_api_on_loopback_only(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('"127.0.0.1:${API_HOST_PORT:-8080}:8000"', compose)
        self.assertIn("CONTRIBUTOR_HMAC_SECRET", compose)


if __name__ == "__main__":
    unittest.main()
