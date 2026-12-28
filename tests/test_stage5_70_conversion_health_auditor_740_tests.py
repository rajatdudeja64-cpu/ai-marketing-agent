"""Stage 5.70 Automated Tests (20 tests -> 740 / 740 CI Tests · 86 OpenAPI Routes · 37 SEO Pages).

Verifies Google Ads Conversion Tracking, Primary-Action Hygiene & Enhanced Conversions Health Auditor:
  - Clean buyer-only Primary actions + Count aligned + Enhanced + GCLID + Consent v2 + DDA -> 100/100 Grade A+ & Smart Bidding Safe
  - Micro-conversion inflation (Page View / Button Click set as Primary) + Count='Every' lead double-counting -> Grade D & Smart Bidding BLOCKED
  - E-commerce dynamic transaction values & Count='Every' enforcement (vs Count='One' critical flag)
  - UK/EU GBP/EUR strict Consent Mode v2 critical compliance flag & GCLID redirect stripping detection
  - Workspace audit grounding (real currency, budget, seal) + 404 + X-API-Key auth
  - Formula-injection-safe PAUSED-Review Blueprint CSV & XSS-safe printable HTML/PDF audit
  - 86 documented OpenAPI 3.0.3 routes (POST /tools/conversion-health & POST /workspaces/{id}/conversion-health-audit)
  - 37th SEO page (docs/conversion-health.html) structure, JSON-LD, Node syntax + live VM execution, 37-URL sitemap.xml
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
    evaluate_google_ads_conversion_health,
    run_workspace_conversion_health_audit,
    update_workspace_settings,
)
from utils.exports import build_conversion_health_audit_html, build_conversion_health_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage570ConversionHealthAuditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_70_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "conv-ws-eur", currency: str = "EUR"):
        ensure_workspace(
            name="BerlinMed Clinic DE",
            workspace_id=ws_id,
            plan_tier="AGENCY",
            max_monthly_budget=8000.0,
            max_daily_budget=250.0,
            monthly_budget=5500.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="BerlinMed Clinic DE",
            currency=currency,
            monthly_budget=5500.0,
            max_monthly_budget=8000.0,
            max_daily_budget=250.0,
            landing_url="https://berlinmed.de/termin",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_clean_first_party_ecommerce_signal_scores_100_grade_a_plus_and_smart_bidding_safe(self):
        rep = evaluate_google_ads_conversion_health(
            primary_actions=["Completed Order Purchase"],
            business_model="ecommerce",
            count_setting="every",
            has_dynamic_values=True,
            enhanced_conversions_enabled=True,
            auto_tagging_enabled=True,
            redirect_preserves_gclid=True,
            consent_mode_v2_enabled=True,
            data_driven_attribution=True,
            click_window_days=30,
            reported_monthly_conversions=90,
            monthly_ad_spend=180000.0,
            currency="INR",
        )
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["tracking_score"], 100)
        self.assertEqual(rep["tracking_grade"], "A+")
        self.assertTrue(rep["summary"]["smart_bidding_safe_to_enable"])
        self.assertEqual(rep["summary"]["critical_flags_count"], 0)
        self.assertEqual(rep["summary"]["micro_conversion_leaks_count"], 0)
        self.assertEqual(rep["summary"]["est_monthly_bad_signal_exposure"], 0.0)

    def test_02_micro_conversion_inflation_and_lead_count_every_blocks_smart_bidding(self):
        rep = evaluate_google_ads_conversion_health(
            primary_actions="Lead Form Submit\nPage View\nButton Click",
            business_model="local_service",
            count_setting="every",
            enhanced_conversions_enabled=False,
            auto_tagging_enabled=True,
            redirect_preserves_gclid=True,
            consent_mode_v2_enabled=False,
            data_driven_attribution=False,
            click_window_days=7,
            reported_monthly_conversions=65,
            monthly_ad_spend=3000.0,
            currency="USD",
        )
        self.assertEqual(rep["tracking_grade"], "D")
        self.assertFalse(rep["summary"]["smart_bidding_safe_to_enable"])
        self.assertEqual(rep["summary"]["micro_conversion_leaks_count"], 2)
        self.assertGreaterEqual(rep["summary"]["critical_flags_count"], 2)
        self.assertGreater(rep["summary"]["est_monthly_bad_signal_exposure"], 500.0)
        # Blueprint demotes Page View & Button Click to Secondary
        sec_rows = [b for b in rep["conversion_action_blueprint"] if "Secondary" in b["optimization_tier"]]
        self.assertEqual(len(sec_rows), 2)

    def test_03_uk_gbp_account_missing_consent_mode_v2_triggers_critical_compliance_flag(self):
        rep = evaluate_google_ads_conversion_health(
            primary_actions=["Booked Demo Call"],
            business_model="saas_demo",
            count_setting="one",
            enhanced_conversions_enabled=True,
            auto_tagging_enabled=True,
            redirect_preserves_gclid=True,
            consent_mode_v2_enabled=False,
            data_driven_attribution=True,
            click_window_days=30,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["summary"]["critical_flags_count"], 1)
        self.assertFalse(rep["summary"]["smart_bidding_safe_to_enable"])
        self.assertEqual(rep["pillars"][4]["status"], "CRITICAL")

    def test_04_ecommerce_count_one_and_gclid_stripping_flagged_as_critical(self):
        rep = evaluate_google_ads_conversion_health(
            primary_actions=["Checkout Purchase"],
            business_model="ecommerce",
            count_setting="one",
            has_dynamic_values=False,
            auto_tagging_enabled=True,
            redirect_preserves_gclid=False,
            consent_mode_v2_enabled=True,
            currency="EUR",
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["pillars"][1]["status"], "CRITICAL")
        self.assertEqual(rep["pillars"][3]["status"], "CRITICAL")
        self.assertFalse(rep["summary"]["smart_bidding_safe_to_enable"])

    def test_05_empty_primary_actions_triggers_zero_purity_and_fallback_blueprint(self):
        rep = evaluate_google_ads_conversion_health(
            primary_actions="",
            business_model="lead_gen",
            count_setting="one",
            currency="USD",
        )
        self.assertEqual(rep["pillars"][0]["score"], 0)
        self.assertEqual(rep["pillars"][0]["status"], "CRITICAL")
        self.assertEqual(len(rep["conversion_action_blueprint"]), 1)
        self.assertEqual(rep["conversion_action_blueprint"][0]["action_name"], "Qualified Lead Form Submit")

    def test_06_workspace_audit_grounds_in_real_currency_budget_and_seal(self):
        ws_id = self._seed_ws("ws-conv-de", currency="EUR")
        rep = run_workspace_conversion_health_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["workspace_name"], "BerlinMed Clinic DE")
        self.assertEqual(rep["currency"], "EUR")
        self.assertEqual(rep["symbol"], "€")
        self.assertEqual(rep["summary"]["monthly_ad_spend"], 5500.0)
        self.assertTrue(rep["summary"]["smart_bidding_safe_to_enable"])
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])
        self.assertEqual(rep["security_attestation"]["google_ads_default"], "PAUSED")

    def test_07_workspace_audit_custom_micro_conversion_override_flags_inflation(self):
        ws_id = self._seed_ws("ws-conv-infl", currency="EUR")
        rep = run_workspace_conversion_health_audit(
            ws_id,
            primary_actions=["Lead Submit", "Scroll 50%"],
            count_setting="every",
            consent_mode_v2_enabled=False,
            db_path=self.db_path,
        )
        self.assertFalse(rep["summary"]["smart_bidding_safe_to_enable"])
        self.assertEqual(rep["summary"]["micro_conversion_leaks_count"], 1)

    def test_08_workspace_audit_missing_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_conversion_health_audit("missing-ws-570", db_path=self.db_path)

    def test_09_blueprint_csv_neutralizes_formula_injection_and_locks_paused_review(self):
        rep = evaluate_google_ads_conversion_health(
            primary_actions=["=HYPERLINK(1)", "+SUM(A1:A5) Page View"],
            campaign_name="=CMD('calc') Search",
            currency="USD",
        )
        csv_text = build_conversion_health_csv(rep)
        self.assertIn("'=CMD('calc') Search", csv_text)
        self.assertIn("'=HYPERLINK(1)", csv_text)
        self.assertIn("'+SUM(A1:A5) Page View", csv_text)
        self.assertIn(",Paused Review", csv_text)

    def test_10_audit_html_escapes_xss_payloads(self):
        rep = evaluate_google_ads_conversion_health(
            primary_actions=["<img src=x onerror=alert(2)> Lead"],
            campaign_name="<script>alert(1)</script> Tracking",
            currency="USD",
        )
        html_doc = build_conversion_health_audit_html(rep, agency_name="<svg onload=alert(3)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(2)>", html_doc)
        self.assertNotIn("<svg onload=alert(3)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(3)&gt;", html_doc)

    def test_11_public_api_85th_route_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "primary_actions": ["Booked Demo Call"],
            "business_model": "saas_demo",
            "count_setting": "one",
            "enhanced_conversions_enabled": True,
            "auto_tagging_enabled": True,
            "redirect_preserves_gclid": True,
            "consent_mode_v2_enabled": True,
            "data_driven_attribution": True,
            "click_window_days": 30,
            "reported_monthly_conversions": 42,
            "monthly_ad_spend": 4000.0,
            "currency": "USD",
            "campaign_name": "Clean SaaS Tracking",
        }
        r_json = client.post("/tools/conversion-health", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.70")
        self.assertEqual(jb["conversion_health_audit"]["tracking_score"], 100)
        self.assertEqual(jb["conversion_health_audit"]["tracking_grade"], "A+")

        r_html = client.post("/tools/conversion-health?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Clean SaaS Tracking", r_html.text)

        r_csv = client.post("/tools/conversion-health?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/conversion-health?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Conversion Tracking", r_md.text)

    def test_12_public_api_conversion_health_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/conversion-health", json={"monthly_ad_spend": -50})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_86th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-conv-ws", currency="EUR")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/conversion-health-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.70")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["conversion_health_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/conversion-health-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/conversion-health-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("BerlinMed Clinic DE", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/conversion-health-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Conversion Tracking", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-570/conversion-health-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_86th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-conv-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage570-signal-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/conversion-health-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/conversion-health-audit",
                json={},
                headers={"X-API-Key": "stage570-signal-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_86_routes_and_v5_70(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.70")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.70")
        self.assertGreaterEqual(len(spec["paths"]), 86)
        self.assertIn("/tools/conversion-health", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/conversion-health-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_740_tests_86_routes_37_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.70")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 86)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 37)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 740)
            self.assertIn("conversion-health.html", body["links"]["conversion_health_auditor"])

    def test_17_conversion_health_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "conversion-health.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Conversion Tracking &amp; Enhanced Conversions Health Auditor",
            'data-ch-preset="inflated_clinic"',
            'data-ch-preset="uk_saas_gap"',
            'data-ch-preset="clean_ecom_in"',
            "https://stratamark-ai-api.onrender.com/tools/conversion-health",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/conversion-health.html",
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

    def test_18_conversion_health_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "conversion-health.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateConversionHealth", "buildConversionHealthCsv", "buildConversionHealthMarkdown", "buildConversionHealthPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "conv_health_inline.js"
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

const rep = ctx.evaluateConversionHealth({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  model: "local_service",
  count: "every",
  spend: 3000,
  convs: 65,
  window: 7,
  actions: "=HYPER(1)\nPage View\nButton Click",
  dynValues: false,
  enhanced: false,
  autoTag: true,
  gclidOk: true,
  consentV2: false,
  dda: false
});
if (rep.summary.smart_bidding_safe_to_enable) throw new Error("Expected smart bidding blocked");
if (rep.summary.micro_conversion_leaks_count !== 2) throw new Error("Expected 2 micro leaks");

const csv = ctx.buildConversionHealthCsv(rep);
if (!csv.includes("'=EVIL_CAMP") || !csv.includes("'=HYPER(1)")) throw new Error("CSV formula neutralization failed: " + csv);
if (!csv.includes('"Paused Review"')) throw new Error("CSV missing Paused Review status");

const html = ctx.buildConversionHealthPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildConversionHealthMarkdown(rep);
if (!md.includes("# Google Ads Conversion Tracking")) throw new Error("Markdown missing heading");
console.log("NODE_VM_CONVERSION_HEALTH_OK");
"""
            harness_file = Path(self.tmp.name) / "ch_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_CONVERSION_HEALTH_OK", run.stdout)

    def test_19_app_py_wires_lazy_conversion_health_downloads_and_sentry_release_v5(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.',
            "run_workspace_conversion_health_audit",
            "build_conversion_health_audit_html",
            "build_conversion_health_csv",
            "dl_conversion_health_html_",
            "dl_conversion_health_csv_",
            "Downloads)",
        ):
            self.assertIn(token, app_src)

    def test_20_sitemap_reaches_37_urls_and_docs_crosslink_conversion_health(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertGreaterEqual(len(locs), 37)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/conversion-health.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("conversion-health.html", doc_txt, msg=f"{doc_name} missing conversion-health.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("conversion-health.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 740)


if __name__ == "__main__":
    unittest.main()
