"""Stage 5.72 (v5.72) tests — 90 OpenAPI Routes Milestone: Google Ads Shopping Feed & Merchant Center Disapproval Auditor (780/780 CI Tests)."""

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
    evaluate_google_ads_shopping_feed,
    init_db,
    run_workspace_shopping_feed_audit,
    update_workspace_settings,
)
from utils.exports import build_shopping_feed_csv, build_shopping_feed_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage572ShoppingFeed90Routes780Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage572.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "gmc-ws", currency: str = "GBP", budget: float = 4200.0) -> str:
        ensure_workspace(
            name="ThamesHome Store UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="ThamesHome Store UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_clean_merchant_center_scores_100_a_plus_low_risk(self):
        rep = evaluate_google_ads_shopping_feed(
            total_skus=300,
            disapproved_skus=0,
            missing_gtin_pct=2.0,
            unoptimized_titles_pct=10.0,
            zero_click_zombie_skus_pct=8.0,
            price_mismatch_warnings=0,
            custom_labels_configured=True,
            shipping_tax_configured=True,
            out_of_stock_clicks_pct=0.5,
            negative_keywords_active=True,
            account_negatives_count=120,
            feed_sync_frequency="realtime_api",
            monthly_ad_spend=5000.0,
            currency="USD",
            store_name="Clean GMC Direct",
        )
        self.assertEqual(rep["feed_score"], 100)
        self.assertEqual(rep["feed_grade"], "A+")
        self.assertEqual(rep["suspension_risk_level"], "Low")
        self.assertEqual(rep["summary"]["disapproval_rate_pct"], 0.0)
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_critical_disapproved_feed_triggers_high_suspension_risk(self):
        rep = evaluate_google_ads_shopping_feed(
            total_skus=400,
            disapproved_skus=80,
            missing_gtin_pct=45.0,
            unoptimized_titles_pct=60.0,
            zero_click_zombie_skus_pct=50.0,
            price_mismatch_warnings=22,
            custom_labels_configured=False,
            shipping_tax_configured=False,
            out_of_stock_clicks_pct=18.0,
            negative_keywords_active=False,
            account_negatives_count=0,
            feed_sync_frequency="manual",
            monthly_ad_spend=10000.0,
            currency="USD",
            store_name="Broken D2C Feed",
        )
        self.assertEqual(rep["feed_grade"], "F")
        self.assertLess(rep["feed_score"], 45)
        self.assertIn("High", rep["suspension_risk_level"])
        self.assertEqual(rep["summary"]["disapproval_rate_pct"], 20.0)
        self.assertEqual(rep["summary"]["active_eligible_skus"], 320)
        self.assertGreater(rep["summary"]["estimated_monthly_waste"], 2500.0)
        self.assertLessEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_moderate_gmc_warnings_elevated_risk(self):
        rep = evaluate_google_ads_shopping_feed(
            total_skus=500,
            disapproved_skus=10,
            missing_gtin_pct=12.0,
            unoptimized_titles_pct=25.0,
            zero_click_zombie_skus_pct=25.0,
            price_mismatch_warnings=2,
            custom_labels_configured=True,
            shipping_tax_configured=True,
            out_of_stock_clicks_pct=3.0,
            negative_keywords_active=True,
            account_negatives_count=30,
            feed_sync_frequency="daily",
            monthly_ad_spend=4000.0,
            currency="GBP",
        )
        self.assertEqual(rep["suspension_risk_level"], "Elevated")
        self.assertEqual(rep["symbol"], "£")
        self.assertGreaterEqual(rep["feed_score"], 60)
        self.assertLess(rep["feed_score"], 95)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_shopping_feed(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_disapproved_above_total_and_invalid_sync_freq(self):
        rep = evaluate_google_ads_shopping_feed(
            total_skus=50,
            disapproved_skus=999,
            feed_sync_frequency="invalid_mode",
            currency="BTC",
            monthly_ad_spend=-500.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["disapproved_skus"], 50)
        self.assertEqual(rep["summary"]["active_eligible_skus"], 0)
        self.assertEqual(rep["summary"]["feed_sync_frequency"], "manual")
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_shopping_feed(store_name="=cmd|' /C calc'!A0")
        csv_doc = build_shopping_feed_csv(rep)
        self.assertIn("Merchant Store,Rule Type,Feed Attribute,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=cmd", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_shopping_feed(store_name="<script>alert('gmc')</script>Store")
        html_doc = build_shopping_feed_html(rep, agency_name="<b>Agency</b>")
        self.assertNotIn("<script>alert('gmc')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;Agency&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_pillars(self):
        rep = evaluate_google_ads_shopping_feed(store_name="NordicGear EU", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Shopping Feed & Merchant Center Guardrail Audit — NordicGear EU", md)
        self.assertIn("GMC Disapproval & Catalog Eligibility", md)
        self.assertIn("Shopping Query Negative Keyword Shield", md)

    def test_09_workspace_audit_grounds_currency_budget_and_saved_negatives(self):
        ws_id = self._seed_ws("gmc-negs-ws", currency="INR", budget=250000.0)
        add_workspace_negative_keywords(
            ws_id,
            [f"free term {i}" for i in range(55)],
            match_type="PHRASE",
            db_path=self.db_path,
        )
        rep = run_workspace_shopping_feed_audit(
            ws_id,
            disapproved_skus=0,
            missing_gtin_pct=1.0,
            unoptimized_titles_pct=5.0,
            zero_click_zombie_skus_pct=5.0,
            price_mismatch_warnings=0,
            out_of_stock_clicks_pct=0.0,
            feed_sync_frequency="realtime_api",
            db_path=self.db_path,
        )
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["saved_workspace_negatives_count"], 55)
        self.assertEqual(rep["feed_score"], 100)
        self.assertEqual(rep["feed_grade"], "A+")

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_shopping_feed_audit("does-not-exist-572", db_path=self.db_path)

    def test_11_public_api_89th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "total_skus": 200,
            "disapproved_skus": 0,
            "missing_gtin_pct": 1.0,
            "unoptimized_titles_pct": 5.0,
            "zero_click_zombie_skus_pct": 10.0,
            "price_mismatch_warnings": 0,
            "custom_labels_configured": True,
            "shipping_tax_configured": True,
            "out_of_stock_clicks_pct": 0.5,
            "negative_keywords_active": True,
            "account_negatives_count": 100,
            "feed_sync_frequency": "realtime_api",
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "store_name": "Locked GMC API Store",
        }
        r_json = client.post("/tools/shopping-feed-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.84")
        self.assertEqual(jb["shopping_feed_audit"]["feed_score"], 100)
        self.assertEqual(jb["shopping_feed_audit"]["feed_grade"], "A+")

        r_html = client.post("/tools/shopping-feed-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Locked GMC API Store", r_html.text)

        r_csv = client.post("/tools/shopping-feed-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/shopping-feed-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Shopping Feed", r_md.text)

    def test_12_public_api_shopping_feed_rejects_invalid_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/shopping-feed-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_90th_route_milestone_all_formats_and_404(self):
        ws_id = self._seed_ws("api-gmc-ws", currency="EUR", budget=5000.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/shopping-feed-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.84")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["shopping_feed_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/shopping-feed-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/shopping-feed-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("ThamesHome Store UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/shopping-feed-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Shopping Feed", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-572/shopping-feed-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_90th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-gmc-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage572-90routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/shopping-feed-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/shopping-feed-audit",
                json={},
                headers={"X-API-Key": "stage572-90routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_smashes_90_routes_milestone_and_v5_72(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.84")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.84")
        self.assertGreaterEqual(len(spec["paths"]), 90)
        self.assertIn("/tools/shopping-feed-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/shopping-feed-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_780_tests_90_routes_39_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.84")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 90)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 39)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 780)
            self.assertIn("shopping-audit.html", body["links"]["shopping_feed_auditor"])

    def test_17_shopping_audit_html_structure_presets_schema_ph_badge_no_dm_spam(self):
        txt = (ROOT / "docs" / "shopping-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Shopping Feed &amp; Merchant Center Disapproval Auditor",
            'data-sf-preset="disapproved_dtc"',
            'data-sf-preset="uk_shopify_feed"',
            'data-sf-preset="locked_merchant_in"',
            "https://stratamark-ai-api.onrender.com/tools/shopping-feed-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/shopping-audit.html",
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

    def test_18_shopping_audit_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "shopping-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateShoppingFeed", "buildShoppingFeedCsv", "buildShoppingFeedMarkdown", "buildShoppingFeedPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateShoppingFeed(SF_PRESETS.locked_merchant_in);\n"
                + "const r2 = evaluateShoppingFeed(SF_PRESETS.disapproved_dtc);\n"
                + "const csv = buildShoppingFeedCsv(r2);\n"
                + "const md = buildShoppingFeedMarkdown(r1);\n"
                + "const h = buildShoppingFeedPrintHtml(r2, 'Agency');\n"
                + "if (r1.feed_score !== 100 || r1.feed_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.feed_grade !== 'F' || !r2.suspension_risk_level.includes('High')) throw new Error('Expected High risk F');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('KalaCraft Direct')) throw new Error('Missing MD store');\n"
                + "if (!h.includes('6-Pillar Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE572_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE572_OK", proc.stdout)

    def test_19_sitemap_39_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 39)
        self.assertIn("/shopping-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("shopping-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.72", changelog)
        self.assertIn("90 OpenAPI Routes Milestone", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("shopping-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 780)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 90)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 39)

    def test_20_control_center_app_py_wires_shopping_feed_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_shopping_feed_audit",
            "build_shopping_feed_html",
            "build_shopping_feed_csv",
            "dl_shopping_feed_html_",
            "dl_shopping_feed_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
