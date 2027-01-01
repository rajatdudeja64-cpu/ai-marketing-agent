"""Stage 5.76 (v5.76) tests — Google Ads Broad Match & Close-Variant Waste Auditor (98 OpenAPI Routes, 43 SEO Pages, 860/860 CI Tests) + Safari UI Polish."""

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
    add_workspace_negative_keywords,
    ensure_workspace,
    evaluate_google_ads_broad_match_audit,
    init_db,
    run_workspace_broad_match_audit,
    update_workspace_settings,
)
from utils.exports import build_broad_match_audit_csv, build_broad_match_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage576BroadMatch98Routes860Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage576.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "bm-ws", currency: str = "GBP", budget: float = 4000.0) -> str:
        ensure_workspace(
            name="LondonDental UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonDental UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_locked_exact_phrase_scores_100_a_plus(self):
        rep = evaluate_google_ads_broad_match_audit(
            broad_match_spend_pct=0.0,
            bid_strategy="value_based_troas",
            close_variant_bleed_pct=2.0,
            account_negatives_count=120,
            search_terms_review_days=4,
            brand_exclusions_applied=True,
            monthly_conversions=50,
            competitor_terms_leaking=False,
            exact_phrase_core_isolated=True,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="Tight Exact Core",
        )
        self.assertEqual(rep["match_score"], 100)
        self.assertEqual(rep["match_grade"], "A+")
        self.assertEqual(rep["match_control_tier"], "Tight Exact/Phrase Shield")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_runaway_broad_bleed_scores_grade_f(self):
        rep = evaluate_google_ads_broad_match_audit(
            broad_match_spend_pct=70.0,
            bid_strategy="manual_cpc",
            close_variant_bleed_pct=30.0,
            account_negatives_count=5,
            search_terms_review_days=35,
            brand_exclusions_applied=False,
            monthly_conversions=8,
            competitor_terms_leaking=True,
            exact_phrase_core_isolated=False,
            monthly_ad_spend=10000.0,
            currency="USD",
            campaign_name="Runaway Broad",
        )
        self.assertEqual(rep["match_grade"], "F")
        self.assertLess(rep["match_score"], 30)
        self.assertEqual(rep["match_control_tier"], "Runaway Broad Bleed")
        self.assertGreater(rep["summary"]["estimated_monthly_waste"], 4000.0)
        self.assertLessEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_partial_phrase_shield_tier(self):
        rep = evaluate_google_ads_broad_match_audit(
            broad_match_spend_pct=20.0,
            bid_strategy="target_cpa",
            close_variant_bleed_pct=12.0,
            account_negatives_count=35,
            search_terms_review_days=12,
            brand_exclusions_applied=True,
            monthly_conversions=24,
            competitor_terms_leaking=False,
            exact_phrase_core_isolated=False,
            monthly_ad_spend=3800.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertIn(rep["match_control_tier"], ("Controlled Variant Drift", "Runaway Broad Bleed"))
        self.assertGreaterEqual(rep["match_score"], 55)
        self.assertLess(rep["match_score"], 88)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_broad_match_audit(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_bid_currency_and_spend(self):
        rep = evaluate_google_ads_broad_match_audit(
            bid_strategy="bogus_bid",
            broad_match_spend_pct=250.0,
            close_variant_bleed_pct=120.0,
            currency="SOL",
            monthly_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["bid_strategy"], "manual_cpc")
        self.assertEqual(rep["summary"]["broad_match_spend_pct"], 100.0)
        self.assertEqual(rep["summary"]["close_variant_bleed_pct"], 80.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_broad_match_audit(campaign_name="=CMD|' /C calc'!A0")
        csv_doc = build_broad_match_audit_csv(rep)
        self.assertIn("Campaign,Rule Type,Match / Query Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_broad_match_audit(campaign_name="<script>alert('bm')</script>Search")
        html_doc = build_broad_match_audit_html(rep, agency_name="<b>PPC</b>")
        self.assertNotIn("<script>alert('bm')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;PPC&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_pillars(self):
        rep = evaluate_google_ads_broad_match_audit(campaign_name="BerlinSearch Core", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Broad Match & Close-Variant Waste Audit — BerlinSearch Core", md)
        self.assertIn("Broad Match Ratio & Smart Bidding Gate", md)
        self.assertIn("Conversion Density Gate (>=30/mo)", md)

    def test_09_workspace_audit_grounds_saved_negatives_and_currency(self):
        ws_id = self._seed_ws("bm-negs-ws", currency="INR", budget=250000.0)
        add_workspace_negative_keywords(
            ws_id,
            [f"free blocker {i}" for i in range(65)],
            match_type="PHRASE",
            db_path=self.db_path,
        )
        rep = run_workspace_broad_match_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["saved_workspace_negatives_count"], 65)
        self.assertEqual(rep["match_score"], 100)
        self.assertEqual(rep["match_grade"], "A+")

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_broad_match_audit("missing-ws-576", db_path=self.db_path)

    def test_11_public_api_97th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "broad_match_spend_pct": 0.0,
            "bid_strategy": "value_based_troas",
            "close_variant_bleed_pct": 2.0,
            "account_negatives_count": 90,
            "search_terms_review_days": 5,
            "brand_exclusions_applied": True,
            "monthly_conversions": 45,
            "competitor_terms_leaking": False,
            "exact_phrase_core_isolated": True,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "Locked Exact API",
        }
        r_json = client.post("/tools/broad-match-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.82")
        self.assertEqual(jb["broad_match_audit"]["match_score"], 100)
        self.assertEqual(jb["broad_match_audit"]["match_grade"], "A+")

        r_html = client.post("/tools/broad-match-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Locked Exact API", r_html.text)

        r_csv = client.post("/tools/broad-match-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/broad-match-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Broad Match", r_md.text)

    def test_12_public_api_broad_match_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/broad-match-auditor", json={"monthly_ad_spend": -50})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_98th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-bm-ws", currency="EUR", budget=5000.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/broad-match-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.82")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["broad_match_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/broad-match-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/broad-match-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonDental UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/broad-match-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Broad Match", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-576/broad-match-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_98th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-bm-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage576-98routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/broad-match-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/broad-match-audit",
                json={},
                headers={"X-API-Key": "stage576-98routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_98_routes_and_v5_76(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.82")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.82")
        self.assertGreaterEqual(len(spec["paths"]), 98)
        self.assertIn("/tools/broad-match-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/broad-match-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_860_tests_98_routes_43_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.82")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 98)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 43)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 860)
            self.assertIn("broad-match-audit.html", body["links"]["broad_match_auditor"])

    def test_17_broad_match_html_and_offline_crm_safari_polish(self):
        txt = (ROOT / "docs" / "broad-match-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Broad Match &amp; Close-Variant Waste Auditor",
            'data-bm-preset="runaway_broad_us"',
            'data-bm-preset="uk_phrase_partial"',
            'data-bm-preset="locked_exact_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/broad-match-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/broad-match-audit.html",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, txt)

        self.assertNotRegex(txt.lower(), r"dm\s+us\s+to|dm\s+me\s+for")

        crm_txt = (ROOT / "docs" / "offline-crm-audit.html").read_text(encoding="utf-8")
        self.assertIn("align-items:end;", crm_txt)
        self.assertIn("CloudOps B2B Pipeline", crm_txt)
        self.assertIn('.replace(/`/g, "")', crm_txt)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("SoftwareApplication", types)
        self.assertIn("FAQPage", types)

    def test_18_broad_match_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "broad-match-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateBroadMatchAudit", "buildBroadMatchCsv", "buildBroadMatchMarkdown", "buildBroadMatchPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateBroadMatchAudit(BM_PRESETS.locked_exact_in);\n"
                + "const r2 = evaluateBroadMatchAudit(BM_PRESETS.runaway_broad_us);\n"
                + "const csv = buildBroadMatchCsv(r2);\n"
                + "const md = buildBroadMatchMarkdown(r1);\n"
                + "const h = buildBroadMatchPrintHtml(r2, 'Agency');\n"
                + "if (r1.match_score !== 100 || r1.match_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.match_grade !== 'F' || !r2.match_control_tier.includes('Runaway')) throw new Error('Expected Runaway F');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('SaaSStack Exact Core')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE576_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE576_OK", proc.stdout)

    def test_19_sitemap_43_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 43)
        self.assertIn("/broad-match-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("broad-match-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.76", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("broad-match-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 860)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 98)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 43)

    def test_20_control_center_app_py_wires_broad_match_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_broad_match_audit",
            "build_broad_match_audit_html",
            "build_broad_match_audit_csv",
            "dl_broad_match_html_",
            "dl_broad_match_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
