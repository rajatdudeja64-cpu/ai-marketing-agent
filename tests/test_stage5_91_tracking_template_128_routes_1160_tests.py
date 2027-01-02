"""Stage 5.91 (v5.91) tests — Google Ads Tracking Template, Final-URL Suffix & GA4 Auto-Tagging (GCLID) Auditor (128 OpenAPI Routes, 58 SEO Pages, 1,160/1,160 CI Tests)."""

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
    evaluate_google_ads_tracking_template_audit,
    init_db,
    run_workspace_tracking_template_audit,
    update_workspace_settings,
)
from utils.exports import build_tracking_template_audit_csv, build_tracking_template_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage591TrackingTemplate128Routes1160Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage591.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "trk-ws", currency: str = "GBP", budget: float = 9120.0) -> str:
        ensure_workspace(
            name="Edinburgh Clinics UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="Edinburgh Clinics UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_lossless_parallel_valuetrack_scores_100_a_plus(self):
        rep = evaluate_google_ads_tracking_template_audit(
            tracking_architecture_mode="auto_tag_plus_suffix",
            ga4_unattributed_direct_share_pct=3.5,
            auto_tagging_gclid_enabled=True,
            final_url_suffix_valuetrack_standardized=True,
            parallel_tracking_redirect_clean=True,
            cross_domain_linker_and_checkout_preserved=True,
            manual_utm_override_disabled_in_ga4=True,
            monthly_tracked_ad_spend=3040.0,
            currency="USD",
            property_name="StrataMark Parallel ValueTrack",
        )
        self.assertEqual(rep["tracking_score"], 100)
        self.assertEqual(rep["tracking_grade"], "A+")
        self.assertEqual(rep["status_label"], "100% GCLID & GA4 ATTRIBUTION LOCKED")
        self.assertEqual(rep["tracking_tier"], "Lossless Parallel ValueTrack")
        self.assertEqual(rep["summary"]["estimated_monthly_blind_spend"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_broken_redirect_dark_traffic_scores_grade_f_20(self):
        rep = evaluate_google_ads_tracking_template_audit(
            tracking_architecture_mode="redirect_template_legacy",
            ga4_unattributed_direct_share_pct=36.0,
            auto_tagging_gclid_enabled=False,
            final_url_suffix_valuetrack_standardized=False,
            parallel_tracking_redirect_clean=False,
            cross_domain_linker_and_checkout_preserved=False,
            manual_utm_override_disabled_in_ga4=False,
            monthly_tracked_ad_spend=4560.0,
            currency="USD",
            property_name="Apex SaaS — GA4 & Tracking Template",
        )
        self.assertEqual(rep["tracking_grade"], "F")
        self.assertEqual(rep["tracking_score"], 20)
        self.assertEqual(rep["tracking_tier"], "Broken Tracking & Dark Traffic")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_ga4_watch_tier_scores_66(self):
        rep = evaluate_google_ads_tracking_template_audit(
            tracking_architecture_mode="auto_tag_only",
            ga4_unattributed_direct_share_pct=15.0,
            auto_tagging_gclid_enabled=True,
            final_url_suffix_valuetrack_standardized=False,
            parallel_tracking_redirect_clean=True,
            cross_domain_linker_and_checkout_preserved=False,
            manual_utm_override_disabled_in_ga4=True,
            monthly_tracked_ad_spend=3040.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["tracking_tier"], "Partial Attribution Drift (Watch)")
        self.assertEqual(rep["tracking_score"], 66)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_tracking_template_audit(monthly_tracked_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_tracking_mode_and_ranges(self):
        rep = evaluate_google_ads_tracking_template_audit(
            currency="MATIC",
            tracking_architecture_mode="mystery_pixel",
            ga4_unattributed_direct_share_pct=999.0,
            monthly_tracked_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["tracking_architecture_mode"], "redirect_template_legacy")
        self.assertEqual(rep["summary"]["ga4_unattributed_direct_share_pct"], 100.0)
        self.assertGreaterEqual(rep["summary"]["monthly_tracked_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_tracking_template_audit(property_name="=CMD|' /C calc'!A0")
        csv_doc = build_tracking_template_audit_csv(rep)
        self.assertIn("Property,Rule Type,Tracking Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_tracking_template_audit(property_name="<script>alert('trk')</script>GA4")
        html_doc = build_tracking_template_audit_html(rep, agency_name="<b>TrackOps</b>")
        self.assertNotIn("<script>alert('trk')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;TrackOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_tracking_pillars(self):
        rep = evaluate_google_ads_tracking_template_audit(property_name="Zurich GA4", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Tracking Template, Final-URL Suffix & GA4 Attribution Audit — Zurich GA4", md)
        self.assertIn("Google Ads Auto-Tagging (GCLID) & Tracking Architecture", md)
        self.assertIn("GA4 Auto-Tagging Priority vs. Manual UTM Override Hygiene", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("trk-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_tracking_template_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["tracking_score"], 100)
        self.assertEqual(rep["tracking_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_tracking_template_audit("missing-ws-591", db_path=self.db_path)

    def test_11_public_api_127th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "tracking_architecture_mode": "auto_tag_plus_suffix",
            "ga4_unattributed_direct_share_pct": 3.5,
            "auto_tagging_gclid_enabled": True,
            "final_url_suffix_valuetrack_standardized": True,
            "parallel_tracking_redirect_clean": True,
            "cross_domain_linker_and_checkout_preserved": True,
            "manual_utm_override_disabled_in_ga4": True,
            "monthly_tracked_ad_spend": 3040.0,
            "currency": "USD",
            "property_name": "1160 Tests Tracking API",
        }
        r_json = client.post("/tools/tracking-template-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.94")
        self.assertEqual(jb["tracking_template_audit"]["tracking_score"], 100)
        self.assertEqual(jb["tracking_template_audit"]["tracking_grade"], "A+")

        r_html = client.post("/tools/tracking-template-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1160 Tests Tracking API", r_html.text)

        r_csv = client.post("/tools/tracking-template-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/tracking-template-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Tracking Template, Final-URL Suffix & GA4 Attribution Audit", r_md.text)

    def test_12_public_api_tracking_template_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/tracking-template-auditor", json={"monthly_tracked_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_128th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-trk-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/tracking-template-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.94")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["tracking_template_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/tracking-template-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/tracking-template-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("Edinburgh Clinics UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/tracking-template-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Tracking Template, Final-URL Suffix & GA4 Attribution Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-591/tracking-template-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_128th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-trk-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage591-128routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/tracking-template-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/tracking-template-audit",
                json={},
                headers={"X-API-Key": "stage591-128routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_128_routes_and_v5_91(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.94")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.94")
        self.assertGreaterEqual(len(spec["paths"]), 128)
        self.assertIn("/tools/tracking-template-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/tracking-template-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1160_tests_128_routes_58_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.94")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 128)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 58)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1160)
            self.assertIn("utm-tracking-audit.html", body["links"]["tracking_template_auditor"])

    def test_17_utm_tracking_html_58th_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "utm-tracking-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Tracking Template, Final-URL Suffix &amp; GA4 Auto-Tagging Auditor",
            "58th Free SEO Page",
            "1,160 CI Tests",
            'data-trk-preset="broken_redirect_us"',
            'data-trk-preset="uk_ga4_watch"',
            'data-trk-preset="clean_valuetrack_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/tracking-template-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/utm-tracking-audit.html",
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

    def test_18_utm_tracking_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "utm-tracking-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateTrackingTemplateAudit", "buildTrackingTemplateCsv", "buildTrackingTemplateMarkdown", "buildTrackingTemplatePrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateTrackingTemplateAudit(TRK_PRESETS.clean_valuetrack_in);\n"
                + "const r2 = evaluateTrackingTemplateAudit(TRK_PRESETS.broken_redirect_us);\n"
                + "const r3 = evaluateTrackingTemplateAudit(TRK_PRESETS.uk_ga4_watch);\n"
                + "const csv = buildTrackingTemplateCsv(r2);\n"
                + "const md = buildTrackingTemplateMarkdown(r1);\n"
                + "const h = buildTrackingTemplatePrintHtml(r2, 'Agency');\n"
                + "if (r1.tracking_score !== 100 || r1.tracking_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.tracking_grade !== 'F' || r2.tracking_score !== 20) throw new Error('Expected Broken F 20');\n"
                + "if (r3.tracking_tier !== 'Partial Attribution Drift (Watch)' || r3.tracking_score !== 66) throw new Error('Expected Watch 66');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Parallel ValueTrack')) throw new Error('Missing MD property');\n"
                + "if (!h.includes('6-Pillar Tracking Template Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE591_1160TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE591_1160TESTS_OK", proc.stdout)

    def test_19_sitemap_58_urls_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 58)
        self.assertIn("/utm-tracking-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("utm-tracking-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.91", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("utm-tracking-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1160)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 128)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 58)

    def test_20_control_center_wires_tracking_template_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_tracking_template_audit",
            "build_tracking_template_audit_html",
            "build_tracking_template_audit_csv",
            "dl_tracking_template_html_",
            "dl_tracking_template_csv_",
            "Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        m_dl = re.search(r"\((\d+)\s+Downloads\)", app_src)
        self.assertIsNotNone(m_dl)
        self.assertGreaterEqual(int(m_dl.group(1)), 67)


if __name__ == "__main__":
    unittest.main()
