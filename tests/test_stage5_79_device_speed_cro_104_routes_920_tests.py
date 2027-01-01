"""Stage 5.79 (v5.79) tests — Google Ads Mobile vs. Desktop Device & Landing-Page Speed CRO Auditor (104 OpenAPI Routes, 46 SEO Pages, 920/920 CI Tests)."""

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
    evaluate_google_ads_device_speed_audit,
    init_db,
    run_workspace_device_speed_audit,
    update_workspace_settings,
)
from utils.exports import build_device_speed_audit_csv, build_device_speed_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage579DeviceSpeedCro104Routes920Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage579.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "ds-ws", currency: str = "GBP", budget: float = 4256.0) -> str:
        ensure_workspace(
            name="LondonMobile UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonMobile UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_fast_parity_locked_scores_100_a_plus(self):
        rep = evaluate_google_ads_device_speed_audit(
            mobile_lcp_seconds=1.8,
            mobile_page_speed_score=92,
            mobile_cvr_pct=4.4,
            desktop_cvr_pct=5.0,
            tablet_spend_pct=2.0,
            tablet_bid_capped=True,
            device_bid_adjustments_set=True,
            cta_visible_mobile_fold=True,
            form_fields_count=3,
            sticky_call_or_cta_enabled=True,
            click_to_call_tracked=True,
            mobile_friendly_tap_targets=True,
            ga4_device_funnel_tracked=True,
            monthly_cwv_check_active=True,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="Fast Mobile Core",
        )
        self.assertEqual(rep["device_cro_score"], 100)
        self.assertEqual(rep["device_cro_grade"], "A+")
        self.assertEqual(rep["status_label"], "MOBILE CRO & SPEED LOCKED")
        self.assertEqual(rep["device_cro_tier"], "Fast & Parity-Locked")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_slow_mobile_bleed_scores_grade_f_20(self):
        rep = evaluate_google_ads_device_speed_audit(
            mobile_lcp_seconds=5.4,
            mobile_page_speed_score=38,
            mobile_cvr_pct=1.4,
            desktop_cvr_pct=4.8,
            tablet_spend_pct=18.0,
            tablet_bid_capped=False,
            device_bid_adjustments_set=False,
            cta_visible_mobile_fold=False,
            form_fields_count=9,
            sticky_call_or_cta_enabled=False,
            click_to_call_tracked=False,
            mobile_friendly_tap_targets=False,
            ga4_device_funnel_tracked=False,
            monthly_cwv_check_active=False,
            monthly_ad_spend=7000.0,
            currency="USD",
            campaign_name="Slow Mobile US",
        )
        self.assertEqual(rep["device_cro_grade"], "F")
        self.assertEqual(rep["device_cro_score"], 20)
        self.assertEqual(rep["device_cro_tier"], "Severe Mobile Bounce Bleed")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_parity_watch_tier(self):
        rep = evaluate_google_ads_device_speed_audit(
            mobile_lcp_seconds=3.1,
            mobile_page_speed_score=68,
            mobile_cvr_pct=2.8,
            desktop_cvr_pct=4.5,
            tablet_spend_pct=8.0,
            tablet_bid_capped=True,
            device_bid_adjustments_set=False,
            cta_visible_mobile_fold=True,
            form_fields_count=4,
            sticky_call_or_cta_enabled=True,
            click_to_call_tracked=True,
            mobile_friendly_tap_targets=False,
            ga4_device_funnel_tracked=True,
            monthly_cwv_check_active=True,
            monthly_ad_spend=4200.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["device_cro_tier"], "Moderate Mobile Drag (Watch)")
        self.assertEqual(rep["device_cro_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_device_speed_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_lcp_psi_fields_and_spend(self):
        rep = evaluate_google_ads_device_speed_audit(
            currency="ETH",
            mobile_lcp_seconds=99.0,
            mobile_page_speed_score=250,
            tablet_spend_pct=140.0,
            form_fields_count=99,
            monthly_ad_spend=-10.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["mobile_lcp_seconds"], 30.0)
        self.assertEqual(rep["summary"]["mobile_page_speed_score"], 100)
        self.assertEqual(rep["summary"]["tablet_spend_pct"], 100.0)
        self.assertEqual(rep["summary"]["form_fields_count"], 40)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_device_speed_audit(campaign_name="=CMD|' /C calc'!A0")
        csv_doc = build_device_speed_audit_csv(rep)
        self.assertIn("Campaign,Rule Type,Device / CRO Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_device_speed_audit(campaign_name="<script>alert('cro')</script>Mobile")
        html_doc = build_device_speed_audit_html(rep, agency_name="<b>SpeedCo</b>")
        self.assertNotIn("<script>alert('cro')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;SpeedCo&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_cro_pillars(self):
        rep = evaluate_google_ads_device_speed_audit(campaign_name="BerlinMobile Core", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Mobile vs. Desktop Device & Speed CRO Audit — BerlinMobile Core", md)
        self.assertIn("Mobile Core Web Vitals & LCP Speed Shield", md)
        self.assertIn("GA4 Device Reporting & Monthly CWV Checks", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("ds-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_device_speed_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["device_cro_score"], 100)
        self.assertEqual(rep["device_cro_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_device_speed_audit("missing-ws-579", db_path=self.db_path)

    def test_11_public_api_103rd_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "mobile_lcp_seconds": 1.8,
            "mobile_page_speed_score": 92,
            "mobile_cvr_pct": 4.4,
            "desktop_cvr_pct": 5.0,
            "tablet_spend_pct": 2.0,
            "tablet_bid_capped": True,
            "device_bid_adjustments_set": True,
            "cta_visible_mobile_fold": True,
            "form_fields_count": 3,
            "sticky_call_or_cta_enabled": True,
            "click_to_call_tracked": True,
            "mobile_friendly_tap_targets": True,
            "ga4_device_funnel_tracked": True,
            "monthly_cwv_check_active": True,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "920 Tests Mobile API",
        }
        r_json = client.post("/tools/device-speed-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.84")
        self.assertEqual(jb["device_speed_audit"]["device_cro_score"], 100)
        self.assertEqual(jb["device_speed_audit"]["device_cro_grade"], "A+")

        r_html = client.post("/tools/device-speed-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("920 Tests Mobile API", r_html.text)

        r_csv = client.post("/tools/device-speed-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/device-speed-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Mobile vs. Desktop Device", r_md.text)

    def test_12_public_api_device_speed_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/device-speed-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_104th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-ds-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/device-speed-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.84")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["device_speed_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/device-speed-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/device-speed-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonMobile UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/device-speed-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Mobile vs. Desktop Device", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-579/device-speed-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_104th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-ds-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage579-920tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/device-speed-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/device-speed-audit",
                json={},
                headers={"X-API-Key": "stage579-920tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_104_routes_and_v5_79(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.84")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.84")
        self.assertGreaterEqual(len(spec["paths"]), 104)
        self.assertIn("/tools/device-speed-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/device-speed-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_920_tests_104_routes_46_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.84")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 104)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 46)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 920)
            self.assertIn("device-speed-audit.html", body["links"]["device_speed_auditor"])

    def test_17_device_speed_html_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "device-speed-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Mobile vs. Desktop Device &amp; Speed CRO Auditor",
            'data-ds-preset="slow_mobile_bleed_us"',
            'data-ds-preset="uk_parity_watch"',
            'data-ds-preset="fast_parity_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/device-speed-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/device-speed-audit.html",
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

    def test_18_device_speed_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "device-speed-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateDeviceSpeedAudit", "buildDeviceSpeedCsv", "buildDeviceSpeedMarkdown", "buildDeviceSpeedPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateDeviceSpeedAudit(DS_PRESETS.fast_parity_in);\n"
                + "const r2 = evaluateDeviceSpeedAudit(DS_PRESETS.slow_mobile_bleed_us);\n"
                + "const r3 = evaluateDeviceSpeedAudit(DS_PRESETS.uk_parity_watch);\n"
                + "const csv = buildDeviceSpeedCsv(r2);\n"
                + "const md = buildDeviceSpeedMarkdown(r1);\n"
                + "const h = buildDeviceSpeedPrintHtml(r2, 'Agency');\n"
                + "if (r1.device_cro_score !== 100 || r1.device_cro_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.device_cro_grade !== 'F' || r2.device_cro_score !== 20) throw new Error('Expected Bleed F 20');\n"
                + "if (r3.device_cro_tier !== 'Moderate Mobile Drag (Watch)' || r3.device_cro_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('CloudOps Fast Mobile')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Mobile CRO Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE579_920TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE579_920TESTS_OK", proc.stdout)

    def test_19_sitemap_46_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 46)
        self.assertIn("/device-speed-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("device-speed-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.79", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("device-speed-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 920)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 104)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 46)

    def test_20_control_center_app_py_wires_device_speed_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_device_speed_audit",
            "build_device_speed_audit_html",
            "build_device_speed_audit_csv",
            "dl_device_speed_html_",
            "dl_device_speed_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
