"""Stage 5.66 Automated Tests (20 tests -> 660 / 660 total CI tests).

Verifies Google Ads Bid Strategy & Smart Bidding Conversion Readiness Advisor:
  - Hard block of Smart Bidding when primary conversion tracking is unverified
  - Volume gates (<15 Maximize Clicks w/ Max CPC Cap, 15-29 Maximize Conversions, 30-49 tCPA / Max Conv Value, 50+ tROAS / tCPA)
  - Premature automation detection, Learning-Limited 2x CPA daily cap guard, Enhanced Conversions flag
  - Multi-currency USD / GBP / EUR / INR & 30.4x safe daily cap math
  - Workspace stored budget & 30.4x ceiling audit grounding
  - Formula-injection-safe blueprint CSV & XSS-safe printable HTML/PDF reports
  - 78 OpenAPI 3.0.3 routes (POST /tools/bid-strategy-advisor & POST /workspaces/{id}/bid-strategy-audit)
  - 33rd SEO page (docs/bidding.html) structure, Node syntax + live VM execution, 33-URL sitemap.xml
"""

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
    evaluate_google_ads_bid_strategy,
    run_workspace_bid_strategy_audit,
    update_workspace_settings,
)
from utils.exports import build_bid_strategy_audit_html, build_bid_strategy_blueprint_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage566BidStrategyAdvisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_66_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "scale-ecom-in", currency: str = "INR"):
        ensure_workspace(
            name="PureRoast India",
            workspace_id=ws_id,
            plan_tier="AGENCY",
            max_monthly_budget=200000.0,
            max_daily_budget=6000.0,
            monthly_budget=180000.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="PureRoast India",
            currency=currency,
            monthly_budget=180000.0,
            max_monthly_budget=200000.0,
            max_daily_budget=6000.0,
            landing_url="https://pureroast.in/beans",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_unverified_tracking_hard_blocks_smart_bidding_and_flags_premature(self):
        rep = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=3000.0,
            monthly_conversions=45,
            avg_cpc=4.0,
            current_strategy="performance_max",
            conversion_tracking_verified=False,
            currency="USD",
        )
        self.assertEqual(rep["recommended_strategy"], "manual_cpc")
        self.assertTrue(rep["premature_automation_detected"])
        self.assertIn(rep["readiness_grade"], ("D", "F"))
        self.assertTrue(any("unverified" in w.lower() for w in rep["warnings"]))

    def test_02_cold_start_under_15_conversions_recommends_max_clicks_with_cpc_cap(self):
        rep = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=3000.0,
            monthly_conversions=6,
            avg_cpc=4.0,
            current_strategy="target_cpa",
            conversion_tracking_verified=True,
            currency="USD",
        )
        self.assertEqual(rep["recommended_strategy"], "maximize_clicks")
        self.assertTrue(rep["premature_automation_detected"])
        self.assertAlmostEqual(rep["metrics"]["safe_max_cpc_cap"], 4.60, places=2)
        self.assertAlmostEqual(rep["metrics"]["safe_daily_cap_30_4x"], round(3000.0 / 30.4, 2), places=2)
        self.assertEqual(rep["metrics"]["conversions_needed_for_next_tier"], 9)

    def test_03_transition_zone_15_to_29_recommends_uncapped_maximize_conversions(self):
        rep = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=4200.0,
            monthly_conversions=22,
            avg_cpc=5.0,
            business_model="saas_demo",
            current_strategy="maximize_conversions",
            conversion_tracking_verified=True,
            has_enhanced_conversions=True,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["recommended_strategy"], "maximize_conversions")
        self.assertTrue(rep["strategy_aligned"])
        self.assertFalse(rep["premature_automation_detected"])
        self.assertEqual(rep["metrics"]["conversions_needed_for_next_tier"], 8)

    def test_04_30_to_49_conversions_lead_gen_unlocks_target_cpa_with_10pct_buffer(self):
        rep = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=4000.0,
            monthly_conversions=40,
            avg_cpc=3.5,
            business_model="lead_gen",
            current_strategy="target_cpa",
            conversion_tracking_verified=True,
            has_enhanced_conversions=True,
            currency="EUR",
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["recommended_strategy"], "target_cpa")
        # Trailing CPA = 4000/40 = 100 -> initial tCPA = 110.0
        self.assertAlmostEqual(rep["metrics"]["recommended_initial_tcpa"], 110.0, places=2)
        self.assertIsNone(rep["metrics"]["recommended_initial_troas"])

    def test_05_30_to_49_conversions_ecommerce_recommends_maximize_conversion_value(self):
        rep = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=5000.0,
            monthly_conversions=38,
            avg_cpc=2.5,
            avg_order_value=220.0,
            business_model="ecommerce",
            current_strategy="maximize_conversion_value",
            conversion_tracking_verified=True,
            has_enhanced_conversions=True,
            currency="USD",
        )
        self.assertEqual(rep["recommended_strategy"], "maximize_conversion_value")
        self.assertTrue(rep["strategy_aligned"])

    def test_06_50_plus_conversions_ecommerce_unlocks_target_roas_and_grade_a_plus(self):
        rep = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=180000.0,
            monthly_conversions=90,
            avg_cpc=40.0,
            avg_order_value=8000.0,
            business_model="ecommerce",
            current_strategy="target_roas",
            conversion_tracking_verified=True,
            has_enhanced_conversions=True,
            currency="INR",
        )
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["recommended_strategy"], "target_roas")
        self.assertEqual(rep["readiness_grade"], "A+")
        self.assertEqual(rep["readiness_score"], 100)
        # Trailing ROAS = (90*8000)/180000 = 4.0 -> initial tROAS = 3.40x
        self.assertAlmostEqual(rep["metrics"]["recommended_initial_troas"], 3.40, places=2)

    def test_07_low_daily_budget_vs_cpa_triggers_learning_limited_warning(self):
        rep = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=1500.0,  # ~49.34/day
            monthly_conversions=18,   # CPA = 83.33 -> 2x CPA = 166.67 > 49.34
            avg_cpc=6.0,
            business_model="lead_gen",
            current_strategy="maximize_conversions",
            conversion_tracking_verified=True,
            currency="USD",
        )
        self.assertFalse(rep["metrics"]["daily_cpa_budget_healthy"])
        self.assertTrue(any("learning-limited" in w.lower() for w in rep["warnings"]))

    def test_08_workspace_audit_reads_stored_currency_spend_and_30_4x_ceiling(self):
        ws_id = self._seed_ws("ws-bid-in", currency="INR")
        rep = run_workspace_bid_strategy_audit(
            ws_id,
            monthly_conversions=65,
            avg_cpc=45.0,
            avg_order_value=7500.0,
            business_model="ecommerce",
            current_strategy="target_roas",
            has_enhanced_conversions=True,
            db_path=self.db_path,
        )
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertTrue(rep["stored_30_4x_ceiling_ok"])
        self.assertEqual(rep["recommended_strategy"], "target_roas")
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])

    def test_09_workspace_audit_unknown_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_bid_strategy_audit("missing-ws-566", db_path=self.db_path)

    def test_10_blueprint_csv_neutralizes_spreadsheet_formula_injection(self):
        rep = evaluate_google_ads_bid_strategy(
            campaign_name="=CMD('calc') Search",
            monthly_ad_spend=3000.0,
            monthly_conversions=40,
            business_model="lead_gen",
            currency="USD",
        )
        csv_text = build_bid_strategy_blueprint_csv(rep)
        self.assertIn("'=CMD('calc') Search", csv_text)
        self.assertIn(",Paused,", csv_text)

    def test_11_audit_html_escapes_xss_payloads(self):
        rep = evaluate_google_ads_bid_strategy(
            campaign_name="<script>alert(1)</script> Core",
            monthly_ad_spend=3000.0,
            monthly_conversions=8,
            currency="USD",
        )
        html_doc = build_bid_strategy_audit_html(rep, agency_name="<svg onload=alert(2)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<svg onload=alert(2)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(2)&gt;", html_doc)

    def test_12_public_api_bid_strategy_advisor_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "monthly_ad_spend": 3600.0,
            "monthly_conversions": 36,
            "avg_cpc": 3.0,
            "business_model": "lead_gen",
            "current_strategy": "maximize_conversions",
            "conversion_tracking_verified": True,
            "has_enhanced_conversions": True,
            "currency": "USD",
            "campaign_name": "SaaS Core Search",
        }
        r_json = client.post("/tools/bid-strategy-advisor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.89")
        self.assertEqual(jb["bid_strategy_audit"]["recommended_strategy"], "target_cpa")

        r_html = client.post("/tools/bid-strategy-advisor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("SaaS Core Search", r_html.text)

        r_csv = client.post("/tools/bid-strategy-advisor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn("Safe Daily Budget (30.4x Cap)", r_csv.text)

        r_md = client.post("/tools/bid-strategy-advisor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Bid Strategy", r_md.text)

    def test_13_public_api_bid_strategy_rejects_invalid_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/bid-strategy-advisor", json={"monthly_ad_spend": -500})
        self.assertEqual(r.status_code, 422)

    def test_14_workspace_api_bid_strategy_audit_all_formats_and_404(self):
        ws_id = self._seed_ws("api-bid-ws", currency="INR")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/bid-strategy-audit", json={"monthly_conversions": 55, "business_model": "ecommerce"})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.89")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["bid_strategy_audit"]["currency"], "INR")
            self.assertEqual(jb["bid_strategy_audit"]["recommended_strategy"], "target_roas")

            r_csv = client.post(f"/workspaces/{ws_id}/bid-strategy-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])

            r_html = client.post(f"/workspaces/{ws_id}/bid-strategy-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("PureRoast India", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/bid-strategy-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Bid Strategy", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-566/bid-strategy-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_15_workspace_api_bid_strategy_audit_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-bid-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage566-secret-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/bid-strategy-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/bid-strategy-audit",
                json={},
                headers={"X-API-Key": "stage566-secret-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_16_openapi_spec_reaches_78_routes_and_v5_66(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.89")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.89")
        self.assertGreaterEqual(len(spec["paths"]), 78)
        self.assertIn("/tools/bid-strategy-advisor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/bid-strategy-audit", spec["paths"])

    def test_17_public_metrics_summary_reports_660_tests_78_routes_33_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.89")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 78)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 33)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 660)
            self.assertIn("bidding.html", body["links"]["bid_strategy_advisor"])

    def test_18_bidding_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "bidding.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Bid Strategy",
            'data-bid-preset="cold_clinic"',
            'data-bid-preset="transition_saas"',
            'data-bid-preset="scale_ecom"',
            "https://stratamark-ai-api.onrender.com/tools/bid-strategy-advisor",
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

    def test_19_bidding_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "bidding.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateBidStrategy", "buildBidBlueprintCsv", "buildBidMarkdown", "buildBidPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "bidding_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[2], "utf8");
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(src, ctx);

const rep = ctx.evaluateBidStrategy({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  model: "local_service",
  current: "target_cpa",
  spend: 3000,
  convs: 6,
  cpc: 4.0,
  aov: 400,
  trackingOk: true,
  enhancedOk: false
});
if (rep.recommended_strategy !== "maximize_clicks") throw new Error("Expected maximize_clicks");
if (!rep.premature_automation_detected) throw new Error("Expected premature automation flag");

const csv = ctx.buildBidBlueprintCsv(rep);
if (!csv.includes("'=EVIL_CAMP")) throw new Error("CSV formula neutralization failed: " + csv);
const html = ctx.buildBidPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildBidMarkdown(rep);
if (!md.includes("# Google Ads Bid Strategy")) throw new Error("Markdown missing heading");
console.log("NODE_VM_BIDDING_OK");
"""
            harness_file = Path(self.tmp.name) / "bid_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_BIDDING_OK", run.stdout)

    def test_20_sitemap_reaches_33_urls_and_docs_crosslink_bidding(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertGreaterEqual(len(locs), 33)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/bidding.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("bidding.html", doc_txt, msg=f"{doc_name} missing bidding.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("bidding.html", readme)


if __name__ == "__main__":
    unittest.main()
