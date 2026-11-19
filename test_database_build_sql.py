import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SQL = (ROOT / "database/sql/01_build_road_network.sql").read_text(encoding="utf-8")
IMPORT_PS = (ROOT / "scripts/import-road-network.ps1").read_text(encoding="utf-8")
BUILD_PS = (ROOT / "scripts/build-road-network.ps1").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")


class RoadGraphBuildContractTests(unittest.TestCase):
    def test_graph_build_is_transactional(self):
        self.assertIn("BEGIN;", SQL)
        self.assertIn("COMMIT;", SQL)
        self.assertLess(SQL.index("BEGIN;"), SQL.index("DROP TABLE IF EXISTS public.road_segments"))
        self.assertLess(SQL.index("DROP TABLE IF EXISTS public.road_segments"), SQL.index("CREATE TABLE public.road_segments"))

    def test_build_has_visible_timed_steps(self):
        self.assertIn("\\timing on", SQL)
        for step in range(1, 10):
            self.assertIn(f"Step {step}/9:", SQL)

    def test_traffic_graph_is_prishtina_scoped(self):
        self.assertIn("ST_MakeEnvelope(21.08, 42.58, 21.27, 42.74, 4326)", SQL)
        self.assertIn("rw.geom && a.geom", SQL)

    def test_indexes_on_large_final_table_are_created_after_bulk_insert(self):
        insert_at = SQL.index("INSERT INTO public.road_segments(")
        index_at = SQL.index("CREATE INDEX road_segments_geom_gix")
        self.assertGreater(index_at, insert_at)

    def test_graph_build_does_not_drop_raw_osm_source_tables(self):
        self.assertNotIn("DROP TABLE IF EXISTS public.road_ways", SQL)
        self.assertNotIn("DROP TABLE IF EXISTS public.traffic_control_nodes", SQL)

    def test_build_only_recovery_script_exists(self):
        self.assertTrue((ROOT / "scripts/build-road-network.ps1").exists())
        self.assertIn("/sql/01_build_road_network.sql", BUILD_PS)

    def test_import_skips_raw_import_when_source_tables_exist(self):
        self.assertIn("Raw OSM source tables already exist", IMPORT_PS)
        self.assertIn("$ForceSourceImport", IMPORT_PS)
        self.assertIn("Type REIMPORT", IMPORT_PS)

    def test_postgis_volume_uses_compose_project_scoping(self):
        self.assertIn("postgis_data:/var/lib/postgresql/data", COMPOSE)
        self.assertIn("volumes:\n  postgis_data:", COMPOSE)
        self.assertNotIn("name: prishtina-routing-poc_postgis_data", COMPOSE)
        self.assertNotIn("container_name:", COMPOSE)


if __name__ == "__main__":
    unittest.main()
