"""Stage 5.71 Automated Tests (20 tests -> 760 / 760 CI Tests · 88 OpenAPI Routes · 38 SEO Pages).

Verifies Google Ads Performance Max (PMax) Brand Cannibalization & Asset Group Guardrail Auditor:
  - Locked non-brand PMax (Brand Exclusions + URL Expansion OFF + 2+ videos + signals + negatives + apps excluded) -> 100/100 A+
  - Brand-cannibalizing PMax (Brand Exclusions OFF + URL Expansion ON no excl + 0 videos) -> Grade D, true non-brand ROAS < reported ROAS
  - Multi-currency USD / GBP / EUR / INR reclaimable monthly/annual spend & 30.4x daily cap math
  - Workspace PMax audit grounding (real budget, currency, saved workspace negative library count, seal) + 404 + X-API-Key auth
  - Formula-injection-safe PAUSED PMax Guardrails CSV & XSS-safe printable HTML/PDF audit
  - 88 documented OpenAPI 3.0.3 routes (POST /tools/pmax-auditor & POST /workspaces/{id}/pmax-audit)
  - 38th SEO page (docs/pmax-audit.html) structure, JSON-LD, Node syntax + live VM execution, 38-URL sitemap.xml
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
    ensure_workspace,
    evaluate_google_ads_pmax_audit,
    run_workspace_pmax_audit,
    update_workspace_settings,
)
from utils.exports import build_pmax_audit_html, build_pmax_guardrails_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage571PmaxAuditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_71_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "pmax-ws-in", currency: str = "INR"):
        ensure_workspace(
            name="PureRoast India",
            workspace_id=ws_id,
            plan_tier="AGENCY",
            max_monthly_budget=250000.0,
            max_daily_budget=7500.0,
            monthly_budget=200000.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="PureRoast India",
            currency=currency,
            monthly_budget=200000.0,
            max_monthly_budget=250000.0,
            max_daily_budget=7500.0,
            landing_url="https://pureroast.in/shop",
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(
            workspace_id=ws_id,
            keywords=["free", "jobs", "salary", "login", "support", "reddit", "diy", "pdf", "wholesale", "cheap", "refund"],
            match_type="PHRASE",
            category="PMax Account Negatives",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_fully_locked_non_brand_pmax_scores_100_grade_a_plus(self):
        rep = evaluate_google_ads_pmax_audit(
            brand_exclusions_applied=True,
            estimated_brand_spend_pct=0.0,
            url_expansion_enabled=False,
            url_exclusions_configured=True,
            custom_video_count=3,
            has_audience_signals=True,
            has_customer_match_list=True,
            account_negatives_count=25,
            mobile_app_placements_excluded=True,
            asset_groups_count=4,
            separate_brand_search_campaign=True,
            reported_roas=4.9,
            monthly_ad_spend=200000.0,
            currency="INR",
        )
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["pmax_score"], 100)
        self.assertEqual(rep["pmax_grade"], "A+")
        self.assertEqual(rep["summary"]["estimated_true_nonbrand_roas"], 4.9)
        self.assertEqual(rep["summary"]["brand_cannibalized_monthly_spend"], 0.0)
        self.assertEqual(rep["summary"]["critical_leaks_count"], 0)

    def test_02_brand_cannibalizing_pmax_uncovers_lower_true_nonbrand_roas_and_3_critical_leaks(self):
        rep = evaluate_google_ads_pmax_audit(
            brand_exclusions_applied=False,
            estimated_brand_spend_pct=40.0,
            url_expansion_enabled=True,
            url_exclusions_configured=False,
            custom_video_count=0,
            has_audience_signals=False,
            has_customer_match_list=False,
            account_negatives_count=0,
            mobile_app_placements_excluded=False,
            asset_groups_count=1,
            separate_brand_search_campaign=False,
            reported_roas=6.2,
            monthly_ad_spend=6000.0,
            currency="USD",
        )
        self.assertEqual(rep["pmax_grade"], "D")
        self.assertEqual(rep["summary"]["critical_leaks_count"], 3)
        self.assertLess(rep["summary"]["estimated_true_nonbrand_roas"], 6.2)
        self.assertAlmostEqual(rep["summary"]["brand_cannibalized_monthly_spend"], 2400.0, places=2)
        self.assertGreater(rep["summary"]["total_monthly_reclaimable_spend"], 1500.0)

    def test_03_single_video_and_url_expansion_with_exclusions_triggers_warn_not_critical(self):
        rep = evaluate_google_ads_pmax_audit(
            brand_exclusions_applied=True,
            url_expansion_enabled=True,
            url_exclusions_configured=True,
            custom_video_count=1,
            has_audience_signals=True,
            has_customer_match_list=True,
            account_negatives_count=15,
            mobile_app_placements_excluded=True,
            asset_groups_count=2,
            separate_brand_search_campaign=True,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["summary"]["critical_leaks_count"], 0)
        self.assertEqual(rep["pillars"][1]["status"], "WARN")
        self.assertEqual(rep["pillars"][2]["status"], "WARN")
        self.assertEqual(rep["pmax_grade"], "A")

    def test_04_euro_currency_safe_daily_cap_30_4x_and_markdown_output(self):
        rep = evaluate_google_ads_pmax_audit(
            brand_exclusions_applied=False,
            estimated_brand_spend_pct=30.0,
            monthly_ad_spend=3040.0,
            currency="EUR",
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)
        self.assertIn("€", rep["markdown_report"])

    def test_05_zero_custom_videos_flags_auto_slideshow_trap_in_fixes(self):
        rep = evaluate_google_ads_pmax_audit(custom_video_count=0, currency="USD")
        self.assertEqual(rep["pillars"][2]["status"], "CRITICAL")
        self.assertTrue(any("youtube videos" in f.lower() for f in rep["recommended_fixes"]))

    def test_06_workspace_audit_reads_real_budget_currency_and_saved_negative_library(self):
        ws_id = self._seed_ws("ws-pmax-in", currency="INR")
        rep = run_workspace_pmax_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["workspace_name"], "PureRoast India")
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["summary"]["monthly_ad_spend"], 200000.0)
        self.assertGreaterEqual(rep["saved_workspace_negatives_count"], 11)
        self.assertEqual(rep["pmax_score"], 100)
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])

    def test_07_workspace_audit_leaky_override_uncovers_brand_cannibalization(self):
        ws_id = self._seed_ws("ws-pmax-leak", currency="INR")
        rep = run_workspace_pmax_audit(
            ws_id,
            brand_exclusions_applied=False,
            estimated_brand_spend_pct=35.0,
            custom_video_count=0,
            reported_roas=6.0,
            db_path=self.db_path,
        )
        self.assertLess(rep["summary"]["estimated_true_nonbrand_roas"], 6.0)
        self.assertGreater(rep["summary"]["brand_cannibalized_monthly_spend"], 50000.0)

    def test_08_workspace_audit_missing_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_pmax_audit("missing-ws-571", db_path=self.db_path)

    def test_09_guardrails_csv_neutralizes_formula_injection_and_locks_paused(self):
        rep = evaluate_google_ads_pmax_audit(campaign_name="=CMD('calc') PMax", currency="USD")
        csv_text = build_pmax_guardrails_csv(rep)
        self.assertIn("'=CMD('calc') PMax", csv_text)
        self.assertIn(",Paused", csv_text)
        self.assertNotIn(",Enabled", csv_text)
        self.assertIn("Brand Exclusion", csv_text)

    def test_10_audit_html_escapes_xss_payloads(self):
        rep = evaluate_google_ads_pmax_audit(campaign_name="<script>alert(1)</script> PMax", currency="USD")
        html_doc = build_pmax_audit_html(rep, agency_name="<svg onload=alert(2)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<svg onload=alert(2)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(2)&gt;", html_doc)

    def test_11_public_api_87th_route_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "brand_exclusions_applied": True,
            "url_expansion_enabled": False,
            "custom_video_count": 2,
            "has_audience_signals": True,
            "has_customer_match_list": True,
            "account_negatives_count": 20,
            "mobile_app_placements_excluded": True,
            "asset_groups_count": 3,
            "separate_brand_search_campaign": True,
            "reported_roas": 5.0,
            "monthly_ad_spend": 5000.0,
            "currency": "USD",
            "campaign_name": "Clean Non-Brand PMax",
        }
        r_json = client.post("/tools/pmax-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.87")
        self.assertEqual(jb["pmax_audit"]["pmax_score"], 100)
        self.assertEqual(jb["pmax_audit"]["pmax_grade"], "A+")

        r_html = client.post("/tools/pmax-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Clean Non-Brand PMax", r_html.text)

        r_csv = client.post("/tools/pmax-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused", r_csv.text)

        r_md = client.post("/tools/pmax-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Performance Max", r_md.text)

    def test_12_public_api_pmax_auditor_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/pmax-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_88th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-pmax-ws", currency="INR")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/pmax-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.87")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["pmax_audit"]["currency"], "INR")

            r_csv = client.post(f"/workspaces/{ws_id}/pmax-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/pmax-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("PureRoast India", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/pmax-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Performance Max", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-571/pmax-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_88th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-pmax-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage571-pmax-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/pmax-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/pmax-audit",
                json={},
                headers={"X-API-Key": "stage571-pmax-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_88_routes_and_v5_71(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.87")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.87")
        self.assertGreaterEqual(len(spec["paths"]), 88)
        self.assertIn("/tools/pmax-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/pmax-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_760_tests_88_routes_38_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.87")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 88)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 38)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 760)
            self.assertIn("pmax-audit.html", body["links"]["pmax_auditor"])

    def test_17_pmax_audit_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "pmax-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Performance Max (PMax) Brand Cannibalization Auditor",
            'data-pm-preset="brand_cannibal_ecom"',
            'data-pm-preset="uk_lead_pmax"',
            'data-pm-preset="locked_d2c_in"',
            "https://stratamark-ai-api.onrender.com/tools/pmax-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/pmax-audit.html",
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

    def test_18_pmax_audit_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "pmax-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluatePmaxAudit", "buildPmaxCsv", "buildPmaxMarkdown", "buildPmaxPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "pmax_audit_inline.js"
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

const rep = ctx.evaluatePmaxAudit({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  spend: 6000,
  roas: 6.2,
  brandPct: 40,
  videos: 0,
  negs: 0,
  groups: 1,
  brandExcl: false,
  urlExp: true,
  urlExcl: false,
  audSig: false,
  custMatch: false,
  appExcl: false,
  sepBrand: false
});
if (rep.summary.critical_leaks_count !== 3) throw new Error("Expected 3 critical leaks");
if (rep.summary.estimated_true_nonbrand_roas >= 6.2) throw new Error("Expected lower true non-brand ROAS");

const csv = ctx.buildPmaxCsv(rep);
if (!csv.includes("'=EVIL_CAMP")) throw new Error("CSV formula neutralization failed: " + csv);
if (!csv.includes('"Paused"')) throw new Error("CSV missing Paused status");

const html = ctx.buildPmaxPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildPmaxMarkdown(rep);
if (!md.includes("# Google Ads Performance Max")) throw new Error("Markdown missing heading");
console.log("NODE_VM_PMAX_AUDIT_OK");
"""
            harness_file = Path(self.tmp.name) / "pm_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_PMAX_AUDIT_OK", run.stdout)

    def test_19_app_py_wires_lazy_pmax_downloads_and_sentry_release_v5(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.',
            "run_workspace_pmax_audit",
            "build_pmax_audit_html",
            "build_pmax_guardrails_csv",
            "dl_pmax_audit_html_",
            "dl_pmax_audit_csv_",
            "Downloads)",
        ):
            self.assertIn(token, app_src)

    def test_20_sitemap_reaches_38_urls_and_docs_crosslink_pmax_audit(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertGreaterEqual(len(locs), 38)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/pmax-audit.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("pmax-audit.html", doc_txt, msg=f"{doc_name} missing pmax-audit.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("pmax-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 760)


if __name__ == "__main__":
    unittest.main()
