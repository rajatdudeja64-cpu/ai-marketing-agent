"""Stage 5.68 Automated Tests (20 tests -> HISTORIC 700 / 700 CI Tests Milestone · 82 OpenAPI Routes · 35 SEO Pages).

Verifies Google Ads Ad Group Structure & STAG (Single Theme Ad Group) Granularity Grader:
  - Tight STAG structure scoring A+ (90-100) with zero bloat, high theme cohesion & exact/phrase anchors
  - Bloated kitchen-sink ad groups (>12 keywords), mixed-intent theme cohesion drop, auto-split STAG blueprint
  - Broad-only bleed detection, 0-RSA & >3-RSA coverage penalties
  - Cross-ad-group duplicate keyword cannibalization & non-buyer poison stripping (free/jobs/salary/diy/reddit)
  - Multi-currency USD / GBP / EUR / INR CPC savings & extra monthly clicks inside the same hard cap
  - Workspace STAG audit grounding (currency, budget, seal) + 404 + X-API-Key auth
  - Formula-injection-safe PAUSED Google Ads Editor STAG CSV & XSS-safe printable HTML/PDF audit
  - 82 documented OpenAPI 3.0.3 routes (POST /tools/ad-groups-grader & POST /workspaces/{id}/ad-groups-audit)
  - 35th SEO page (docs/ad-groups.html) structure, JSON-LD, Node syntax + live VM execution, 35-URL sitemap.xml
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
    evaluate_google_ads_ad_groups,
    run_workspace_ad_groups_audit,
    update_workspace_settings,
)
from utils.exports import build_ad_groups_audit_html, build_ad_groups_stag_editor_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage568AdGroupsStagGraderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_68_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "stag-ws-eur", currency: str = "EUR"):
        ensure_workspace(
            name="NordicCare Dental EU",
            workspace_id=ws_id,
            plan_tier="AGENCY",
            max_monthly_budget=6000.0,
            max_daily_budget=190.0,
            monthly_budget=4800.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="NordicCare Dental EU",
            currency=currency,
            monthly_budget=4800.0,
            max_monthly_budget=6000.0,
            max_daily_budget=190.0,
            landing_url="https://nordiccare.eu/implants",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_clean_stag_architecture_scores_100_grade_a_plus(self):
        rep = evaluate_google_ads_ad_groups(
            ad_groups=[
                {
                    "ad_group": "STAG - Dental Implants",
                    "rsa_count": 2,
                    "keywords": [
                        "[dental implants cost]",
                        "[titanium dental implants]",
                        '"dental implants clinic"',
                        '"best dental implants"',
                    ],
                },
                {
                    "ad_group": "STAG - Teeth Whitening",
                    "rsa_count": 2,
                    "keywords": [
                        "[teeth whitening clinic]",
                        "[laser teeth whitening]",
                        '"professional teeth whitening"',
                    ],
                },
            ],
            monthly_ad_spend=4000.0,
            avg_cpc=4.0,
            currency="USD",
        )
        self.assertEqual(rep["structure_score"], 100)
        self.assertEqual(rep["structure_grade"], "A+")
        self.assertEqual(rep["summary"]["bloated_groups_count"], 0)
        self.assertEqual(rep["summary"]["mixed_theme_groups_count"], 0)
        self.assertEqual(rep["summary"]["duplicate_cross_group_count"], 0)
        self.assertEqual(rep["summary"]["poison_keywords_count"], 0)

    def test_02_bloated_kitchen_sink_broad_group_detected_and_auto_split_to_paused_stags(self):
        lines = "\n".join([
            "All Dental | emergency dentist near me | BROAD | 1",
            "All Dental | urgent toothache extraction | BROAD | 1",
            "All Dental | teeth whitening clinic | BROAD | 1",
            "All Dental | laser whitening gel | BROAD | 1",
            "All Dental | dental implants cost | BROAD | 1",
            "All Dental | titanium tooth implant | BROAD | 1",
            "All Dental | invisalign clear aligners | BROAD | 1",
            "All Dental | pediatric kids dentist | BROAD | 1",
            "All Dental | root canal specialist | BROAD | 1",
            "All Dental | veneers smile makeover | BROAD | 1",
            "All Dental | wisdom teeth removal | BROAD | 1",
            "All Dental | orthodontist braces clinic | BROAD | 1",
            "All Dental | free dental checkup clinic | BROAD | 1",
            "All Dental | dental assistant jobs salary | BROAD | 1",
        ])
        rep = evaluate_google_ads_ad_groups(lines, monthly_ad_spend=3200.0, avg_cpc=4.0, currency="USD")
        self.assertEqual(rep["summary"]["bloated_groups_count"], 1)
        self.assertEqual(rep["summary"]["mixed_theme_groups_count"], 1)
        self.assertEqual(rep["summary"]["poison_keywords_count"], 2)
        self.assertIn(rep["structure_grade"], ("C", "D"))
        self.assertGreater(rep["summary"]["recommended_stag_count"], 2)
        self.assertGreater(rep["summary"]["est_cpc_reduction_pct"], 10.0)
        self.assertGreater(rep["summary"]["est_extra_clicks_same_cap"], 0)
        # Poison keywords excluded from clean PAUSED STAG blueprint
        bp_kws = [r["keyword"].lower() for r in rep["recommended_stag_blueprint"]]
        self.assertFalse(any("free" in k or "jobs" in k for k in bp_kws))
        self.assertTrue(all(r["status"] == "Paused" for r in rep["recommended_stag_blueprint"]))

    def test_03_cross_group_duplicate_keyword_cannibalization_detected(self):
        lines = (
            "Core Software | [bookkeeping software] | EXACT | 2\n"
            "Core Software | [bookkeeping automation] | EXACT | 2\n"
            "UK Demos | [bookkeeping software] | EXACT | 2\n"
            "UK Demos | [bookkeeping demo] | EXACT | 2"
        )
        rep = evaluate_google_ads_ad_groups(lines, currency="GBP")
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["summary"]["duplicate_cross_group_count"], 1)
        self.assertEqual(rep["cross_group_duplicates"][0]["keyword"], "bookkeeping software")
        self.assertEqual(len(rep["cross_group_duplicates"][0]["ad_groups"]), 2)

    def test_04_rsa_coverage_gaps_zero_and_excessive_penalized(self):
        rep = evaluate_google_ads_ad_groups(
            ad_groups=[
                {"ad_group": "Zero Ads Group", "rsa_count": 0, "keywords": ["[audit tool]", "[audit software]", "[audit checker]"]},
                {"ad_group": "Too Many RSAs", "rsa_count": 5, "keywords": ["[guardrail tool]", "[guardrail software]", "[guardrail caps]"]},
            ],
            currency="EUR",
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["summary"]["rsa_gap_groups_count"], 2)
        self.assertLess(rep["pillar_scores"]["rsa_coverage"]["score"], 15)

    def test_05_multi_currency_inr_csv_header_skipped_and_markdown_formatted(self):
        raw_csv = (
            "Ad Group,Keyword,Match Type,RSA Count\n"
            "STAG - Coffee,[single origin coffee],EXACT,2\n"
            "STAG - Coffee,[specialty coffee beans],EXACT,2\n"
            "STAG - Coffee,\"roasted coffee online\",PHRASE,2\n"
        )
        rep = evaluate_google_ads_ad_groups(raw_csv, monthly_ad_spend=180000.0, avg_cpc=36.0, currency="INR")
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["summary"]["total_keywords"], 3)
        self.assertIn("₹180,000/mo", rep["markdown_report"])

    def test_06_empty_input_raises_value_error(self):
        with self.assertRaises(ValueError):
            evaluate_google_ads_ad_groups("   \n  ")

    def test_07_workspace_audit_grounds_in_stored_currency_budget_and_seal(self):
        ws_id = self._seed_ws("ws-stag-eu", currency="EUR")
        rep = run_workspace_ad_groups_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["workspace_name"], "NordicCare Dental EU")
        self.assertEqual(rep["currency"], "EUR")
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["summary"]["monthly_ad_spend"], 4800.0)
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])
        self.assertEqual(rep["security_attestation"]["google_ads_default"], "PAUSED")

    def test_08_workspace_audit_missing_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_ad_groups_audit("missing-ws-568", db_path=self.db_path)

    def test_09_stag_editor_csv_neutralizes_formula_injection_and_locks_paused(self):
        rep = evaluate_google_ads_ad_groups(
            ad_groups=[
                {"ad_group": "+SUM(A1:A5) Group", "rsa_count": 2, "keywords": ["=HYPERLINK(1)", "@IMPORT(2)"]},
            ],
            campaign_name="=CMD('calc') Search",
            currency="USD",
        )
        csv_text = build_ad_groups_stag_editor_csv(rep)
        self.assertIn("'=CMD('calc') Search", csv_text)
        self.assertIn("'+SUM(A1:A5) Group", csv_text)
        self.assertIn("'=HYPERLINK(1)", csv_text)
        self.assertIn("'@IMPORT(2)", csv_text)
        self.assertIn(",Paused", csv_text)
        self.assertNotIn(",Enabled", csv_text)

    def test_10_audit_html_escapes_xss_payloads(self):
        rep = evaluate_google_ads_ad_groups(
            ad_groups=[{"ad_group": "<img src=x onerror=alert(2)>", "rsa_count": 1, "keywords": ["[safe keyword]"]}],
            campaign_name="<script>alert(1)</script> Core",
            currency="USD",
        )
        html_doc = build_ad_groups_audit_html(rep, agency_name="<svg onload=alert(3)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(2)>", html_doc)
        self.assertNotIn("<svg onload=alert(3)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(3)&gt;", html_doc)

    def test_11_public_api_81st_route_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "ad_groups": "STAG - Implants | [dental implants cost] | EXACT | 2\nSTAG - Implants | [dental implants clinic] | EXACT | 2\nSTAG - Implants | \"dental implants specialist\" | PHRASE | 2",
            "monthly_ad_spend": 3000.0,
            "avg_cpc": 4.0,
            "currency": "USD",
            "campaign_name": "Implant Search STAG",
        }
        r_json = client.post("/tools/ad-groups-grader", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.69")
        self.assertEqual(jb["ad_groups_audit"]["structure_grade"], "A+")

        r_html = client.post("/tools/ad-groups-grader?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Implant Search STAG", r_html.text)

        r_csv = client.post("/tools/ad-groups-grader?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused", r_csv.text)

        r_md = client.post("/tools/ad-groups-grader?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Ad Group Structure", r_md.text)

    def test_12_public_api_ad_groups_rejects_empty_keywords_422(self):
        client = TestClient(app)
        r = client.post("/tools/ad-groups-grader", json={"ad_groups": "   "})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_82nd_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-stag-ws", currency="EUR")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/ad-groups-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.69")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["ad_groups_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/ad-groups-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/ad-groups-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("NordicCare Dental EU", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/ad-groups-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Ad Group Structure", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-568/ad-groups-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_82nd_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-stag-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage568-700-tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/ad-groups-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/ad-groups-audit",
                json={},
                headers={"X-API-Key": "stage568-700-tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_82_routes_and_v5_68(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.69")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.69")
        self.assertGreaterEqual(len(spec["paths"]), 82)
        self.assertIn("/tools/ad-groups-grader", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/ad-groups-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_700_tests_82_routes_35_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.69")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 82)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 35)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 700)
            self.assertIn("ad-groups.html", body["links"]["ad_groups_grader"])

    def test_17_ad_groups_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "ad-groups.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Ad Group Structure &amp; STAG Granularity Grader",
            'data-ag-preset="bloated_clinic"',
            'data-ag-preset="mixed_saas"',
            'data-ag-preset="clean_stag_ecom"',
            "https://stratamark-ai-api.onrender.com/tools/ad-groups-grader",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ad-groups.html",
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

    def test_18_ad_groups_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "ad-groups.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAdGroups", "buildAdGroupsCsv", "buildAdGroupsMarkdown", "buildAdGroupsPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "ad_groups_inline.js"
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

const rep = ctx.evaluateAdGroups({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  spend: 3000,
  cpc: 4.0,
  lines: [
    "+GROUP | =HYPER(1) | BROAD | 1",
    "+GROUP | dental implants cost | BROAD | 1",
    "+GROUP | teeth whitening clinic | BROAD | 1",
    "+GROUP | free dental checkup | BROAD | 1",
    "Other Group | dental implants cost | EXACT | 2"
  ].join("\n")
});
if (rep.summary.duplicate_cross_group_count !== 1) throw new Error("Expected 1 cross-group duplicate");
if (rep.summary.poison_keywords_count !== 1) throw new Error("Expected 1 poison keyword");

const csv = ctx.buildAdGroupsCsv(rep);
if (!csv.includes("'=EVIL_CAMP") || !csv.includes("'=HYPER(1)")) throw new Error("CSV formula neutralization failed: " + csv);
if (!csv.includes('"Paused"')) throw new Error("CSV missing Paused status");

const html = ctx.buildAdGroupsPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildAdGroupsMarkdown(rep);
if (!md.includes("# Google Ads Ad Group Structure")) throw new Error("Markdown missing heading");
console.log("NODE_VM_AD_GROUPS_OK");
"""
            harness_file = Path(self.tmp.name) / "ag_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_AD_GROUPS_OK", run.stdout)

    def test_19_app_py_wires_lazy_stag_downloads_and_sentry_release_v5_68(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.6',
            "run_workspace_ad_groups_audit",
            "build_ad_groups_audit_html",
            "build_ad_groups_stag_editor_csv",
            "dl_ad_groups_html_",
            "dl_ad_groups_csv_",
            "Downloads)",
        ):
            self.assertIn(token, app_src)

    def test_20_sitemap_reaches_35_urls_and_docs_crosslink_ad_groups(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertGreaterEqual(len(locs), 35)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ad-groups.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("ad-groups.html", doc_txt, msg=f"{doc_name} missing ad-groups.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("ad-groups.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 700)


if __name__ == "__main__":
    unittest.main()
