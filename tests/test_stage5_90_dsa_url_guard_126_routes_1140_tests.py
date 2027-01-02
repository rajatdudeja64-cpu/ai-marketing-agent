"""Stage 5.90 (v5.90) tests — Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Auditor (126 OpenAPI Routes, 57 SEO Pages, 1,140/1,140 CI Tests)."""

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
    evaluate_google_ads_dsa_url_guard_audit,
    init_db,
    run_workspace_dsa_url_guard_audit,
    update_workspace_settings,
)
from utils.exports import build_dsa_url_guard_csv, build_dsa_url_guard_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage590DsaUrlGuard126Routes1140Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage590.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "dsa-ws", currency: str = "GBP", budget: float = 15200.0) -> str:
        ensure_workspace(
            name="Manchester Home UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="Manchester Home UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_curated_page_feed_scores_100_a_plus(self):
        rep = evaluate_google_ads_dsa_url_guard_audit(
            dsa_targeting_mode="curated_page_feed_only",
            non_converting_url_spend_pct=1.0,
            blog_careers_login_legal_excluded=True,
            out_of_stock_and_404_urls_blocked=True,
            exact_search_keywords_negated_in_dsa=True,
            brand_terms_excluded_from_dsa=True,
            dsa_search_term_harvest_cadence_days=7,
            monthly_dsa_ad_spend=3040.0,
            currency="USD",
            domain_name="StrataMark Curated Page Feed",
        )
        self.assertEqual(rep["dsa_guard_score"], 100)
        self.assertEqual(rep["dsa_guard_grade"], "A+")
        self.assertEqual(rep["status_label"], "CURATED DSA PAGE FEED LOCKED")
        self.assertEqual(rep["dsa_guard_tier"], "Curated High-Intent Page Feed")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_open_domain_bleed_scores_grade_f_20(self):
        rep = evaluate_google_ads_dsa_url_guard_audit(
            dsa_targeting_mode="entire_domain_open",
            non_converting_url_spend_pct=34.0,
            blog_careers_login_legal_excluded=False,
            out_of_stock_and_404_urls_blocked=False,
            exact_search_keywords_negated_in_dsa=False,
            brand_terms_excluded_from_dsa=False,
            dsa_search_term_harvest_cadence_days=35,
            monthly_dsa_ad_spend=3040.0,
            currency="USD",
            domain_name="acmecloud.io — Entire Domain DSA",
        )
        self.assertEqual(rep["dsa_guard_grade"], "F")
        self.assertEqual(rep["dsa_guard_score"], 20)
        self.assertEqual(rep["dsa_guard_tier"], "Open-Domain Crawl Bleed")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_dsa_watch_tier_scores_66(self):
        rep = evaluate_google_ads_dsa_url_guard_audit(
            dsa_targeting_mode="specific_url_rules",
            non_converting_url_spend_pct=10.0,
            blog_careers_login_legal_excluded=True,
            out_of_stock_and_404_urls_blocked=True,
            exact_search_keywords_negated_in_dsa=True,
            brand_terms_excluded_from_dsa=False,
            dsa_search_term_harvest_cadence_days=14,
            monthly_dsa_ad_spend=3040.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["dsa_guard_tier"], "DSA URL Drift (Watch)")
        self.assertEqual(rep["dsa_guard_score"], 66)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_dsa_url_guard_audit(monthly_dsa_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_dsa_mode_and_ranges(self):
        rep = evaluate_google_ads_dsa_url_guard_audit(
            currency="ADA",
            dsa_targeting_mode="crawl_planet",
            non_converting_url_spend_pct=999.0,
            dsa_search_term_harvest_cadence_days=999,
            monthly_dsa_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["dsa_targeting_mode"], "entire_domain_open")
        self.assertEqual(rep["summary"]["non_converting_url_spend_pct"], 100.0)
        self.assertEqual(rep["summary"]["dsa_search_term_harvest_cadence_days"], 90)
        self.assertGreaterEqual(rep["summary"]["monthly_dsa_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_dsa_url_guard_audit(domain_name="=CMD|' /C calc'!A0")
        csv_doc = build_dsa_url_guard_csv(rep)
        self.assertIn("Domain,Rule Type,DSA URL Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_dsa_url_guard_audit(domain_name="<script>alert('dsa')</script>Domain")
        html_doc = build_dsa_url_guard_html(rep, agency_name="<b>CrawlOps</b>")
        self.assertNotIn("<script>alert('dsa')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;CrawlOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_dsa_guard_pillars(self):
        rep = evaluate_google_ads_dsa_url_guard_audit(domain_name="hamburg-shop.de", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Audit — hamburg-shop.de", md)
        self.assertIn("Curated Page-Feed & URL-Rule Scope Lock", md)
        self.assertIn("Dynamic Headline Compliance & Landing-Page Intent Match", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("dsa-cert-ws", currency="INR", budget=1520000.0)
        rep = run_workspace_dsa_url_guard_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["dsa_guard_score"], 100)
        self.assertEqual(rep["dsa_guard_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_dsa_url_guard_audit("missing-ws-590", db_path=self.db_path)

    def test_11_public_api_125th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "dsa_targeting_mode": "curated_page_feed_only",
            "non_converting_url_spend_pct": 1.0,
            "blog_careers_login_legal_excluded": True,
            "out_of_stock_and_404_urls_blocked": True,
            "exact_search_keywords_negated_in_dsa": True,
            "brand_terms_excluded_from_dsa": True,
            "dsa_search_term_harvest_cadence_days": 7,
            "monthly_dsa_ad_spend": 3040.0,
            "currency": "USD",
            "domain_name": "1140 Tests DSA API",
        }
        r_json = client.post("/tools/dsa-url-guard-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.90")
        self.assertEqual(jb["dsa_url_guard_audit"]["dsa_guard_score"], 100)
        self.assertEqual(jb["dsa_url_guard_audit"]["dsa_guard_grade"], "A+")

        r_html = client.post("/tools/dsa-url-guard-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1140 Tests DSA API", r_html.text)

        r_csv = client.post("/tools/dsa-url-guard-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/dsa-url-guard-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Audit", r_md.text)

    def test_12_public_api_dsa_url_guard_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/dsa-url-guard-auditor", json={"monthly_dsa_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_126th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-dsa-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/dsa-url-guard-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.90")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["dsa_url_guard_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/dsa-url-guard-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/dsa-url-guard-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("Manchester Home UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/dsa-url-guard-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-590/dsa-url-guard-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_126th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-dsa-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage590-126routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/dsa-url-guard-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/dsa-url-guard-audit",
                json={},
                headers={"X-API-Key": "stage590-126routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_126_routes_and_v5_90(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.90")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.90")
        self.assertGreaterEqual(len(spec["paths"]), 126)
        self.assertIn("/tools/dsa-url-guard-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/dsa-url-guard-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1140_tests_126_routes_57_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.90")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 126)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 57)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1140)
            self.assertIn("dsa-url-guard.html", body["links"]["dsa_url_guard_auditor"])

    def test_17_dsa_url_guard_html_57th_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "dsa-url-guard.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Dynamic Search Ads (DSA) &amp; URL-Bleed Guard Auditor",
            "57th Free SEO Page",
            "1,140 CI Tests",
            'data-dsa-preset="open_domain_bleed_us"',
            'data-dsa-preset="uk_dsa_watch"',
            'data-dsa-preset="curated_feed_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/dsa-url-guard-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/dsa-url-guard.html",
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

    def test_18_dsa_url_guard_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "dsa-url-guard.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateDsaUrlGuardAudit", "buildDsaUrlGuardCsv", "buildDsaUrlGuardMarkdown", "buildDsaUrlGuardPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateDsaUrlGuardAudit(DSA_PRESETS.curated_feed_in);\n"
                + "const r2 = evaluateDsaUrlGuardAudit(DSA_PRESETS.open_domain_bleed_us);\n"
                + "const r3 = evaluateDsaUrlGuardAudit(DSA_PRESETS.uk_dsa_watch);\n"
                + "const csv = buildDsaUrlGuardCsv(r2);\n"
                + "const md = buildDsaUrlGuardMarkdown(r1);\n"
                + "const h = buildDsaUrlGuardPrintHtml(r2, 'Agency');\n"
                + "if (r1.dsa_guard_score !== 100 || r1.dsa_guard_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.dsa_guard_grade !== 'F' || r2.dsa_guard_score !== 20) throw new Error('Expected Bleed F 20');\n"
                + "if (r3.dsa_guard_tier !== 'DSA URL Drift (Watch)' || r3.dsa_guard_score !== 66) throw new Error('Expected Watch 66');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Curated Page Feed')) throw new Error('Missing MD domain');\n"
                + "if (!h.includes('6-Pillar DSA URL Guard Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE590_1140TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE590_1140TESTS_OK", proc.stdout)

    def test_19_sitemap_57_urls_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 57)
        self.assertIn("/dsa-url-guard.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("dsa-url-guard.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.90", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("dsa-url-guard.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1140)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 126)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 57)

    def test_20_control_center_wires_dsa_url_guard_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_dsa_url_guard_audit",
            "build_dsa_url_guard_html",
            "build_dsa_url_guard_csv",
            "dl_dsa_url_guard_html_",
            "dl_dsa_url_guard_csv_",
            "Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        m_dl = re.search(r"\((\d+)\s+Downloads\)", app_src)
        self.assertIsNotNone(m_dl)
        self.assertGreaterEqual(int(m_dl.group(1)), 65)


if __name__ == "__main__":
    unittest.main()
