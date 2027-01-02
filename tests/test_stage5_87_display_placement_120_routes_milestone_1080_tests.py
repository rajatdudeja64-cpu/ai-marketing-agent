"""Stage 5.87 (v5.87) tests — 120-Route Milestone: Display Network & Mobile-App Junk-Click Shield Auditor (120 OpenAPI Routes, 54 SEO Pages, 1,080/1,080 CI Tests)."""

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
    evaluate_google_ads_display_placement_audit,
    init_db,
    run_workspace_display_placement_audit,
    update_workspace_settings,
)
from utils.exports import build_display_placement_audit_csv, build_display_placement_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage587DisplayPlacement120Routes1080Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage587.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "dp-ws", currency: str = "GBP", budget: float = 12160.0) -> str:
        ensure_workspace(
            name="London Clinic UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="London Clinic UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_clean_brand_safe_inventory_scores_100_a_plus(self):
        rep = evaluate_google_ads_display_placement_audit(
            display_inventory_mode="limited_strict",
            mobile_app_spend_share_pct=1.5,
            search_display_expansion_disabled=True,
            all_141_mobile_app_categories_excluded=True,
            parked_domains_and_made_for_ads_blocked=True,
            sensitive_content_and_kids_exclusions_active=True,
            frequency_cap_impressions_per_day=3,
            placement_audit_cadence_days=7,
            viewable_ctr_anomaly_pct=0.55,
            monthly_display_ad_spend=3040.0,
            currency="USD",
            campaign_name="StrataMark Clean Display Shield",
        )
        self.assertEqual(rep["display_shield_score"], 100)
        self.assertEqual(rep["display_shield_grade"], "A+")
        self.assertEqual(rep["status_label"], "CLEAN PLACEMENT SHIELD LOCKED")
        self.assertEqual(rep["display_shield_tier"], "Clean Brand-Safe Inventory")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_junk_app_mfa_bleed_scores_grade_f_20(self):
        rep = evaluate_google_ads_display_placement_audit(
            display_inventory_mode="search_expansion_on",
            mobile_app_spend_share_pct=44.0,
            search_display_expansion_disabled=False,
            all_141_mobile_app_categories_excluded=False,
            parked_domains_and_made_for_ads_blocked=False,
            sensitive_content_and_kids_exclusions_active=False,
            frequency_cap_impressions_per_day=0,
            placement_audit_cadence_days=45,
            viewable_ctr_anomaly_pct=4.6,
            monthly_display_ad_spend=3600.0,
            currency="USD",
            campaign_name="Apex SaaS — Display & Search Exp",
        )
        self.assertEqual(rep["display_shield_grade"], "F")
        self.assertEqual(rep["display_shield_score"], 20)
        self.assertEqual(rep["display_shield_tier"], "Junk-App & MFA Click Bleed")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_display_watch_tier_scores_68(self):
        rep = evaluate_google_ads_display_placement_audit(
            display_inventory_mode="standard_filtered",
            mobile_app_spend_share_pct=15.0,
            search_display_expansion_disabled=True,
            all_141_mobile_app_categories_excluded=False,
            parked_domains_and_made_for_ads_blocked=True,
            sensitive_content_and_kids_exclusions_active=True,
            frequency_cap_impressions_per_day=6,
            placement_audit_cadence_days=14,
            viewable_ctr_anomaly_pct=1.8,
            monthly_display_ad_spend=3040.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["display_shield_tier"], "Placement Drift (Watch)")
        self.assertEqual(rep["display_shield_score"], 68)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_display_placement_audit(monthly_display_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_inventory_mode_and_ranges(self):
        rep = evaluate_google_ads_display_placement_audit(
            currency="SOL",
            display_inventory_mode="anything_goes",
            mobile_app_spend_share_pct=999.0,
            viewable_ctr_anomaly_pct=999.0,
            frequency_cap_impressions_per_day=999,
            placement_audit_cadence_days=999,
            monthly_display_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["display_inventory_mode"], "search_expansion_on")
        self.assertEqual(rep["summary"]["mobile_app_spend_share_pct"], 100.0)
        self.assertEqual(rep["summary"]["viewable_ctr_anomaly_pct"], 25.0)
        self.assertEqual(rep["summary"]["frequency_cap_impressions_per_day"], 50)
        self.assertEqual(rep["summary"]["placement_audit_cadence_days"], 90)
        self.assertGreaterEqual(rep["summary"]["monthly_display_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_display_placement_audit(campaign_name="=CMD|' /C calc'!A0")
        csv_doc = build_display_placement_audit_csv(rep)
        self.assertIn("Campaign,Rule Type,Placement Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_display_placement_audit(campaign_name="<script>alert('dp')</script>Display")
        html_doc = build_display_placement_audit_html(rep, agency_name="<b>CleanAds</b>")
        self.assertNotIn("<script>alert('dp')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;CleanAds&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_display_shield_pillars(self):
        rep = evaluate_google_ads_display_placement_audit(campaign_name="Munich Retail Display", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Display Network & Mobile-App Junk-Click Shield Audit — Munich Retail Display", md)
        self.assertIn("Search-with-Display Expansion Kill-Switch & Inventory Mode", md)
        self.assertIn("Weekly Placement Exclusion Hygiene & Brand-Safety Cadence", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("dp-cert-ws", currency="INR", budget=1216000.0)
        rep = run_workspace_display_placement_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["display_shield_score"], 100)
        self.assertEqual(rep["display_shield_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_display_placement_audit("missing-ws-587", db_path=self.db_path)

    def test_11_public_api_119th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "display_inventory_mode": "limited_strict",
            "mobile_app_spend_share_pct": 1.5,
            "search_display_expansion_disabled": True,
            "all_141_mobile_app_categories_excluded": True,
            "parked_domains_and_made_for_ads_blocked": True,
            "sensitive_content_and_kids_exclusions_active": True,
            "frequency_cap_impressions_per_day": 3,
            "placement_audit_cadence_days": 7,
            "viewable_ctr_anomaly_pct": 0.55,
            "monthly_display_ad_spend": 3040.0,
            "currency": "USD",
            "campaign_name": "120 Routes Milestone API",
        }
        r_json = client.post("/tools/display-placement-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.87")
        self.assertEqual(jb["display_placement_audit"]["display_shield_score"], 100)
        self.assertEqual(jb["display_placement_audit"]["display_shield_grade"], "A+")

        r_html = client.post("/tools/display-placement-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("120 Routes Milestone API", r_html.text)

        r_csv = client.post("/tools/display-placement-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/display-placement-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Display Network & Mobile-App Junk-Click Shield Audit", r_md.text)

    def test_12_public_api_display_placement_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/display-placement-auditor", json={"monthly_display_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_120th_route_milestone_all_formats_and_404(self):
        ws_id = self._seed_ws("api-dp-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/display-placement-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.87")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["display_placement_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/display-placement-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/display-placement-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("London Clinic UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/display-placement-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Display Network & Mobile-App Junk-Click Shield Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-587/display-placement-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_120th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-dp-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage587-120routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/display-placement-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/display-placement-audit",
                json={},
                headers={"X-API-Key": "stage587-120routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_smashes_120_routes_milestone_and_v5_87(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.87")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.87")
        self.assertGreaterEqual(len(spec["paths"]), 120)
        self.assertIn("/tools/display-placement-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/display-placement-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1080_tests_120_routes_54_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.87")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 120)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 54)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1080)
            self.assertIn("display-placement-audit.html", body["links"]["display_placement_auditor"])

    def test_17_display_placement_html_54th_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "display-placement-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Display Network &amp; Mobile-App Junk-Click Shield Auditor",
            "54th Free SEO Page",
            "120 OpenAPI Routes Milestone",
            "1,080 CI Tests",
            'data-dp-preset="junk_app_bleed_us"',
            'data-dp-preset="uk_display_watch"',
            'data-dp-preset="shielded_display_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/display-placement-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/display-placement-audit.html",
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

    def test_18_display_placement_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "display-placement-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateDisplayPlacementAudit", "buildDisplayPlacementCsv", "buildDisplayPlacementMarkdown", "buildDisplayPlacementPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateDisplayPlacementAudit(DP_PRESETS.shielded_display_in);\n"
                + "const r2 = evaluateDisplayPlacementAudit(DP_PRESETS.junk_app_bleed_us);\n"
                + "const r3 = evaluateDisplayPlacementAudit(DP_PRESETS.uk_display_watch);\n"
                + "const csv = buildDisplayPlacementCsv(r2);\n"
                + "const md = buildDisplayPlacementMarkdown(r1);\n"
                + "const h = buildDisplayPlacementPrintHtml(r2, 'Agency');\n"
                + "if (r1.display_shield_score !== 100 || r1.display_shield_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.display_shield_grade !== 'F' || r2.display_shield_score !== 20) throw new Error('Expected Bleed F 20');\n"
                + "if (r3.display_shield_tier !== 'Placement Drift (Watch)' || r3.display_shield_score !== 68) throw new Error('Expected Watch 68');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Clean Display Shield')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Display Placement Shield Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE587_120ROUTES_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE587_120ROUTES_OK", proc.stdout)

    def test_19_sitemap_54_urls_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 54)
        self.assertIn("/display-placement-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("display-placement-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("120 REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("120 REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.87", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("display-placement-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1080)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 120)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 54)

    def test_20_control_center_wires_display_placement_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_display_placement_audit",
            "build_display_placement_audit_html",
            "build_display_placement_audit_csv",
            "dl_display_placement_html_",
            "dl_display_placement_csv_",
            "(59 Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
