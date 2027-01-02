"""Stage 5.82 (v5.82) tests — Google Ads Seasonality & Peak-Day Budget Surge Guardrail Auditor (110 OpenAPI Routes, 49 SEO Pages, 980/980 CI Tests)."""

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
    evaluate_google_ads_seasonality_surge_audit,
    init_db,
    run_workspace_seasonality_surge_audit,
    update_workspace_settings,
)
from utils.exports import build_seasonality_surge_audit_csv, build_seasonality_surge_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage582SeasonalitySurge110Routes980Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage582.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "ss-ws", currency: str = "GBP", budget: float = 4560.0) -> str:
        ensure_workspace(
            name="LondonRetail UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonRetail UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_peak_ready_surge_shield_scores_100_a_plus(self):
        rep = evaluate_google_ads_seasonality_surge_audit(
            promo_window_type="short_1_to_7d",
            seasonality_adjustment_configured=True,
            expected_cvr_lift_pct=35.0,
            daily_budget_hike_pct=20.0,
            gradual_ramp_days_before=10,
            hard_max_cpc_or_roas_floor=True,
            post_event_rollback_scheduled=True,
            promo_extensions_and_countdowns_ready=True,
            inventory_and_lp_promo_verified=True,
            inventory_buffer_days=30,
            anomaly_hourly_spend_alert_enabled=True,
            emergency_stop_tested=True,
            peak_daily_budget=280.0,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="Peak-Ready BFCM Shield",
        )
        self.assertEqual(rep["seasonality_score"], 100)
        self.assertEqual(rep["seasonality_grade"], "A+")
        self.assertEqual(rep["status_label"], "PEAK SURGE SHIELD LOCKED")
        self.assertEqual(rep["surge_readiness_tier"], "Peak-Ready Surge Shield")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["worst_case_2x_day_spend"], 560.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_uncapped_bfcm_surge_scores_grade_f_20(self):
        rep = evaluate_google_ads_seasonality_surge_audit(
            promo_window_type="short_1_to_7d",
            seasonality_adjustment_configured=False,
            expected_cvr_lift_pct=45.0,
            daily_budget_hike_pct=120.0,
            gradual_ramp_days_before=0,
            hard_max_cpc_or_roas_floor=False,
            post_event_rollback_scheduled=False,
            promo_extensions_and_countdowns_ready=False,
            inventory_and_lp_promo_verified=False,
            inventory_buffer_days=2,
            anomaly_hourly_spend_alert_enabled=False,
            emergency_stop_tested=False,
            peak_daily_budget=650.0,
            monthly_ad_spend=6000.0,
            currency="USD",
            campaign_name="BFCM Uncapped Surge",
        )
        self.assertEqual(rep["seasonality_grade"], "F")
        self.assertEqual(rep["seasonality_score"], 20)
        self.assertEqual(rep["surge_readiness_tier"], "Uncapped Surge Blowup")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)
        self.assertEqual(rep["summary"]["worst_case_2x_day_spend"], 1300.0)

    def test_03_uk_holiday_watch_tier_scores_70(self):
        rep = evaluate_google_ads_seasonality_surge_audit(
            promo_window_type="medium_8_to_14d",
            seasonality_adjustment_configured=True,
            expected_cvr_lift_pct=25.0,
            daily_budget_hike_pct=40.0,
            gradual_ramp_days_before=4,
            hard_max_cpc_or_roas_floor=True,
            post_event_rollback_scheduled=True,
            promo_extensions_and_countdowns_ready=False,
            inventory_and_lp_promo_verified=True,
            inventory_buffer_days=21,
            anomaly_hourly_spend_alert_enabled=True,
            emergency_stop_tested=True,
            peak_daily_budget=280.0,
            monthly_ad_spend=4560.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["surge_readiness_tier"], "Peak Pacing Drift (Watch)")
        self.assertEqual(rep["seasonality_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_seasonality_surge_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_window_ramp_and_spend(self):
        rep = evaluate_google_ads_seasonality_surge_audit(
            currency="DOGE",
            promo_window_type="weird_window",
            expected_cvr_lift_pct=999.0,
            daily_budget_hike_pct=999.0,
            gradual_ramp_days_before=500,
            inventory_buffer_days=999,
            peak_daily_budget=-20.0,
            monthly_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["promo_window_type"], "short_1_to_7d")
        self.assertEqual(rep["summary"]["expected_cvr_lift_pct"], 200.0)
        self.assertEqual(rep["summary"]["daily_budget_hike_pct"], 500.0)
        self.assertEqual(rep["summary"]["gradual_ramp_days_before"], 60)
        self.assertEqual(rep["summary"]["inventory_buffer_days"], 365)
        self.assertGreaterEqual(rep["summary"]["peak_daily_budget"], 10.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_seasonality_surge_audit(campaign_name="=CMD|' /C calc'!A0")
        csv_doc = build_seasonality_surge_audit_csv(rep)
        self.assertIn("Campaign,Rule Type,Seasonality Guardrail Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_seasonality_surge_audit(campaign_name="<script>alert('surge')</script>BFCM")
        html_doc = build_seasonality_surge_audit_html(rep, agency_name="<b>PeakOps</b>")
        self.assertNotIn("<script>alert('surge')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;PeakOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_seasonality_pillars(self):
        rep = evaluate_google_ads_seasonality_surge_audit(campaign_name="BerlinQ4 Core", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Seasonality & Peak-Day Budget Surge Guardrail Audit — BerlinQ4 Core", md)
        self.assertIn("Smart Bidding Seasonality Adjustment Scope", md)
        self.assertIn("Hourly Surge Anomaly Alert & 1-Click Kill Switch", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("ss-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_seasonality_surge_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["seasonality_score"], 100)
        self.assertEqual(rep["seasonality_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_seasonality_surge_audit("missing-ws-582", db_path=self.db_path)

    def test_11_public_api_109th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "promo_window_type": "short_1_to_7d",
            "seasonality_adjustment_configured": True,
            "expected_cvr_lift_pct": 35.0,
            "daily_budget_hike_pct": 20.0,
            "gradual_ramp_days_before": 10,
            "hard_max_cpc_or_roas_floor": True,
            "post_event_rollback_scheduled": True,
            "promo_extensions_and_countdowns_ready": True,
            "inventory_and_lp_promo_verified": True,
            "inventory_buffer_days": 30,
            "anomaly_hourly_spend_alert_enabled": True,
            "emergency_stop_tested": True,
            "peak_daily_budget": 280.0,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "980 Tests Seasonality API",
        }
        r_json = client.post("/tools/seasonality-surge-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.89")
        self.assertEqual(jb["seasonality_surge_audit"]["seasonality_score"], 100)
        self.assertEqual(jb["seasonality_surge_audit"]["seasonality_grade"], "A+")

        r_html = client.post("/tools/seasonality-surge-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("980 Tests Seasonality API", r_html.text)

        r_csv = client.post("/tools/seasonality-surge-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/seasonality-surge-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Seasonality & Peak-Day Budget Surge", r_md.text)

    def test_12_public_api_seasonality_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/seasonality-surge-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_110th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-ss-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/seasonality-surge-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.89")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["seasonality_surge_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/seasonality-surge-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/seasonality-surge-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonRetail UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/seasonality-surge-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Seasonality & Peak-Day Budget Surge", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-582/seasonality-surge-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_110th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-ss-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage582-980tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/seasonality-surge-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/seasonality-surge-audit",
                json={},
                headers={"X-API-Key": "stage582-980tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_110_routes_and_v5_82(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.89")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.89")
        self.assertGreaterEqual(len(spec["paths"]), 110)
        self.assertIn("/tools/seasonality-surge-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/seasonality-surge-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_980_tests_110_routes_49_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.89")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 110)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 49)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 980)
            self.assertIn("seasonality-guard.html", body["links"]["seasonality_surge_auditor"])

    def test_17_seasonality_guard_html_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "seasonality-guard.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Seasonality &amp; Peak-Day Budget Surge Auditor",
            'data-ss-preset="uncapped_surge_us"',
            'data-ss-preset="uk_holiday_watch"',
            'data-ss-preset="locked_peak_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/seasonality-surge-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/seasonality-guard.html",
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

    def test_18_seasonality_guard_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "seasonality-guard.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateSeasonalitySurgeAudit", "buildSeasonalitySurgeCsv", "buildSeasonalitySurgeMarkdown", "buildSeasonalitySurgePrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateSeasonalitySurgeAudit(SS_PRESETS.locked_peak_in);\n"
                + "const r2 = evaluateSeasonalitySurgeAudit(SS_PRESETS.uncapped_surge_us);\n"
                + "const r3 = evaluateSeasonalitySurgeAudit(SS_PRESETS.uk_holiday_watch);\n"
                + "const csv = buildSeasonalitySurgeCsv(r2);\n"
                + "const md = buildSeasonalitySurgeMarkdown(r1);\n"
                + "const h = buildSeasonalitySurgePrintHtml(r2, 'Agency');\n"
                + "if (r1.seasonality_score !== 100 || r1.seasonality_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.seasonality_grade !== 'F' || r2.seasonality_score !== 20) throw new Error('Expected Surge F 20');\n"
                + "if (r3.surge_readiness_tier !== 'Peak Pacing Drift (Watch)' || r3.seasonality_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('Diwali Festive Surge Shield')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Seasonality Surge Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE582_980TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE582_980TESTS_OK", proc.stdout)

    def test_19_sitemap_49_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 49)
        self.assertIn("/seasonality-guard.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("seasonality-guard.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.82", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("seasonality-guard.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 980)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 110)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 49)

    def test_20_control_center_app_py_wires_seasonality_surge_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_seasonality_surge_audit",
            "build_seasonality_surge_audit_html",
            "build_seasonality_surge_audit_csv",
            "dl_seasonality_surge_html_",
            "dl_seasonality_surge_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
