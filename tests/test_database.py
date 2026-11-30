import tempfile
import unittest
from pathlib import Path
from unittest import mock

from database import db
from safety import guardrails


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "marketing_agent.db"
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_save_and_list_workflow_runs(self):
        run_id = db.save_workflow_run(
            business={"name": "OmniAssist AI", "monthly_budget": 20000.0, "currency": "INR"},
            strategy={
                "strategy_name": "Morning Habit Acquisition",
                "google_ads_monthly_budget": 14000.0,
                "instagram_monthly_budget": 6000.0,
            },
            research={"high_intent_keywords": [{"keyword": "ai assistant", "match_type": "Exact"}]},
            content={"instagram_posts": [{"format": "Reel"}, {"format": "Carousel"}]},
            db_path=self.db_path,
        )
        self.assertGreaterEqual(run_id, 1)
        rows = db.list_workflow_runs(limit=5, db_path=self.db_path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Business"], "OmniAssist AI")
        self.assertEqual(rows[0]["Keywords"], 1)
        self.assertEqual(rows[0]["IG Drafts"], 2)

    def test_save_and_list_performance_snapshots(self):
        snap_id = db.save_performance_snapshot(
            business_name="OmniAssist AI",
            snapshot={
                "google_ads": {
                    "total_campaigns": 3,
                    "impressions_30d": 1500,
                    "clicks_30d": 75,
                    "ctr_percent": 5.0,
                    "cost_30d": 1200.0,
                },
                "instagram": {
                    "username": "omniassist_ai",
                    "followers": 9935,
                    "avg_engagement_per_post": 14.5,
                },
            },
            health_score=84,
            executive_summary="Healthy baseline across both channels.",
            db_path=self.db_path,
        )
        self.assertGreaterEqual(snap_id, 1)
        rows = db.list_performance_snapshots(limit=5, db_path=self.db_path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Instagram"], "@omniassist_ai")
        self.assertEqual(rows[0]["IG Followers"], 9935)
        self.assertEqual(rows[0]["Health Score"], 84)

    def test_guardrails_log_activity_mirrors_into_sqlite(self):
        guardrails.log_activity("TEST_ACTION", {"note": "verified"}, status="COMPLETED")
        events = db.list_activity_events(limit=5, db_path=guardrails.get_default_db_path())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["action"], "TEST_ACTION")
        self.assertEqual(events[0]["details"]["note"], "verified")


if __name__ == "__main__":
    unittest.main()
