"""Stage 5.83 (v5.83) DOUBLE MILESTONE tests — Agency Multi-Account Portfolio & Client Retention Command Auditor (1,000/1,000 CI Tests, 50 SEO Pages, 112 OpenAPI Routes)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    ensure_workspace,
    evaluate_google_ads_agency_command_audit,
    init_db,
    run_workspace_agency_command_audit,
    update_workspace_settings,
)
from utils.exports import build_agency_command_audit_csv, build_agency_command_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage583AgencyCommand1000Tests50PagesMilestone(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage583.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "ac-ws", currency: str = "GBP", budget: float = 60800.0) -> str:
        ensure_workspace(
            name="Mayfair Digital UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="Mayfair Digital UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_elite_high_retention_mcc_scores_100_a_plus(self):
        rep = evaluate_google_ads_agency_command_audit(
            active_client_accounts=14,
            account_managers_count=2,
            accounts_with_hard_spend_caps_pct=100.0,
            paused_default_launch_enforced=True,
            qbr_reporting_cadence="monthly",
            white_label_automated_reports=True,
            avg_client_tenure_months=18.0,
            monthly_client_churn_pct=2.0,
            rbac_and_client_signoff_trail=True,
            onboarding_checklist_standardized=True,
            cross_account_anomaly_alerts=True,
            blueprint_cloning_enabled=True,
            avg_monthly_retainer=2500.0,
            total_managed_ad_spend=60800.0,
            currency="USD",
            agency_portfolio_name="Elite Guardrail MCC",
        )
        self.assertEqual(rep["agency_command_score"], 100)
        self.assertEqual(rep["agency_command_grade"], "A+")
        self.assertEqual(rep["status_label"], "ELITE AGENCY COMMAND LOCKED")
        self.assertEqual(rep["agency_command_tier"], "Elite High-Retention MCC")
        self.assertEqual(rep["summary"]["accounts_per_manager"], 7.0)
        self.assertEqual(rep["summary"]["monthly_agency_mrr"], 35000.0)
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_overloaded_churn_risk_mcc_scores_grade_f_20(self):
        rep = evaluate_google_ads_agency_command_audit(
            active_client_accounts=18,
            account_managers_count=1,
            accounts_with_hard_spend_caps_pct=40.0,
            paused_default_launch_enforced=False,
            qbr_reporting_cadence="none",
            white_label_automated_reports=False,
            avg_client_tenure_months=4.0,
            monthly_client_churn_pct=11.0,
            rbac_and_client_signoff_trail=False,
            onboarding_checklist_standardized=False,
            cross_account_anomaly_alerts=False,
            blueprint_cloning_enabled=False,
            avg_monthly_retainer=1800.0,
            total_managed_ad_spend=45000.0,
            currency="USD",
            agency_portfolio_name="Overloaded PPC Agency MCC",
        )
        self.assertEqual(rep["agency_command_grade"], "F")
        self.assertEqual(rep["agency_command_score"], 20)
        self.assertEqual(rep["agency_command_tier"], "Burnout & Churn Risk MCC")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)
        self.assertEqual(rep["summary"]["accounts_per_manager"], 18.0)

    def test_03_uk_boutique_watch_tier_scores_70(self):
        rep = evaluate_google_ads_agency_command_audit(
            active_client_accounts=12,
            account_managers_count=1,
            accounts_with_hard_spend_caps_pct=80.0,
            paused_default_launch_enforced=True,
            qbr_reporting_cadence="quarterly",
            white_label_automated_reports=False,
            avg_client_tenure_months=8.0,
            monthly_client_churn_pct=5.0,
            rbac_and_client_signoff_trail=True,
            onboarding_checklist_standardized=True,
            cross_account_anomaly_alerts=True,
            blueprint_cloning_enabled=True,
            avg_monthly_retainer=1400.0,
            total_managed_ad_spend=60800.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["agency_command_tier"], "Growing Boutique (Watch)")
        self.assertEqual(rep["agency_command_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_agency_command_audit(total_managed_ad_spend=30400.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 1000.0, places=2)

    def test_05_clamping_invalid_currency_cadence_counts_and_spend(self):
        rep = evaluate_google_ads_agency_command_audit(
            currency="SOL",
            qbr_reporting_cadence="every_leap_year",
            active_client_accounts=9999,
            account_managers_count=999,
            accounts_with_hard_spend_caps_pct=999.0,
            avg_client_tenure_months=999.0,
            monthly_client_churn_pct=999.0,
            avg_monthly_retainer=-10.0,
            total_managed_ad_spend=-500.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["qbr_reporting_cadence"], "none")
        self.assertEqual(rep["summary"]["active_client_accounts"], 500)
        self.assertEqual(rep["summary"]["account_managers_count"], 100)
        self.assertEqual(rep["summary"]["accounts_with_hard_spend_caps_pct"], 100.0)
        self.assertEqual(rep["summary"]["avg_client_tenure_months"], 120.0)
        self.assertEqual(rep["summary"]["monthly_client_churn_pct"], 100.0)
        self.assertGreaterEqual(rep["summary"]["avg_monthly_retainer"], 100.0)
        self.assertGreaterEqual(rep["summary"]["total_managed_ad_spend"], 500.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_agency_command_audit(agency_portfolio_name="=CMD|' /C calc'!A0")
        csv_doc = build_agency_command_audit_csv(rep)
        self.assertIn("Portfolio,Rule Type,Agency Command Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_agency_command_audit(agency_portfolio_name="<script>alert('mcc')</script>Agency")
        html_doc = build_agency_command_audit_html(rep, agency_name="<b>CommandOps</b>")
        self.assertNotIn("<script>alert('mcc')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;CommandOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_agency_pillars(self):
        rep = evaluate_google_ads_agency_command_audit(agency_portfolio_name="BerlinMCC Scale", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Agency Multi-Account Portfolio & Client Retention Command Audit — BerlinMCC Scale", md)
        self.assertIn("Cross-Account Spend-Cap & PAUSED-Default Shield", md)
        self.assertIn("Portfolio-Wide Anomaly Monitoring & Blueprint Cloning", md)

    def test_09_workspace_audit_grounds_currency_budget_workspace_count_and_seal(self):
        ws_id = self._seed_ws("ac-cert-ws", currency="INR", budget=1520000.0)
        rep = run_workspace_agency_command_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["agency_command_score"], 100)
        self.assertEqual(rep["agency_command_grade"], "A+")
        self.assertGreaterEqual(rep["total_platform_workspaces"], 1)
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_agency_command_audit("missing-ws-583", db_path=self.db_path)

    def test_11_public_api_111th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "active_client_accounts": 14,
            "account_managers_count": 2,
            "accounts_with_hard_spend_caps_pct": 100.0,
            "paused_default_launch_enforced": True,
            "qbr_reporting_cadence": "monthly",
            "white_label_automated_reports": True,
            "avg_client_tenure_months": 18.0,
            "monthly_client_churn_pct": 2.0,
            "rbac_and_client_signoff_trail": True,
            "onboarding_checklist_standardized": True,
            "cross_account_anomaly_alerts": True,
            "blueprint_cloning_enabled": True,
            "avg_monthly_retainer": 2500.0,
            "total_managed_ad_spend": 60800.0,
            "currency": "USD",
            "agency_portfolio_name": "1000 Tests Agency MCC API",
        }
        r_json = client.post("/tools/agency-command-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.83")
        self.assertEqual(jb["agency_command_audit"]["agency_command_score"], 100)
        self.assertEqual(jb["agency_command_audit"]["agency_command_grade"], "A+")

        r_html = client.post("/tools/agency-command-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1000 Tests Agency MCC API", r_html.text)

        r_csv = client.post("/tools/agency-command-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/agency-command-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Agency Multi-Account Portfolio & Client Retention Command Audit", r_md.text)

    def test_12_public_api_agency_command_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/agency-command-auditor", json={"total_managed_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_112th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-ac-ws", currency="EUR", budget=91200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/agency-command-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.83")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["agency_command_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/agency-command-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/agency-command-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("Mayfair Digital UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/agency-command-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Agency Multi-Account Portfolio & Client Retention Command Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-583/agency-command-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_112th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-ac-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage583-1000tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/agency-command-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/agency-command-audit",
                json={},
                headers={"X-API-Key": "stage583-1000tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_112_routes_and_v5_83(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.83")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.83")
        self.assertGreaterEqual(len(spec["paths"]), 112)
        self.assertIn("/tools/agency-command-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/agency-command-audit", spec["paths"])

    def test_16_public_metrics_summary_smashes_1000_tests_50_pages_112_routes(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.83")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 112)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 50)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1000)
            self.assertIn("agency-command.html", body["links"]["agency_command_auditor"])

    def test_17_agency_command_html_50th_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "agency-command.html").read_text(encoding="utf-8")
        for token in (
            "Agency Multi-Account Portfolio &amp; Client Retention Command Auditor",
            "50th Free SEO Page",
            "1,000 CI Tests",
            'data-ac-preset="churn_risk_agency_us"',
            'data-ac-preset="uk_growth_watch"',
            'data-ac-preset="elite_mcc_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/agency-command-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/agency-command.html",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, txt)

        self.assertNotRegex(txt.lower(), r"dm\s+us\s+to|dm\s+me\s+for")

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("SoftwareApplication", types)
        self.assertIn("FAQPage", types)

    def test_18_agency_command_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "agency-command.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAgencyCommandAudit", "buildAgencyCommandCsv", "buildAgencyCommandMarkdown", "buildAgencyCommandPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateAgencyCommandAudit(AC_PRESETS.elite_mcc_in);\n"
                + "const r2 = evaluateAgencyCommandAudit(AC_PRESETS.churn_risk_agency_us);\n"
                + "const r3 = evaluateAgencyCommandAudit(AC_PRESETS.uk_growth_watch);\n"
                + "const csv = buildAgencyCommandCsv(r2);\n"
                + "const md = buildAgencyCommandMarkdown(r1);\n"
                + "const h = buildAgencyCommandPrintHtml(r2, 'Agency');\n"
                + "if (r1.agency_command_score !== 100 || r1.agency_command_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.agency_command_grade !== 'F' || r2.agency_command_score !== 20) throw new Error('Expected Burnout F 20');\n"
                + "if (r3.agency_command_tier !== 'Growing Boutique (Watch)' || r3.agency_command_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataScale Elite Agency MCC')) throw new Error('Missing MD portfolio');\n"
                + "if (!h.includes('6-Pillar Agency Portfolio Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE583_1000TESTS_50PAGES_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE583_1000TESTS_50PAGES_OK", proc.stdout)

    def test_19_sitemap_50_urls_nav_changelog_and_readme_double_milestone_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 50)
        self.assertIn("/agency-command.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("agency-command.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.83", changelog)
        self.assertIn("1,000 / 1,000", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("agency-command.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1000)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 112)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 50)

    def test_20_control_center_app_py_wires_agency_command_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_agency_command_audit",
            "build_agency_command_audit_html",
            "build_agency_command_audit_csv",
            "dl_agency_command_html_",
            "dl_agency_command_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
