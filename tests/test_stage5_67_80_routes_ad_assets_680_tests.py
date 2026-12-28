"""Stage 5.67 Automated Tests (20 tests -> 680 / 680 total CI tests · 80 OpenAPI Routes Milestone).

Verifies Google Ads Ad Extensions & Asset Coverage Grader:
  - 7-pillar 100-point scoring (Sitelinks 25, Callouts 20, Snippets 15, Call 10, Image 10, Logo 10, Price/Lead 10)
  - 25-character policy limit & duplicate asset violation detection + score penalty
  - Multi-currency USD / GBP / EUR / INR & modeled CTR lift + extra clicks at same hard cap
  - Snippet header validation fallback & workspace audit grounding (real currency, spend, seal)
  - Formula-injection-safe PAUSED Google Ads Editor CSV & XSS-safe printable HTML/PDF audit
  - Historic 80 OpenAPI 3.0.3 endpoints milestone (POST /tools/ad-assets-grader & POST /workspaces/{id}/ad-assets-audit)
  - 34th SEO page (docs/ad-assets.html) structure, JSON-LD, Node syntax + live VM execution, 34-URL sitemap.xml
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
    evaluate_google_ads_assets,
    run_workspace_assets_audit,
    update_workspace_settings,
)
from utils.exports import build_ad_assets_audit_html, build_ad_assets_editor_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage567AdAssetsGraderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_67_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "ad-assets-ws-gbp", currency: str = "GBP"):
        ensure_workspace(
            name="CloudLedger UK",
            workspace_id=ws_id,
            plan_tier="PRO",
            max_monthly_budget=5000.0,
            max_daily_budget=160.0,
            monthly_budget=4500.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="CloudLedger UK",
            currency=currency,
            monthly_budget=4500.0,
            max_monthly_budget=5000.0,
            max_daily_budget=160.0,
            landing_url="https://cloudledger.co.uk/demo",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_full_seven_pillar_coverage_scores_100_grade_a_plus_zero_violations(self):
        rep = evaluate_google_ads_assets(
            sitelinks=["Live Demo", "Pricing Plans", "Case Studies", "Book Audit"],
            callouts=["Hard Spend Caps", "PAUSED Safe", "Zero Setup Fee", "24h Support"],
            structured_snippets=["Search Audits", "Negative Packs", "Budget Caps"],
            snippet_header="Services",
            has_call_asset=True,
            has_image_asset=True,
            has_business_logo=True,
            has_price_or_lead_form=True,
            monthly_ad_spend=4000.0,
            avg_cpc=4.0,
            currency="USD",
        )
        self.assertEqual(rep["coverage_score"], 100)
        self.assertEqual(rep["coverage_grade"], "A+")
        self.assertEqual(rep["summary"]["pillars_passed"], 7)
        self.assertEqual(rep["summary"]["violations_count"], 0)
        self.assertEqual(rep["summary"]["est_ctr_lift_pct"], 0.0)
        self.assertEqual(rep["summary"]["extra_monthly_clicks_same_cap"], 0)

    def test_02_over_25_char_and_duplicate_assets_flagged_as_violations_with_penalty(self):
        rep = evaluate_google_ads_assets(
            sitelinks=[
                "Emergency Visits",
                "Emergency Visits",  # duplicate
                "This Sitelink Headline Is Way Too Long For Google Ads",  # >25 chars
            ],
            callouts=[
                "Same Day Slots",
                "Same Day Slots",  # duplicate
                "Another Extremely Long Callout Over Twenty Five Chars",
            ],
            structured_snippets=["Dental Implants", "Super Long Structured Snippet Over 25 Chars"],
            has_call_asset=False,
            has_image_asset=False,
            has_business_logo=False,
            has_price_or_lead_form=False,
            currency="USD",
        )
        self.assertEqual(rep["summary"]["valid_sitelinks_count"], 1)
        self.assertEqual(rep["summary"]["valid_callouts_count"], 1)
        self.assertEqual(rep["summary"]["valid_snippets_count"], 1)
        self.assertEqual(rep["summary"]["violations_count"], 5)
        self.assertEqual(rep["coverage_grade"], "D")
        self.assertGreater(rep["summary"]["est_ctr_lift_pct"], 15.0)
        self.assertGreater(rep["summary"]["extra_monthly_clicks_same_cap"], 0)

    def test_03_empty_assets_scores_zero_grade_d_and_lists_all_priority_fixes(self):
        rep = evaluate_google_ads_assets(
            sitelinks="",
            callouts="",
            structured_snippets="",
            monthly_ad_spend=3000.0,
            avg_cpc=3.0,
            currency="EUR",
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["coverage_score"], 0)
        self.assertEqual(rep["coverage_grade"], "D")
        self.assertEqual(rep["summary"]["pillars_passed"], 0)
        self.assertGreaterEqual(len(rep["recommended_fixes"]), 7)

    def test_04_string_multiline_input_and_invalid_snippet_header_fallback(self):
        rep = evaluate_google_ads_assets(
            sitelinks="Pricing\nFree Audit\nCase Studies\nContact Us",
            callouts="Hard Caps\nPAUSED First\nZero Retainer\nInstant CSV",
            structured_snippets="Search\nShopping\nYouTube",
            snippet_header="NotAValidHeader",
            has_image_asset=True,
            has_business_logo=True,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["snippet_header"], "Services")
        self.assertEqual(rep["coverage_score"], 80)
        self.assertEqual(rep["coverage_grade"], "A")
        self.assertEqual(rep["summary"]["pillars_passed"], 5)

    def test_05_multi_currency_inr_models_extra_clicks_inside_same_hard_cap(self):
        rep = evaluate_google_ads_assets(
            sitelinks=["Starter Pack", "Coffee Club"],
            callouts=["Roasted Fresh", "Free Shipping"],
            structured_snippets=["Chikmagalur", "Coorg"],
            snippet_header="Brands",
            has_call_asset=True,
            has_image_asset=False,
            has_business_logo=False,
            has_price_or_lead_form=False,
            monthly_ad_spend=180000.0,
            avg_cpc=36.0,
            currency="INR",
        )
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["snippet_header"], "Brands")
        self.assertGreater(rep["summary"]["extra_monthly_clicks_same_cap"], 200)
        self.assertIn("₹180,000/mo", rep["markdown_report"])

    def test_06_workspace_audit_grounds_in_real_currency_budget_and_seal(self):
        ws_id = self._seed_ws("ws-ast-uk", currency="GBP")
        rep = run_workspace_assets_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["workspace_name"], "CloudLedger UK")
        self.assertEqual(rep["currency"], "GBP")
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["summary"]["monthly_ad_spend"], 4500.0)
        self.assertEqual(rep["landing_url"], "https://cloudledger.co.uk/demo")
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])
        self.assertEqual(rep["security_attestation"]["google_ads_default"], "PAUSED")

    def test_07_workspace_audit_accepts_custom_asset_overrides(self):
        ws_id = self._seed_ws("ws-ast-override", currency="GBP")
        rep = run_workspace_assets_audit(
            ws_id,
            sitelinks=["A", "B", "C", "D"],
            callouts=["C1", "C2", "C3", "C4"],
            structured_snippets=["S1", "S2", "S3"],
            has_call_asset=True,
            has_image_asset=True,
            has_business_logo=True,
            has_price_or_lead_form=True,
            db_path=self.db_path,
        )
        self.assertEqual(rep["coverage_score"], 100)
        self.assertEqual(rep["coverage_grade"], "A+")

    def test_08_workspace_audit_missing_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_assets_audit("nonexistent-ws-567", db_path=self.db_path)

    def test_09_editor_csv_neutralizes_formula_injection_and_locks_paused(self):
        rep = evaluate_google_ads_assets(
            campaign_name="=CMD('calc') Search",
            sitelinks=["=HYPERLINK(1)", "Safe Sitelink"],
            callouts=["+SUM(A1:A5)", "Zero Waste"],
            structured_snippets=["@IMPORT(1)", "Services Core"],
            currency="USD",
        )
        csv_text = build_ad_assets_editor_csv(rep)
        self.assertIn("'=CMD('calc') Search", csv_text)
        self.assertIn("'=HYPERLINK(1)", csv_text)
        self.assertIn("'+SUM(A1:A5)", csv_text)
        self.assertIn("'@IMPORT(1)", csv_text)
        self.assertIn(",Paused", csv_text)
        self.assertNotIn(",Enabled", csv_text)

    def test_10_audit_html_escapes_xss_payloads(self):
        rep = evaluate_google_ads_assets(
            campaign_name="<script>alert(1)</script> Search",
            sitelinks=["<img src=x onerror=alert(2)> Too Long Headline For Violation"],
            callouts=["Safe Callout"],
            currency="USD",
        )
        html_doc = build_ad_assets_audit_html(rep, agency_name="<svg onload=alert(3)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(2)>", html_doc)
        self.assertNotIn("<svg onload=alert(3)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(3)&gt;", html_doc)

    def test_11_public_api_ad_assets_grader_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "sitelinks": ["Live Demo", "Pricing Plans", "Case Studies", "Free Audit"],
            "callouts": ["Hard Spend Caps", "PAUSED Default", "Zero Retainer", "Fast Setup"],
            "structured_snippets": ["Search Audits", "Negative Packs", "Budget Caps"],
            "snippet_header": "Services",
            "has_call_asset": True,
            "has_image_asset": True,
            "has_business_logo": True,
            "has_price_or_lead_form": False,
            "monthly_ad_spend": 3000.0,
            "avg_cpc": 4.0,
            "currency": "USD",
            "campaign_name": "Core Search Assets",
        }
        r_json = client.post("/tools/ad-assets-grader", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.69")
        self.assertEqual(jb["ad_assets_audit"]["coverage_score"], 90)
        self.assertEqual(jb["ad_assets_audit"]["coverage_grade"], "A+")

        r_html = client.post("/tools/ad-assets-grader?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Core Search Assets", r_html.text)

        r_csv = client.post("/tools/ad-assets-grader?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn("Sitelink,Sitelink #1,Live Demo", r_csv.text)
        self.assertIn(",Paused", r_csv.text)

        r_md = client.post("/tools/ad-assets-grader?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Ad Assets", r_md.text)

    def test_12_public_api_ad_assets_grader_rejects_invalid_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/ad-assets-grader", json={"monthly_ad_spend": -250})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_80th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-ast-ws", currency="GBP")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/ad-assets-audit", json={"has_call_asset": True, "has_price_or_lead_form": True})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.69")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["ad_assets_audit"]["currency"], "GBP")
            self.assertEqual(jb["ad_assets_audit"]["coverage_score"], 100)

            r_csv = client.post(f"/workspaces/{ws_id}/ad-assets-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/ad-assets-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("CloudLedger UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/ad-assets-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Ad Assets", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-567/ad-assets-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_80th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-ast-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage567-milestone80-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/ad-assets-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/ad-assets-audit",
                json={},
                headers={"X-API-Key": "stage567-milestone80-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_smashes_80_endpoints_milestone_and_v5_67(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.69")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.69")
        self.assertGreaterEqual(len(spec["paths"]), 80)
        self.assertIn("/tools/ad-assets-grader", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/ad-assets-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_80_routes_680_tests_34_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.69")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 80)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 34)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 680)
            self.assertIn("ad-assets.html", body["links"]["ad_assets_grader"])

    def test_17_ad_assets_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "ad-assets.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Ad Extensions &amp; Asset Coverage Grader",
            'data-ast-preset="local_clinic"',
            'data-ast-preset="b2b_saas"',
            'data-ast-preset="d2c_ecom"',
            "https://stratamark-ai-api.onrender.com/tools/ad-assets-grader",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ad-assets.html",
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

    def test_18_ad_assets_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "ad-assets.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAdAssets", "buildAdAssetsCsv", "buildAdAssetsMarkdown", "buildAdAssetsPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "ad_assets_inline.js"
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

const rep = ctx.evaluateAdAssets({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  snippetHeader: "Services",
  spend: 3000,
  cpc: 4.0,
  sitelinks: "=HYPER(1)\nPricing Guide\nThis Sitelink Is Much Longer Than Twenty Five Chars",
  callouts: "Hard Spend Caps\nHard Spend Caps",
  snippets: "Audits\nGuardrails\nNegatives",
  hasCall: true,
  hasImage: false,
  hasLogo: false,
  hasPriceLead: false
});
if (rep.summary.violations_count !== 2) throw new Error("Expected 2 violations, got " + rep.summary.violations_count);
if (rep.summary.est_ctr_lift_pct <= 0) throw new Error("Expected positive CTR lift");

const csv = ctx.buildAdAssetsCsv(rep);
if (!csv.includes("'=EVIL_CAMP") || !csv.includes("'=HYPER(1)")) throw new Error("CSV formula neutralization failed: " + csv);
if (!csv.includes('"Paused"')) throw new Error("CSV missing Paused status");

const html = ctx.buildAdAssetsPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildAdAssetsMarkdown(rep);
if (!md.includes("# Google Ads Ad Assets")) throw new Error("Markdown missing heading");
console.log("NODE_VM_AD_ASSETS_OK");
"""
            harness_file = Path(self.tmp.name) / "ast_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_AD_ASSETS_OK", run.stdout)

    def test_19_app_py_wires_lazy_ad_assets_downloads_and_sentry_release_v5_67(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.6',
            "run_workspace_assets_audit",
            "build_ad_assets_audit_html",
            "build_ad_assets_editor_csv",
            "dl_ad_assets_html_",
            "dl_ad_assets_csv_",
            "Downloads)",
        ):
            self.assertIn(token, app_src)

    def test_20_sitemap_reaches_34_urls_and_docs_crosslink_ad_assets(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertGreaterEqual(len(locs), 34)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ad-assets.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("ad-assets.html", doc_txt, msg=f"{doc_name} missing ad-assets.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("ad-assets.html", readme)
        m_routes = re.search(r"`(\d+)` OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 80)


if __name__ == "__main__":
    unittest.main()
