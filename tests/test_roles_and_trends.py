import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database import auth, db
from safety import guardrails


class RolesAndTrendsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self.db_path = self.log_path.with_name("marketing_agent.db")
        self._log_patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._log_patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._log_patcher.stop()
        self._tmp.cleanup()

    def test_workspace_team_roles_invite_update_remove_and_protect_last_owner(self):
        owner = auth.register_user(
            email="founder@northstar.co",
            password="OwnerPassword!99",
            full_name="Maya Singh",
            business_name="Northstar Agency",
            plan_tier="AGENCY",
            db_path=self.db_path,
        )
        wid = owner["workspace_id"]
        other_ws = db.ensure_workspace("Other Brand", plan_tier="FREE", db_path=self.db_path)

        # Permission matrix checks
        self.assertTrue(auth.can_role_perform("OWNER", "publish_live"))
        self.assertTrue(auth.can_role_perform("OWNER", "manage_team"))
        self.assertTrue(auth.can_role_perform("EDITOR", "run_workflow"))
        self.assertFalse(auth.can_role_perform("EDITOR", "publish_live"))
        self.assertFalse(auth.can_role_perform("EDITOR", "manage_team"))
        self.assertFalse(auth.can_role_perform("VIEWER", "run_workflow"))
        self.assertTrue(auth.can_role_perform("VIEWER", "export_reports"))

        editor = auth.invite_workspace_member(
            workspace_id=wid,
            email="editor@northstar.co",
            full_name="Jordan Lee",
            password="EditorPass!99",
            role="EDITOR",
            db_path=self.db_path,
        )
        viewer = auth.invite_workspace_member(
            workspace_id=wid,
            email="client@northstar.co",
            full_name="Sam Client",
            password="ViewerPass!99",
            role="VIEWER",
            db_path=self.db_path,
        )
        self.assertEqual(editor["role"], "EDITOR")
        self.assertEqual(viewer["role"], "VIEWER")

        # Strict workspace isolation
        self.assertEqual(len(auth.list_workspace_members(wid, db_path=self.db_path)), 3)
        self.assertEqual(len(auth.list_workspace_members(other_ws["id"], db_path=self.db_path)), 0)

        # Cannot demote or remove the last remaining OWNER
        with self.assertRaises(ValueError):
            auth.update_workspace_member_role(wid, owner["email"], "EDITOR", db_path=self.db_path)
        with self.assertRaises(ValueError):
            auth.remove_workspace_member(wid, owner["email"], db_path=self.db_path)

        # Promote editor -> OWNER, then demote original owner works cleanly
        promoted = auth.update_workspace_member_role(wid, editor["email"], "OWNER", db_path=self.db_path)
        self.assertEqual(promoted["role"], "OWNER")
        self.assertTrue(auth.remove_workspace_member(wid, viewer["email"], db_path=self.db_path))
        self.assertEqual(len(auth.list_workspace_members(wid, db_path=self.db_path)), 2)

    def test_workspace_team_member_rest_api_endpoints(self):
        r_reg = self.client.post(
            "/auth/register",
            json={
                "email": "boss@studio.uk",
                "password": "BossPassword!123",
                "full_name": "Oliver Grant",
                "business_name": "Studio UK",
            },
        )
        self.assertEqual(r_reg.status_code, 201)
        wid = r_reg.json()["user"]["workspace_id"]

        r_inv = self.client.post(
            f"/workspaces/{wid}/members",
            json={
                "email": "analyst@studio.uk",
                "full_name": "Liam Reed",
                "password": "AnalystPass!123",
                "role": "VIEWER",
            },
        )
        self.assertEqual(r_inv.status_code, 201)
        self.assertNotIn("password_hash", r_inv.text)
        self.assertEqual(r_inv.json()["member"]["role"], "VIEWER")

        r_list = self.client.get(f"/workspaces/{wid}/members")
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(len(r_list.json()["members"]), 2)
        self.assertNotIn("password_hash", r_list.text)

        r_upd = self.client.put(f"/workspaces/{wid}/members/analyst@studio.uk/role", json={"role": "EDITOR"})
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.json()["member"]["role"], "EDITOR")

        r_del = self.client.delete(f"/workspaces/{wid}/members/analyst@studio.uk")
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(r_del.json()["removed"])

    def test_compare_workflow_runs_computes_budget_deltas_and_keyword_diffs(self):
        ws = db.ensure_workspace("Compare Labs", plan_tier="PRO", db_path=self.db_path)
        other = db.ensure_workspace("Isolated Co", plan_tier="FREE", db_path=self.db_path)

        run_a = db.save_workflow_run(
            business={"name": "Compare Labs", "monthly_budget": 2000.0, "currency": "USD"},
            strategy={
                "strategy_name": "Lean Launch",
                "positioning": "Fast start",
                "offer": "Free audit",
                "google_ads_monthly_budget": 1000.0,
                "instagram_monthly_budget": 1000.0,
            },
            research={
                "high_intent_keywords": [
                    {"keyword": "ai marketing tool", "match_type": "Exact"},
                    {"keyword": "google ads automation", "match_type": "Phrase"},
                ],
                "negative_keywords": ["free course", "jobs"],
            },
            content={"instagram_posts": [{"format": "Reel", "caption": "Post 1"}]},
            workspace_id=ws["id"],
            db_path=self.db_path,
        )
        run_b = db.save_workflow_run(
            business={"name": "Compare Labs", "monthly_budget": 3500.0, "currency": "USD"},
            strategy={
                "strategy_name": "Scale Search",
                "positioning": "Zero-waste growth",
                "offer": "14-day pilot",
                "google_ads_monthly_budget": 2450.0,
                "instagram_monthly_budget": 1050.0,
            },
            research={
                "high_intent_keywords": [
                    {"keyword": "google ads automation", "match_type": "Exact"},
                    {"keyword": "saas ppc management software", "match_type": "Exact"},
                ],
                "negative_keywords": ["free course", "internship"],
            },
            content={"instagram_posts": [{"format": "Reel", "caption": "P1"}, {"format": "Carousel", "caption": "P2"}]},
            workspace_id=ws["id"],
            db_path=self.db_path,
        )

        diff = db.compare_workflow_runs(run_a, run_b, workspace_id=ws["id"], db_path=self.db_path)
        self.assertEqual(diff["monthly_budget_delta"], 1500.0)
        self.assertEqual(diff["google_ads_budget_delta"], 1450.0)
        self.assertEqual(diff["instagram_budget_delta"], 50.0)
        self.assertEqual(diff["added_keywords"], ["saas ppc management software"])
        self.assertEqual(diff["removed_keywords"], ["ai marketing tool"])
        self.assertEqual(diff["shared_keywords"], ["google ads automation"])
        self.assertEqual(diff["added_negatives"], ["internship"])
        self.assertEqual(diff["removed_negatives"], ["jobs"])

        # Cross-workspace isolation must block reading another tenant's run
        with self.assertRaises(ValueError):
            db.compare_workflow_runs(run_a, run_b, workspace_id=other["id"], db_path=self.db_path)

        # REST API compare endpoint works cleanly
        r_cmp = self.client.get(f"/workspaces/{ws['id']}/runs/compare?run_a={run_a}&run_b={run_b}")
        self.assertEqual(r_cmp.status_code, 200)
        self.assertEqual(r_cmp.json()["comparison"]["monthly_budget_delta"], 1500.0)

    def test_kpi_trend_series_returns_chronological_points_and_api_exposes_trends(self):
        ws = db.ensure_workspace("Trend Co", plan_tier="PRO", db_path=self.db_path)
        for score, ctr, followers in [(62, 1.4, 1000), (74, 2.1, 1250), (88, 3.3, 1500)]:
            db.save_performance_snapshot(
                business_name="Trend Co",
                snapshot={
                    "google_ads": {"total_campaigns": 3, "impressions_30d": 5000, "clicks_30d": 120, "ctr_percent": ctr, "cost_30d": 300.0},
                    "instagram": {"username": "trendco", "followers": followers, "avg_engagement_per_post": 42.5},
                },
                health_score=score,
                executive_summary=f"Score {score}",
                workspace_id=ws["id"],
                db_path=self.db_path,
            )

        points = db.get_kpi_trend_series(workspace_id=ws["id"], db_path=self.db_path)
        self.assertEqual([p["Health Score"] for p in points], [62, 74, 88])
        self.assertEqual([p["Instagram Followers"] for p in points], [1000, 1250, 1500])
        self.assertEqual([p["Google Ads CTR (%)"] for p in points], [1.4, 2.1, 3.3])

        r_runs = self.client.get(f"/workspaces/{ws['id']}/runs")
        self.assertEqual(r_runs.status_code, 200)
        self.assertEqual(len(r_runs.json()["kpi_trends"]), 3)


if __name__ == "__main__":
    unittest.main()
