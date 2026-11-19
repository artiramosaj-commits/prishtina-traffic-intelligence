from pathlib import Path
import json
import unittest

ROOT = Path(__file__).parent


class MobileCollectorContractTests(unittest.TestCase):
    def test_expo_app_is_foreground_only(self):
        config = json.loads((ROOT / "apps/mobile/app.json").read_text(encoding="utf-8"))
        expo = config["expo"]
        self.assertEqual(expo["extra"]["trackingMode"], "foreground-only")
        plugin = next(p for p in expo["plugins"] if isinstance(p, list) and p[0] == "expo-location")
        self.assertFalse(plugin[1].get("isIosBackgroundLocationEnabled", False))
        self.assertFalse(plugin[1].get("isAndroidBackgroundLocationEnabled", False))

    def test_mobile_app_sends_scoped_ingest_key_not_admin_key(self):
        source = (ROOT / "apps/mobile/App.tsx").read_text(encoding="utf-8")
        self.assertIn("'X-Ingest-Key': configRef.current.ingestKey", source)
        self.assertNotIn("'X-API-Key':", source)

    def test_mobile_api_profile_is_opt_in_and_separate_port(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('profiles: ["mobile-lan"]', compose)
        self.assertIn('"${API_LAN_HOST_PORT:-8091}:8000"', compose)
        self.assertIn('"127.0.0.1:${API_HOST_PORT:-8080}:8000"', compose)

    def test_app_discloses_foreground_only_and_real_data_storage(self):
        source = (ROOT / "apps/mobile/App.tsx").read_text(encoding="utf-8")
        self.assertIn("foreground-only", source)
        self.assertIn("accepted samples are saved", source)
        self.assertIn("Do not operate the phone while driving", source)

    def test_mobile_start_script_creates_scoped_key(self):
        source = (ROOT / "scripts/start-mobile-api.ps1").read_text(encoding="utf-8")
        self.assertIn("MOBILE_INGEST_KEY", source)
        self.assertIn("RandomNumberGenerator", source)
        self.assertIn("--profile mobile-lan", source)
