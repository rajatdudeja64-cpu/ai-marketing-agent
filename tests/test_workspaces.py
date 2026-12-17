import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import orchestrator
from database import db
from safety import guardrails


class SaaSWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "marketing_agent.db"
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_workspace_creation_and_tenant_isolation(self):
        ws_a = db.ensure_workspace("Acme Fitness", plan_tier="FREE", db_path=self.db_path)
        ws_b = db.ensure_workspace("Bloom Cafe", plan_tier="PRO", db_path=self.db_path)
        self.assertEqual(ws_a["id"], "acme-fitness")
        self.assertEqual(ws_a["monthly_run_limit"], 10)
        self.assertEqual(ws_b["monthly_run_limit"], 100)

        db.save_workflow_run(
            business={"name": "Acme Fitness", "monthly_budget": 10000, "currency": "INR"},
            strategy={"strategy_name": "S1", "google_ads_monthly_budget": 5000, "instagram_monthly_budget": 5000},
            research={"high_intent_keywords": []},
            content={"instagram_posts": []},
            workspace_id=ws_a["id"],
            db_path=self.db_path,
        )
        db.save_content_calendar_drafts(
            business_name="Bloom Cafe",
            posts=[{"format": "Reel", "caption": "Fresh coffee"}],
            workspace_id=ws_b["id"],
            db_path=self.db_path,
        )

        # Workspace A sees only its own runs and 0 of Workspace B's calendar drafts
        self.assertEqual(len(db.list_workflow_runs(workspace_id=ws_a["id"], db_path=self.db_path)), 1)
        self.assertEqual(len(db.list_workflow_runs(workspace_id=ws_b["id"], db_path=self.db_path)), 0)
        self.assertEqual(len(db.list_content_calendar(workspace_id=ws_a["id"], db_path=self.db_path)), 0)
        self.assertEqual(len(db.list_content_calendar(workspace_id=ws_b["id"], db_path=self.db_path)), 1)

    def test_workspace_quota_blocks_when_plan_limit_reached(self):
        ws = db.ensure_workspace("Free Client", plan_tier="FREE", db_path=self.db_path)
        for _ in range(10):
            db.save_workflow_run(
                business={"name": "Free Client", "monthly_budget": 5000, "currency": "INR"},
                strategy={"strategy_name": "S1", "google_ads_monthly_budget": 2500, "instagram_monthly_budget": 2500},
                research={"high_intent_keywords": []},
                content={"instagram_posts": []},
                workspace_id=ws["id"],
                db_path=self.db_path,
            )

        ok, msg = guardrails.check_workspace_quota(ws["id"], db_path=self.db_path)
        self.assertFalse(ok)
        self.assertIn("monthly limit", msg.lower())

        # Orchestrator also blocks before calling LLM agents
        with mock.patch.object(orchestrator, "run_strategy_agent") as m_strat:
            res = orchestrator.run_marketing_workflow(
                business={"name": "Free Client", "product": "X", "audience": "Y", "goal": "Get More Sales", "monthly_budget": 5000.0, "currency": "INR"},
                max_monthly=25000.0,
                max_daily=1000.0,
                strategy_config={"name": "S1", "google_ads_share": 50},
                workspace_id=ws["id"],
            )
        self.assertTrue(res["blocked"])
        self.assertIn("monthly limit", res["guardrail_message"].lower())
        m_strat.assert_not_called()

    def test_non_destructive_migration_of_legacy_sqlite_db(self):
        # Simulate an existing pre-Stage-5.1 database without workspace_id columns
        conn = sqlite3.connect(str(self.db_path))
        conn.executescript(
            """
            CREATE TABLE workflow_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                business_name TEXT NOT NULL,
                strategy_name TEXT NOT NULL,
                currency TEXT NOT NULL,
                monthly_budget REAL NOT NULL,
                google_ads_budget REAL NOT NULL,
                instagram_budget REAL NOT NULL,
                keywords_count INTEGER NOT NULL,
                instagram_posts_count INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            );
            INSERT INTO workflow_runs (
                created_at, business_name, strategy_name, currency,
                monthly_budget, google_ads_budget, instagram_budget,
                keywords_count, instagram_posts_count, payload_json
            ) VALUES (
                '2026-12-01T08:00:00+00:00', 'StrataMark AI', 'Legacy Run', 'INR',
                15000, 6750, 8250, 12, 5, '{}'
            );
            """
        )
        conn.commit()
        conn.close()

        # init_db must add workspace_id='default' without losing existing rows
        db.init_db(self.db_path)
        runs = db.list_workflow_runs(workspace_id="default", db_path=self.db_path)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["Business"], "StrataMark AI")
        self.assertEqual(runs[0]["Strategy"], "Legacy Run")

    def test_seed_calm_instagram_schedule_is_idempotent(self):
        first = db.seed_calm_instagram_schedule(workspace_id="default", db_path=self.db_path)
        self.assertEqual(len(first), 5)
        second = db.seed_calm_instagram_schedule(workspace_id="default", db_path=self.db_path)
        self.assertEqual(second, [])
        items = db.list_content_calendar(workspace_id="default", db_path=self.db_path)
        self.assertEqual(len(items), 5)
        self.assertTrue(all(row["Status"] == "DRAFT" for row in items))

    def test_workspace_settings_persist_and_validate(self):
        ws = db.ensure_workspace(name="Sunrise Coffee", plan_tier="FREE", db_path=self.db_path)
        updated = db.update_workspace_settings(
            workspace_id=ws["id"],
            business_name="Sunrise Artisan Coffee",
            product="Single-origin roasted beans delivered fresh across Bengaluru",
            audience="Coffee lovers in Bengaluru & Mumbai",
            goal="Get More Sales",
            monthly_budget=18000,
            currency="INR",
            landing_url="https://sunrisecoffee.in",
            max_monthly_budget=30000,
            max_daily_budget=1200,
            db_path=self.db_path,
        )
        self.assertEqual(updated["business_name"], "Sunrise Artisan Coffee")
        self.assertEqual(updated["max_monthly_budget"], 30000.0)
        self.assertEqual(updated["max_daily_budget"], 1200.0)

        reloaded = db.get_workspace_settings(ws["id"], db_path=self.db_path)
        self.assertEqual(reloaded["product"], "Single-origin roasted beans delivered fresh across Bengaluru")
        self.assertEqual(reloaded["landing_url"], "https://sunrisecoffee.in")
        self.assertEqual(reloaded["goal"], "Get More Sales")

        with self.assertRaises(ValueError):
            db.update_workspace_settings(ws["id"], currency="BTC", db_path=self.db_path)
        with self.assertRaises(ValueError):
            db.update_workspace_settings(ws["id"], max_monthly_budget=500, db_path=self.db_path)

    def test_new_workspace_defaults_to_usd_2000_and_tracks_4_step_onboarding_progress(self):
        ws = db.ensure_workspace(name="Global SaaS Studio", plan_tier="FREE", db_path=self.db_path)
        settings = db.get_workspace_settings(ws["id"], db_path=self.db_path)
        self.assertEqual(settings["currency"], "USD")
        self.assertEqual(settings["monthly_budget"], 2000.0)

        p0 = db.get_workspace_onboarding_progress(ws["id"], has_connected_channel=False, db_path=self.db_path)
        self.assertEqual(p0["completed_count"], 0)
        self.assertEqual(p0["percent_complete"], 0)
        self.assertFalse(p0["all_complete"])

        db.update_workspace_settings(
            ws["id"],
            product="AI Analytics SaaS",
            audience="B2B founders in US & UK",
            db_path=self.db_path,
        )
        p1 = db.get_workspace_onboarding_progress(ws["id"], has_connected_channel=False, db_path=self.db_path)
        self.assertEqual(p1["completed_count"], 1)

        db.save_workflow_run(
            business={"name": "Global SaaS Studio", "monthly_budget": 2000, "currency": "USD"},
            strategy={"strategy_name": "S1", "google_ads_monthly_budget": 1000, "instagram_monthly_budget": 1000},
            research={"high_intent_keywords": []},
            content={"instagram_posts": []},
            workspace_id=ws["id"],
            db_path=self.db_path,
        )
        p2 = db.get_workspace_onboarding_progress(ws["id"], has_connected_channel=True, db_path=self.db_path)
        self.assertEqual(p2["completed_count"], 3)
        self.assertEqual(p2["percent_complete"], 75)

        db.save_content_calendar_drafts(
            business_name="Global SaaS Studio",
            posts=[{"format": "Carousel", "caption": "7-day formula"}],
            workspace_id=ws["id"],
            db_path=self.db_path,
        )
        p4 = db.get_workspace_onboarding_progress(ws["id"], has_connected_channel=True, db_path=self.db_path)
        self.assertEqual(p4["completed_count"], 4)
        self.assertEqual(p4["percent_complete"], 100)
        self.assertTrue(p4["all_complete"])


if __name__ == "__main__":
    unittest.main()
