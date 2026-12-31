"""Stage 5.74 (v5.74) tests — Google Ads Remarketing, Customer Match & Audience Hygiene Guardrail Auditor (94 OpenAPI Routes, 41 SEO Pages, 820/820 CI Tests)."""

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
    evaluate_google_ads_audience_audit,
    init_db,
    run_workspace_audience_audit,
    update_workspace_settings,
)
from utils.exports import build_audience_audit_csv, build_audience_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage574AudienceHygiene94Routes820Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage574.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "aud-ws", currency: str = "GBP", budget: float = 4500.0) -> str:
        ensure_workspace(
            name="FinStack SaaS UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="FinStack SaaS UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_first_party_locked_audience_scores_100_a_plus(self):
        rep = evaluate_google_ads_audience_audit(
            search_audience_mode="observation",
            existing_customers_excluded=True,
            converter_overlap_spend_pct=0.5,
            customer_match_uploaded=True,
            customer_match_list_size=5000,
            customer_match_days_stale=10,
            optimized_targeting_disabled_on_retargeting=True,
            remarketing_window_days=30,
            ga4_audiences_linked=True,
            segmented_funnel_lists_count=6,
            remarketing_freq_cap_per_day=4,
            consent_signals_verified=True,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="First-Party Locked Search",
        )
        self.assertEqual(rep["audience_score"], 100)
        self.assertEqual(rep["audience_grade"], "A+")
        self.assertEqual(rep["audience_hygiene_tier"], "First-Party Locked")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_targeting_lock_and_optimized_targeting_leak_scores_grade_f(self):
        rep = evaluate_google_ads_audience_audit(
            search_audience_mode="targeting",
            existing_customers_excluded=False,
            converter_overlap_spend_pct=25.0,
            customer_match_uploaded=False,
            customer_match_list_size=0,
            customer_match_days_stale=200,
            optimized_targeting_disabled_on_retargeting=False,
            remarketing_window_days=540,
            ga4_audiences_linked=False,
            segmented_funnel_lists_count=1,
            remarketing_freq_cap_per_day=0,
            consent_signals_verified=False,
            monthly_ad_spend=10000.0,
            currency="USD",
            campaign_name="Leaky Retargeting",
        )
        self.assertEqual(rep["audience_grade"], "F")
        self.assertLess(rep["audience_score"], 30)
        self.assertIn("Cold Leak", rep["audience_hygiene_tier"])
        self.assertGreater(rep["summary"]["estimated_monthly_waste"], 4000.0)
        self.assertLessEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_partial_segmentation_moderate_tier(self):
        rep = evaluate_google_ads_audience_audit(
            search_audience_mode="observation",
            existing_customers_excluded=True,
            converter_overlap_spend_pct=4.0,
            customer_match_uploaded=True,
            customer_match_list_size=600,
            customer_match_days_stale=50,
            optimized_targeting_disabled_on_retargeting=False,
            remarketing_window_days=120,
            ga4_audiences_linked=True,
            segmented_funnel_lists_count=2,
            remarketing_freq_cap_per_day=6,
            consent_signals_verified=True,
            monthly_ad_spend=4000.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["audience_hygiene_tier"], "Partial Segmentation")
        self.assertGreaterEqual(rep["audience_score"], 65)
        self.assertLess(rep["audience_score"], 88)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_audience_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_mode_currency_and_window(self):
        rep = evaluate_google_ads_audience_audit(
            search_audience_mode="invalid_mode",
            remarketing_window_days=9999,
            converter_overlap_spend_pct=999.0,
            currency="DOGE",
            monthly_ad_spend=-100.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["search_audience_mode"], "targeting")
        self.assertEqual(rep["summary"]["remarketing_window_days"], 540)
        self.assertEqual(rep["summary"]["converter_overlap_spend_pct"], 80.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_audience_audit(campaign_name="=HYPERLINK(\"http://evil\")")
        csv_doc = build_audience_audit_csv(rep)
        self.assertIn("Campaign,Rule Type,Audience / Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=HYPERLINK", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_audience_audit(campaign_name="<script>alert('aud')</script>RLSA")
        html_doc = build_audience_audit_html(rep, agency_name="<i>Agency</i>")
        self.assertNotIn("<script>alert('aud')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;i&gt;Agency&lt;/i&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_pillars(self):
        rep = evaluate_google_ads_audience_audit(campaign_name="MunichTech RLSA", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Remarketing, Customer Match & Audience Hygiene Audit — MunichTech RLSA", md)
        self.assertIn("Search Observation vs. Targeting Mode Lock", md)
        self.assertIn("Retargeting Frequency Cap & Consent Signals", md)

    def test_09_workspace_audit_grounds_currency_and_budget(self):
        ws_id = self._seed_ws("aud-in-ws", currency="INR", budget=240000.0)
        rep = run_workspace_audience_audit(
            ws_id,
            converter_overlap_spend_pct=0.0,
            db_path=self.db_path,
        )
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["audience_score"], 100)
        self.assertEqual(rep["audience_grade"], "A+")

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_audience_audit("missing-ws-574", db_path=self.db_path)

    def test_11_public_api_93rd_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "search_audience_mode": "observation",
            "existing_customers_excluded": True,
            "converter_overlap_spend_pct": 0.0,
            "customer_match_uploaded": True,
            "customer_match_list_size": 3000,
            "customer_match_days_stale": 10,
            "optimized_targeting_disabled_on_retargeting": True,
            "remarketing_window_days": 30,
            "ga4_audiences_linked": True,
            "segmented_funnel_lists_count": 5,
            "remarketing_freq_cap_per_day": 4,
            "consent_signals_verified": True,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "Locked Audience API",
        }
        r_json = client.post("/tools/audience-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.77")
        self.assertEqual(jb["audience_audit"]["audience_score"], 100)
        self.assertEqual(jb["audience_audit"]["audience_grade"], "A+")

        r_html = client.post("/tools/audience-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Locked Audience API", r_html.text)

        r_csv = client.post("/tools/audience-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/audience-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Remarketing", r_md.text)

    def test_12_public_api_audience_auditor_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/audience-auditor", json={"monthly_ad_spend": -50})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_94th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-aud-ws", currency="EUR", budget=5000.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/audience-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.77")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["audience_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/audience-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/audience-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("FinStack SaaS UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/audience-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Remarketing", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-574/audience-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_94th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-aud-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage574-94routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/audience-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/audience-audit",
                json={},
                headers={"X-API-Key": "stage574-94routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_94_routes_and_v5_74(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.77")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.77")
        self.assertGreaterEqual(len(spec["paths"]), 94)
        self.assertIn("/tools/audience-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/audience-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_820_tests_94_routes_41_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.77")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 94)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 41)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 820)
            self.assertIn("audience-audit.html", body["links"]["audience_hygiene_auditor"])

    def test_17_audience_audit_html_structure_presets_schema_ph_badge_no_dm_spam(self):
        txt = (ROOT / "docs" / "audience-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Remarketing, Customer Match &amp; Audience Hygiene Auditor",
            'data-au-preset="leaky_retargeting_us"',
            'data-au-preset="uk_saas_partial"',
            'data-au-preset="locked_firstparty_in"',
            "https://stratamark-ai-api.onrender.com/tools/audience-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/audience-audit.html",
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

    def test_18_audience_audit_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "audience-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAudienceAudit", "buildAudienceAuditCsv", "buildAudienceAuditMarkdown", "buildAudienceAuditPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateAudienceAudit(AU_PRESETS.locked_firstparty_in);\n"
                + "const r2 = evaluateAudienceAudit(AU_PRESETS.leaky_retargeting_us);\n"
                + "const csv = buildAudienceAuditCsv(r2);\n"
                + "const md = buildAudienceAuditMarkdown(r1);\n"
                + "const h = buildAudienceAuditPrintHtml(r2, 'Agency');\n"
                + "if (r1.audience_score !== 100 || r1.audience_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.audience_grade !== 'F' || !r2.audience_hygiene_tier.includes('Cold Leak')) throw new Error('Expected Cold Leak F');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('PureRoast Direct')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE574_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE574_OK", proc.stdout)

    def test_19_sitemap_41_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 41)
        self.assertIn("/audience-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("audience-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.74", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("audience-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 820)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 94)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 41)

    def test_20_control_center_app_py_wires_audience_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_audience_audit",
            "build_audience_audit_html",
            "build_audience_audit_csv",
            "dl_audience_audit_html_",
            "dl_audience_audit_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
