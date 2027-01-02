"""Stage 5.80 (v5.80) tests — Google Ads Call-Only & Local Service Lead Guardrail Auditor (106 OpenAPI Routes, 47 SEO Pages, 940/940 CI Tests)."""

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
    evaluate_google_ads_local_call_audit,
    init_db,
    run_workspace_local_call_audit,
    update_workspace_settings,
)
from utils.exports import build_local_call_audit_csv, build_local_call_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage580LocalCallLeads106Routes940Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage580.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "lc-ws", currency: str = "GBP", budget: float = 3648.0) -> str:
        ensure_workspace(
            name="LondonPhysio UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonPhysio UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_qualified_local_call_engine_scores_100_a_plus(self):
        rep = evaluate_google_ads_local_call_audit(
            call_ads_business_hours_only=True,
            after_hours_missed_call_pct=2.0,
            call_duration_threshold_sec=90,
            call_recording_or_tracking_active=True,
            presence_only_geo_locked=True,
            service_radius_miles=12.0,
            out_of_area_call_pct=2.0,
            gbp_linked_verified=True,
            review_rating_stars=4.9,
            location_assets_active=True,
            local_negatives_count=95,
            competitor_and_job_terms_blocked=True,
            missed_call_sms_back_active=True,
            front_desk_answer_rate_pct=94.0,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="Qualified Local Core",
        )
        self.assertEqual(rep["local_call_score"], 100)
        self.assertEqual(rep["local_call_grade"], "A+")
        self.assertEqual(rep["status_label"], "LOCAL CALL ENGINE LOCKED")
        self.assertEqual(rep["local_call_tier"], "Qualified Local Call Engine")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_after_hours_call_bleed_scores_grade_f_20(self):
        rep = evaluate_google_ads_local_call_audit(
            call_ads_business_hours_only=False,
            after_hours_missed_call_pct=32.0,
            call_duration_threshold_sec=10,
            call_recording_or_tracking_active=False,
            presence_only_geo_locked=False,
            service_radius_miles=60.0,
            out_of_area_call_pct=28.0,
            gbp_linked_verified=False,
            review_rating_stars=3.8,
            location_assets_active=False,
            local_negatives_count=8,
            competitor_and_job_terms_blocked=False,
            missed_call_sms_back_active=False,
            front_desk_answer_rate_pct=52.0,
            monthly_ad_spend=4500.0,
            currency="USD",
            campaign_name="After-Hours Bleed US",
        )
        self.assertEqual(rep["local_call_grade"], "F")
        self.assertEqual(rep["local_call_score"], 20)
        self.assertEqual(rep["local_call_tier"], "Unqualified Call Bleed")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_clinic_leaky_funnel_watch_tier(self):
        rep = evaluate_google_ads_local_call_audit(
            call_ads_business_hours_only=True,
            after_hours_missed_call_pct=10.0,
            call_duration_threshold_sec=45,
            call_recording_or_tracking_active=True,
            presence_only_geo_locked=True,
            service_radius_miles=20.0,
            out_of_area_call_pct=10.0,
            gbp_linked_verified=True,
            review_rating_stars=4.6,
            location_assets_active=True,
            local_negatives_count=35,
            competitor_and_job_terms_blocked=False,
            missed_call_sms_back_active=True,
            front_desk_answer_rate_pct=88.0,
            monthly_ad_spend=3200.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["local_call_tier"], "Leaky Call Funnel (Watch)")
        self.assertEqual(rep["local_call_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_local_call_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_stars_radius_and_spend(self):
        rep = evaluate_google_ads_local_call_audit(
            currency="XRP",
            after_hours_missed_call_pct=200.0,
            call_duration_threshold_sec=9999,
            service_radius_miles=999.0,
            review_rating_stars=9.0,
            monthly_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["after_hours_missed_call_pct"], 100.0)
        self.assertEqual(rep["summary"]["call_duration_threshold_sec"], 600)
        self.assertEqual(rep["summary"]["service_radius_miles"], 500.0)
        self.assertEqual(rep["summary"]["review_rating_stars"], 5.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_local_call_audit(campaign_name="=CMD|' /C calc'!A0")
        csv_doc = build_local_call_audit_csv(rep)
        self.assertIn("Campaign,Rule Type,Local Call Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_local_call_audit(campaign_name="<script>alert('loc')</script>Dental")
        html_doc = build_local_call_audit_html(rep, agency_name="<b>LocalCo</b>")
        self.assertNotIn("<script>alert('loc')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;LocalCo&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_local_call_pillars(self):
        rep = evaluate_google_ads_local_call_audit(campaign_name="BerlinClinic Call", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Call-Only & Local Service Lead Guardrail Audit — BerlinClinic Call", md)
        self.assertIn("Business-Hours Call Ad Scheduling Shield", md)
        self.assertIn("Speed-to-Answer & Missed-Call SMS Hygiene", md)

    def test_09_workspace_audit_grounds_saved_negatives_currency_and_seal(self):
        ws_id = self._seed_ws("lc-cert-ws", currency="INR", budget=243200.0)
        add_workspace_negative_keywords(
            ws_id,
            [f"local blocker {i}" for i in range(55)],
            match_type="PHRASE",
            db_path=self.db_path,
        )
        rep = run_workspace_local_call_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["saved_workspace_negatives_count"], 55)
        self.assertEqual(rep["local_call_score"], 100)
        self.assertEqual(rep["local_call_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_local_call_audit("missing-ws-580", db_path=self.db_path)

    def test_11_public_api_105th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "call_ads_business_hours_only": True,
            "after_hours_missed_call_pct": 2.0,
            "call_duration_threshold_sec": 90,
            "call_recording_or_tracking_active": True,
            "presence_only_geo_locked": True,
            "service_radius_miles": 12.0,
            "out_of_area_call_pct": 2.0,
            "gbp_linked_verified": True,
            "review_rating_stars": 4.9,
            "location_assets_active": True,
            "local_negatives_count": 85,
            "competitor_and_job_terms_blocked": True,
            "missed_call_sms_back_active": True,
            "front_desk_answer_rate_pct": 94.0,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "940 Tests Local API",
        }
        r_json = client.post("/tools/local-call-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.91")
        self.assertEqual(jb["local_call_audit"]["local_call_score"], 100)
        self.assertEqual(jb["local_call_audit"]["local_call_grade"], "A+")

        r_html = client.post("/tools/local-call-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("940 Tests Local API", r_html.text)

        r_csv = client.post("/tools/local-call-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/local-call-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Call-Only & Local Service", r_md.text)

    def test_12_public_api_local_call_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/local-call-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_106th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-lc-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/local-call-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.91")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["local_call_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/local-call-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/local-call-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonPhysio UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/local-call-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Call-Only & Local Service", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-580/local-call-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_106th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-lc-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage580-940tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/local-call-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/local-call-audit",
                json={},
                headers={"X-API-Key": "stage580-940tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_106_routes_and_v5_80(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.91")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.91")
        self.assertGreaterEqual(len(spec["paths"]), 106)
        self.assertIn("/tools/local-call-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/local-call-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_940_tests_106_routes_47_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.91")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 106)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 47)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 940)
            self.assertIn("local-call-audit.html", body["links"]["local_call_auditor"])

    def test_17_local_call_html_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "local-call-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Call-Only &amp; Local Service Lead Auditor",
            'data-lc-preset="missed_call_bleed_us"',
            'data-lc-preset="uk_clinic_watch"',
            'data-lc-preset="locked_local_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/local-call-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/local-call-audit.html",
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

    def test_18_local_call_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "local-call-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateLocalCallAudit", "buildLocalCallCsv", "buildLocalCallMarkdown", "buildLocalCallPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateLocalCallAudit(LC_PRESETS.locked_local_in);\n"
                + "const r2 = evaluateLocalCallAudit(LC_PRESETS.missed_call_bleed_us);\n"
                + "const r3 = evaluateLocalCallAudit(LC_PRESETS.uk_clinic_watch);\n"
                + "const csv = buildLocalCallCsv(r2);\n"
                + "const md = buildLocalCallMarkdown(r1);\n"
                + "const h = buildLocalCallPrintHtml(r2, 'Agency');\n"
                + "if (r1.local_call_score !== 100 || r1.local_call_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.local_call_grade !== 'F' || r2.local_call_score !== 20) throw new Error('Expected Bleed F 20');\n"
                + "if (r3.local_call_tier !== 'Leaky Call Funnel (Watch)' || r3.local_call_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('DelhiSmile Call Core')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Local Call Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE580_940TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE580_940TESTS_OK", proc.stdout)

    def test_19_sitemap_47_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 47)
        self.assertIn("/local-call-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("local-call-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.80", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("local-call-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 940)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 106)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 47)

    def test_20_control_center_app_py_wires_local_call_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_local_call_audit",
            "build_local_call_audit_html",
            "build_local_call_audit_csv",
            "dl_local_call_html_",
            "dl_local_call_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
