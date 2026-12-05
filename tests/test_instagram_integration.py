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

    def test_multi_format_guardrail_for_carousel_story_and_reel(self):
        # Carousel needs 2..10 HTTPS URLs
        ok, msg = guardrails.check_instagram_media_guardrail(
            post_type="CAROUSEL",
            caption="Swipe deck #AI",
            media_urls=["https://example.com/1.jpg"],
            human_approved=True,
        )
        self.assertFalse(ok)
        self.assertIn("between 2 and 10", msg)

        # Story allows empty caption, still requires approval & HTTPS
        ok_story, _ = guardrails.check_instagram_media_guardrail(
            post_type="STORIES",
            caption="",
            media_urls=["https://example.com/story.jpg"],
            human_approved=True,
        )
        self.assertTrue(ok_story)

        # Reel blocked without approval
        ok_reel, _ = guardrails.check_instagram_media_guardrail(
            post_type="REELS",
            caption="Watch now",
            media_urls=["https://example.com/reel.mp4"],
            human_approved=False,
        )
        self.assertFalse(ok_reel)

    def test_publish_carousel_story_and_reel_flows_with_polling(self):
        post_calls = []

        def fake_post(path, token, payload=None, base_url=None):
            post_calls.append((path, dict(payload or {})))
            if path.endswith("/media"):
                return {"id": f"container_{len(post_calls)}"}
            if path.endswith("/media_publish"):
                return {"id": f"pub_{payload['creation_id']}"}
            raise AssertionError(f"Unexpected path {path}")

        poll_states = iter([
            {"status_code": "IN_PROGRESS"},
            {"status_code": "FINISHED"},
            {"status_code": "FINISHED"},
            {"status_code": "FINISHED"},
        ])

        def fake_get(path, token, params=None, base_url=None):
            return next(poll_states)

        with mock.patch.dict("os.environ", {"INSTAGRAM_ACCESS_TOKEN": "EAA_MULTI_SECRET", "INSTAGRAM_ACCOUNT_ID": "17841463635019567"}):
            with mock.patch.object(instagram, "_graph_post", side_effect=fake_post), \
                 mock.patch.object(instagram, "_graph_get", side_effect=fake_get), \
                 mock.patch.object(instagram.time, "sleep", return_value=None):
                # 1. Carousel (3 slides)
                car_res = instagram_agent.execute_approved_instagram_media(
                    post_type="CAROUSEL",
                    caption="3-slide carousel #StrataMarkAI",
                    media_urls=[
                        "https://example.com/s1.jpg",
                        "https://example.com/s2.jpg",
                        "https://example.com/s3.jpg",
                    ],
                    human_approved=True,
                )
                self.assertTrue(car_res["success"])
                self.assertEqual(len(car_res["data"]["child_ids"]), 3)
                # Parent container payload must include CAROUSEL and comma-joined children
                parent_payload = post_calls[3][1]
                self.assertEqual(parent_payload["media_type"], "CAROUSEL")
                self.assertEqual(parent_payload["children"], "container_1,container_2,container_3")

                # 2. Story (no caption required)
                story_res = instagram_agent.execute_approved_instagram_media(
                    post_type="STORIES",
                    caption="",
                    media_urls=["https://example.com/story.jpg"],
                    human_approved=True,
                )
                self.assertTrue(story_res["success"])
                self.assertEqual(story_res["data"]["post_type"], "STORIES")

                # 3. Reel (MP4 video + share_to_feed + cover)
                reel_res = instagram_agent.execute_approved_instagram_media(
                    post_type="REELS",
                    caption="60s AI demo #Reels",
                    media_urls=["https://example.com/demo.mp4"],
                    share_to_feed=True,
                    cover_url="https://example.com/cover.jpg",
                    human_approved=True,
                )
                self.assertTrue(reel_res["success"])
                self.assertEqual(reel_res["data"]["post_type"], "REELS")
                reel_create_payload = [p for path, p in post_calls if p.get("media_type") == "REELS"][0]
                self.assertEqual(reel_create_payload["video_url"], "https://example.com/demo.mp4")
                self.assertEqual(reel_create_payload["cover_url"], "https://example.com/cover.jpg")
                self.assertEqual(reel_create_payload["share_to_feed"], "true")


if __name__ == "__main__":
    unittest.main()
