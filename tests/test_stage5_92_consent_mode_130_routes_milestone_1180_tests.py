"""Stage 5.92 (v5.92) tests — Google Ads Consent Mode v2 & Enhanced Conversions (EEA/UK Compliance) Shield Auditor (130 OpenAPI Routes Milestone, 59 SEO Pages, 1,180/1,180 CI Tests)."""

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
    evaluate_google_ads_consent_mode_audit,
    init_db,
    run_workspace_consent_mode_audit,
    update_workspace_settings,
)
from utils.exports import build_consent_mode_audit_csv, build_consent_mode_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage592ConsentMode130RoutesMilestone1180Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage592.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "cm2-ws", currency: str = "GBP", budget: float = 9120.0) -> str:
        ensure_workspace(
            name="London Clinics UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="London Clinics UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_advanced_consent_v2_scores_100_a_plus(self):
        rep = evaluate_google_ads_consent_mode_audit(
            consent_mode_architecture="advanced_v2_cmp",
            eea_uk_traffic_share_pct=18.0,
            ad_user_data_and_personalization_signals_sent=True,
            google_certified_cmp_tcf_v2_active=True,
            enhanced_conversions_sha256_hashed_enabled=True,
            conversion_modeling_and_url_passthrough_enabled=True,
            default_denied_before_tags_fire_verified=True,
            monthly_google_ads_spend=3040.0,
            currency="USD",
            property_name="StrataMark Advanced Consent v2",
        )
        self.assertEqual(rep["consent_score"], 100)
        self.assertEqual(rep["consent_grade"], "A+")
        self.assertEqual(rep["status_label"], "100% CONSENT MODE V2 & EEA/UK SHIELD LOCKED")
        self.assertEqual(rep["consent_tier"], "Advanced Consent v2 + Enhanced Conversions")
        self.assertEqual(rep["summary"]["estimated_monthly_unmodeled_spend"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_unconsented_eea_uk_freeze_risk_scores_grade_f_20(self):
        rep = evaluate_google_ads_consent_mode_audit(
            consent_mode_architecture="no_consent_mode",
            eea_uk_traffic_share_pct=48.0,
            ad_user_data_and_personalization_signals_sent=False,
            google_certified_cmp_tcf_v2_active=False,
            enhanced_conversions_sha256_hashed_enabled=False,
            conversion_modeling_and_url_passthrough_enabled=False,
            default_denied_before_tags_fire_verified=False,
            monthly_google_ads_spend=4560.0,
            currency="GBP",
            property_name="EuroShop Ltd — EEA/UK Consent & Tagging",
        )
        self.assertEqual(rep["consent_grade"], "F")
        self.assertEqual(rep["consent_score"], 20)
        self.assertEqual(rep["consent_tier"], "EEA/UK Remarketing Freeze Risk")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_basic_cmp_eu_watch_tier_scores_72(self):
        rep = evaluate_google_ads_consent_mode_audit(
            consent_mode_architecture="basic_v2_cmp",
            eea_uk_traffic_share_pct=35.0,
            ad_user_data_and_personalization_signals_sent=True,
            google_certified_cmp_tcf_v2_active=True,
            enhanced_conversions_sha256_hashed_enabled=False,
            conversion_modeling_and_url_passthrough_enabled=False,
            default_denied_before_tags_fire_verified=True,
            monthly_google_ads_spend=3040.0,
            currency="EUR",
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["consent_tier"], "Basic CMP / Partial Signal Drift (Watch)")
        self.assertEqual(rep["consent_score"], 72)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_consent_mode_audit(monthly_google_ads_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_consent_mode_and_ranges(self):
        rep = evaluate_google_ads_consent_mode_audit(
            currency="SOL",
            consent_mode_architecture="unknown_banner",
            eea_uk_traffic_share_pct=250.0,
            monthly_google_ads_spend=-10.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["consent_mode_architecture"], "no_consent_mode")
        self.assertEqual(rep["summary"]["eea_uk_traffic_share_pct"], 100.0)
        self.assertGreaterEqual(rep["summary"]["monthly_google_ads_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_consent_mode_audit(property_name="=CMD|' /C calc'!A0")
        csv_doc = build_consent_mode_audit_csv(rep)
        self.assertIn("Property,Rule Type,Consent Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_consent_mode_audit(property_name="<script>alert('cm2')</script>CMP")
        html_doc = build_consent_mode_audit_html(rep, agency_name="<b>PrivacyOps</b>")
        self.assertNotIn("<script>alert('cm2')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;PrivacyOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_consent_pillars(self):
        rep = evaluate_google_ads_consent_mode_audit(property_name="Dublin E-Com", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Consent Mode v2 & Enhanced Conversions Audit — Dublin E-Com", md)
        self.assertIn("Consent Mode v2 Signals (ad_user_data & ad_personalization)", md)
        self.assertIn("Tag Execution Order (consent default=denied Before Tags Fire)", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("cm2-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_consent_mode_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["consent_score"], 100)
        self.assertEqual(rep["consent_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_consent_mode_audit("missing-ws-592", db_path=self.db_path)

    def test_11_public_api_129th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "consent_mode_architecture": "advanced_v2_cmp",
            "eea_uk_traffic_share_pct": 18.0,
            "ad_user_data_and_personalization_signals_sent": True,
            "google_certified_cmp_tcf_v2_active": True,
            "enhanced_conversions_sha256_hashed_enabled": True,
            "conversion_modeling_and_url_passthrough_enabled": True,
            "default_denied_before_tags_fire_verified": True,
            "monthly_google_ads_spend": 3040.0,
            "currency": "USD",
            "property_name": "130 Routes Consent API",
        }
        r_json = client.post("/tools/consent-mode-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.94")
        self.assertEqual(jb["consent_mode_audit"]["consent_score"], 100)
        self.assertEqual(jb["consent_mode_audit"]["consent_grade"], "A+")

        r_html = client.post("/tools/consent-mode-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("130 Routes Consent API", r_html.text)

        r_csv = client.post("/tools/consent-mode-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/consent-mode-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Consent Mode v2 & Enhanced Conversions Audit", r_md.text)

    def test_12_public_api_consent_mode_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/consent-mode-auditor", json={"monthly_google_ads_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_130th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-cm2-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/consent-mode-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.94")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["consent_mode_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/consent-mode-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/consent-mode-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("London Clinics UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/consent-mode-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Consent Mode v2 & Enhanced Conversions Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-592/consent-mode-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_130th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-cm2-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage592-130routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/consent-mode-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/consent-mode-audit",
                json={},
                headers={"X-API-Key": "stage592-130routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_130_routes_milestone_and_v5_92(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.94")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.94")
        self.assertGreaterEqual(len(spec["paths"]), 130)
        self.assertIn("/tools/consent-mode-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/consent-mode-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1180_tests_130_routes_59_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.94")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 130)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 59)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1180)
            self.assertIn("consent-mode-audit.html", body["links"]["consent_mode_auditor"])

    def test_17_consent_mode_html_59th_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "consent-mode-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Consent Mode v2 &amp; Enhanced Conversions Compliance Auditor",
            "59th Free SEO Page",
            "130 OpenAPI Routes Milestone",
            "1,180 CI Tests",
            'data-cm2-preset="eea_unconsented_uk"',
            'data-cm2-preset="basic_cmp_eu_watch"',
            'data-cm2-preset="advanced_v2_clean_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/consent-mode-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/consent-mode-audit.html",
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

    def test_18_consent_mode_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "consent-mode-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateConsentModeAudit", "buildConsentModeCsv", "buildConsentModeMarkdown", "buildConsentModePrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateConsentModeAudit(CM2_PRESETS.advanced_v2_clean_in);\n"
                + "const r2 = evaluateConsentModeAudit(CM2_PRESETS.eea_unconsented_uk);\n"
                + "const r3 = evaluateConsentModeAudit(CM2_PRESETS.basic_cmp_eu_watch);\n"
                + "const csv = buildConsentModeCsv(r2);\n"
                + "const md = buildConsentModeMarkdown(r1);\n"
                + "const h = buildConsentModePrintHtml(r2, 'Agency');\n"
                + "if (r1.consent_score !== 100 || r1.consent_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.consent_grade !== 'F' || r2.consent_score !== 20) throw new Error('Expected Unconsented F 20');\n"
                + "if (r3.consent_tier !== 'Basic CMP / Partial Signal Drift (Watch)' || r3.consent_score !== 72) throw new Error('Expected Watch 72');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Advanced Consent v2')) throw new Error('Missing MD property');\n"
                + "if (!h.includes('6-Pillar Consent Mode v2 Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE592_130ROUTES_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE592_130ROUTES_OK", proc.stdout)

    def test_19_sitemap_59_urls_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 59)
        self.assertIn("/consent-mode-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("consent-mode-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.92", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("consent-mode-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1180)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 130)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 59)

    def test_20_control_center_wires_consent_mode_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_consent_mode_audit",
            "build_consent_mode_audit_html",
            "build_consent_mode_audit_csv",
            "dl_consent_mode_html_",
            "dl_consent_mode_csv_",
            "Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        m_dl = re.search(r"\((\d+)\s+Downloads\)", app_src)
        self.assertIsNotNone(m_dl)
        self.assertGreaterEqual(int(m_dl.group(1)), 69)


if __name__ == "__main__":
    unittest.main()
