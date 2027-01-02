"""Stage 5.85 (v5.85) tests — Google Ads Lead-Form CRO & Spam-Lead Shield Auditor (116 OpenAPI Routes, 52 SEO Pages, 1,040/1,040 CI Tests)."""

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
    evaluate_google_ads_lead_form_cro_audit,
    init_db,
    run_workspace_lead_form_cro_audit,
    update_workspace_settings,
)
from utils.exports import build_lead_form_cro_audit_csv, build_lead_form_cro_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage585LeadFormCro116Routes1040Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage585.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "lfc-ws", currency: str = "GBP", budget: float = 3648.0) -> str:
        ensure_workspace(
            name="LondonClinic UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonClinic UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_high_cvr_spam_free_lead_engine_scores_100_a_plus(self):
        rep = evaluate_google_ads_lead_form_cro_audit(
            form_fields_count=4,
            spam_protection_mode="honeypot_turnstile",
            junk_spam_lead_rate_pct=2.0,
            speed_to_lead_minutes=2.0,
            above_fold_cta_and_trust_proof=True,
            work_email_or_phone_validation=True,
            dedicated_thank_you_conversion_tag=True,
            mobile_autofill_and_thumb_cta=True,
            multi_step_micro_commitment=True,
            crm_instant_autoresponder_sms=True,
            qualified_lead_crm_sync=True,
            privacy_consent_banner_clean=True,
            monthly_ad_spend=6080.0,
            currency="USD",
            landing_page_name="Verified SaaS Demo Funnel",
        )
        self.assertEqual(rep["lead_cro_score"], 100)
        self.assertEqual(rep["lead_cro_grade"], "A+")
        self.assertEqual(rep["status_label"], "SPAM-FREE CRO ENGINE LOCKED")
        self.assertEqual(rep["lead_cro_tier"], "High-CVR Verified Lead Engine")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_high_friction_spam_magnet_scores_grade_f_20(self):
        rep = evaluate_google_ads_lead_form_cro_audit(
            form_fields_count=11,
            spam_protection_mode="none",
            junk_spam_lead_rate_pct=38.0,
            speed_to_lead_minutes=180.0,
            above_fold_cta_and_trust_proof=False,
            work_email_or_phone_validation=False,
            dedicated_thank_you_conversion_tag=False,
            mobile_autofill_and_thumb_cta=False,
            multi_step_micro_commitment=False,
            crm_instant_autoresponder_sms=False,
            qualified_lead_crm_sync=False,
            privacy_consent_banner_clean=False,
            monthly_ad_spend=5000.0,
            currency="USD",
            landing_page_name="High-Friction B2B Lead Form",
        )
        self.assertEqual(rep["lead_cro_grade"], "F")
        self.assertEqual(rep["lead_cro_score"], 20)
        self.assertEqual(rep["lead_cro_tier"], "High-Friction Spam Magnet")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_service_form_watch_tier_scores_70(self):
        rep = evaluate_google_ads_lead_form_cro_audit(
            form_fields_count=7,
            spam_protection_mode="basic_captcha",
            junk_spam_lead_rate_pct=14.0,
            speed_to_lead_minutes=20.0,
            above_fold_cta_and_trust_proof=True,
            work_email_or_phone_validation=True,
            dedicated_thank_you_conversion_tag=False,
            mobile_autofill_and_thumb_cta=True,
            multi_step_micro_commitment=True,
            crm_instant_autoresponder_sms=True,
            qualified_lead_crm_sync=True,
            privacy_consent_banner_clean=True,
            monthly_ad_spend=3648.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["lead_cro_tier"], "Form Friction Drift (Watch)")
        self.assertEqual(rep["lead_cro_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_lead_form_cro_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_spam_mode_fields_and_spend(self):
        rep = evaluate_google_ads_lead_form_cro_audit(
            currency="XRP",
            spam_protection_mode="magic_wall",
            form_fields_count=99,
            junk_spam_lead_rate_pct=999.0,
            speed_to_lead_minutes=99999.0,
            monthly_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["spam_protection_mode"], "none")
        self.assertEqual(rep["summary"]["form_fields_count"], 30)
        self.assertEqual(rep["summary"]["junk_spam_lead_rate_pct"], 100.0)
        self.assertEqual(rep["summary"]["speed_to_lead_minutes"], 10080.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_lead_form_cro_audit(landing_page_name="=CMD|' /C calc'!A0")
        csv_doc = build_lead_form_cro_audit_csv(rep)
        self.assertIn("Landing Page,Rule Type,Lead CRO Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_lead_form_cro_audit(landing_page_name="<script>alert('cro')</script>Form")
        html_doc = build_lead_form_cro_audit_html(rep, agency_name="<b>LeadLab</b>")
        self.assertNotIn("<script>alert('cro')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;LeadLab&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_lead_cro_pillars(self):
        rep = evaluate_google_ads_lead_form_cro_audit(landing_page_name="BerlinB2B Form", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Lead-Form CRO & Spam-Lead Shield Audit — BerlinB2B Form", md)
        self.assertIn("Form-Field Friction & Mobile Thumb-Zone UX", md)
        self.assertIn("Qualified Lead CRM Sync & Privacy Consent Trust", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("lfc-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_lead_form_cro_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["lead_cro_score"], 100)
        self.assertEqual(rep["lead_cro_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_lead_form_cro_audit("missing-ws-585", db_path=self.db_path)

    def test_11_public_api_115th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "form_fields_count": 4,
            "spam_protection_mode": "honeypot_turnstile",
            "junk_spam_lead_rate_pct": 2.0,
            "speed_to_lead_minutes": 2.0,
            "above_fold_cta_and_trust_proof": True,
            "work_email_or_phone_validation": True,
            "dedicated_thank_you_conversion_tag": True,
            "mobile_autofill_and_thumb_cta": True,
            "multi_step_micro_commitment": True,
            "crm_instant_autoresponder_sms": True,
            "qualified_lead_crm_sync": True,
            "privacy_consent_banner_clean": True,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "landing_page_name": "1040 Tests Lead CRO API",
        }
        r_json = client.post("/tools/lead-form-cro-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.88")
        self.assertEqual(jb["lead_form_cro_audit"]["lead_cro_score"], 100)
        self.assertEqual(jb["lead_form_cro_audit"]["lead_cro_grade"], "A+")

        r_html = client.post("/tools/lead-form-cro-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1040 Tests Lead CRO API", r_html.text)

        r_csv = client.post("/tools/lead-form-cro-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/lead-form-cro-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Lead-Form CRO & Spam-Lead Shield Audit", r_md.text)

    def test_12_public_api_lead_form_cro_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/lead-form-cro-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_116th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-lfc-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/lead-form-cro-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.88")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["lead_form_cro_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/lead-form-cro-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/lead-form-cro-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonClinic UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/lead-form-cro-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Lead-Form CRO & Spam-Lead Shield Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-585/lead-form-cro-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_116th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-lfc-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage585-1040tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/lead-form-cro-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/lead-form-cro-audit",
                json={},
                headers={"X-API-Key": "stage585-1040tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_116_routes_and_v5_85(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.88")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.88")
        self.assertGreaterEqual(len(spec["paths"]), 116)
        self.assertIn("/tools/lead-form-cro-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/lead-form-cro-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1040_tests_116_routes_52_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.88")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 116)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 52)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1040)
            self.assertIn("lead-form-cro-audit.html", body["links"]["lead_form_cro_auditor"])

    def test_17_lead_form_cro_html_52nd_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "lead-form-cro-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Lead-Form CRO &amp; Spam-Lead Shield Auditor",
            "52nd Free SEO Page",
            "1,040 CI Tests",
            'data-lfc-preset="leaky_spam_form_us"',
            'data-lfc-preset="uk_service_watch"',
            'data-lfc-preset="high_cvr_shield_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/lead-form-cro-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/lead-form-cro-audit.html",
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

    def test_18_lead_form_cro_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "lead-form-cro-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateLeadFormCroAudit", "buildLeadFormCroCsv", "buildLeadFormCroMarkdown", "buildLeadFormCroPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateLeadFormCroAudit(LFC_PRESETS.high_cvr_shield_in);\n"
                + "const r2 = evaluateLeadFormCroAudit(LFC_PRESETS.leaky_spam_form_us);\n"
                + "const r3 = evaluateLeadFormCroAudit(LFC_PRESETS.uk_service_watch);\n"
                + "const csv = buildLeadFormCroCsv(r2);\n"
                + "const md = buildLeadFormCroMarkdown(r1);\n"
                + "const h = buildLeadFormCroPrintHtml(r2, 'Agency');\n"
                + "if (r1.lead_cro_score !== 100 || r1.lead_cro_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.lead_cro_grade !== 'F' || r2.lead_cro_score !== 20) throw new Error('Expected Spam F 20');\n"
                + "if (r3.lead_cro_tier !== 'Form Friction Drift (Watch)' || r3.lead_cro_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('Verified SaaS Demo Funnel')) throw new Error('Missing MD page');\n"
                + "if (!h.includes('6-Pillar Lead-Form CRO Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE585_1040TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE585_1040TESTS_OK", proc.stdout)

    def test_19_sitemap_52_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 52)
        self.assertIn("/lead-form-cro-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("lead-form-cro-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.85", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("lead-form-cro-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1040)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 116)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 52)

    def test_20_control_center_app_py_wires_lead_form_cro_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_lead_form_cro_audit",
            "build_lead_form_cro_audit_html",
            "build_lead_form_cro_audit_csv",
            "dl_lead_form_cro_html_",
            "dl_lead_form_cro_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
