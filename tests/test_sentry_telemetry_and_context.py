import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from agents import content_agent, orchestrator, research_agent, strategy_agent
from agents.strategy_presets import MARKETING_STRATEGIES
from api.server import app
from safety import guardrails
from utils import telemetry
from utils.sentry_trace_benchmark import build_realistic_agency_fixtures


class SentryTelemetryAndContextTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_telemetry_noops_safely_when_dsn_unset_and_exposes_safe_status(self):
        with mock.patch.object(telemetry, "_SENTRY_INITIALIZED", False), \
             mock.patch.dict("os.environ", {"SENTRY_DSN": ""}):
            ok = telemetry.init_sentry_telemetry(dsn="")
            self.assertFalse(ok)
            status = telemetry.get_telemetry_status()
            self.assertEqual(status["provider"], "sentry")
            self.assertTrue(status["sdk_installed"])
            self.assertFalse(status["enabled"])
            self.assertNotIn("dsn", status)

            with telemetry.start_agent_conversation(workspace_id="ws-1") as conv_id:
                self.assertTrue(conv_id.startswith("conv_"))
                with telemetry.trace_tool_span("check_budget_guardrail") as set_out:
                    set_out({"allowed": True})
                with telemetry.trace_agent_span("Strategy Agent"):
                    pass

    def test_init_sentry_wires_google_genai_and_conversation_id_spans(self):
        fake_span = mock.MagicMock()
        fake_span.__enter__.return_value = fake_span
        fake_scope = mock.MagicMock()
        fake_scope.__enter__.return_value = fake_scope

        with mock.patch.object(telemetry, "_SENTRY_INITIALIZED", False), \
             mock.patch.object(telemetry.sentry_sdk, "init") as m_init, \
             mock.patch.object(telemetry.sentry_sdk, "isolation_scope", return_value=fake_scope), \
             mock.patch.object(telemetry.sentry_sdk, "new_trace") as m_new_trace, \
             mock.patch.object(telemetry.sentry_sdk, "start_span", return_value=fake_span) as m_span, \
             mock.patch.object(telemetry.sentry_ai, "set_conversation_id") as m_set_conv:
            ok = telemetry.init_sentry_telemetry(dsn="https://public@o1.ingest.us.sentry.io/1", environment="test")
            self.assertTrue(ok)
            m_init.assert_called_once()
            init_kwargs = m_init.call_args.kwargs
            self.assertEqual(init_kwargs["traces_sample_rate"], 1.0)
            self.assertEqual(init_kwargs["data_collection"], {"gen_ai": {"inputs": True, "outputs": True}})

            with telemetry.start_agent_conversation(conversation_id="conv_test123", workspace_id="ws-demo") as cid:
                self.assertEqual(cid, "conv_test123")
                with telemetry.trace_tool_span("check_budget_guardrail", tool_input={"cap": 1000}) as set_out:
                    set_out({"allowed": True})
                with telemetry.trace_agent_span("Strategy Agent", conversation_id=cid):
                    pass

            m_new_trace.assert_called_once()
            m_set_conv.assert_called_once_with("conv_test123")
            self.assertEqual(m_span.call_count, 3)
            fake_span.set_attribute.assert_called()
            fake_scope.remove_conversation_id.assert_called_once()

    def test_scoped_context_optimizer_cuts_50_campaign_prompt_bloat_over_50_percent(self):
        _biz, live_campaigns, ig_overview = build_realistic_agency_fixtures()
        baseline = orchestrator.build_scoped_agent_context(
            live_campaigns=live_campaigns,
            instagram_overview=ig_overview,
            sample_limit=50,
            optimize_context=False,
        )
        optimized = orchestrator.build_scoped_agent_context(
            live_campaigns=live_campaigns,
            instagram_overview=ig_overview,
            sample_limit=50,
            optimize_context=True,
        )
        self.assertEqual(baseline["stats"]["mode"], "baseline")
        self.assertEqual(optimized["stats"]["mode"], "optimized")
        self.assertGreater(optimized["stats"]["chars_saved"], 5000)
        self.assertGreaterEqual(optimized["stats"]["reduction_pct"], 55.0)
        self.assertLess(optimized["stats"]["total_context_chars"], baseline["stats"]["total_context_chars"])

    def test_scoped_context_preserves_small_accounts_verbatim(self):
        small_rows = [{"Campaign Name": "Solo Search", "Status": "PAUSED", "Channel": "SEARCH", "Daily Budget": "20.00"}]
        small_ig = {"profile": {"username": "solo_brand", "followers_count": 100, "media_count": 2}, "recent_media": []}
        res = orchestrator.build_scoped_agent_context(small_rows, small_ig, optimize_context=True)
        self.assertEqual(res["stats"]["mode"], "optimized_small")
        self.assertIn("Solo Search", res["strategy"][0])
        self.assertIn("Solo Search", res["research"][0])
        self.assertIn("Solo Search", res["content"][0])

    def test_orchestrator_returns_conversation_id_and_context_stats(self):
        biz, live_campaigns, ig_overview = build_realistic_agency_fixtures()
        strat_cfg = {**MARKETING_STRATEGIES[0], "sample_limit": 50}

        def fake_ask(prompt):
            if "Strategy Agent" in prompt:
                return {"positioning": "Guardrail-first AI", "target_persona": "Founders", "core_steps": ["A", "B", "C"]}
            if "Research Agent" in prompt:
                return {"high_intent_keywords": [{"keyword": "ai marketing", "match_type": "Exact"}], "negative_keywords": ["free"], "target_locations": ["US"], "audience_interests": ["SaaS"]}
            return {
                "google_ads_headlines": ["AI Marketing", "Hard Spend Caps", "Start Free Today"],
                "google_ads_descriptions": ["Plan Google Ads safely with PAUSED launches.", "Hard daily spend caps built in."],
                "instagram_posts": [{"format": "Reel", "visual_idea": "Demo", "caption": "Hi", "hashtags": ["#AI"]}],
            }

        with mock.patch.object(strategy_agent, "ask_gemini_json", side_effect=fake_ask), \
             mock.patch.object(research_agent, "ask_gemini_json", side_effect=fake_ask), \
             mock.patch.object(content_agent, "ask_gemini_json", side_effect=fake_ask):
            res = orchestrator.run_marketing_workflow(
                business=biz,
                max_monthly=2500.0,
                max_daily=100.0,
                strategy_config=strat_cfg,
                live_campaigns=live_campaigns,
                instagram_overview=ig_overview,
                conversation_id="conv_custom999",
                optimize_context=True,
            )

        self.assertFalse(res["blocked"])
        self.assertEqual(res["conversation_id"], "conv_custom999")
        self.assertGreaterEqual(res["context_stats"]["reduction_pct"], 55.0)

    def test_health_endpoint_reports_v5_23_and_safe_telemetry_status(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["version"], "5.23")
        self.assertEqual(body["telemetry"]["provider"], "sentry")
        self.assertTrue(body["telemetry"]["sdk_installed"])
        self.assertNotIn("dsn", body["telemetry"])


if __name__ == "__main__":
    unittest.main()
