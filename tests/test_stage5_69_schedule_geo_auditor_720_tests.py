"""Stage 5.69 Automated Tests (20 tests -> 720 / 720 CI Tests · 84 OpenAPI Routes · 36 SEO Pages).

Verifies Google Ads Geo-Targeting, Dayparting (Ad Schedule) & Network Leak Auditor:
  - Fully locked Presence-Only + Display OFF + Search Partners OFF + aligned schedule -> 100/100 Grade A+ & 0% leak
  - Leaky Google defaults (Presence-or-Interest + Display ON + Partners ON + 24/7 burn on business-hours clinic) -> Grade D & critical leaks
  - Partial locks (extended hours off-hours spend, unadjusted Tablet spend >8%, Mobile CVR drop >35%, timezone unverified)
  - Multi-currency USD / GBP / EUR / INR monthly/annual leak & 30.4x safe daily cap math
  - Workspace audit grounding (real currency, stored budget/caps, seal) + 404 + X-API-Key auth
  - Formula-injection-safe PAUSED Editor Schedule & Geo Lock CSV & XSS-safe printable HTML/PDF audit
  - 84 documented OpenAPI 3.0.3 routes (POST /tools/schedule-geo-auditor & POST /workspaces/{id}/schedule-geo-audit)
  - 36th SEO page (docs/schedule-geo.html) structure, JSON-LD, Node syntax + live VM execution, 36-URL sitemap.xml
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
    evaluate_google_ads_schedule_geo,
    run_workspace_schedule_geo_audit,
    update_workspace_settings,
)
from utils.exports import build_schedule_geo_audit_html, build_schedule_geo_editor_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage569ScheduleGeoAuditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage5_69_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, ws_id: str = "geo-ws-gbp", currency: str = "GBP"):
        ensure_workspace(
            name="Thames Dental London",
            workspace_id=ws_id,
            plan_tier="PRO",
            max_monthly_budget=5000.0,
            max_daily_budget=160.0,
            monthly_budget=4200.0,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws_id,
            business_name="Thames Dental London",
            currency=currency,
            monthly_budget=4200.0,
            max_monthly_budget=5000.0,
            max_daily_budget=160.0,
            landing_url="https://thamesdental.co.uk/book",
            db_path=self.db_path,
        )
        return ws_id

    def test_01_fully_locked_guardrails_score_100_grade_a_plus_zero_leak(self):
        rep = evaluate_google_ads_schedule_geo(
            location_option="presence_only",
            display_network_enabled=False,
            search_partners_enabled=False,
            ad_schedule_mode="business_hours",
            business_hours_only=True,
            off_hours_spend_pct=0.0,
            excluded_locations_count=4,
            tablet_spend_pct=3.0,
            mobile_cvr_gap_pct=10.0,
            account_timezone_verified=True,
            monthly_ad_spend=3000.0,
            avg_cpc=4.0,
            currency="USD",
        )
        self.assertEqual(rep["targeting_score"], 100)
        self.assertEqual(rep["targeting_grade"], "A+")
        self.assertEqual(rep["summary"]["estimated_waste_pct"], 0.0)
        self.assertEqual(rep["summary"]["monthly_leak_amount"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)
        self.assertEqual(rep["summary"]["critical_leaks_count"], 0)

    def test_02_leaky_google_defaults_clinic_flags_three_critical_leaks_and_grade_d(self):
        rep = evaluate_google_ads_schedule_geo(
            location_option="presence_or_interest",
            display_network_enabled=True,
            search_partners_enabled=True,
            ad_schedule_mode="24_7",
            business_hours_only=True,
            off_hours_spend_pct=24.0,
            excluded_locations_count=0,
            tablet_spend_pct=12.0,
            mobile_cvr_gap_pct=40.0,
            account_timezone_verified=False,
            monthly_ad_spend=3000.0,
            avg_cpc=4.0,
            currency="USD",
        )
        self.assertEqual(rep["targeting_score"], 0)
        self.assertEqual(rep["targeting_grade"], "D")
        self.assertEqual(rep["summary"]["critical_leaks_count"], 3)
        self.assertGreaterEqual(rep["summary"]["estimated_waste_pct"], 35.0)
        self.assertGreater(rep["summary"]["monthly_leak_amount"], 1000.0)
        self.assertGreater(rep["summary"]["recoverable_monthly_clicks"], 200)
        self.assertTrue(any(r["setting"] == "Tablets" and r["value"] == "-50%" for r in rep["recommended_schedule_rows"]))

    def test_03_ecommerce_24_7_without_business_hours_only_not_penalized_for_24_7(self):
        rep = evaluate_google_ads_schedule_geo(
            location_option="presence_only",
            display_network_enabled=False,
            search_partners_enabled=False,
            ad_schedule_mode="24_7",
            business_hours_only=False,
            excluded_locations_count=5,
            tablet_spend_pct=4.0,
            mobile_cvr_gap_pct=5.0,
            account_timezone_verified=True,
            monthly_ad_spend=180000.0,
            avg_cpc=36.0,
            currency="INR",
        )
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["targeting_score"], 100)
        self.assertEqual(rep["targeting_grade"], "A+")
        # 24/7 store schedule includes Sunday
        self.assertTrue(any(r["setting"] == "Sunday" for r in rep["recommended_schedule_rows"]))

    def test_04_extended_hours_high_off_hours_spend_and_search_partners_warn(self):
        rep = evaluate_google_ads_schedule_geo(
            location_option="presence_only",
            display_network_enabled=False,
            search_partners_enabled=True,
            ad_schedule_mode="extended_hours",
            business_hours_only=True,
            off_hours_spend_pct=20.0,
            excluded_locations_count=2,
            tablet_spend_pct=5.0,
            mobile_cvr_gap_pct=15.0,
            account_timezone_verified=True,
            monthly_ad_spend=4500.0,
            avg_cpc=5.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["targeting_score"], 82)
        self.assertEqual(rep["targeting_grade"], "A")
        self.assertGreater(rep["summary"]["estimated_waste_pct"], 5.0)
        self.assertIn("£", rep["markdown_report"])

    def test_05_safe_daily_cap_30_4x_and_invalid_enum_fallback(self):
        rep = evaluate_google_ads_schedule_geo(
            location_option="invalid_loc_mode",
            ad_schedule_mode="invalid_sched",
            monthly_ad_spend=3040.0,
            currency="EUR",
        )
        self.assertEqual(rep["symbol"], "€")
        self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)
        self.assertEqual(rep["pillars"][0]["status"], "CRITICAL")

    def test_06_workspace_audit_grounds_in_real_currency_budget_and_caps(self):
        ws_id = self._seed_ws("ws-geo-uk", currency="GBP")
        rep = run_workspace_schedule_geo_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["workspace_name"], "Thames Dental London")
        self.assertEqual(rep["currency"], "GBP")
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["summary"]["monthly_ad_spend"], 4200.0)
        self.assertEqual(rep["stored_daily_cap"], 160.0)
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])
        self.assertEqual(rep["security_attestation"]["google_ads_default"], "PAUSED")

    def test_07_workspace_audit_custom_leaky_override_detects_waste(self):
        ws_id = self._seed_ws("ws-geo-leaky", currency="GBP")
        rep = run_workspace_schedule_geo_audit(
            ws_id,
            location_option="presence_or_interest",
            display_network_enabled=True,
            ad_schedule_mode="24_7",
            business_hours_only=True,
            db_path=self.db_path,
        )
        self.assertGreater(rep["summary"]["monthly_leak_amount"], 500.0)
        self.assertEqual(rep["summary"]["critical_leaks_count"], 3)

    def test_08_workspace_audit_missing_workspace_raises_value_error(self):
        with self.assertRaises(ValueError):
            run_workspace_schedule_geo_audit("missing-ws-569", db_path=self.db_path)

    def test_09_editor_csv_neutralizes_formula_injection_and_locks_paused(self):
        rep = evaluate_google_ads_schedule_geo(
            campaign_name="=CMD('calc') Local Search",
            currency="USD",
        )
        csv_text = build_schedule_geo_editor_csv(rep)
        self.assertIn("'=CMD('calc') Local Search", csv_text)
        self.assertIn(",Paused", csv_text)
        self.assertNotIn(",Enabled", csv_text)
        self.assertIn("Presence: People in or regularly in your targeted locations", csv_text)

    def test_10_audit_html_escapes_xss_payloads(self):
        rep = evaluate_google_ads_schedule_geo(
            campaign_name="<script>alert(1)</script> Geo",
            currency="USD",
        )
        html_doc = build_schedule_geo_audit_html(rep, agency_name="<svg onload=alert(2)>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<svg onload=alert(2)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("&lt;svg onload=alert(2)&gt;", html_doc)

    def test_11_public_api_83rd_route_json_html_csv_markdown(self):
        client = TestClient(app)
        payload = {
            "location_option": "presence_only",
            "display_network_enabled": False,
            "search_partners_enabled": False,
            "ad_schedule_mode": "business_hours",
            "business_hours_only": True,
            "excluded_locations_count": 3,
            "tablet_spend_pct": 4.0,
            "mobile_cvr_gap_pct": 10.0,
            "account_timezone_verified": True,
            "monthly_ad_spend": 3000.0,
            "avg_cpc": 4.0,
            "currency": "USD",
            "campaign_name": "Locked Local Search",
        }
        r_json = client.post("/tools/schedule-geo-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.69")
        self.assertEqual(jb["schedule_geo_audit"]["targeting_score"], 100)
        self.assertEqual(jb["schedule_geo_audit"]["targeting_grade"], "A+")

        r_html = client.post("/tools/schedule-geo-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Locked Local Search", r_html.text)

        r_csv = client.post("/tools/schedule-geo-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused", r_csv.text)

        r_md = client.post("/tools/schedule-geo-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Geo-Targeting", r_md.text)

    def test_12_public_api_schedule_geo_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/schedule-geo-auditor", json={"monthly_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_84th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-geo-ws", currency="GBP")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/schedule-geo-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.69")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["schedule_geo_audit"]["currency"], "GBP")

            r_csv = client.post(f"/workspaces/{ws_id}/schedule-geo-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/schedule-geo-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("Thames Dental London", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/schedule-geo-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Geo-Targeting", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-569/schedule-geo-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_84th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-geo-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage569-geo-lock-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/schedule-geo-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/schedule-geo-audit",
                json={},
                headers={"X-API-Key": "stage569-geo-lock-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_84_routes_and_v5_69(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.69")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.69")
        self.assertGreaterEqual(len(spec["paths"]), 84)
        self.assertIn("/tools/schedule-geo-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/schedule-geo-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_720_tests_84_routes_36_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.69")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 84)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 36)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 720)
            self.assertIn("schedule-geo.html", body["links"]["schedule_geo_auditor"])

    def test_17_schedule_geo_html_structure_presets_schema_ph_badge_and_no_dm_spam(self):
        txt = (ROOT / "docs" / "schedule-geo.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Geo-Targeting, Dayparting &amp; Network Leak Auditor",
            'data-sg-preset="leaky_clinic"',
            'data-sg-preset="b2b_uk"',
            'data-sg-preset="locked_ecom_in"',
            "https://stratamark-ai-api.onrender.com/tools/schedule-geo-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/schedule-geo.html",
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

    def test_18_schedule_geo_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "schedule-geo.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateScheduleGeo", "buildScheduleGeoCsv", "buildScheduleGeoMarkdown", "buildScheduleGeoPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "schedule_geo_inline.js"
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

const rep = ctx.evaluateScheduleGeo({
  campaign: "=EVIL_CAMP <script>x</script>",
  agency: "Test Agency",
  currency: "USD",
  locationOption: "presence_or_interest",
  scheduleMode: "24_7",
  spend: 3000,
  cpc: 4.0,
  offHours: 24,
  excl: 0,
  tablet: 12,
  mobGap: 20,
  displayOn: true,
  partnersOn: true,
  bizHoursOnly: true,
  tzVerified: true
});
if (rep.summary.critical_leaks_count !== 3) throw new Error("Expected 3 critical leaks");
if (rep.summary.estimated_waste_pct < 30) throw new Error("Expected >=30% waste");

const csv = ctx.buildScheduleGeoCsv(rep);
if (!csv.includes("'=EVIL_CAMP")) throw new Error("CSV formula neutralization failed: " + csv);
if (!csv.includes('"Paused"')) throw new Error("CSV missing Paused status");

const html = ctx.buildScheduleGeoPrintHtml(rep);
if (html.includes("<script>x</script>") || !html.includes("&lt;script&gt;x&lt;/script&gt;")) {
  throw new Error("HTML XSS escaping failed");
}
const md = ctx.buildScheduleGeoMarkdown(rep);
if (!md.includes("# Google Ads Geo-Targeting")) throw new Error("Markdown missing heading");
console.log("NODE_VM_SCHEDULE_GEO_OK");
"""
            harness_file = Path(self.tmp.name) / "sg_vm.js"
            harness_file.write_text(harness, encoding="utf-8")
            run = subprocess.run([node_bin, str(harness_file), str(js_file)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, msg=run.stderr)
            self.assertIn("NODE_VM_SCHEDULE_GEO_OK", run.stdout)

    def test_19_app_py_wires_lazy_schedule_geo_downloads_and_sentry_release_v5_69(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.6',
            "run_workspace_schedule_geo_audit",
            "build_schedule_geo_audit_html",
            "build_schedule_geo_editor_csv",
            "dl_schedule_geo_html_",
            "dl_schedule_geo_csv_",
            "Downloads)",
        ):
            self.assertIn(token, app_src)

    def test_20_sitemap_reaches_36_urls_and_docs_crosslink_schedule_geo(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertGreaterEqual(len(locs), 36)
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/schedule-geo.html", locs)
        for doc_name in ("index.html", "tools.html", "changelog.html"):
            doc_txt = (ROOT / "docs" / doc_name).read_text(encoding="utf-8")
            self.assertIn("schedule-geo.html", doc_txt, msg=f"{doc_name} missing schedule-geo.html link")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("schedule-geo.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 720)


if __name__ == "__main__":
    unittest.main()
