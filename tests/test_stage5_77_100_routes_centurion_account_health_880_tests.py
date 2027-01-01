"""Stage 5.77 (v5.77) tests — CENTURION 100 OpenAPI Routes Milestone: Google Ads Account-Wide Master Guardrail & Executive Health Scorecard (44 SEO Pages, 880/880 CI Tests)."""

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
    add_workspace_negative_keywords,
    ensure_workspace,
    evaluate_google_ads_account_health,
    init_db,
    run_workspace_account_health_scorecard,
    update_workspace_settings,
)
from utils.exports import build_account_health_csv, build_account_health_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage577Centurion100RoutesAccountHealth880Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage577.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "ah-ws", currency: str = "GBP", budget: float = 6080.0) -> str:
        ensure_workspace(
            name="ApexBoard UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="ApexBoard UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_boardroom_certified_account_scores_100_a_plus(self):
        rep = evaluate_google_ads_account_health(
            hard_caps_enforced=True,
            paused_default_launches=True,
            monthly_ad_spend=15200.0,
            daily_budget_total=500.0,
            conversion_tracking_verified=True,
            enhanced_conversions_active=True,
            offline_crm_connected=True,
            account_negatives_count=120,
            weekly_search_terms_audit=True,
            broad_match_guarded=True,
            pmax_brand_excluded=True,
            youtube_kids_tv_blocked=True,
            gmc_disapproval_rate_pct=0.5,
            avg_quality_score=8.2,
            landing_page_speed_ok=True,
            ad_assets_complete=True,
            existing_customers_excluded=True,
            consent_mode_v2_verified=True,
            emergency_stop_ready=True,
            currency="USD",
            account_name="Boardroom Certified US",
        )
        self.assertEqual(rep["account_score"], 100)
        self.assertEqual(rep["account_grade"], "A+")
        self.assertEqual(rep["status_label"], "EXECUTIVE GUARDRAILS LOCKED")
        self.assertEqual(rep["executive_risk_tier"], "Boardroom Certified (Low Risk)")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["overspend_ceiling_excess"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_uncapped_exposed_account_scores_grade_f_and_flags_30_4x_excess(self):
        rep = evaluate_google_ads_account_health(
            hard_caps_enforced=False,
            paused_default_launches=False,
            monthly_ad_spend=10000.0,
            daily_budget_total=550.0,
            conversion_tracking_verified=False,
            enhanced_conversions_active=False,
            offline_crm_connected=False,
            account_negatives_count=10,
            weekly_search_terms_audit=False,
            broad_match_guarded=False,
            pmax_brand_excluded=False,
            youtube_kids_tv_blocked=False,
            gmc_disapproval_rate_pct=15.0,
            avg_quality_score=4.5,
            landing_page_speed_ok=False,
            ad_assets_complete=False,
            existing_customers_excluded=False,
            consent_mode_v2_verified=False,
            emergency_stop_ready=False,
            currency="USD",
            account_name="Uncapped Exposure US",
        )
        self.assertEqual(rep["account_grade"], "F")
        self.assertEqual(rep["account_score"], 20)
        self.assertEqual(rep["executive_risk_tier"], "High Spend-Leak Exposure")
        self.assertAlmostEqual(rep["summary"]["projected_30_4x_ceiling"], 16720.0, places=2)
        self.assertAlmostEqual(rep["summary"]["overspend_ceiling_excess"], 6720.0, places=2)
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_partial_governance_watch_tier(self):
        rep = evaluate_google_ads_account_health(
            hard_caps_enforced=True,
            paused_default_launches=False,
            monthly_ad_spend=6000.0,
            daily_budget_total=220.0,
            conversion_tracking_verified=True,
            enhanced_conversions_active=True,
            offline_crm_connected=False,
            account_negatives_count=38,
            weekly_search_terms_audit=True,
            broad_match_guarded=False,
            pmax_brand_excluded=True,
            youtube_kids_tv_blocked=True,
            gmc_disapproval_rate_pct=1.5,
            avg_quality_score=6.2,
            landing_page_speed_ok=True,
            ad_assets_complete=False,
            existing_customers_excluded=True,
            consent_mode_v2_verified=True,
            emergency_stop_ready=True,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["executive_risk_tier"], "Partial Governance (Watch)")
        self.assertGreaterEqual(rep["account_score"], 65)
        self.assertLess(rep["account_score"], 88)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_account_health(monthly_ad_spend=3040.0, daily_budget_total=100.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_qs_gmc_and_spend(self):
        rep = evaluate_google_ads_account_health(
            currency="BTC",
            monthly_ad_spend=-500.0,
            daily_budget_total=-10.0,
            gmc_disapproval_rate_pct=150.0,
            avg_quality_score=14.0,
            account_negatives_count=-5,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)
        self.assertGreaterEqual(rep["summary"]["daily_budget_total"], 1.0)
        self.assertEqual(rep["summary"]["gmc_disapproval_rate_pct"], 100.0)
        self.assertEqual(rep["summary"]["avg_quality_score"], 10.0)
        self.assertEqual(rep["summary"]["account_negatives_count"], 0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_account_health(account_name="=CMD|' /C calc'!A0")
        csv_doc = build_account_health_csv(rep)
        self.assertIn("Account,Rule Type,Executive Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_account_health(account_name="<script>alert('exec')</script>Account")
        html_doc = build_account_health_html(rep, agency_name="<b>ExecCo</b>")
        self.assertNotIn("<script>alert('exec')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;ExecCo&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_executive_pillars(self):
        rep = evaluate_google_ads_account_health(account_name="BerlinExec Core", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Account-Wide Master Guardrail & Executive Health Scorecard — BerlinExec Core", md)
        self.assertIn("Hard Budget Caps & 30.4x Overspend Shield", md)
        self.assertIn("First-Party Audiences, Consent v2 & Kill-Switch", md)

    def test_09_workspace_scorecard_grounds_saved_negatives_budget_and_seal(self):
        ws_id = self._seed_ws("ah-cert-ws", currency="INR", budget=304000.0)
        add_workspace_negative_keywords(
            ws_id,
            [f"exec blocker {i}" for i in range(65)],
            match_type="PHRASE",
            db_path=self.db_path,
        )
        rep = run_workspace_account_health_scorecard(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["saved_workspace_negatives_count"], 65)
        self.assertEqual(rep["account_score"], 100)
        self.assertEqual(rep["account_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_scorecard_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_account_health_scorecard("missing-ws-577", db_path=self.db_path)

    def test_11_public_api_99th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "hard_caps_enforced": True,
            "paused_default_launches": True,
            "monthly_ad_spend": 6080.0,
            "daily_budget_total": 200.0,
            "conversion_tracking_verified": True,
            "enhanced_conversions_active": True,
            "offline_crm_connected": True,
            "account_negatives_count": 90,
            "weekly_search_terms_audit": True,
            "broad_match_guarded": True,
            "pmax_brand_excluded": True,
            "youtube_kids_tv_blocked": True,
            "gmc_disapproval_rate_pct": 0.5,
            "avg_quality_score": 8.0,
            "landing_page_speed_ok": True,
            "ad_assets_complete": True,
            "existing_customers_excluded": True,
            "consent_mode_v2_verified": True,
            "emergency_stop_ready": True,
            "currency": "USD",
            "account_name": "Centurion Certified API",
        }
        r_json = client.post("/tools/account-health-scorecard", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.84")
        self.assertEqual(jb["account_health_scorecard"]["account_score"], 100)
        self.assertEqual(jb["account_health_scorecard"]["account_grade"], "A+")

        r_html = client.post("/tools/account-health-scorecard?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Centurion Certified API", r_html.text)

        r_csv = client.post("/tools/account-health-scorecard?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/account-health-scorecard?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Account-Wide Master Guardrail", r_md.text)

    def test_12_public_api_account_health_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/account-health-scorecard", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_100th_centurion_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-ah-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/account-health-scorecard", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.84")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["account_health_scorecard"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/account-health-scorecard?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/account-health-scorecard?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("ApexBoard UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/account-health-scorecard?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Account-Wide Master Guardrail", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-577/account-health-scorecard", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_100th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-ah-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage577-centurion-100-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/account-health-scorecard", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/account-health-scorecard",
                json={},
                headers={"X-API-Key": "stage577-centurion-100-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_smashes_100_routes_centurion_milestone(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.84")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.84")
        self.assertGreaterEqual(len(spec["paths"]), 100)
        self.assertIn("/tools/account-health-scorecard", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/account-health-scorecard", spec["paths"])

    def test_16_public_metrics_summary_reports_880_tests_100_routes_44_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.84")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 100)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 44)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 880)
            self.assertIn("account-health.html", body["links"]["account_health_scorecard"])

    def test_17_account_health_html_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "account-health.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Account-Wide Master Guardrail &amp; Executive Health Scorecard",
            'data-ah-preset="exposed_agency_us"',
            'data-ah-preset="uk_growth_watch"',
            'data-ah-preset="certified_enterprise_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/account-health-scorecard",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/account-health.html",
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

    def test_18_account_health_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "account-health.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAccountHealth", "buildAccountHealthCsv", "buildAccountHealthMarkdown", "buildAccountHealthPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateAccountHealth(AH_PRESETS.certified_enterprise_in);\n"
                + "const r2 = evaluateAccountHealth(AH_PRESETS.exposed_agency_us);\n"
                + "const r3 = evaluateAccountHealth(AH_PRESETS.uk_growth_watch);\n"
                + "const csv = buildAccountHealthCsv(r2);\n"
                + "const md = buildAccountHealthMarkdown(r1);\n"
                + "const h = buildAccountHealthPrintHtml(r2, 'Agency');\n"
                + "if (r1.account_score !== 100 || r1.account_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.account_grade !== 'F' || r2.account_score !== 20) throw new Error('Expected Exposed F 20');\n"
                + "if (r3.executive_risk_tier !== 'Partial Governance (Watch)') throw new Error('Expected Partial Governance');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('CloudScale India Core')) throw new Error('Missing MD account');\n"
                + "if (!h.includes('6-Pillar Executive Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE577_CENTURION_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE577_CENTURION_OK", proc.stdout)

    def test_19_sitemap_44_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 44)
        self.assertIn("/account-health.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("account-health.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.77", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("account-health.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 880)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 100)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 44)

    def test_20_control_center_app_py_wires_account_health_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_account_health_scorecard",
            "build_account_health_html",
            "build_account_health_csv",
            "dl_account_health_html_",
            "dl_account_health_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
