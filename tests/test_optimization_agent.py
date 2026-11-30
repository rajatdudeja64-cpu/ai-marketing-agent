import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import optimization_agent
from database import db
from integrations import google_ads
from safety import guardrails


class OptimizationAgentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_optimization_guardrail_blocks_unsafe_or_unapproved_actions(self):
        ok, msg = guardrails.check_optimization_guardrail("PAUSE_CAMPAIGN", "12345", human_approved=False)
        self.assertFalse(ok)
        self.assertIn("human approval", msg.lower())

        ok, msg = guardrails.check_optimization_guardrail("PAUSE_CAMPAIGN", "12345", human_approved=True, emergency_stop=True)
        self.assertFalse(ok)
        self.assertIn("Emergency Stop", msg)

        ok, msg = guardrails.check_optimization_guardrail("INCREASE_BUDGET", "12345", human_approved=True)
        self.assertFalse(ok)
        self.assertIn("not permitted", msg)

        ok, msg = guardrails.check_optimization_guardrail("PAUSE_CAMPAIGN", "not-numeric", human_approved=True)
        self.assertFalse(ok)
        self.assertIn("numeric", msg.lower())

    def test_execute_approved_pause_campaign_calls_mutate_and_logs(self):
        captured = {}

        def fake_post(url, headers, payload, label):
            captured["url"] = url
            captured["payload"] = payload
            return {"results": [{"resourceName": "customers/7315795729/campaigns/24554585401"}]}

        with mock.patch.object(google_ads, "_headers", return_value={"Authorization": "Bearer x"}), \
             mock.patch.object(google_ads, "_post_mutate", side_effect=fake_post):
            res = optimization_agent.execute_approved_pause_campaign(
                customer_id="731-579-5729",
                login_customer_id="520-130-1135",
                campaign_id="24554585401",
                campaign_name="Broad Cold Search",
                human_approved=True,
                emergency_stop=False,
            )

        self.assertTrue(res["success"])
        self.assertEqual(res["data"]["status"], "PAUSED")
        self.assertTrue(captured["url"].endswith("/customers/7315795729/campaigns:mutate"))
        self.assertEqual(captured["payload"]["operations"][0]["update"]["status"], "PAUSED")
        self.assertEqual(captured["payload"]["operations"][0]["updateMask"], "status")

        events = db.list_activity_events(limit=5, db_path=guardrails.get_default_db_path())
        self.assertEqual(events[0]["action"], "OPTIMIZATION_CAMPAIGN_PAUSED")

    def test_execute_approved_negative_keywords_deduplicates_and_mutates(self):
        captured = {}

        def fake_post(url, headers, payload, label):
            captured["url"] = url
            captured["payload"] = payload
            return {"results": [{"resourceName": f"c/{i}"} for i in range(len(payload["operations"]))]}

        with mock.patch.object(google_ads, "_headers", return_value={"Authorization": "Bearer x"}), \
             mock.patch.object(google_ads, "_post_mutate", side_effect=fake_post):
            res = optimization_agent.execute_approved_negative_keywords(
                customer_id="7315795729",
                login_customer_id="5201301135",
                campaign_id="24554585401",
                negative_keywords=["free jobs", "Free Jobs", "internship"],
                campaign_name="Broad Cold Search",
                human_approved=True,
            )

        self.assertTrue(res["success"])
        self.assertEqual(res["data"]["negative_keywords_added"], 2)
        self.assertTrue(captured["url"].endswith("/customers/7315795729/campaignCriteria:mutate"))
        self.assertEqual(len(captured["payload"]["operations"]), 2)
        self.assertTrue(captured["payload"]["operations"][0]["create"]["negative"])

    def test_execute_approved_negative_keywords_rejects_empty_list(self):
        with mock.patch.object(optimization_agent, "add_campaign_negative_keywords") as m_add:
            res = optimization_agent.execute_approved_negative_keywords(
                customer_id="7315795729",
                login_customer_id="5201301135",
                campaign_id="24554585401",
                negative_keywords=["   ", ""],
                human_approved=True,
            )
        self.assertFalse(res["success"])
        m_add.assert_not_called()


if __name__ == "__main__":
    unittest.main()
