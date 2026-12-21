import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    ensure_workspace,
    evaluate_workspace_alert_rules,
    get_workspace_alert_rules,
    list_activity_events,
    update_workspace_alert_rules,
)

ROOT = Path(__file__).resolve().parent.parent


class Stage541PricingAndAlertRulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "alerts_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_workspace_alert_rules_defaults_update_and_validation(self):
        ws = ensure_workspace(
            name="Apex Dental",
            workspace_id="apex-dental",
            max_monthly_budget=10000.0,
            currency="USD",
            db_path=self.db_path,
        )
        defaults = get_workspace_alert_rules(ws["id"], db_path=self.db_path)
        self.assertTrue(defaults["is_default"])
        self.assertEqual(defaults["budget_warn_pct"], 75.0)
        self.assertEqual(defaults["budget_critical_pct"], 90.0)
        self.assertTrue(defaults["auto_freeze_on_critical"])

        updated = update_workspace_alert_rules(
            workspace_id=ws["id"],
            budget_warn_pct=65.0,
            budget_critical_pct=85.0,
            min_ctr_pct=2.0,
            min_health_score=75,
            max_cpa=40.0,
            auto_freeze_on_critical=True,
            db_path=self.db_path,
        )
        self.assertFalse(updated["is_default"])
        self.assertEqual(updated["budget_warn_pct"], 65.0)
        self.assertEqual(updated["budget_critical_pct"], 85.0)
        self.assertEqual(updated["min_ctr_pct"], 2.0)
        self.assertEqual(updated["max_cpa"], 40.0)

        # Invalid warn >= critical must raise ValueError
        with self.assertRaises(ValueError):
            update_workspace_alert_rules(
                workspace_id=ws["id"],
                budget_warn_pct=92.0,
                budget_critical_pct=85.0,
                db_path=self.db_path,
            )

    def test_workspace_alert_rules_evaluate_ok_warning_and_critical_auto_freeze(self):
        ws = ensure_workspace(
            name="Orbit SaaS",
            workspace_id="orbit-saas",
            max_monthly_budget=10000.0,
            db_path=self.db_path,
        )
        update_workspace_alert_rules(
            workspace_id=ws["id"],
            budget_warn_pct=70.0,
            budget_critical_pct=90.0,
            min_ctr_pct=2.0,
            min_health_score=75,
            max_cpa=50.0,
            auto_freeze_on_critical=True,
            db_path=self.db_path,
        )

        ok_res = evaluate_workspace_alert_rules(
            ws["id"],
            current_spend=4000.0,
            ctr_percent=3.1,
            health_score=86,
            current_cpa=32.0,
            db_path=self.db_path,
        )
        self.assertEqual(ok_res["overall_status"], "OK")
        self.assertFalse(ok_res["recommend_emergency_stop"])
        self.assertEqual(ok_res["triggered_count"], 0)

        warn_res = evaluate_workspace_alert_rules(
            ws["id"],
            current_spend=7600.0,
            ctr_percent=1.6,
            health_score=78,
            current_cpa=55.0,
            db_path=self.db_path,
        )
        self.assertEqual(warn_res["overall_status"], "WARNING")
        self.assertFalse(warn_res["recommend_emergency_stop"])
        self.assertEqual(warn_res["triggered_count"], 3)

        crit_res = evaluate_workspace_alert_rules(
            ws["id"],
            current_spend=9500.0,
            ctr_percent=0.7,
            health_score=48,
            current_cpa=80.0,
            db_path=self.db_path,
        )
        self.assertEqual(crit_res["overall_status"], "CRITICAL")
        self.assertTrue(crit_res["recommend_emergency_stop"])
        self.assertEqual(crit_res["triggered_count"], 4)

    def test_workspace_alert_rules_reject_missing_workspace(self):
        with self.assertRaises(ValueError):
            get_workspace_alert_rules("no-such-ws", db_path=self.db_path)
        with self.assertRaises(ValueError):
            evaluate_workspace_alert_rules("no-such-ws", current_spend=100.0, db_path=self.db_path)

    def test_alerts_rest_api_get_put_evaluate_and_audit_logging(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch("safety.guardrails.get_default_db_path", return_value=self.db_path),
        ):
            ensure_workspace(
                name="Velocity Agency",
                workspace_id="velocity-agency",
                max_monthly_budget=5000.0,
                db_path=self.db_path,
            )
            client = TestClient(app)

            r_get = client.get("/workspaces/velocity-agency/alerts")
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.json()["alert_rules"]["budget_warn_pct"], 75.0)

            r_put = client.put(
                "/workspaces/velocity-agency/alerts",
                json={"budget_warn_pct": 70, "budget_critical_pct": 85, "max_cpa": 35.0},
            )
            self.assertEqual(r_put.status_code, 200)
            self.assertEqual(r_put.json()["alert_rules"]["budget_critical_pct"], 85.0)

            r_eval = client.post(
                "/workspaces/velocity-agency/alerts/evaluate",
                json={"current_spend": 4600.0, "ctr_percent": 1.1, "health_score": 60, "current_cpa": 52.0},
            )
            self.assertEqual(r_eval.status_code, 200)
            ev = r_eval.json()["evaluation"]
            self.assertEqual(ev["overall_status"], "CRITICAL")
            self.assertTrue(ev["recommend_emergency_stop"])

            events = list_activity_events(limit=10, workspace_id="velocity-agency", db_path=self.db_path)
            actions = [e["action"] for e in events]
            self.assertIn("ALERT_RULES_UPDATED", actions)
            self.assertIn("ALERT_CRITICAL_TRIGGERED", actions)

            self.assertEqual(client.get("/workspaces/missing-404/alerts").status_code, 404)

    def test_alerts_rest_api_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "alerts-secret-541"}),
        ):
            ensure_workspace(name="Secured WS", workspace_id="secured-ws", db_path=self.db_path)
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/secured-ws/alerts").status_code, 401)
            self.assertEqual(
                client.post("/workspaces/secured-ws/alerts/evaluate", json={"current_spend": 100}).status_code,
                401,
            )
            ok = client.get("/workspaces/secured-ws/alerts", headers={"X-API-Key": "alerts-secret-541"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_41_and_openapi_documents_30_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.41")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 30)
        self.assertIn("/workspaces/{workspace_id}/alerts", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/alerts/evaluate", spec["paths"])

    def test_pricing_html_has_canonical_valid_faq_jsonld_and_multi_currency_roi(self):
        html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/pricing.html" />',
            html,
        )
        for token in [
            "Free Beta",
            "Pro Growth",
            "Agency Scale",
            'id="prProPrice"',
            'id="prAgencyPrice"',
            'id="prRetainerSlider"',
            'id="prProSaveOut"',
            "Dodo Payments",
            "30 REST API",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "FAQPage")
        self.assertEqual(len(payload["mainEntity"]), 4)

    def test_sitemap_includes_pricing_html_with_12_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/pricing.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 12)

    def test_navigation_links_pricing_html_across_core_pages_and_changelog_v5_41(self):
        for fname in (
            "index.html",
            "tools.html",
            "agencies.html",
            "integrations.html",
            "security.html",
            "compare.html",
            "changelog.html",
            "status.html",
        ):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="pricing.html"', html, msg=f"Missing pricing.html link in {fname}")

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.41", chg)
        self.assertIn("260 / 260", chg)
        self.assertIn("30 (OpenAPI 3.0)", chg)

    def test_app_py_and_readme_wire_alert_rules_and_v5_41_260_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Workspace Spend-Threshold & KPI Alert Rules", app_src)
        self.assertIn("update_workspace_alert_rules", app_src)
        self.assertIn("evaluate_workspace_alert_rules", app_src)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.41", rd)
        self.assertIn("260 / 260", rd)
        self.assertIn("pricing.html", rd)
        self.assertIn("30 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
