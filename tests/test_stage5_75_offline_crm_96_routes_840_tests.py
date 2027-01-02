"""Stage 5.75 (v5.75) tests — Google Ads Offline CRM Conversion & Multi-Touch Attribution Guardrail Auditor (96 OpenAPI Routes, 42 SEO Pages, 840/840 CI Tests)."""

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
    evaluate_google_ads_offline_crm_audit,
    init_db,
    run_workspace_offline_crm_audit,
    update_workspace_settings,
)
from utils.exports import build_offline_crm_audit_csv, build_offline_crm_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage575OfflineCrm96Routes840Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage575.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "crm-ws", currency: str = "GBP", budget: float = 5200.0) -> str:
        ensure_workspace(
            name="FinEdge RevOps UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="FinEdge RevOps UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_revenue_locked_loop_scores_100_a_plus(self):
        rep = evaluate_google_ads_offline_crm_audit(
            gclid_capture_rate_pct=96.0,
            wbraid_gbraid_captured=True,
            upload_mode="automated_api",
            upload_latency_days=1,
            closed_won_revenue_values=True,
            sales_cycle_days=45,
            attribution_window_days=60,
            order_id_dedupe_enabled=True,
            optimizing_on_qualified_stage=True,
            spam_junk_lead_pct=5.0,
            enhanced_conversions_for_leads=True,
            consent_mode_v2_verified=True,
            monthly_ad_spend=6080.0,
            currency="USD",
            pipeline_name="Clean RevOps Loop",
        )
        self.assertEqual(rep["attribution_score"], 100)
        self.assertEqual(rep["attribution_grade"], "A+")
        self.assertEqual(rep["attribution_tier"], "Revenue-Locked Loop")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_blind_b2b_lead_count_pipeline_scores_grade_f(self):
        rep = evaluate_google_ads_offline_crm_audit(
            gclid_capture_rate_pct=35.0,
            wbraid_gbraid_captured=False,
            upload_mode="manual_csv",
            upload_latency_days=30,
            closed_won_revenue_values=False,
            sales_cycle_days=75,
            attribution_window_days=30,
            order_id_dedupe_enabled=False,
            optimizing_on_qualified_stage=False,
            spam_junk_lead_pct=40.0,
            enhanced_conversions_for_leads=False,
            consent_mode_v2_verified=False,
            monthly_ad_spend=10000.0,
            currency="USD",
            pipeline_name="Blind B2B Funnel",
        )
        self.assertEqual(rep["attribution_grade"], "F")
        self.assertLess(rep["attribution_score"], 30)
        self.assertEqual(rep["attribution_tier"], "Blind Lead-Count Bidding")
        self.assertGreater(rep["summary"]["estimated_monthly_waste"], 4000.0)
        self.assertLessEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_partial_hubspot_sync_tier(self):
        rep = evaluate_google_ads_offline_crm_audit(
            gclid_capture_rate_pct=78.0,
            wbraid_gbraid_captured=True,
            upload_mode="zapier_daily",
            upload_latency_days=5,
            closed_won_revenue_values=True,
            sales_cycle_days=45,
            attribution_window_days=30,
            order_id_dedupe_enabled=True,
            optimizing_on_qualified_stage=False,
            spam_junk_lead_pct=16.0,
            enhanced_conversions_for_leads=True,
            consent_mode_v2_verified=False,
            monthly_ad_spend=4000.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["attribution_tier"], "Partial CRM Feedback")
        self.assertGreaterEqual(rep["attribution_score"], 65)
        self.assertLess(rep["attribution_score"], 88)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_offline_crm_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_mode_currency_and_window_max_90(self):
        rep = evaluate_google_ads_offline_crm_audit(
            upload_mode="magic_sync",
            attribution_window_days=365,
            gclid_capture_rate_pct=150.0,
            currency="ETH",
            monthly_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["upload_mode"], "manual_csv")
        self.assertEqual(rep["summary"]["attribution_window_days"], 90)
        self.assertEqual(rep["summary"]["gclid_capture_rate_pct"], 100.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_offline_crm_audit(pipeline_name="=CMD|' /C calc'!A0")
        csv_doc = build_offline_crm_audit_csv(rep)
        self.assertIn("Pipeline,Rule Type,Attribution Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_offline_crm_audit(pipeline_name="<script>alert('crm')</script>Pipe")
        html_doc = build_offline_crm_audit_html(rep, agency_name="<i>RevOps</i>")
        self.assertNotIn("<script>alert('crm')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;i&gt;RevOps&lt;/i&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_pillars(self):
        rep = evaluate_google_ads_offline_crm_audit(pipeline_name="BerlinB2B CRM", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Offline CRM Conversion & Attribution Guardrail Audit — BerlinB2B CRM", md)
        self.assertIn("GCLID, WBRAID & GBRAID Click-ID Capture", md)
        self.assertIn("Enhanced Conversions for Leads & Consent v2", md)

    def test_09_workspace_audit_grounds_currency_and_budget(self):
        ws_id = self._seed_ws("crm-in-ws", currency="INR", budget=300000.0)
        rep = run_workspace_offline_crm_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["attribution_score"], 100)
        self.assertEqual(rep["attribution_grade"], "A+")

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_offline_crm_audit("missing-ws-575", db_path=self.db_path)

    def test_11_public_api_95th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "gclid_capture_rate_pct": 95.0,
            "wbraid_gbraid_captured": True,
            "upload_mode": "automated_api",
            "upload_latency_days": 1,
            "closed_won_revenue_values": True,
            "sales_cycle_days": 45,
            "attribution_window_days": 60,
            "order_id_dedupe_enabled": True,
            "optimizing_on_qualified_stage": True,
            "spam_junk_lead_pct": 4.0,
            "enhanced_conversions_for_leads": True,
            "consent_mode_v2_verified": True,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "pipeline_name": "Locked CRM API",
        }
        r_json = client.post("/tools/offline-crm-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.94")
        self.assertEqual(jb["offline_crm_audit"]["attribution_score"], 100)
        self.assertEqual(jb["offline_crm_audit"]["attribution_grade"], "A+")

        r_html = client.post("/tools/offline-crm-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Locked CRM API", r_html.text)

        r_csv = client.post("/tools/offline-crm-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/offline-crm-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Offline CRM", r_md.text)

    def test_12_public_api_offline_crm_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/offline-crm-auditor", json={"monthly_ad_spend": -50})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_96th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-crm-ws", currency="EUR", budget=5500.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/offline-crm-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.94")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["offline_crm_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/offline-crm-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/offline-crm-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("FinEdge RevOps UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/offline-crm-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Offline CRM", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-575/offline-crm-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_96th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-crm-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage575-96routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/offline-crm-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/offline-crm-audit",
                json={},
                headers={"X-API-Key": "stage575-96routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_96_routes_and_v5_75(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.94")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.94")
        self.assertGreaterEqual(len(spec["paths"]), 96)
        self.assertIn("/tools/offline-crm-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/offline-crm-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_840_tests_96_routes_42_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.94")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 96)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 42)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 840)
            self.assertIn("offline-crm-audit.html", body["links"]["offline_crm_auditor"])

    def test_17_offline_crm_html_structure_presets_schema_ph_badge_no_dm_spam(self):
        txt = (ROOT / "docs" / "offline-crm-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Offline CRM Conversion &amp; Attribution Auditor",
            'data-crm-preset="blind_b2b_us"',
            'data-crm-preset="uk_hubspot_partial"',
            'data-crm-preset="locked_revops_in"',
            "https://stratamark-ai-api.onrender.com/tools/offline-crm-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/offline-crm-audit.html",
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

    def test_18_offline_crm_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "offline-crm-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateOfflineCrmAudit", "buildOfflineCrmCsv", "buildOfflineCrmMarkdown", "buildOfflineCrmPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateOfflineCrmAudit(CRM_PRESETS.locked_revops_in);\n"
                + "const r2 = evaluateOfflineCrmAudit(CRM_PRESETS.blind_b2b_us);\n"
                + "const csv = buildOfflineCrmCsv(r2);\n"
                + "const md = buildOfflineCrmMarkdown(r1);\n"
                + "const h = buildOfflineCrmPrintHtml(r2, 'Agency');\n"
                + "if (r1.attribution_score !== 100 || r1.attribution_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.attribution_grade !== 'F' || !r2.attribution_tier.includes('Blind')) throw new Error('Expected Blind F');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('SaaSStack India')) throw new Error('Missing MD pipeline');\n"
                + "if (!h.includes('6-Pillar Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE575_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE575_OK", proc.stdout)

    def test_19_sitemap_42_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 42)
        self.assertIn("/offline-crm-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("offline-crm-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.75", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("offline-crm-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 840)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 96)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 42)

    def test_20_control_center_app_py_wires_offline_crm_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_offline_crm_audit",
            "build_offline_crm_audit_html",
            "build_offline_crm_audit_csv",
            "dl_offline_crm_html_",
            "dl_offline_crm_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
