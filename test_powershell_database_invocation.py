import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class PowerShellDatabaseInvocationTests(unittest.TestCase):
    def test_database_scripts_do_not_use_nested_sh_shell(self):
        for name in [
            "scripts/import-road-network.ps1",
            "scripts/build-road-network.ps1",
            "scripts/check-road-network.ps1",
            "scripts/check-import-progress.ps1",
        ]:
            content = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("sh -lc", content, name)

    def test_database_commands_use_shared_settings_helper(self):
        for name in [
            "scripts/import-road-network.ps1",
            "scripts/build-road-network.ps1",
            "scripts/check-road-network.ps1",
            "scripts/check-import-progress.ps1",
        ]:
            content = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("database-functions.ps1", content, name)

    def test_source_preflight_keeps_sql_string_literals(self):
        for name in ["scripts/import-road-network.ps1", "scripts/build-road-network.ps1"]:
            content = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("to_regclass('public.road_ways')", content, name)
            self.assertIn("to_regclass('public.traffic_control_nodes')", content, name)


if __name__ == "__main__":
    unittest.main()
