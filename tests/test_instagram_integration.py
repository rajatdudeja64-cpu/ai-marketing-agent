import tempfile
import unittest
from pathlib import Path
from unittest import mock

from integrations import instagram
from safety import guardrails


class InstagramIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_missing_token_raises_clear_error(self):
        with mock.patch.object(instagram, "_get_env_or_secret", return_value=None):
            self.assertFalse(instagram.is_instagram_configured())
            with self.assertRaises(ValueError):
                instagram.get_instagram_profile()

    def test_api_base_selection_by_token_prefix(self):
        self.assertEqual(instagram._api_base_for_token("IGAA12345"), instagram.INSTAGRAM_GRAPH_BASE)
        self.assertEqual(instagram._api_base_for_token("EAAX12345"), instagram.FACEBOOK_GRAPH_BASE)

    def test_error_sanitizes_token(self):
        secret = "EAAX_SUPER_SECRET_TOKEN_123"
        msg = instagram._sanitize_error(f"Bad request using {secret}", secret)
        self.assertNotIn(secret, msg)
        self.assertIn("[REDACTED]", msg)

    def test_fetch_instagram_overview_formats_and_logs_without_token(self):
        fake_profile = {
            "id": "17841463635019567",
            "username": "omniassist_ai",
            "name": "OmniAssist AI",
            "followers_count": 120,
            "follows_count": 15,
            "media_count": 3,
        }
        fake_media = {
            "data": [
                {
                    "id": "9001",
                    "caption": "Launching our AI assistant!",
                    "media_type": "IMAGE",
                    "permalink": "https://www.instagram.com/p/abc/",
                    "timestamp": "2026-11-29T10:00:00+0000",
                    "like_count": 24,
                    "comments_count": 4,
                }
            ]
        }

        def fake_get(path, token, params=None, base_url=None):
            if path.endswith("/media"):
                return fake_media
            return fake_profile

        with mock.patch.object(instagram, "_get_access_token", return_value="EAA_TEST_TOKEN"), \
             mock.patch.object(instagram, "_resolve_account_node", return_value="17841463635019567"), \
             mock.patch.object(instagram, "_graph_get", side_effect=fake_get):
            overview = instagram.fetch_instagram_overview(media_limit=5)

        self.assertEqual(overview["profile"]["username"], "omniassist_ai")
        self.assertEqual(len(overview["recent_media"]), 1)
        self.assertEqual(overview["recent_media"][0]["Likes"], 24)
        log_text = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("EAA_TEST_TOKEN", log_text)
        self.assertIn("omniassist_ai", log_text)

        summary = instagram.summarize_instagram_account(overview)
        self.assertIn("@omniassist_ai", summary)
        self.assertIn("likes: 24", summary)


if __name__ == "__main__":
    unittest.main()
