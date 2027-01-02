"""Stage 5.94 (v5.94) tests — Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Auditor (134 OpenAPI Routes, 61 SEO Pages, 1,220/1,220 CI Tests)."""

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
    evaluate_google_ads_click_fraud_audit,
    init_db,
    run_workspace_click_fraud_audit,
    update_workspace_settings,
)
from utils.exports import build_click_fraud_audit_csv, build_click_fraud_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage594ClickFraud134Routes1220Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage594.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "cfd-ws", currency: str = "GBP", budget: float = 9120.0) -> str:
        ensure_workspace(
            name="Manchester Plumbing UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="Manchester Plumbing UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_hardened_ip_bot_shield_scores_100_a_plus(self):
        rep = evaluate_google_ads_click_fraud_audit(
            click_shield_mode="locked_ip_and_geo_shield",
            invalid_and_bot_click_share_pct=2.0,
            ip_exclusions_and_competitor_ips_blocked=True,
            datacenter_vpn_and_bot_farms_filtered=True,
            geo_presence_only_blocking_foreign_farms=True,
            zero_scroll_bounce_velocity_alerts_active=True,
            monthly_invalid_click_refund_audit_active=True,
            monthly_google_ads_spend=3040.0,
            currency="USD",
            account_name="StrataMark Hardened Click Shield",
        )
        self.assertEqual(rep["click_fraud_score"], 100)
        self.assertEqual(rep["click_fraud_grade"], "A+")
        self.assertEqual(rep["status_label"], "100% CLICK-FRAUD & BOT-TRAFFIC SHIELD LOCKED")
        self.assertEqual(rep["click_fraud_tier"], "Hardened IP & Bot-Click Shield")
        self.assertEqual(rep["summary"]["estimated_monthly_fraud_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_unprotected_high_cpc_drain_scores_grade_f_20(self):
        rep = evaluate_google_ads_click_fraud_audit(
            click_shield_mode="unprotected_open_clicks",
            invalid_and_bot_click_share_pct=24.0,
            ip_exclusions_and_competitor_ips_blocked=False,
            datacenter_vpn_and_bot_farms_filtered=False,
            geo_presence_only_blocking_foreign_farms=False,
            zero_scroll_bounce_velocity_alerts_active=False,
            monthly_invalid_click_refund_audit_active=False,
            monthly_google_ads_spend=4560.0,
            currency="USD",
            account_name="Metro Locksmiths — High-CPC Unprotected Search",
        )
        self.assertEqual(rep["click_fraud_grade"], "F")
        self.assertEqual(rep["click_fraud_score"], 20)
        self.assertEqual(rep["click_fraud_tier"], "Unprotected Competitor & Bot Drain")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_basic_blocklist_watch_tier_scores_72(self):
        rep = evaluate_google_ads_click_fraud_audit(
            click_shield_mode="basic_ip_blocklist",
            invalid_and_bot_click_share_pct=10.0,
            ip_exclusions_and_competitor_ips_blocked=True,
            datacenter_vpn_and_bot_farms_filtered=True,
            geo_presence_only_blocking_foreign_farms=True,
            zero_scroll_bounce_velocity_alerts_active=False,
            monthly_invalid_click_refund_audit_active=True,
            monthly_google_ads_spend=3040.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["click_fraud_tier"], "Basic IP Blocklist / Partial Exposure (Watch)")
        self.assertEqual(rep["click_fraud_score"], 72)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_click_fraud_audit(monthly_google_ads_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_shield_mode_and_ranges(self):
        rep = evaluate_google_ads_click_fraud_audit(
            currency="BTC",
            click_shield_mode="mystery_bot_filter",
            invalid_and_bot_click_share_pct=300.0,
            monthly_google_ads_spend=-20.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["click_shield_mode"], "unprotected_open_clicks")
        self.assertEqual(rep["summary"]["invalid_and_bot_click_share_pct"], 100.0)
        self.assertGreaterEqual(rep["summary"]["monthly_google_ads_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_click_fraud_audit(account_name="=CMD|' /C calc'!A0")
        csv_doc = build_click_fraud_audit_csv(rep)
        self.assertIn("Account,Rule Type,Fraud Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_click_fraud_audit(account_name="<script>alert('cfd')</script>Locksmith")
        html_doc = build_click_fraud_audit_html(rep, agency_name="<b>FraudOps</b>")
        self.assertNotIn("<script>alert('cfd')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;FraudOps&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_click_fraud_pillars(self):
        rep = evaluate_google_ads_click_fraud_audit(account_name="Paris Roofers", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit — Paris Roofers", md)
        self.assertIn("Invalid-Click & Repeat-IP Anomaly Shield (<=4% Bot Share)", md)
        self.assertIn("Monthly Invalid-Traffic Credit Audit & 30.4x Cap Containment", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("cfd-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_click_fraud_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["click_fraud_score"], 100)
        self.assertEqual(rep["click_fraud_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_click_fraud_audit("missing-ws-594", db_path=self.db_path)

    def test_11_public_api_133rd_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "click_shield_mode": "locked_ip_and_geo_shield",
            "invalid_and_bot_click_share_pct": 2.0,
            "ip_exclusions_and_competitor_ips_blocked": True,
            "datacenter_vpn_and_bot_farms_filtered": True,
            "geo_presence_only_blocking_foreign_farms": True,
            "zero_scroll_bounce_velocity_alerts_active": True,
            "monthly_invalid_click_refund_audit_active": True,
            "monthly_google_ads_spend": 3040.0,
            "currency": "USD",
            "account_name": "1220 Tests Click-Fraud API",
        }
        r_json = client.post("/tools/click-fraud-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.94")
        self.assertEqual(jb["click_fraud_audit"]["click_fraud_score"], 100)
        self.assertEqual(jb["click_fraud_audit"]["click_fraud_grade"], "A+")

        r_html = client.post("/tools/click-fraud-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1220 Tests Click-Fraud API", r_html.text)

        r_csv = client.post("/tools/click-fraud-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/click-fraud-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit", r_md.text)

    def test_12_public_api_click_fraud_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/click-fraud-auditor", json={"monthly_google_ads_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_134th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-cfd-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/click-fraud-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.94")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["click_fraud_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/click-fraud-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/click-fraud-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("Manchester Plumbing UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/click-fraud-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-594/click-fraud-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_134th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-cfd-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage594-134routes-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/click-fraud-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/click-fraud-audit",
                json={},
                headers={"X-API-Key": "stage594-134routes-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_134_routes_and_v5_94(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.94")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.94")
        self.assertGreaterEqual(len(spec["paths"]), 134)
        self.assertIn("/tools/click-fraud-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/click-fraud-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1220_tests_134_routes_61_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.94")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 134)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 61)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1220)
            self.assertIn("click-fraud-audit.html", body["links"]["click_fraud_auditor"])

    def test_17_click_fraud_html_61st_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "click-fraud-audit.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Click-Fraud, Bot-Traffic &amp; IP-Exclusion Shield Auditor",
            "61st Free SEO Page",
            "1,220 CI Tests",
            'data-cfd-preset="unprotected_locksmith_us"',
            'data-cfd-preset="uk_basic_blocklist_watch"',
            'data-cfd-preset="locked_shield_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/click-fraud-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/click-fraud-audit.html",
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

    def test_18_click_fraud_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "click-fraud-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateClickFraudAudit", "buildClickFraudCsv", "buildClickFraudMarkdown", "buildClickFraudPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateClickFraudAudit(CFD_PRESETS.locked_shield_in);\n"
                + "const r2 = evaluateClickFraudAudit(CFD_PRESETS.unprotected_locksmith_us);\n"
                + "const r3 = evaluateClickFraudAudit(CFD_PRESETS.uk_basic_blocklist_watch);\n"
                + "const csv = buildClickFraudCsv(r2);\n"
                + "const md = buildClickFraudMarkdown(r1);\n"
                + "const h = buildClickFraudPrintHtml(r2, 'Agency');\n"
                + "if (r1.click_fraud_score !== 100 || r1.click_fraud_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.click_fraud_grade !== 'F' || r2.click_fraud_score !== 20) throw new Error('Expected Drain F 20');\n"
                + "if (r3.click_fraud_tier !== 'Basic IP Blocklist / Partial Exposure (Watch)' || r3.click_fraud_score !== 72) throw new Error('Expected Watch 72');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Hardened Click Shield')) throw new Error('Missing MD account');\n"
                + "if (!h.includes('6-Pillar Click-Fraud Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE594_1220TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE594_1220TESTS_OK", proc.stdout)

    def test_19_sitemap_61_urls_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 61)
        self.assertIn("/click-fraud-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("click-fraud-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.94", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("click-fraud-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1220)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 134)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 61)

    def test_20_control_center_wires_click_fraud_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_click_fraud_audit",
            "build_click_fraud_audit_html",
            "build_click_fraud_audit_csv",
            "dl_click_fraud_html_",
            "dl_click_fraud_csv_",
            "Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        m_dl = re.search(r"\((\d+)\s+Downloads\)", app_src)
        self.assertIsNotNone(m_dl)
        self.assertGreaterEqual(int(m_dl.group(1)), 73)


if __name__ == "__main__":
    unittest.main()
