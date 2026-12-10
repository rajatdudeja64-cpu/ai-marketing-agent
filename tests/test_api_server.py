import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from agents import content_agent, research_agent, strategy_agent
from api.server import app
from safety import guardrails


class ApiServerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_health_endpoint_is_public(self):
        with mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "top-secret-key"}):
            resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

    def test_api_key_auth_protects_workspace_endpoints(self):
        with mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "top-secret-key"}):
            r_unauth = self.client.get("/workspaces")
            self.assertEqual(r_unauth.status_code, 401)

            r_bad = self.client.get("/workspaces", headers={"X-API-Key": "wrong"})
            self.assertEqual(r_bad.status_code, 401)

            r_ok = self.client.get("/workspaces", headers={"X-API-Key": "top-secret-key"})
            self.assertEqual(r_ok.status_code, 200)
            self.assertGreaterEqual(len(r_ok.json()["workspaces"]), 1)

    def test_create_workspace_and_read_usage_and_calendar(self):
        r_create = self.client.post(
            "/workspaces",
            json={"name": "Nova Dental", "plan_tier": "PRO", "max_monthly_budget": 40000, "max_daily_budget": 1500},
        )
        self.assertEqual(r_create.status_code, 201)
        wid = r_create.json()["workspace"]["id"]
        self.assertEqual(wid, "nova-dental")

        r_usage = self.client.get(f"/workspaces/{wid}/usage")
        self.assertEqual(r_usage.status_code, 200)
        self.assertEqual(r_usage.json()["usage"]["plan_tier"], "PRO")
        self.assertEqual(r_usage.json()["usage"]["monthly_run_limit"], 100)

        r_cal = self.client.get(f"/workspaces/{wid}/calendar")
        self.assertEqual(r_cal.status_code, 200)
        self.assertEqual(r_cal.json()["content_calendar"], [])

    def test_workflow_run_endpoint_enforces_guardrails_and_persists_to_workspace(self):
        # Emergency stop returns 403
        r_blocked = self.client.post(
            "/workflows/run",
            json={
                "workspace_id": "default",
                "business": {"name": "StrataMark AI", "product": "AI Marketing Manager", "monthly_budget": 15000},
                "emergency_stop": True,
            },
        )
        self.assertEqual(r_blocked.status_code, 403)
        self.assertTrue(r_blocked.json()["blocked"])

        # Valid workflow with mocked Gemini succeeds and stores in workspace runs
        def fake_ask(prompt):
            if "Strategy Agent" in prompt:
                return {
                    "strategy_name": "Founder-Led SaaS Launch",
                    "positioning": "Safe AI marketing.",
                    "target_persona": "Founders",
                    "offer": "Free audit",
                    "tone": "Direct",
                    "primary_channel": "Google Search",
                    "google_ads_monthly_budget": 6750,
                    "instagram_monthly_budget": 8250,
                    "core_steps": ["Step 1", "Step 2", "Step 3"],
                }
            if "Research Agent" in prompt:
                return {
                    "high_intent_keywords": [{"keyword": "ai marketing agent", "match_type": "Exact"}],
                    "negative_keywords": ["free course"],
                    "target_locations": ["Bengaluru"],
                    "audience_interests": ["SaaS"],
                }
            return {
                "google_ads_headlines": ["StrataMark AI", "Hard Spend Caps", "Safe AI Ads"],
                "google_ads_descriptions": [
                    "Autonomous AI marketing behind hard budget caps.",
                    "Human approval on every Google Ads campaign and Instagram post.",
                ],
                "instagram_posts": [{"format": "Reel", "visual_idea": "Demo", "caption": "Hi", "hashtags": ["#StrataMarkAI"]}],
            }

        with mock.patch.object(strategy_agent, "ask_gemini_json", side_effect=fake_ask), \
             mock.patch.object(research_agent, "ask_gemini_json", side_effect=fake_ask), \
             mock.patch.object(content_agent, "ask_gemini_json", side_effect=fake_ask):
            r_ok = self.client.post(
                "/workflows/run",
                json={
                    "workspace_id": "default",
                    "business": {"name": "StrataMark AI", "product": "AI Marketing Manager", "monthly_budget": 15000},
                },
            )

        self.assertEqual(r_ok.status_code, 200)
        self.assertFalse(r_ok.json()["blocked"])
        self.assertGreaterEqual(r_ok.json()["run_id"], 1)

        r_runs = self.client.get("/workspaces/default/runs")
        self.assertEqual(r_runs.status_code, 200)
        self.assertEqual(len(r_runs.json()["workflow_runs"]), 1)

    def test_workspace_settings_get_and_put_endpoints(self):
        r_create = self.client.post("/workspaces", json={"name": "Petal Studio", "plan_tier": "FREE"})
        self.assertEqual(r_create.status_code, 201)
        wid = r_create.json()["workspace"]["id"]

        r_put = self.client.put(
            f"/workspaces/{wid}/settings",
            json={
                "product": "Same-day hand-tied flower bouquets",
                "audience": "Delhi NCR",
                "goal": "Get More Sales",
                "monthly_budget": 12000,
                "currency": "INR",
                "landing_url": "https://petalstudio.in",
                "max_monthly_budget": 20000,
                "max_daily_budget": 800,
            },
        )
        self.assertEqual(r_put.status_code, 200)
        self.assertEqual(r_put.json()["settings"]["max_daily_budget"], 800.0)

        r_get = self.client.get(f"/workspaces/{wid}/settings")
        self.assertEqual(r_get.status_code, 200)
        self.assertEqual(r_get.json()["settings"]["product"], "Same-day hand-tied flower bouquets")


if __name__ == "__main__":
    unittest.main()
