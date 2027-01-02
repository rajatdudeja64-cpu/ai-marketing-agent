"""Stage 5.81 (v5.81) tests — Google Ads RSA Ad Fatigue & A/B Experiment Guardrail Auditor (108 OpenAPI Routes, 48 SEO Pages, 960/960 CI Tests)."""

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
    evaluate_google_ads_rsa_experiment_audit,
    init_db,
    run_workspace_rsa_experiment_audit,
    update_workspace_settings,
)
from utils.exports import build_rsa_experiment_audit_csv, build_rsa_experiment_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage581RsaExperiment108Routes960Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage581.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "re-ws", currency: str = "GBP", budget: float = 4256.0) -> str:
        ensure_workspace(
            name="LondonCreative UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonCreative UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_high_velocity_creative_lab_scores_100_a_plus(self):
        rep = evaluate_google_ads_rsa_experiment_audit(
            rsa_ad_strength="excellent",
            unique_headlines_count=15,
            unique_descriptions_count=4,
            days_since_copy_refresh=21,
            ctr_drop_90d_pct=0.0,
            pinned_positions_count=1,
            ad_rotation_optimized=True,
            ab_experiment_running=True,
            test_clicks_per_variant=480,
            disapproved_ads_count=0,
            excessive_caps_or_policy_risk=False,
            low_rated_assets_replaced_monthly=True,
            active_rsas_per_ad_group=2,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="High-Velocity RSA Lab",
        )
        self.assertEqual(rep["rsa_test_score"], 100)
        self.assertEqual(rep["rsa_test_grade"], "A+")
        self.assertEqual(rep["status_label"], "CREATIVE ENGINE LOCKED")
        self.assertEqual(rep["rsa_testing_tier"], "High-Velocity Creative Lab")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_stale_over_pinned_rsas_score_grade_f_20(self):
        rep = evaluate_google_ads_rsa_experiment_audit(
            rsa_ad_strength="poor",
            unique_headlines_count=4,
            unique_descriptions_count=2,
            days_since_copy_refresh=180,
            ctr_drop_90d_pct=28.0,
            pinned_positions_count=7,
            ad_rotation_optimized=False,
            ab_experiment_running=False,
            test_clicks_per_variant=40,
            disapproved_ads_count=3,
            excessive_caps_or_policy_risk=True,
            low_rated_assets_replaced_monthly=False,
            active_rsas_per_ad_group=4,
            monthly_ad_spend=5500.0,
            currency="USD",
            campaign_name="Stale Pinned US",
        )
        self.assertEqual(rep["rsa_test_grade"], "F")
        self.assertEqual(rep["rsa_test_score"], 20)
        self.assertEqual(rep["rsa_testing_tier"], "Severe Ad Fatigue Bleed")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_copy_drift_watch_tier(self):
        rep = evaluate_google_ads_rsa_experiment_audit(
            rsa_ad_strength="average",
            unique_headlines_count=8,
            unique_descriptions_count=3,
            days_since_copy_refresh=65,
            ctr_drop_90d_pct=10.0,
            pinned_positions_count=3,
            ad_rotation_optimized=True,
            ab_experiment_running=True,
            test_clicks_per_variant=350,
            disapproved_ads_count=1,
            excessive_caps_or_policy_risk=False,
            low_rated_assets_replaced_monthly=True,
            active_rsas_per_ad_group=2,
            monthly_ad_spend=4000.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["rsa_testing_tier"], "Stale Copy Drift (Watch)")
        self.assertEqual(rep["rsa_test_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_rsa_experiment_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_strength_pins_and_spend(self):
        rep = evaluate_google_ads_rsa_experiment_audit(
            currency="LTC",
            rsa_ad_strength="invalid_strength",
            unique_headlines_count=99,
            unique_descriptions_count=99,
            pinned_positions_count=99,
            monthly_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["rsa_ad_strength"], "poor")
        self.assertEqual(rep["summary"]["unique_headlines_count"], 15)
        self.assertEqual(rep["summary"]["unique_descriptions_count"], 4)
        self.assertEqual(rep["summary"]["pinned_positions_count"], 15)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_rsa_experiment_audit(campaign_name="=CMD|' /C calc'!A0")
        csv_doc = build_rsa_experiment_audit_csv(rep)
        self.assertIn("Campaign,Rule Type,RSA Creative Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_rsa_experiment_audit(campaign_name="<script>alert('rsa')</script>Copy")
        html_doc = build_rsa_experiment_audit_html(rep, agency_name="<b>AdLab</b>")
        self.assertNotIn("<script>alert('rsa')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;AdLab&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_rsa_pillars(self):
        rep = evaluate_google_ads_rsa_experiment_audit(campaign_name="BerlinRSA Core", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads RSA Ad Fatigue & A/B Experiment Guardrail Audit — BerlinRSA Core", md)
        self.assertIn("RSA Ad Strength & Asset Diversity Shield", md)
        self.assertIn("Winner Promotion & Low-Asset Pruning Cadence", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("re-cert-ws", currency="INR", budget=273600.0)
        rep = run_workspace_rsa_experiment_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["rsa_test_score"], 100)
        self.assertEqual(rep["rsa_test_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_rsa_experiment_audit("missing-ws-581", db_path=self.db_path)

    def test_11_public_api_107th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "rsa_ad_strength": "excellent",
            "unique_headlines_count": 15,
            "unique_descriptions_count": 4,
            "days_since_copy_refresh": 21,
            "ctr_drop_90d_pct": 0.0,
            "pinned_positions_count": 1,
            "ad_rotation_optimized": True,
            "ab_experiment_running": True,
            "test_clicks_per_variant": 480,
            "disapproved_ads_count": 0,
            "excessive_caps_or_policy_risk": False,
            "low_rated_assets_replaced_monthly": True,
            "active_rsas_per_ad_group": 2,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "960 Tests RSA API",
        }
        r_json = client.post("/tools/rsa-experiment-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.93")
        self.assertEqual(jb["rsa_experiment_audit"]["rsa_test_score"], 100)
        self.assertEqual(jb["rsa_experiment_audit"]["rsa_test_grade"], "A+")

        r_html = client.post("/tools/rsa-experiment-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("960 Tests RSA API", r_html.text)

        r_csv = client.post("/tools/rsa-experiment-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/rsa-experiment-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads RSA Ad Fatigue", r_md.text)

    def test_12_public_api_rsa_experiment_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/rsa-experiment-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_108th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-re-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/rsa-experiment-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.93")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["rsa_experiment_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/rsa-experiment-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/rsa-experiment-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonCreative UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/rsa-experiment-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads RSA Ad Fatigue", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-581/rsa-experiment-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_108th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-re-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage581-960tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/rsa-experiment-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/rsa-experiment-audit",
                json={},
                headers={"X-API-Key": "stage581-960tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_108_routes_and_v5_81(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.93")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.93")
        self.assertGreaterEqual(len(spec["paths"]), 108)
        self.assertIn("/tools/rsa-experiment-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/rsa-experiment-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_960_tests_108_routes_48_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.93")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 108)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 48)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 960)
            self.assertIn("rsa-experiment-audit.html", body["links"]["rsa_experiment_auditor"])

    def test_17_rsa_experiment_html_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "rsa-experiment-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads RSA Ad Fatigue &amp; A/B Experiment Auditor",
            'data-re-preset="fatigued_pinned_us"',
            'data-re-preset="uk_testing_watch"',
            'data-re-preset="high_velocity_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/rsa-experiment-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/rsa-experiment-audit.html",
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

    def test_18_rsa_experiment_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "rsa-experiment-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateRsaExperimentAudit", "buildRsaExperimentCsv", "buildRsaExperimentMarkdown", "buildRsaExperimentPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateRsaExperimentAudit(RE_PRESETS.high_velocity_in);\n"
                + "const r2 = evaluateRsaExperimentAudit(RE_PRESETS.fatigued_pinned_us);\n"
                + "const r3 = evaluateRsaExperimentAudit(RE_PRESETS.uk_testing_watch);\n"
                + "const csv = buildRsaExperimentCsv(r2);\n"
                + "const md = buildRsaExperimentMarkdown(r1);\n"
                + "const h = buildRsaExperimentPrintHtml(r2, 'Agency');\n"
                + "if (r1.rsa_test_score !== 100 || r1.rsa_test_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.rsa_test_grade !== 'F' || r2.rsa_test_score !== 20) throw new Error('Expected Fatigue F 20');\n"
                + "if (r3.rsa_testing_tier !== 'Stale Copy Drift (Watch)' || r3.rsa_test_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('CloudGrowth RSA Lab')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar RSA Creative Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE581_960TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE581_960TESTS_OK", proc.stdout)

    def test_19_sitemap_48_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 48)
        self.assertIn("/rsa-experiment-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("rsa-experiment-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.81", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("rsa-experiment-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 960)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 108)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 48)

    def test_20_control_center_app_py_wires_rsa_experiment_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_rsa_experiment_audit",
            "build_rsa_experiment_audit_html",
            "build_rsa_experiment_audit_csv",
            "dl_rsa_experiment_html_",
            "dl_rsa_experiment_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
