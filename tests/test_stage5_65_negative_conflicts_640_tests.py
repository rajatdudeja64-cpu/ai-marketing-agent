"""Stage 5.65 Automated Tests (20 tests -> 640 / 640 total CI tests).

Verifies Google Ads Negative Keyword Conflict Detector:
  - Exact Google Ads negative BROAD / PHRASE / EXACT matching semantics
  - Word-order independence for BROAD vs. contiguous order for PHRASE vs. exact identity for EXACT
  - Multi-currency delivery-at-risk estimates (USD / GBP / EUR / INR) & conflict grading (A+..F)
  - Workspace saved Negative Keyword Library grounding + secret-free attestation
  - Formula-injection-safe conflict-free CSV & XSS-safe printable HTML/PDF reports
  - 76 OpenAPI 3.0.3 routes (POST /tools/negative-conflicts & POST /workspaces/{id}/negative-conflicts)
  - 32nd SEO page (docs/conflicts.html) structure, Node syntax + live VM execution, 32-URL sitemap.xml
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
    detect_negative_keyword_conflicts,
    ensure_workspace,
    run_workspace_negative_conflict_audit,
    update_workspace_settings,
)
from utils.exports import (
    build_clean_negatives_conflict_free_csv,
    build_negative_conflicts_audit_html,
)

ROOT = Path(__file__).resolve().parent.parent


class Stage565NegativeConflictDetectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_65_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "bakery-in", currency: str = "INR"):
        ensure_workspace(
            name="PureBite Bakery",
            workspace_id=ws_id,
            plan_tier="PRO",
            max_monthly_budget=180000.0,
            max_daily_budget=5500.0,
            monthly_budget=150000.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="PureBite Bakery",
            currency=currency,
            monthly_budget=150000.0,
            max_monthly_budget=180000.0,
            max_daily_budget=5500.0,
            landing_url="https://purebite.in/cookies",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_negative_broad_blocks_all_words_in_any_order(self):
        rep = detect_negative_keyword_conflicts(
            positive_keywords=["[emergency dentist free consultation]", "[dentist implants cost]"],
            negative_keywords=["consultation free"],  # BROAD: both words appear in reverse order!
            currency="USD",
            monthly_ad_spend=2000.0,
        )
        self.assertEqual(rep["summary"]["broad_conflicts_count"], 1)
        self.assertEqual(rep["summary"]["blocked_positives_count"], 1)
        self.assertEqual(rep["conflicts"][0]["blocked_positive"], "emergency dentist free consultation")
        self.assertEqual(rep["summary"]["est_monthly_traffic_at_risk"], 1000.0)

    def test_02_negative_phrase_requires_exact_contiguous_word_order(self):
        rep = detect_negative_keyword_conflicts(
            positive_keywords=[
                '"book free dental consultation"',
                '"dental free consultation booking"',  # different word order -> must NOT be blocked by phrase "free dental"
            ],
            negative_keywords=['"free dental"'],
            currency="USD",
            monthly_ad_spend=2000.0,
        )
        self.assertEqual(rep["summary"]["phrase_conflicts_count"], 1)
        self.assertEqual(rep["summary"]["blocked_positives_count"], 1)
        self.assertEqual(rep["conflicts"][0]["blocked_positive"], "book free dental consultation")

    def test_03_negative_exact_blocks_only_identical_keyword(self):
        rep = detect_negative_keyword_conflicts(
            positive_keywords=["[teeth whitening clinic]", "[teeth whitening clinic near me]"],
            negative_keywords=["[teeth whitening clinic]"],
            currency="USD",
            monthly_ad_spend=2000.0,
        )
        self.assertEqual(rep["summary"]["exact_conflicts_count"], 1)
        self.assertEqual(rep["summary"]["blocked_positives_count"], 1)
        self.assertEqual(rep["safe_positives"][0]["keyword"], "teeth whitening clinic near me")

    def test_04_clean_negatives_earn_grade_a_plus_and_preserve_all_negatives(self):
        rep = detect_negative_keyword_conflicts(
            positive_keywords=["[emergency dentist near me]", '"dental implants cost"'],
            negative_keywords=["jobs", '"salary guide"', "[diy crown repair]"],
            currency="GBP",
            monthly_ad_spend=3000.0,
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["conflict_grade"], "A+")
        self.assertEqual(rep["summary"]["total_conflicts_count"], 0)
        self.assertEqual(rep["summary"]["clean_negatives_count"], 3)

    def test_05_csv_and_dash_prefix_syntax_parsing_for_negatives(self):
        rep = detect_negative_keyword_conflicts(
            positive_keywords="Positive keyword\nfree trial crm,PHRASE\ncrm pricing,EXACT",
            negative_keywords="Negative keyword\n-free,BROAD\n-[crm pricing]\n-jobs",
            currency="EUR",
            monthly_ad_spend=4000.0,
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["summary"]["broad_conflicts_count"], 1)
        self.assertEqual(rep["summary"]["exact_conflicts_count"], 1)
        self.assertEqual(rep["summary"]["clean_negatives_count"], 1)
        self.assertEqual(rep["clean_negatives"][0]["keyword"], "jobs")
        self.assertEqual(rep["conflict_grade"], "F")

    def test_06_empty_positives_or_negatives_raises_value_error(self):
        with self.assertRaises(ValueError):
            detect_negative_keyword_conflicts("", "free\njobs")
        with self.assertRaises(ValueError):
            detect_negative_keyword_conflicts("[dentist near me]", "   ")

    def test_07_workspace_audit_reads_saved_negative_library_and_currency(self):
        ws_id = self._seed_ws("bakery-saved-lib", currency="INR")
        add_workspace_negative_keywords(ws_id, ["free", "jobs", "recipe"], match_type="BROAD", db_path=self.db_path)
        rep = run_workspace_negative_conflict_audit(
            ws_id,
            positive_keywords=['"gluten free cookies india"', "[keto almond bread]"],
            db_path=self.db_path,
        )
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["saved_library_count"], 3)
        self.assertEqual(rep["summary"]["blocked_positives_count"], 1)
        self.assertEqual(rep["summary"]["clean_negatives_count"], 2)
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])

    def test_08_workspace_audit_default_fallback_when_inputs_omitted(self):
        ws_id = self._seed_ws("bakery-defaults", currency="USD")
        rep = run_workspace_negative_conflict_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertGreaterEqual(rep["summary"]["positives_analyzed"], 4)
        self.assertGreaterEqual(rep["summary"]["negatives_analyzed"], 4)

    def test_09_workspace_audit_unknown_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_negative_conflict_audit("missing-ws-565", db_path=self.db_path)

    def test_10_conflict_free_csv_neutralizes_formula_injection_and_omits_blockers(self):
        rep = detect_negative_keyword_conflicts(
            positive_keywords=["[buy crm software]"],
            negative_keywords=["crm", "=SUM(A1:A5) jobs", "+CMD('calc') salary", "@HYPERLINK('x') diy"],
            campaign_name="=EVIL_CAMPAIGN",
        )
        csv_text = build_clean_negatives_conflict_free_csv(rep)
        self.assertIn("'=EVIL_CAMPAIGN", csv_text)
        self.assertIn("'=SUM(A1:A5) jobs", csv_text)
        self.assertIn("'+CMD('calc') salary", csv_text)
        self.assertIn("'@HYPERLINK('x') diy", csv_text)
        self.assertNotIn(",crm,", csv_text)
        self.assertIn(",Paused,VERIFIED_CONFLICT_FREE", csv_text)

    def test_11_conflict_html_escapes_xss_payloads(self):
        rep = detect_negative_keyword_conflicts(
            positive_keywords=["<script>alert(1)</script> free trial"],
            negative_keywords=["free"],
            campaign_name="<img src=x onerror=alert(2)>",
        )
        html_doc = build_negative_conflicts_audit_html(rep, agency_name="<svg onload=alert(3)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(2)>", html_doc)
        self.assertNotIn("<svg onload=alert(3)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(3)&gt;", html_doc)

    def test_12_public_api_negative_conflicts_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "positive_keywords": '[free dental consultation]\n[emergency dentist near me]',
            "negative_keywords": 'free\n"jobs"\nsalary',
            "currency": "USD",
            "monthly_ad_spend": 3000.0,
            "campaign_name": "Dental Core Search",
        }
        r_json = client.post("/tools/negative-conflicts", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.76")
        self.assertEqual(jb["conflict_audit"]["summary"]["total_conflicts_count"], 1)
        self.assertEqual(jb["conflict_audit"]["summary"]["clean_negatives_count"], 2)

        r_html = client.post("/tools/negative-conflicts?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Dental Core Search", r_html.text)

        r_csv = client.post("/tools/negative-conflicts?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn("VERIFIED_CONFLICT_FREE", r_csv.text)

        r_md = client.post("/tools/negative-conflicts?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Negative Keyword Conflict Audit", r_md.text)

    def test_13_public_api_negative_conflicts_rejects_empty_list_422(self):
        client = TestClient(app)
        r = client.post("/tools/negative-conflicts", json={"positive_keywords": "  ", "negative_keywords": "free"})
        self.assertEqual(r.status_code, 422)

    def test_14_workspace_api_negative_conflicts_all_formats_and_404(self):
        ws_id = self._seed_ws("api-ncf-ws", currency="GBP")
        add_workspace_negative_keywords(ws_id, ["free", "reddit"], match_type="BROAD", db_path=self.db_path)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/negative-conflicts", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.76")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["conflict_audit"]["currency"], "GBP")

            r_csv = client.post(f"/workspaces/{ws_id}/negative-conflicts?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])

            r_html = client.post(f"/workspaces/{ws_id}/negative-conflicts?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("PureBite Bakery", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/negative-conflicts?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Negative Keyword Conflict Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-565/negative-conflicts", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_15_workspace_api_negative_conflicts_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-ncf-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage565-secret-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/negative-conflicts", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/negative-conflicts",
                json={},
                headers={"X-API-Key": "stage565-secret-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_16_openapi_spec_reaches_76_routes_and_v5_65(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.76")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.76")
        self.assertGreaterEqual(len(spec["paths"]), 76)
        self.assertIn("/tools/negative-conflicts", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/negative-conflicts", spec["paths"])

    def test_17_public_metrics_summary_reports_640_tests_76_routes_32_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.76")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 76)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 32)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 640)
            self.assertIn("conflicts.html", body["links"]["negative_conflicts"])

    def test_18_conflicts_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "conflicts.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Negative Keyword Conflict Detector",
            'data-ncf-preset="local_clinic"',
            'data-ncf-preset="b2b_saas"',
            'data-ncf-preset="d2c_ecom"',
            "https://stratamark-ai-api.onrender.com/tools/negative-conflicts",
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

    def test_19_conflicts_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "conflicts.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in (
            "parseKeywordList",
            "negativeBlocksPositive",
            "detectNegativeConflicts",
            "buildConflictFreeCsv",
            "buildConflictsMarkdown",
            "buildConflictsPrintHtml",
        ):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "conflicts_inline.js"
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

const rep = ctx.detectNegativeConflicts({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  spend: 3000,
  positivesRaw: "[free dental consultation]\n[emergency dentist near me]",
  negativesRaw: "free\n=SUM(A1) jobs"
});
if (rep.summary.total_conflicts_count !== 1) throw new Error("Expected 1 conflict");
if (rep.summary.clean_negatives_count !== 1) throw new Error("Expected 1 clean negative");

const csv = ctx.buildConflictFreeCsv(rep);
if (!csv.includes("'=EVIL_CAMP") || !csv.includes("'=SUM(A1) jobs")) {
  throw new Error("CSV formula neutralization failed: " + csv);
}
const html = ctx.buildConflictsPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildConflictsMarkdown(rep);
if (!md.includes("# Negative Keyword Conflict Audit")) throw new Error("Markdown missing heading");
console.log("NODE_VM_CONFLICTS_OK");
"""
            harness_file = Path(self.tmp.name) / "ncf_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_CONFLICTS_OK", run.stdout)

    def test_20_sitemap_reaches_32_urls_and_docs_crosslink_conflicts(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertGreaterEqual(len(locs), 32)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/conflicts.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("conflicts.html", doc_txt, msg=f"{doc_name} missing conflicts.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("conflicts.html", readme)


if __name__ == "__main__":
    unittest.main()
