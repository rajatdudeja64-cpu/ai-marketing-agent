"""Stage 5.93 (v5.93) TRIPLE HISTORIC MILESTONE tests — Google Ads Account-Structure Consolidation & Hagakure Auditor (1,200/1,200 CI Tests, 60 SEO Pages, 132 OpenAPI Routes)."""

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
    evaluate_google_ads_account_structure_audit,
    init_db,
    run_workspace_account_structure_audit,
    update_workspace_settings,
)
from utils.exports import build_account_structure_audit_csv, build_account_structure_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage593AccountStructure1200Tests60PagesMilestone(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage593.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "str-ws", currency: str = "GBP", budget: float = 9120.0) -> str:
        ensure_workspace(
            name="Bristol Dental UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="Bristol Dental UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_consolidated_hagakure_scores_100_a_plus(self):
        rep = evaluate_google_ads_account_structure_audit(
            structure_architecture_mode="consolidated_hagakure",
            active_campaigns_count=3,
            avg_monthly_conversions_per_campaign=48.0,
            limited_by_budget_campaigns_pct=0.0,
            brand_and_nonbrand_campaigns_separated=True,
            internal_keyword_overlap_eliminated=True,
            shared_budget_waste_guard_locked=True,
            monthly_account_ad_spend=3040.0,
            currency="USD",
            account_name="StrataMark Consolidated Hagakure",
        )
        self.assertEqual(rep["structure_score"], 100)
        self.assertEqual(rep["structure_grade"], "A+")
        self.assertEqual(rep["status_label"], "100% HAGAKURE CONSOLIDATED & SMART-BIDDING READY")
        self.assertEqual(rep["structure_tier"], "Consolidated Hagakure Powerhouse")
        self.assertEqual(rep["summary"]["estimated_monthly_fragmentation_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_fragmented_skag_sprawl_scores_grade_f_20(self):
        rep = evaluate_google_ads_account_structure_audit(
            structure_architecture_mode="fragmented_skag",
            active_campaigns_count=16,
            avg_monthly_conversions_per_campaign=6.0,
            limited_by_budget_campaigns_pct=55.0,
            brand_and_nonbrand_campaigns_separated=False,
            internal_keyword_overlap_eliminated=False,
            shared_budget_waste_guard_locked=False,
            monthly_account_ad_spend=4560.0,
            currency="USD",
            account_name="NorthStar Retail — Fragmented SKAG Sprawl",
        )
        self.assertEqual(rep["structure_grade"], "F")
        self.assertEqual(rep["structure_score"], 20)
        self.assertEqual(rep["structure_tier"], "Fragmented Sprawl & Learning Starvation")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_hybrid_watch_tier_scores_66(self):
        rep = evaluate_google_ads_account_structure_audit(
            structure_architecture_mode="hybrid_segmented",
            active_campaigns_count=8,
            avg_monthly_conversions_per_campaign=20.0,
            limited_by_budget_campaigns_pct=22.0,
            brand_and_nonbrand_campaigns_separated=True,
            internal_keyword_overlap_eliminated=False,
            shared_budget_waste_guard_locked=True,
            monthly_account_ad_spend=3040.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["structure_tier"], "Hybrid Segmented Structure (Watch)")
        self.assertEqual(rep["structure_score"], 66)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_account_structure_audit(monthly_account_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_structure_mode_and_ranges(self):
        rep = evaluate_google_ads_account_structure_audit(
            currency="DOGE",
            structure_architecture_mode="chaos_mode",
            active_campaigns_count=999,
            avg_monthly_conversions_per_campaign=-5.0,
            limited_by_budget_campaigns_pct=250.0,
            monthly_account_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["structure_architecture_mode"], "fragmented_skag")
        self.assertEqual(rep["summary"]["active_campaigns_count"], 200)
        self.assertEqual(rep["summary"]["avg_monthly_conversions_per_campaign"], 0.0)
        self.assertEqual(rep["summary"]["limited_by_budget_campaigns_pct"], 100.0)
        self.assertGreaterEqual(rep["summary"]["monthly_account_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_account_structure_audit(account_name="=CMD|' /C calc'!A0")
        csv_doc = build_account_structure_audit_csv(rep)
        self.assertIn("Account,Rule Type,Structure Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_account_structure_audit(account_name="<script>alert('str')</script>SKAG")
        html_doc = build_account_structure_audit_html(rep, agency_name="<b>HagakureOps</b>")
        self.assertNotIn("<script>alert('str')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;HagakureOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_structure_pillars(self):
        rep = evaluate_google_ads_account_structure_audit(account_name="Munich B2B", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Account-Structure Consolidation & Hagakure Audit — Munich B2B", md)
        self.assertIn("Campaign Consolidation & Hagakure Architecture (<=5 Focused Hubs)", md)
        self.assertIn("Spend-Cap Discipline & Shared-Budget Leakage Control", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("str-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_account_structure_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["structure_score"], 100)
        self.assertEqual(rep["structure_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_account_structure_audit("missing-ws-593", db_path=self.db_path)

    def test_11_public_api_131st_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "structure_architecture_mode": "consolidated_hagakure",
            "active_campaigns_count": 3,
            "avg_monthly_conversions_per_campaign": 48.0,
            "limited_by_budget_campaigns_pct": 0.0,
            "brand_and_nonbrand_campaigns_separated": True,
            "internal_keyword_overlap_eliminated": True,
            "shared_budget_waste_guard_locked": True,
            "monthly_account_ad_spend": 3040.0,
            "currency": "USD",
            "account_name": "1200 Tests Hagakure API",
        }
        r_json = client.post("/tools/account-structure-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.94")
        self.assertEqual(jb["account_structure_audit"]["structure_score"], 100)
        self.assertEqual(jb["account_structure_audit"]["structure_grade"], "A+")

        r_html = client.post("/tools/account-structure-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1200 Tests Hagakure API", r_html.text)

        r_csv = client.post("/tools/account-structure-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/account-structure-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Account-Structure Consolidation & Hagakure Audit", r_md.text)

    def test_12_public_api_account_structure_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/account-structure-auditor", json={"monthly_account_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_132nd_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-str-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/account-structure-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.94")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["account_structure_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/account-structure-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/account-structure-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("Bristol Dental UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/account-structure-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Account-Structure Consolidation & Hagakure Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-593/account-structure-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_132nd_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-str-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage593-1200tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/account-structure-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/account-structure-audit",
                json={},
                headers={"X-API-Key": "stage593-1200tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_132_routes_and_v5_93(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.94")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.94")
        self.assertGreaterEqual(len(spec["paths"]), 132)
        self.assertIn("/tools/account-structure-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/account-structure-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1200_tests_60_pages_132_routes(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.94")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 132)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 60)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1200)
            self.assertIn("account-structure-audit.html", body["links"]["account_structure_auditor"])

    def test_17_account_structure_html_60th_page_milestone_seo_safari_and_schema(self):
        txt = (ROOT / "docs" / "account-structure-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Account-Structure Consolidation &amp; Hagakure Auditor",
            "60th Free SEO Page Milestone",
            "1,200 CI Tests Milestone",
            'data-str-preset="skag_sprawl_us"',
            'data-str-preset="hybrid_uk_watch"',
            'data-str-preset="hagakure_clean_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/account-structure-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/account-structure-audit.html",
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

    def test_18_account_structure_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "account-structure-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAccountStructureAudit", "buildAccountStructureCsv", "buildAccountStructureMarkdown", "buildAccountStructurePrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateAccountStructureAudit(STR_PRESETS.hagakure_clean_in);\n"
                + "const r2 = evaluateAccountStructureAudit(STR_PRESETS.skag_sprawl_us);\n"
                + "const r3 = evaluateAccountStructureAudit(STR_PRESETS.hybrid_uk_watch);\n"
                + "const csv = buildAccountStructureCsv(r2);\n"
                + "const md = buildAccountStructureMarkdown(r1);\n"
                + "const h = buildAccountStructurePrintHtml(r2, 'Agency');\n"
                + "if (r1.structure_score !== 100 || r1.structure_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.structure_grade !== 'F' || r2.structure_score !== 20) throw new Error('Expected Sprawl F 20');\n"
                + "if (r3.structure_tier !== 'Hybrid Segmented Structure (Watch)' || r3.structure_score !== 66) throw new Error('Expected Watch 66');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Consolidated Hagakure')) throw new Error('Missing MD account');\n"
                + "if (!h.includes('6-Pillar Account-Structure Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE593_1200TESTS_60PAGES_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE593_1200TESTS_60PAGES_OK", proc.stdout)

    def test_19_sitemap_60_urls_milestone_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 60)
        self.assertIn("/account-structure-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("account-structure-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.93", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("account-structure-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1200)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 132)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 60)

    def test_20_control_center_wires_account_structure_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_account_structure_audit",
            "build_account_structure_audit_html",
            "build_account_structure_audit_csv",
            "dl_account_structure_html_",
            "dl_account_structure_csv_",
            "Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        m_dl = re.search(r"\((\d+)\s+Downloads\)", app_src)
        self.assertIsNotNone(m_dl)
        self.assertGreaterEqual(int(m_dl.group(1)), 71)


if __name__ == "__main__":
    unittest.main()
