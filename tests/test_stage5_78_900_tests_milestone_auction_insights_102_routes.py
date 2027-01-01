"""Stage 5.78 (v5.78) tests — 900 CI Tests Milestone: Google Ads Competitor Auction Insights & Impression Share Guardrail Auditor (102 OpenAPI Routes, 45 SEO Pages, 900/900 CI Tests)."""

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
    evaluate_google_ads_auction_insights,
    init_db,
    run_workspace_auction_insights_audit,
    update_workspace_settings,
)
from utils.exports import build_auction_insights_csv, build_auction_insights_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage578Milestone900TestsAuctionInsights102Routes(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage578.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "au-ws", currency: str = "GBP", budget: float = 4560.0) -> str:
        ensure_workspace(
            name="LondonAuction UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonAuction UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_profit_first_auction_control_scores_100_a_plus(self):
        rep = evaluate_google_ads_auction_insights(
            search_impression_share_pct=76.0,
            lost_is_budget_pct=6.0,
            lost_is_rank_pct=14.0,
            abs_top_is_pct=36.0,
            competitor_overlap_pct=32.0,
            chasing_abs_top_is_ego=False,
            brand_campaign_isolated=True,
            competitor_conquest_spend_pct=8.0,
            cpc_inflation_90d_pct=5.0,
            max_cpc_cap_set=True,
            avg_quality_score=8.4,
            weekly_auction_insights_review=True,
            exact_match_high_intent_share_pct=74.0,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="Profit-First Core",
        )
        self.assertEqual(rep["auction_score"], 100)
        self.assertEqual(rep["auction_grade"], "A+")
        self.assertEqual(rep["status_label"], "AUCTION DISCIPLINE LOCKED")
        self.assertEqual(rep["auction_posture_tier"], "Profit-First Auction Control")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_ego_bidding_war_scores_grade_f_20(self):
        rep = evaluate_google_ads_auction_insights(
            search_impression_share_pct=34.0,
            lost_is_budget_pct=36.0,
            lost_is_rank_pct=30.0,
            abs_top_is_pct=68.0,
            competitor_overlap_pct=72.0,
            chasing_abs_top_is_ego=True,
            brand_campaign_isolated=False,
            competitor_conquest_spend_pct=32.0,
            cpc_inflation_90d_pct=34.0,
            max_cpc_cap_set=False,
            avg_quality_score=5.0,
            weekly_auction_insights_review=False,
            exact_match_high_intent_share_pct=28.0,
            monthly_ad_spend=6000.0,
            currency="USD",
            campaign_name="Ego War US",
        )
        self.assertEqual(rep["auction_grade"], "F")
        self.assertEqual(rep["auction_score"], 20)
        self.assertEqual(rep["auction_posture_tier"], "Runaway Bidding War")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_competitive_pressure_watch_tier(self):
        rep = evaluate_google_ads_auction_insights(
            search_impression_share_pct=58.0,
            lost_is_budget_pct=16.0,
            lost_is_rank_pct=26.0,
            abs_top_is_pct=48.0,
            competitor_overlap_pct=52.0,
            chasing_abs_top_is_ego=False,
            brand_campaign_isolated=True,
            competitor_conquest_spend_pct=12.0,
            cpc_inflation_90d_pct=16.0,
            max_cpc_cap_set=True,
            avg_quality_score=6.2,
            weekly_auction_insights_review=True,
            exact_match_high_intent_share_pct=60.0,
            monthly_ad_spend=4500.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["auction_posture_tier"], "Competitive Pressure (Watch)")
        self.assertEqual(rep["auction_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_auction_insights(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_percentages_qs_and_spend(self):
        rep = evaluate_google_ads_auction_insights(
            currency="DOGE",
            lost_is_budget_pct=200.0,
            lost_is_rank_pct=-10.0,
            cpc_inflation_90d_pct=999.0,
            avg_quality_score=15.0,
            monthly_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["lost_is_budget_pct"], 100.0)
        self.assertEqual(rep["summary"]["lost_is_rank_pct"], 0.0)
        self.assertEqual(rep["summary"]["cpc_inflation_90d_pct"], 300.0)
        self.assertEqual(rep["summary"]["avg_quality_score"], 10.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_auction_insights(campaign_name="=CMD|' /C calc'!A0")
        csv_doc = build_auction_insights_csv(rep)
        self.assertIn("Campaign,Rule Type,Auction Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_auction_insights(campaign_name="<script>alert('auc')</script>Search")
        html_doc = build_auction_insights_html(rep, agency_name="<b>BidCo</b>")
        self.assertNotIn("<script>alert('auc')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;BidCo&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_auction_pillars(self):
        rep = evaluate_google_ads_auction_insights(campaign_name="BerlinAuction Core", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Competitor Auction Insights & Impression Share Audit — BerlinAuction Core", md)
        self.assertIn("Impression Share Lost to Budget Guard", md)
        self.assertIn("Auction Insights Cadence & Exact-Match Focus", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("au-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_auction_insights_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["auction_score"], 100)
        self.assertEqual(rep["auction_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_auction_insights_audit("missing-ws-578", db_path=self.db_path)

    def test_11_public_api_101st_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "search_impression_share_pct": 78.0,
            "lost_is_budget_pct": 5.0,
            "lost_is_rank_pct": 14.0,
            "abs_top_is_pct": 35.0,
            "competitor_overlap_pct": 30.0,
            "chasing_abs_top_is_ego": False,
            "brand_campaign_isolated": True,
            "competitor_conquest_spend_pct": 6.0,
            "cpc_inflation_90d_pct": 4.0,
            "max_cpc_cap_set": True,
            "avg_quality_score": 8.5,
            "weekly_auction_insights_review": True,
            "exact_match_high_intent_share_pct": 72.0,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "900 Tests Auction API",
        }
        r_json = client.post("/tools/auction-insights-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.83")
        self.assertEqual(jb["auction_insights_audit"]["auction_score"], 100)
        self.assertEqual(jb["auction_insights_audit"]["auction_grade"], "A+")

        r_html = client.post("/tools/auction-insights-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("900 Tests Auction API", r_html.text)

        r_csv = client.post("/tools/auction-insights-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/auction-insights-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Competitor Auction Insights", r_md.text)

    def test_12_public_api_auction_insights_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/auction-insights-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_102nd_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-au-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/auction-insights-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.83")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["auction_insights_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/auction-insights-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/auction-insights-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonAuction UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/auction-insights-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Competitor Auction Insights", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-578/auction-insights-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_102nd_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-au-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage578-900tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/auction-insights-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/auction-insights-audit",
                json={},
                headers={"X-API-Key": "stage578-900tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_102_routes_and_v5_78(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.83")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.83")
        self.assertGreaterEqual(len(spec["paths"]), 102)
        self.assertIn("/tools/auction-insights-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/auction-insights-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_900_tests_102_routes_45_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.83")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 102)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 45)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 900)
            self.assertIn("auction-insights.html", body["links"]["auction_insights_auditor"])

    def test_17_auction_insights_html_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "auction-insights.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Competitor Auction Insights &amp; Impression Share Auditor",
            'data-au-preset="ego_war_us"',
            'data-au-preset="uk_rank_watch"',
            'data-au-preset="profit_locked_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/auction-insights-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/auction-insights.html",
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

    def test_18_auction_insights_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "auction-insights.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAuctionInsights", "buildAuctionInsightsCsv", "buildAuctionInsightsMarkdown", "buildAuctionInsightsPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateAuctionInsights(AU_PRESETS.profit_locked_in);\n"
                + "const r2 = evaluateAuctionInsights(AU_PRESETS.ego_war_us);\n"
                + "const r3 = evaluateAuctionInsights(AU_PRESETS.uk_rank_watch);\n"
                + "const csv = buildAuctionInsightsCsv(r2);\n"
                + "const md = buildAuctionInsightsMarkdown(r1);\n"
                + "const h = buildAuctionInsightsPrintHtml(r2, 'Agency');\n"
                + "if (r1.auction_score !== 100 || r1.auction_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.auction_grade !== 'F' || r2.auction_score !== 20) throw new Error('Expected Ego F 20');\n"
                + "if (r3.auction_posture_tier !== 'Competitive Pressure (Watch)' || r3.auction_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('SaaSStack Exact Core')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Auction Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE578_900TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE578_900TESTS_OK", proc.stdout)

    def test_19_sitemap_45_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 45)
        self.assertIn("/auction-insights.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("auction-insights.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.78", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("auction-insights.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 900)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 102)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 45)

    def test_20_control_center_app_py_wires_auction_insights_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_auction_insights_audit",
            "build_auction_insights_html",
            "build_auction_insights_csv",
            "dl_auction_insights_html_",
            "dl_auction_insights_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
