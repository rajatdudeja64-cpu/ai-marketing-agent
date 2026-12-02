import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import instagram_agent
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
             mock.patch.object(instagram, "get_granted_permissions", return_value=["instagram_basic", "instagram_manage_insights"]), \
             mock.patch.object(instagram, "fetch_media_insights", return_value={"available": True, "reach": 420, "views": 610, "saved": 18, "shares": 7, "total_interactions": 53}), \
             mock.patch.object(instagram, "_graph_get", side_effect=fake_get):
            overview = instagram.fetch_instagram_overview(media_limit=5)

        self.assertEqual(overview["profile"]["username"], "omniassist_ai")
        self.assertTrue(overview["insights_enabled"])
        self.assertEqual(len(overview["recent_media"]), 1)
        self.assertEqual(overview["recent_media"][0]["Likes"], 24)
        self.assertEqual(overview["recent_media"][0]["Reach"], 420)
        self.assertEqual(overview["recent_media"][0]["Saves"], 18)
        log_text = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("EAA_TEST_TOKEN", log_text)
        self.assertIn("omniassist_ai", log_text)

        summary = instagram.summarize_instagram_account(overview)
        self.assertIn("@omniassist_ai", summary)
        self.assertIn("likes: 24", summary)
        self.assertIn("reach: 420", summary)

    def test_fetch_media_insights_degrades_gracefully_without_permission(self):
        with mock.patch.object(instagram, "_get_access_token", return_value="EAA_TEST_TOKEN"), \
             mock.patch.object(
                 instagram,
                 "_graph_get",
                 side_effect=RuntimeError("Instagram API error (400): (#10) Application does not have permission for this action"),
             ):
            ins = instagram.fetch_media_insights("18068913728675895")
        self.assertFalse(ins["available"])
        self.assertIn("instagram_manage_insights", ins["reason"])

    def test_build_instagram_caption_deduplicates_hashtags(self):
        cap = instagram_agent.build_instagram_caption(
            "Meet OmniAssist #AI",
            ["#ai", "Productivity", "#Productivity", ""],
        )
        self.assertEqual(cap, "Meet OmniAssist #AI\n\n#Productivity")

    def test_execute_approved_instagram_post_blocks_without_approval(self):
        with mock.patch.object(instagram_agent, "publish_image_post") as m_pub:
            res = instagram_agent.execute_approved_instagram_post(
                caption="Hello #AI",
                image_url="https://example.com/img.jpg",
                human_approved=False,
            )
        self.assertFalse(res["success"])
        self.assertIn("human approval", res["message"].lower())
        m_pub.assert_not_called()

    def test_publish_image_post_two_step_container_flow_and_agent_logging(self):
        post_calls = []

        def fake_post(path, token, payload=None, base_url=None):
            post_calls.append((path, payload))
            if path.endswith("/media"):
                return {"id": "creation_123"}
            if path.endswith("/media_publish"):
                return {"id": "published_456"}
            raise AssertionError(f"Unexpected path: {path}")

        with mock.patch.object(instagram, "_get_access_token", return_value="EAA_SECRET_TEST"), \
             mock.patch.object(instagram, "_resolve_account_node", return_value="17841463635019567"), \
             mock.patch.object(instagram, "_graph_post", side_effect=fake_post):
            res = instagram_agent.execute_approved_instagram_post(
                caption="Fresh update #OmniAssist",
                image_url="https://example.com/banner.jpg",
                account_id="17841463635019567",
                human_approved=True,
                emergency_stop=False,
            )

        self.assertTrue(res["success"])
        self.assertEqual(res["data"]["creation_id"], "creation_123")
        self.assertEqual(res["data"]["media_id"], "published_456")
        self.assertEqual(post_calls[0][0], "17841463635019567/media")
        self.assertEqual(post_calls[1], ("17841463635019567/media_publish", {"creation_id": "creation_123"}))

        log_text = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("EAA_SECRET_TEST", log_text)
        self.assertIn("INSTAGRAM_POST_PUBLISHED", log_text)
        self.assertIn("published_456", log_text)


if __name__ == "__main__":
    unittest.main()
