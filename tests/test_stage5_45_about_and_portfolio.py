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
    add_workspace_negative_keywords,
    ensure_workspace,
    get_agency_portfolio_overview,
    record_campaign_signoff,
    save_performance_snapshot,
    save_workspace_strategy_template,
    update_workspace_settings,
)
from database.vault import save_workspace_integrations
from utils.exports import build_agency_portfolio_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage545AboutAndAgencyPortfolioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "portfolio_300.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_agency_portfolio_overview_aggregates_all_workspaces_secret_safely(self):
        ws1 = ensure_workspace(
            name="Dental Group Alpha",
            workspace_id="dental-alpha",
            plan_tier="AGENCY",
            max_monthly_budget=12000.0,
            max_daily_budget=450.0,
            currency="USD",
            db_path=self.db_path,
        )
        ws2 = ensure_workspace(
            name="SaaS Startup Beta",
            workspace_id="saas-beta",
            plan_tier="PRO",
            max_monthly_budget=8000.0,
            max_daily_budget=300.0,
            currency="GBP",
            db_path=self.db_path,
        )
        secret_tok = "EAA_SUPER_SECRET_PORTFOLIO_NEVER_LEAK_300"
        save_workspace_integrations(
            workspace_id=ws1["id"],
            instagram_account_id="178414300",
            instagram_access_token=secret_tok,
            db_path=self.db_path,
        )
        record_campaign_signoff(
            workspace_id=ws1["id"],
            campaign_name="Dental Search Launch",
            approver_name="Rajat Owner",
            approver_role="OWNER",
            db_path=self.db_path,
        )
        update_workspace_settings(ws1["id"], max_monthly_budget=15000.0, db_path=self.db_path)
        add_workspace_negative_keywords(ws1["id"], ["free", "jobs"], db_path=self.db_path)
        save_workspace_strategy_template(ws2["id"], "B2B Pricing Search", vertical="B2B SaaS", db_path=self.db_path)
        save_performance_snapshot(
            business_name="Dental Group Alpha",
            snapshot={"google_ads": {"total_campaigns": 2}, "instagram": {"followers": 1500}},
            health_score=90,
            workspace_id=ws1["id"],
            db_path=self.db_path,
        )
        save_performance_snapshot(
            business_name="SaaS Startup Beta",
            snapshot={"google_ads": {"total_campaigns": 1}, "instagram": {"followers": 800}},
            health_score=80,
            workspace_id=ws2["id"],
            db_path=self.db_path,
        )

        port = get_agency_portfolio_overview(db_path=self.db_path)
        # Default workspace + ws1 + ws2 = 3 workspaces
        self.assertEqual(port["total_workspaces"], 3)
        self.assertEqual(port["plan_breakdown"]["AGENCY"], 1)
        self.assertEqual(port["plan_breakdown"]["PRO"], 2)  # default + saas-beta
        self.assertEqual(port["connected_channels_total"], 1)
        self.assertEqual(port["instagram_connected_workspaces"], 1)
        self.assertEqual(port["total_campaign_signoffs"], 1)
        self.assertEqual(port["total_cap_changes"], 1)
        self.assertEqual(port["total_saved_negatives"], 2)
        self.assertEqual(port["total_strategy_templates"], 1)
        self.assertEqual(port["avg_health_score"], 85.0)
        self.assertTrue(port["guardrails_enforced"])

        serialized = json.dumps(port)
        self.assertNotIn(secret_tok, serialized)
        self.assertNotIn("fernet:", serialized)

    def test_agency_portfolio_overview_handles_empty_metrics_cleanly(self):
        port = get_agency_portfolio_overview(db_path=self.db_path)
        self.assertGreaterEqual(port["total_workspaces"], 1)
        self.assertIsNone(port["avg_health_score"])
        self.assertEqual(port["total_campaign_signoffs"], 0)

    def test_agency_portfolio_csv_sanitizes_spreadsheet_formulas_and_excludes_secrets(self):
        ensure_workspace(name="=CMD('calc')", workspace_id="formula-client", db_path=self.db_path)
        port = get_agency_portfolio_overview(db_path=self.db_path)
        csv_text = build_agency_portfolio_csv(port)
        self.assertIn("Workspace ID,Business Name,Plan Tier", csv_text)
        self.assertIn("'=CMD('calc')", csv_text)
        self.assertIn("PAUSED/DRAFT", csv_text)

    def test_portfolio_overview_rest_api_json_and_csv(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace(name="Client Prime", workspace_id="client-prime", plan_tier="AGENCY", db_path=self.db_path)
            client = TestClient(app)

            r_json = client.get("/workspaces/portfolio/overview")
            self.assertEqual(r_json.status_code, 200)
            body = r_json.json()["portfolio"]
            self.assertEqual(body["total_workspaces"], 2)
            self.assertTrue(any(w["workspace_id"] == "client-prime" for w in body["workspaces"]))

            r_csv = client.get("/workspaces/portfolio/overview?format=csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("stratamark-agency-portfolio-overview.csv", r_csv.headers.get("content-disposition", ""))
            self.assertIn("Client Prime", r_csv.text)

    def test_portfolio_overview_rest_api_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "port-key-300"}),
        ):
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/portfolio/overview").status_code, 401)
            ok = client.get("/workspaces/portfolio/overview", headers={"X-API-Key": "port-key-300"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_45_and_openapi_documents_35_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.45")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 35)
        self.assertIn("/workspaces/portfolio/overview", spec["paths"])

    def test_about_html_has_canonical_valid_org_and_person_jsonld_and_press_copy(self):
        html = (ROOT / "docs" / "about.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/about.html" />',
            html,
        )
        for token in [
            "Rajat Dudeja",
            "300 / 300 OK",
            "35 Endpoints",
            'id="copyPressKitBtn"',
            'id="pressFactSheet"',
            "$0 / Month",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("Organization", types)
        self.assertIn("Person", types)

    def test_sitemap_includes_about_html_with_16_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/about.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 16)

    def test_navigation_links_about_html_across_all_12_core_pages(self):
        for fname in (
            "index.html",
            "pricing.html",
            "tools.html",
            "playbooks.html",
            "agencies.html",
            "integrations.html",
            "security.html",
            "compare.html",
            "faq.html",
            "glossary.html",
            "changelog.html",
            "status.html",
        ):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="about.html"', html, msg=f"Missing about.html link in {fname}")

    def test_app_py_admin_gate_changelog_and_readme_hit_300_tests_v5_45(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Agency Multi-Client Portfolio Overview", app_src)
        self.assertIn("get_agency_portfolio_overview", app_src)
        self.assertIn("Download Agency Portfolio Overview CSV", app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.45", chg)
        self.assertIn("300 / 300", chg)
        self.assertIn("35 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.45", rd)
        self.assertIn("300 / 300", rd)
        self.assertIn("about.html", rd)
        self.assertIn("35 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
