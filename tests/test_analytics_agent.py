import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import analytics_agent
from safety import guardrails


class AnalyticsAgentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_compute_performance_snapshot_calculates_exact_kpis(self):
        campaigns = [
            {
                "Campaign Name": "Brand Search",
                "Status": "ENABLED",
                "Channel": "SEARCH",
                "Daily Budget": "500.00",
                "Impressions (30d)": 1000,
                "Clicks (30d)": 50,
                "Cost (30d)": "1,250.50",
            },
            {
                "Campaign Name": "Paused Draft",
                "Status": "PAUSED",
                "Channel": "SEARCH",
                "Daily Budget": "300.00",
                "Impressions (30d)": 0,
                "Clicks (30d)": 0,
                "Cost (30d)": "0.00",
            },
        ]
        ig_overview = {
            "profile": {"username": "omniassist_ai", "followers_count": 10000, "media_count": 2},
            "recent_media": [
                {"Type": "IMAGE", "Caption": "Post 1", "Likes": 80, "Comments": 20},
                {"Type": "REEL", "Caption": "Post 2", "Likes": 120, "Comments": 30},
            ],
        }
        snap = analytics_agent.compute_performance_snapshot(campaigns, ig_overview)
        self.assertEqual(snap["google_ads"]["total_campaigns"], 2)
        self.assertEqual(snap["google_ads"]["enabled_campaigns"], 1)
        self.assertEqual(snap["google_ads"]["paused_campaigns"], 1)
        self.assertEqual(snap["google_ads"]["impressions_30d"], 1000)
        self.assertEqual(snap["google_ads"]["clicks_30d"], 50)
        self.assertEqual(snap["google_ads"]["ctr_percent"], 5.0)
        self.assertEqual(snap["google_ads"]["cost_30d"], 1250.5)
        self.assertEqual(snap["google_ads"]["avg_cpc_30d"], 25.01)
        self.assertEqual(snap["google_ads"]["underperforming_campaigns"], [])

        self.assertTrue(snap["instagram"]["loaded"])
        self.assertEqual(snap["instagram"]["followers"], 10000)
        self.assertEqual(snap["instagram"]["avg_engagement_per_post"], 125.0)
        self.assertEqual(snap["instagram"]["engagement_rate_percent"], 1.25)

    def test_compute_performance_snapshot_flags_underperforming_campaigns(self):
        campaigns = [
            {
                "Campaign Name": "Broad Cold Search",
                "Status": "ENABLED",
                "Impressions (30d)": 500,
                "Clicks (30d)": 2,
                "Cost (30d)": "400.00",
            },
            {
                "Campaign Name": "Zero Click Spender",
                "Status": "ENABLED",
                "Impressions (30d)": 80,
                "Clicks (30d)": 0,
                "Cost (30d)": "150.00",
            },
        ]
        snap = analytics_agent.compute_performance_snapshot(campaigns, None)
        flagged = snap["google_ads"]["underperforming_campaigns"]
        self.assertEqual(len(flagged), 2)
        self.assertTrue(any("Broad Cold Search" in f for f in flagged))
        self.assertTrue(any("Zero Click Spender" in f for f in flagged))

    def test_compute_performance_snapshot_handles_empty_inputs(self):
        snap = analytics_agent.compute_performance_snapshot(None, None)
        self.assertFalse(snap["google_ads"]["loaded"])
        self.assertEqual(snap["google_ads"]["ctr_percent"], 0.0)
        self.assertFalse(snap["instagram"]["loaded"])
        self.assertEqual(snap["instagram"]["engagement_rate_percent"], 0.0)

    def test_run_analytics_agent_normalizes_and_logs(self):
        fake_llm = {
            "executive_summary": "Strong follower base with room to increase posting cadence.",
            "health_score": 145,  # should clamp to 100
            "top_wins": ["9,935 Instagram followers already built"],
            "priority_recommendations": [
                {
                    "channel": "Instagram",
                    "priority": "High",
                    "action": "Publish 3 educational Reels this week.",
                    "expected_impact": "Boost reach and profile visits",
                    "requires_approval": True,
                }
            ],
            "next_7_day_checklist": ["Approve 3 Instagram drafts in Tab 5"],
        }
        ig_overview = {
            "profile": {"username": "omniassist_ai", "followers_count": 9935, "media_count": 1},
            "recent_media": [{"Type": "IMAGE", "Caption": "Launch", "Likes": 0, "Comments": 0}],
        }
        with mock.patch.object(analytics_agent, "ask_gemini_json", return_value=fake_llm):
            report = analytics_agent.run_analytics_agent(
                business={"name": "OmniAssist AI", "product": "AI assistant", "currency": "INR"},
                live_campaigns=[],
                instagram_overview=ig_overview,
            )

        self.assertEqual(report["analysis"]["health_score"], 100)
        self.assertEqual(len(report["analysis"]["priority_recommendations"]), 1)
        self.assertEqual(report["analysis"]["priority_recommendations"][0]["Requires Approval"], "Yes")

        entries = [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(entries[-1]["action"], "ANALYTICS_AGENT")
        self.assertEqual(entries[-1]["details"]["health_score"], 100)


if __name__ == "__main__":
    unittest.main()
