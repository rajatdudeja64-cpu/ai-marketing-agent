import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from starlette.testclient import TestClient

from api.server import app
from database.db import (
    ensure_workspace,
    get_workspace_executive_summary,
    save_performance_snapshot,
    update_workspace_settings,
)
from database.vault import save_workspace_integrations

ROOT = Path(__file__).resolve().parent.parent


class Stage538AgenciesAndWorkspaceSummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "summary_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_workspace_executive_summary_aggregates_caps_channels_and_health_secret_safely(self):
        ws = ensure_workspace(
            name="Apex Growth Agency",
            workspace_id="apex-growth",
            plan_tier="AGENCY",
            max_monthly_budget=18000.0,
            max_daily_budget=600.0,
            monthly_budget=4000.0,
            currency="USD",
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws["id"],
            product="B2B PPC Management",
            audience="SaaS Founders",
            db_path=self.db_path,
        )
        secret_tok = "EAA_NEVER_EXPOSE_IN_SUMMARY_99999"
        save_workspace_integrations(
            workspace_id=ws["id"],
            instagram_account_id="178414888",
            instagram_access_token=secret_tok,
            db_path=self.db_path,
        )
        save_performance_snapshot(
            business_name="Apex Growth Agency",
            snapshot={
                "google_ads": {"total_campaigns": 3, "impressions_30d": 12000, "clicks_30d": 420, "ctr_percent": 3.5, "cost_30d": 950.0},
                "instagram": {"followers_count": 9903, "avg_engagement": 185},
            },
            health_score=89,
            executive_summary="Strong CTR and save rate.",
            workspace_id=ws["id"],
            db_path=self.db_path,
        )

        summary = get_workspace_executive_summary(ws["id"], db_path=self.db_path)
        self.assertEqual(summary["workspace_id"], "apex-growth")
        self.assertEqual(summary["plan_tier"], "AGENCY")
        self.assertEqual(summary["hard_caps"]["max_monthly_budget"], 18000.0)
        self.assertEqual(summary["channels"]["connected_count"], 1)
        self.assertTrue(summary["channels"]["instagram_connected"])
        self.assertFalse(summary["channels"]["google_ads_connected"])
        self.assertEqual(summary["latest_health_score"], 89)
        self.assertEqual(summary["guardrails"]["google_ads_default_status"], "PAUSED")
        self.assertEqual(summary["guardrails"]["instagram_default_status"], "DRAFT")
        self.assertGreaterEqual(summary["onboarding"]["completed_count"], 2)
        self.assertNotIn(secret_tok, json.dumps(summary))

    def test_workspace_executive_summary_rejects_missing_workspace(self):
        with self.assertRaises(ValueError):
            get_workspace_executive_summary("missing-ws-404", db_path=self.db_path)

    def test_get_workspace_summary_endpoint_200_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace(name="Client Alpha", workspace_id="client-alpha", plan_tier="PRO", db_path=self.db_path)
            client = TestClient(app)
            r_ok = client.get("/workspaces/client-alpha/summary")
            self.assertEqual(r_ok.status_code, 200)
            body = r_ok.json()["summary"]
            self.assertEqual(body["workspace_id"], "client-alpha")
            self.assertEqual(body["plan_tier"], "PRO")
            self.assertIsNone(body["latest_health_score"])

            r_404 = client.get("/workspaces/unknown-ws/summary")
            self.assertEqual(r_404.status_code, 404)

    def test_health_v5_38_and_openapi_documents_25_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.38")
        spec = client.get("/openapi.json").json()
        self.assertEqual(len(spec["paths"]), 25)
        self.assertIn("/workspaces/{workspace_id}/summary", spec["paths"])

    def test_agencies_html_has_canonical_valid_faq_jsonld_and_margin_calculator(self):
        html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/agencies.html" />',
            html,
        )
        for token in [
            "Agency Scale",
            'id="agClientsSlider"',
            'id="agRetainerSlider"',
            'id="agMarginOut"',
            'id="agHoursOut"',
            "1-Click Workspace Template Cloner",
            "25 REST API",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "FAQPage")
        self.assertEqual(len(payload["mainEntity"]), 3)

    def test_sitemap_includes_agencies_html_with_9_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/agencies.html", sm)
        self.assertEqual(sm.count("<loc>"), 9)

    def test_navigation_links_agencies_html_across_core_pages(self):
        for fname in ("index.html", "tools.html", "compare.html", "changelog.html"):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="agencies.html"', html, msg=f"Missing agencies.html link in {fname}")

    def test_changelog_includes_v5_38_and_230_tests(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.38", chg)
        self.assertIn("230 / 230", chg)
        self.assertIn("25 (OpenAPI 3.0)", chg)

    def test_app_py_wires_workspace_executive_summary_bar(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("get_workspace_executive_summary", app_src)
        self.assertIn("Workspace Executive Summary & Guardrail Status", app_src)

    def test_readme_updated_to_v5_38_230_tests_and_25_endpoints(self):
        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.38", rd)
        self.assertIn("230 / 230", rd)
        self.assertIn("agencies.html", rd)
        self.assertIn("25 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
