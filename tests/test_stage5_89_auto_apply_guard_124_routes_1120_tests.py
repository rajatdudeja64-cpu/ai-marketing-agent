"""Stage 5.89 (v5.89) tests — Google Ads Auto-Applied Recommendations (AAR) & Search Partners Guard Auditor (124 OpenAPI Routes, 56 SEO Pages, 1,120/1,120 CI Tests)."""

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
    evaluate_google_ads_auto_apply_guard_audit,
    init_db,
    run_workspace_auto_apply_guard_audit,
    update_workspace_settings,
)
from utils.exports import build_auto_apply_guard_csv, build_auto_apply_guard_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage589AutoApplyGuard124Routes1120Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage589.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "aar-ws", currency: str = "GBP", budget: float = 9120.0) -> str:
        ensure_workspace(
            name="Bristol Legal UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="Bristol Legal UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_manual_human_control_fortress_scores_100_a_plus(self):
        rep = evaluate_google_ads_auto_apply_guard_audit(
            aar_autonomy_mode="all_off_manual_lock",
            active_aar_rules_count=0,
            search_partners_network_disabled=True,
            broad_match_auto_upgrade_disabled=True,
            auto_bid_and_budget_raise_disabled=True,
            auto_created_assets_and_final_url_expansion_disabled=True,
            change_history_google_rep_audit_cadence_days=7,
            search_partners_spend_share_pct=0.0,
            monthly_search_ad_spend=3040.0,
            currency="USD",
            account_name="StrataMark Manual-Lock Fortress",
        )
        self.assertEqual(rep["auto_apply_score"], 100)
        self.assertEqual(rep["auto_apply_grade"], "A+")
        self.assertEqual(rep["status_label"], "ZERO STEALTH AUTO-EDITS LOCKED")
        self.assertEqual(rep["auto_apply_tier"], "Manual Human-Control Fortress")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_stealth_aar_hijack_scores_grade_f_20(self):
        rep = evaluate_google_ads_auto_apply_guard_audit(
            aar_autonomy_mode="full_auto_apply_open",
            active_aar_rules_count=11,
            search_partners_network_disabled=False,
            broad_match_auto_upgrade_disabled=False,
            auto_bid_and_budget_raise_disabled=False,
            auto_created_assets_and_final_url_expansion_disabled=False,
            change_history_google_rep_audit_cadence_days=45,
            search_partners_spend_share_pct=24.0,
            monthly_search_ad_spend=4560.0,
            currency="USD",
            account_name="Unprotected Auto-Apply Account",
        )
        self.assertEqual(rep["auto_apply_grade"], "F")
        self.assertEqual(rep["auto_apply_score"], 20)
        self.assertEqual(rep["auto_apply_tier"], "Stealth Auto-Apply Hijack")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_partial_aar_watch_tier_scores_68(self):
        rep = evaluate_google_ads_auto_apply_guard_audit(
            aar_autonomy_mode="reporting_only_safe",
            active_aar_rules_count=2,
            search_partners_network_disabled=False,
            broad_match_auto_upgrade_disabled=True,
            auto_bid_and_budget_raise_disabled=True,
            auto_created_assets_and_final_url_expansion_disabled=False,
            change_history_google_rep_audit_cadence_days=14,
            search_partners_spend_share_pct=8.0,
            monthly_search_ad_spend=3040.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["auto_apply_tier"], "Partial Auto-Apply Drift (Watch)")
        self.assertEqual(rep["auto_apply_score"], 68)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_auto_apply_guard_audit(monthly_search_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_aar_mode_and_ranges(self):
        rep = evaluate_google_ads_auto_apply_guard_audit(
            currency="XRP",
            aar_autonomy_mode="rogue_ai",
            active_aar_rules_count=99,
            search_partners_spend_share_pct=999.0,
            change_history_google_rep_audit_cadence_days=999,
            monthly_search_ad_spend=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["aar_autonomy_mode"], "full_auto_apply_open")
        self.assertEqual(rep["summary"]["active_aar_rules_count"], 25)
        self.assertEqual(rep["summary"]["search_partners_spend_share_pct"], 100.0)
        self.assertEqual(rep["summary"]["change_history_google_rep_audit_cadence_days"], 90)
        self.assertGreaterEqual(rep["summary"]["monthly_search_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_auto_apply_guard_audit(account_name="=CMD|' /C calc'!A0")
        csv_doc = build_auto_apply_guard_csv(rep)
        self.assertIn("Account,Rule Type,Governance Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_auto_apply_guard_audit(account_name="<script>alert('aa')</script>Acct")
        html_doc = build_auto_apply_guard_html(rep, agency_name="<b>GovOps</b>")
        self.assertNotIn("<script>alert('aa')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;GovOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_governance_pillars(self):
        rep = evaluate_google_ads_auto_apply_guard_audit(account_name="Frankfurt Legal", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit — Frankfurt Legal", md)
        self.assertIn("Auto-Applied Recommendations (AAR) Master Kill-Switch", md)
        self.assertIn("Weekly Change-History & Silent Auto-Edit Audit Cadence", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("aar-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_auto_apply_guard_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["auto_apply_score"], 100)
        self.assertEqual(rep["auto_apply_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_auto_apply_guard_audit("missing-ws-589", db_path=self.db_path)

    def test_11_public_api_123rd_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "aar_autonomy_mode": "all_off_manual_lock",
            "active_aar_rules_count": 0,
            "search_partners_network_disabled": True,
            "broad_match_auto_upgrade_disabled": True,
            "auto_bid_and_budget_raise_disabled": True,
            "auto_created_assets_and_final_url_expansion_disabled": True,
            "change_history_google_rep_audit_cadence_days": 7,
            "search_partners_spend_share_pct": 0.0,
            "monthly_search_ad_spend": 3040.0,
            "currency": "USD",
            "account_name": "1120 Tests AAR API",
        }
        r_json = client.post("/tools/auto-apply-guard-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.93")
        self.assertEqual(jb["auto_apply_guard_audit"]["auto_apply_score"], 100)
        self.assertEqual(jb["auto_apply_guard_audit"]["auto_apply_grade"], "A+")

        r_html = client.post("/tools/auto-apply-guard-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1120 Tests AAR API", r_html.text)

        r_csv = client.post("/tools/auto-apply-guard-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/auto-apply-guard-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit", r_md.text)

    def test_12_public_api_auto_apply_guard_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/auto-apply-guard-auditor", json={"monthly_search_ad_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_124th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-aar-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/auto-apply-guard-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.93")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["auto_apply_guard_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/auto-apply-guard-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/auto-apply-guard-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("Bristol Legal UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/auto-apply-guard-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-589/auto-apply-guard-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_124th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-aar-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage589-124routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/auto-apply-guard-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/auto-apply-guard-audit",
                json={},
                headers={"X-API-Key": "stage589-124routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_124_routes_and_v5_89(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.93")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.93")
        self.assertGreaterEqual(len(spec["paths"]), 124)
        self.assertIn("/tools/auto-apply-guard-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/auto-apply-guard-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1120_tests_124_routes_56_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.93")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 124)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 56)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1120)
            self.assertIn("auto-apply-guard.html", body["links"]["auto_apply_guard_auditor"])

    def test_17_auto_apply_guard_html_56th_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "auto-apply-guard.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Auto-Apply (AAR) &amp; Search Partners Guard Auditor",
            "56th Free SEO Page",
            "1,120 CI Tests",
            'data-aa-preset="stealth_aar_bleed_us"',
            'data-aa-preset="uk_aar_watch"',
            'data-aa-preset="manual_locked_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/auto-apply-guard-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/auto-apply-guard.html",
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

    def test_18_auto_apply_guard_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "auto-apply-guard.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAutoApplyGuardAudit", "buildAutoApplyGuardCsv", "buildAutoApplyGuardMarkdown", "buildAutoApplyGuardPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateAutoApplyGuardAudit(AA_PRESETS.manual_locked_in);\n"
                + "const r2 = evaluateAutoApplyGuardAudit(AA_PRESETS.stealth_aar_bleed_us);\n"
                + "const r3 = evaluateAutoApplyGuardAudit(AA_PRESETS.uk_aar_watch);\n"
                + "const csv = buildAutoApplyGuardCsv(r2);\n"
                + "const md = buildAutoApplyGuardMarkdown(r1);\n"
                + "const h = buildAutoApplyGuardPrintHtml(r2, 'Agency');\n"
                + "if (r1.auto_apply_score !== 100 || r1.auto_apply_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.auto_apply_grade !== 'F' || r2.auto_apply_score !== 20) throw new Error('Expected Hijack F 20');\n"
                + "if (r3.auto_apply_tier !== 'Partial Auto-Apply Drift (Watch)' || r3.auto_apply_score !== 68) throw new Error('Expected Watch 68');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Manual-Lock Fortress')) throw new Error('Missing MD account');\n"
                + "if (!h.includes('6-Pillar Auto-Apply Guard Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE589_1120TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE589_1120TESTS_OK", proc.stdout)

    def test_19_sitemap_56_urls_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 56)
        self.assertIn("/auto-apply-guard.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("auto-apply-guard.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.89", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("auto-apply-guard.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1120)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 124)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 56)

    def test_20_control_center_wires_auto_apply_guard_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_auto_apply_guard_audit",
            "build_auto_apply_guard_html",
            "build_auto_apply_guard_csv",
            "dl_auto_apply_guard_html_",
            "dl_auto_apply_guard_csv_",
            "Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        m_dl = re.search(r"\((\d+)\s+Downloads\)", app_src)
        self.assertIsNotNone(m_dl)
        self.assertGreaterEqual(int(m_dl.group(1)), 63)


if __name__ == "__main__":
    unittest.main()
