import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class Osm2pgsqlSchemaContractTests(unittest.TestCase):
    def test_flex_helpers_generate_expected_id_names(self):
        lua = (ROOT / "database/osm2pgsql/roads.lua").read_text(encoding="utf-8")
        self.assertIn("osm2pgsql.define_way_table('road_ways'", lua)
        self.assertIn("osm2pgsql.define_node_table('traffic_control_nodes'", lua)

    def test_road_sql_aliases_way_id_for_internal_osm_id_usage(self):
        sql = (ROOT / "database/sql/01_build_road_network.sql").read_text(encoding="utf-8")
        self.assertIn("rw.way_id::bigint AS osm_id", sql)
        self.assertNotIn("way_id AS osm_id", sql)  # v0.3.2 uses an explicit source alias.

    def test_traffic_control_sql_uses_node_id(self):
        sql = (ROOT / "database/sql/01_build_road_network.sql").read_text(encoding="utf-8")
        self.assertIn("SELECT p.node_id,", sql)
        self.assertNotIn("p.osm_id", sql)

    def test_preflight_checks_source_tables(self):
        sql = (ROOT / "database/sql/01_build_road_network.sql").read_text(encoding="utf-8")
        self.assertIn("to_regclass('public.road_ways')", sql)
        self.assertIn("to_regclass('public.traffic_control_nodes')", sql)


if __name__ == "__main__":
    unittest.main()
