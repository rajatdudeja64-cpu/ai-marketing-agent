"""Stage 5.86 (v5.86) tests — Conversion Funnel Overhaul + Brand-Bidding & Competitor Trademark Defense Auditor (118 OpenAPI Routes, 53 SEO Pages, 1,060/1,060 CI Tests)."""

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
    evaluate_google_ads_brand_defense_audit,
    init_db,
    run_workspace_brand_defense_audit,
    update_workspace_settings,
)
from utils.exports import build_brand_defense_audit_csv, build_brand_defense_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage586BrandDefense118Routes1060Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage586.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "bd-ws", currency: str = "GBP", budget: float = 9120.0) -> str:
        ensure_workspace(
            name="ThamesFinTech UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="ThamesFinTech UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_low_cpc_brand_fortress_scores_100_a_plus(self):
        rep = evaluate_google_ads_brand_defense_audit(
            competitors_bidding_on_brand_count=2,
            organic_rank_one_with_sitelinks=True,
            brand_match_isolation_mode="exact_only",
            brand_excluded_from_nonbrand_and_pmax=True,
            brand_impression_share_pct=96.0,
            brand_cpc_to_nonbrand_ratio_pct=8.0,
            manual_cpc_or_target_is_cap_locked=True,
            trademark_registered_and_monitoring=True,
            brand_support_login_negatives_added=True,
            incrementality_holdout_tested=True,
            monthly_brand_ad_spend=3040.0,
            currency="USD",
            brand_name="StrataMark Brand Exact",
        )
        self.assertEqual(rep["brand_defense_score"], 100)
        self.assertEqual(rep["brand_defense_grade"], "A+")
        self.assertEqual(rep["status_label"], "BRAND FORTRESS LOCKED")
        self.assertEqual(rep["brand_defense_tier"], "Low-CPC Brand Fortress")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_overpaying_unprotected_brand_scores_grade_f_20(self):
        rep = evaluate_google_ads_brand_defense_audit(
            competitors_bidding_on_brand_count=4,
            organic_rank_one_with_sitelinks=False,
            brand_match_isolation_mode="broad_mixed",
            brand_excluded_from_nonbrand_and_pmax=False,
            brand_impression_share_pct=54.0,
            brand_cpc_to_nonbrand_ratio_pct=48.0,
            manual_cpc_or_target_is_cap_locked=False,
            trademark_registered_and_monitoring=False,
            brand_support_login_negatives_added=False,
            incrementality_holdout_tested=False,
            monthly_brand_ad_spend=2400.0,
            currency="USD",
            brand_name="AcmeCloud SaaS",
        )
        self.assertEqual(rep["brand_defense_grade"], "F")
        self.assertEqual(rep["brand_defense_score"], 20)
        self.assertEqual(rep["brand_defense_tier"], "Overpaying & Unprotected Brand")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_brand_watch_tier_scores_70(self):
        rep = evaluate_google_ads_brand_defense_audit(
            competitors_bidding_on_brand_count=1,
            organic_rank_one_with_sitelinks=True,
            brand_match_isolation_mode="exact_phrase",
            brand_excluded_from_nonbrand_and_pmax=True,
            brand_impression_share_pct=82.0,
            brand_cpc_to_nonbrand_ratio_pct=22.0,
            manual_cpc_or_target_is_cap_locked=True,
            trademark_registered_and_monitoring=True,
            brand_support_login_negatives_added=False,
            incrementality_holdout_tested=True,
            monthly_brand_ad_spend=1824.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["brand_defense_tier"], "Brand CPC Drift (Watch)")
        self.assertEqual(rep["brand_defense_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_brand_defense_audit(monthly_brand_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_match_mode_and_ratios(self):
        rep = evaluate_google_ads_brand_defense_audit(
            currency="DOT",
            brand_match_isolation_mode="wild_west",
            competitors_bidding_on_brand_count=99,
            brand_impression_share_pct=999.0,
            brand_cpc_to_nonbrand_ratio_pct=999.0,
            monthly_brand_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["brand_match_isolation_mode"], "unsegmented")
        self.assertEqual(rep["summary"]["competitors_bidding_on_brand_count"], 25)
        self.assertEqual(rep["summary"]["brand_impression_share_pct"], 100.0)
        self.assertEqual(rep["summary"]["brand_cpc_to_nonbrand_ratio_pct"], 150.0)
        self.assertGreaterEqual(rep["summary"]["monthly_brand_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_brand_defense_audit(brand_name="=CMD|' /C calc'!A0")
        csv_doc = build_brand_defense_audit_csv(rep)
        self.assertIn("Brand,Rule Type,Brand Defense Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_brand_defense_audit(brand_name="<script>alert('bd')</script>Brand")
        html_doc = build_brand_defense_audit_html(rep, agency_name="<b>ShieldOps</b>")
        self.assertNotIn("<script>alert('bd')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;ShieldOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_brand_defense_pillars(self):
        rep = evaluate_google_ads_brand_defense_audit(brand_name="BerlinCloud Brand", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Brand-Bidding & Competitor Trademark Defense Audit — BerlinCloud Brand", md)
        self.assertIn("Brand Campaign Isolation & PMax/Non-Brand Exclusion", md)
        self.assertIn("Organic Cannibalization & Incrementality Holdout Discipline", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("bd-cert-ws", currency="INR", budget=760000.0)
        rep = run_workspace_brand_defense_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["brand_defense_score"], 100)
        self.assertEqual(rep["brand_defense_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_brand_defense_audit("missing-ws-586", db_path=self.db_path)

    def test_11_public_api_117th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "competitors_bidding_on_brand_count": 2,
            "organic_rank_one_with_sitelinks": True,
            "brand_match_isolation_mode": "exact_only",
            "brand_excluded_from_nonbrand_and_pmax": True,
            "brand_impression_share_pct": 96.0,
            "brand_cpc_to_nonbrand_ratio_pct": 8.0,
            "manual_cpc_or_target_is_cap_locked": True,
            "trademark_registered_and_monitoring": True,
            "brand_support_login_negatives_added": True,
            "incrementality_holdout_tested": True,
            "monthly_brand_ad_spend": 3040.0,
            "currency": "USD",
            "brand_name": "1060 Tests Brand API",
        }
        r_json = client.post("/tools/brand-defense-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.86")
        self.assertEqual(jb["brand_defense_audit"]["brand_defense_score"], 100)
        self.assertEqual(jb["brand_defense_audit"]["brand_defense_grade"], "A+")

        r_html = client.post("/tools/brand-defense-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1060 Tests Brand API", r_html.text)

        r_csv = client.post("/tools/brand-defense-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/brand-defense-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Brand-Bidding & Competitor Trademark Defense Audit", r_md.text)

    def test_12_public_api_brand_defense_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/brand-defense-auditor", json={"monthly_brand_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_118th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-bd-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/brand-defense-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.86")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["brand_defense_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/brand-defense-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/brand-defense-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("ThamesFinTech UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/brand-defense-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Brand-Bidding & Competitor Trademark Defense Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-586/brand-defense-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_118th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-bd-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage586-1060tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/brand-defense-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/brand-defense-audit",
                json={},
                headers={"X-API-Key": "stage586-1060tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_118_routes_and_v5_86(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.86")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.86")
        self.assertGreaterEqual(len(spec["paths"]), 118)
        self.assertIn("/tools/brand-defense-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/brand-defense-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1060_tests_118_routes_53_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.86")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 118)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 53)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1060)
            self.assertIn("brand-defense-audit.html", body["links"]["brand_defense_auditor"])

    def test_17_brand_defense_html_53rd_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "brand-defense-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Brand-Bidding &amp; Competitor Trademark Defense Auditor",
            "53rd Free SEO Page",
            "1,060 CI Tests",
            'data-bd-preset="bleeding_brand_us"',
            'data-bd-preset="uk_brand_watch"',
            'data-bd-preset="fortress_brand_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/brand-defense-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/brand-defense-audit.html",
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

    def test_18_brand_defense_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "brand-defense-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateBrandDefenseAudit", "buildBrandDefenseCsv", "buildBrandDefenseMarkdown", "buildBrandDefensePrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateBrandDefenseAudit(BD_PRESETS.fortress_brand_in);\n"
                + "const r2 = evaluateBrandDefenseAudit(BD_PRESETS.bleeding_brand_us);\n"
                + "const r3 = evaluateBrandDefenseAudit(BD_PRESETS.uk_brand_watch);\n"
                + "const csv = buildBrandDefenseCsv(r2);\n"
                + "const md = buildBrandDefenseMarkdown(r1);\n"
                + "const h = buildBrandDefensePrintHtml(r2, 'Agency');\n"
                + "if (r1.brand_defense_score !== 100 || r1.brand_defense_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.brand_defense_grade !== 'F' || r2.brand_defense_score !== 20) throw new Error('Expected Bleeding F 20');\n"
                + "if (r3.brand_defense_tier !== 'Brand CPC Drift (Watch)' || r3.brand_defense_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Brand Exact')) throw new Error('Missing MD brand');\n"
                + "if (!h.includes('6-Pillar Brand Defense Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE586_1060TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE586_1060TESTS_OK", proc.stdout)

    def test_19_sitemap_53_urls_conversion_funnel_overhaul_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 53)
        self.assertIn("/brand-defense-audit.html</loc>", sitemap)

        index_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Quick-Jump to All Free Zero-Login", index_html)
        self.assertIn("brand-defense-audit.html", index_html)

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("118 REST API", pricing_html)
        self.assertIn("Launch Agency Workspace", pricing_html)

        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("118 REST API", agencies_html)

        for rel in ("docs/tools.html", "docs/changelog.html"):
            self.assertIn("brand-defense-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.86", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("brand-defense-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1060)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 118)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 53)

    def test_20_control_center_customer_first_signup_and_brand_defense_downloads(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "Launch Your Free Cloud Workspace ($0 Beta)",
            'st.tabs(["Create Free Account / Sign In", "Admin Passcode"])',
            "run_workspace_brand_defense_audit",
            "build_brand_defense_audit_html",
            "build_brand_defense_audit_csv",
            "dl_brand_defense_html_",
            "dl_brand_defense_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        self.assertNotIn("DM `@stratamark.ai`", app_src)


if __name__ == "__main__":
    unittest.main()
