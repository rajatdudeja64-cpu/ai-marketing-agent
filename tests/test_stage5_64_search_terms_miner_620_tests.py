"""Stage 5.64 Automated Tests (20 tests -> 620 / 620 total CI tests).

Verifies Google Ads Search Terms Waste Miner & 1-Click Negative Keyword Harvester:
  - Deterministic CSV/TSV & structured dict parsing across USD/GBP/EUR/INR
  - Intent-poison modifiers, zero-conversion bleeders, high-CPA outliers, winning exact gems
  - Workspace library deduplication + optional auto-save persistence
  - Formula-injection-safe Google Ads Editor Negative CSV & XSS-safe HTML/PDF exports
  - 74 OpenAPI 3.0.3 routes (POST /tools/search-terms-miner & POST /workspaces/{id}/search-terms-audit)
  - 31st SEO-indexed page (docs/search-terms.html) structure, Node syntax + live VM execution, sitemap.xml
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
    add_workspace_negative_keywords,
    analyze_search_terms_report,
    ensure_workspace,
    list_workspace_negative_keywords,
    run_workspace_search_terms_audit,
    update_workspace_settings,
)
from utils.exports import build_search_terms_audit_html, build_search_terms_negatives_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage564SearchTermsMinerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_64_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "dental-clinic-uk", currency: str = "GBP"):
        ensure_workspace(
            name="BrightSmile Dental UK",
            workspace_id=ws_id,
            plan_tier="AGENCY",
            max_monthly_budget=4000.0,
            max_daily_budget=120.0,
            monthly_budget=3000.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="BrightSmile Dental UK",
            currency=currency,
            monthly_budget=3000.0,
            max_monthly_budget=4000.0,
            max_daily_budget=120.0,
            landing_url="https://brightsmile.co.uk/implants",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_parse_csv_with_currency_symbols_and_classify_all_buckets(self):
        raw_csv = (
            "Search term,Clicks,Cost,Conversions\n"
            "emergency dentist near me,45,$180.00,6\n"
            "free dental checkup clinic,36,$144.00,0\n"
            "broad generic dentistry question,28,$84.00,0\n"
            "expensive veneer consult,20,$210.00,1\n"
            "small low spend click,2,$6.00,0\n"
        )
        rep = analyze_search_terms_report(raw_csv, currency="USD", target_cpa=50.0, min_zero_conv_spend=30.0)
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["symbol"], "$")
        self.assertEqual(rep["summary"]["terms_analyzed"], 5)
        self.assertEqual(rep["summary"]["poison_terms_count"], 1)
        self.assertEqual(rep["summary"]["zero_conv_bleeders_count"], 1)
        self.assertEqual(rep["summary"]["high_cpa_outliers_count"], 1)
        self.assertEqual(rep["summary"]["winning_gems_count"], 1)
        # Waste = 144 (poison) + 84 (bleeder) + (210 - 50) (excess CPA) = 388
        self.assertAlmostEqual(rep["summary"]["total_wasted_spend"], 388.0, places=2)
        self.assertEqual(rep["winning_exact_gems"][0]["term"], "emergency dentist near me")

    def test_02_parse_tsv_tab_separated_export_from_google_ads(self):
        tsv = (
            "Query\tClicks\tCost\tConversions\n"
            "dental jobs london salary\t22\t£110.50\t0\n"
            "invisalign consultation london\t30\t£150.00\t5\n"
        )
        rep = analyze_search_terms_report(tsv, currency="GBP", target_cpa=40.0)
        self.assertEqual(rep["currency"], "GBP")
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["summary"]["poison_terms_count"], 1)
        self.assertEqual(rep["summary"]["winning_gems_count"], 1)
        self.assertAlmostEqual(rep["summary"]["total_spend"], 260.50, places=2)

    def test_03_multi_currency_inr_and_eur_formatting_and_annualized_savings(self):
        rows = [
            {"term": "free coffee samples", "clicks": 80, "cost": 3200, "conversions": 0},
            {"term": "buy arabica beans online", "clicks": 90, "cost": 4500, "conversions": 10},
        ]
        rep_inr = analyze_search_terms_report(rows, currency="INR", target_cpa=600.0)
        self.assertEqual(rep_inr["symbol"], "₹")
        self.assertEqual(rep_inr["summary"]["annualized_savings"], 38400.0)
        rep_eur = analyze_search_terms_report(rows, currency="EUR", target_cpa=600.0)
        self.assertEqual(rep_eur["symbol"], "€")

    def test_04_empty_search_terms_raises_value_error(self):
        with self.assertRaises(ValueError):
            analyze_search_terms_report("Search term,Clicks,Cost,Conversions\n", currency="USD")

    def test_05_ultra_clean_report_earns_grade_a_plus(self):
        rows = [
            {"term": "buy dental implant kit", "clicks": 50, "cost": 200.0, "conversions": 8},
            {"term": "same day tooth crown", "clicks": 40, "cost": 160.0, "conversions": 6},
        ]
        rep = analyze_search_terms_report(rows, currency="USD", target_cpa=40.0)
        self.assertEqual(rep["waste_grade"], "A+")
        self.assertEqual(rep["summary"]["total_wasted_spend"], 0.0)
        self.assertEqual(rep["summary"]["suggested_negatives_count"], 0)
        self.assertEqual(rep["summary"]["winning_gems_count"], 2)

    def test_06_existing_negatives_are_skipped_without_duplicates(self):
        rows = [
            {"term": "free software download", "clicks": 30, "cost": 90.0, "conversions": 0},
            {"term": "reddit crm jobs", "clicks": 25, "cost": 75.0, "conversions": 0},
        ]
        rep = analyze_search_terms_report(
            rows,
            currency="USD",
            target_cpa=40.0,
            existing_negatives=["free", "free software download"],
        )
        kws = {n["keyword"] for n in rep["suggested_negatives"]}
        self.assertNotIn("free", kws)
        self.assertNotIn("free software download", kws)
        self.assertGreaterEqual(rep["summary"]["skipped_already_blocked_count"], 2)

    def test_07_workspace_audit_uses_stored_currency_and_deduplicates_library(self):
        ws_id = self._seed_ws("uk-clinic-dedup", currency="GBP")
        add_workspace_negative_keywords(ws_id, ["free", "jobs"], match_type="PHRASE", db_path=self.db_path)
        rep = run_workspace_search_terms_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "GBP")
        self.assertEqual(rep["existing_library_count"], 2)
        self.assertGreaterEqual(rep["summary"]["skipped_already_blocked_count"], 2)
        self.assertEqual(rep["persisted_negatives_count"], 0)
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])

    def test_08_workspace_audit_auto_save_negatives_persists_to_library(self):
        ws_id = self._seed_ws("uk-clinic-save", currency="GBP")
        before = list_workspace_negative_keywords(ws_id, db_path=self.db_path)
        self.assertEqual(len(before), 0)
        rep = run_workspace_search_terms_audit(
            ws_id,
            search_terms=[{"term": "free dental pdf guide", "clicks": 20, "cost": 65.0, "conversions": 0}],
            auto_save_negatives=True,
            db_path=self.db_path,
        )
        self.assertGreaterEqual(rep["persisted_negatives_count"], 2)
        after = list_workspace_negative_keywords(ws_id, db_path=self.db_path)
        self.assertGreaterEqual(len(after), 2)

    def test_09_workspace_audit_unknown_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_search_terms_audit("nonexistent-ws-999", db_path=self.db_path)

    def test_10_negatives_csv_neutralizes_spreadsheet_formula_injection(self):
        rep = analyze_search_terms_report(
            [
                {"term": "=SUM(A1:A5) free hack", "clicks": 15, "cost": 60.0, "conversions": 0},
                {"term": "+CMD('calc') jobs", "clicks": 12, "cost": 48.0, "conversions": 0},
                {"term": "@HYPERLINK('http://evil') diy", "clicks": 10, "cost": 40.0, "conversions": 0},
            ],
            campaign_name="=EVIL_CAMPAIGN",
            currency="USD",
        )
        csv_text = build_search_terms_negatives_csv(rep)
        self.assertIn("'=EVIL_CAMPAIGN", csv_text)
        self.assertIn("'=sum(a1:a5) free hack", csv_text)
        self.assertIn("'+cmd('calc') jobs", csv_text)
        self.assertIn("'@hyperlink('http://evil') diy", csv_text)
        self.assertIn(",Paused,", csv_text)

    def test_11_audit_html_escapes_xss_payloads_completely(self):
        rep = analyze_search_terms_report(
            [{"term": "<script>alert(1)</script> free", "clicks": 20, "cost": 80.0, "conversions": 0}],
            campaign_name="<img src=x onerror=alert(2)>",
            currency="USD",
        )
        html_doc = build_search_terms_audit_html(rep, agency_name="<svg onload=alert(3)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(2)>", html_doc)
        self.assertNotIn("<svg onload=alert(3)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(3)&gt;", html_doc)

    def test_12_public_api_search_terms_miner_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "search_terms": (
                "Search term,Clicks,Cost,Conversions\n"
                "free roofing jobs salary,30,120,0\n"
                "emergency roof repair near me,40,160,5\n"
            ),
            "currency": "USD",
            "target_cpa": 45.0,
            "campaign_name": "Roofing Local Search",
        }
        r_json = client.post("/tools/search-terms-miner", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.64")
        self.assertEqual(jb["search_terms_audit"]["summary"]["poison_terms_count"], 1)
        self.assertEqual(jb["search_terms_audit"]["summary"]["winning_gems_count"], 1)

        r_html = client.post("/tools/search-terms-miner?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Roofing Local Search", r_html.text)

        r_csv = client.post("/tools/search-terms-miner?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn("Campaign Negative Phrase", r_csv.text)

        r_md = client.post("/tools/search-terms-miner?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Search Terms Waste Audit", r_md.text)

    def test_13_public_api_search_terms_miner_rejects_empty_rows_422(self):
        client = TestClient(app)
        r = client.post("/tools/search-terms-miner", json={"search_terms": "   "})
        self.assertEqual(r.status_code, 422)

    def test_14_workspace_api_search_terms_audit_all_formats_and_404(self):
        ws_id = self._seed_ws("api-stm-ws", currency="EUR")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/search-terms-audit", json={"auto_save_negatives": True})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.64")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["search_terms_audit"]["currency"], "EUR")
            self.assertGreater(jb["search_terms_audit"]["persisted_negatives_count"], 0)

            r_csv = client.post(f"/workspaces/{ws_id}/search-terms-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])

            r_html = client.post(f"/workspaces/{ws_id}/search-terms-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("BrightSmile Dental UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/search-terms-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Search Terms Waste Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-564/search-terms-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_15_workspace_api_search_terms_audit_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-stm-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage564-secret-key"}):
            client = TestClient(app)
            r_no = client.post(f"/workspaces/{ws_id}/search-terms-audit", json={})
            self.assertEqual(r_no.status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/search-terms-audit",
                json={},
                headers={"X-API-Key": "stage564-secret-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_16_openapi_spec_reaches_74_routes_and_v5_64(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.64")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.64")
        self.assertGreaterEqual(len(spec["paths"]), 74)
        self.assertIn("/tools/search-terms-miner", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/search-terms-audit", spec["paths"])

    def test_17_public_metrics_summary_reports_620_tests_74_routes_31_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.64")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 74)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 31)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 620)
            self.assertIn("search-terms.html", body["links"]["search_terms_miner"])

    def test_18_search_terms_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "search-terms.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Search Terms Waste Miner",
            'data-stm-preset="local_clinic"',
            'data-stm-preset="b2b_saas"',
            'data-stm-preset="d2c_ecom"',
            "https://stratamark-ai-api.onrender.com/tools/search-terms-miner",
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

    def test_19_search_terms_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "search-terms.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in (
            "parseSearchTermsCsv",
            "mineSearchTerms",
            "buildNegativesEditorCsv",
            "buildSearchTermsMarkdown",
            "buildSearchTermsPrintHtml",
        ):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "search_terms_inline.js"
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

const rep = ctx.mineSearchTerms({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  targetCpa: 45,
  zeroFloor: 25,
  rawCsv: "Search term,Clicks,Cost,Conversions\n=SUM(A1) free tool,30,$120,0\nemergency dentist near me,40,$160,5\n"
});
if (rep.summary.terms_analyzed !== 2) throw new Error("Expected 2 terms");
if (rep.flagged_bleeders.length !== 1) throw new Error("Expected 1 bleeder");
if (rep.winning_exact_gems.length !== 1) throw new Error("Expected 1 winning gem");

const csv = ctx.buildNegativesEditorCsv(rep);
if (!csv.includes("'=EVIL_CAMP") || !csv.includes("'=sum(a1) free tool")) {
  throw new Error("CSV formula neutralization failed: " + csv);
}
const html = ctx.buildSearchTermsPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildSearchTermsMarkdown(rep);
if (!md.includes("# Search Terms Waste Audit")) throw new Error("Markdown missing heading");
console.log("NODE_VM_SEARCH_TERMS_OK");
"""
            harness_file = Path(self.tmp.name) / "stm_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_SEARCH_TERMS_OK", run.stdout)

    def test_20_sitemap_reaches_31_urls_and_docs_crosslink_search_terms(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertEqual(len(locs), 31)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/search-terms.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("search-terms.html", doc_txt, msg=f"{doc_name} missing search-terms.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("search-terms.html", readme)
        self.assertIn("v5.64", readme)


if __name__ == "__main__":
    unittest.main()
