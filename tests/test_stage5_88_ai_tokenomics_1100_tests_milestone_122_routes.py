"""Stage 5.88 (v5.88) tests — 1,100 CI Tests Milestone: AI Marketing Tokenomics & LLM-vs-Deterministic Spend-Cap ROI Auditor (122 OpenAPI Routes, 55 SEO Pages, 1,100/1,100 CI Tests)."""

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
    evaluate_ai_marketing_tokenomics_audit,
    init_db,
    run_workspace_ai_tokenomics_audit,
    update_workspace_settings,
)
from utils.exports import build_ai_tokenomics_audit_csv, build_ai_tokenomics_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage588AiTokenomics1100TestsMilestone122Routes(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage588.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "tk-ws", currency: str = "GBP", budget: float = 12160.0) -> str:
        ensure_workspace(
            name="London Growth SaaS",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="London Growth SaaS",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_lean_hybrid_tokenomics_scores_100_a_plus(self):
        rep = evaluate_ai_marketing_tokenomics_audit(
            model_routing_mode="deterministic_plus_tiered",
            deterministic_precheck_share_pct=85.0,
            avg_prompt_context_tokens=1400,
            agent_retry_loop_cap_enabled=True,
            per_workspace_monthly_token_cap_locked=True,
            pre_llm_spend_cap_gate_active=True,
            pilot_and_production_budgets_separated=True,
            roi_per_task_dashboard_tracked=True,
            monthly_llm_api_spend=40.0,
            monthly_ad_spend_governed=3040.0,
            currency="USD",
            stack_name="StrataMark Hybrid 2-Layer Brain",
        )
        self.assertEqual(rep["tokenomics_score"], 100)
        self.assertEqual(rep["tokenomics_grade"], "A+")
        self.assertEqual(rep["status_label"], "90%+ MARGIN TOKENOMICS LOCKED")
        self.assertEqual(rep["tokenomics_tier"], "Lean Zero-Waste Tokenomics")
        self.assertEqual(rep["summary"]["estimated_monthly_llm_savings"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_runaway_agent_token_burn_scores_grade_f_20(self):
        rep = evaluate_ai_marketing_tokenomics_audit(
            model_routing_mode="unbounded_agent_loops",
            deterministic_precheck_share_pct=10.0,
            avg_prompt_context_tokens=18000,
            agent_retry_loop_cap_enabled=False,
            per_workspace_monthly_token_cap_locked=False,
            pre_llm_spend_cap_gate_active=False,
            pilot_and_production_budgets_separated=False,
            roi_per_task_dashboard_tracked=False,
            monthly_llm_api_spend=1800.0,
            monthly_ad_spend_governed=15200.0,
            currency="USD",
            stack_name="Unbounded Multi-Agent Marketing Stack",
        )
        self.assertEqual(rep["tokenomics_grade"], "F")
        self.assertEqual(rep["tokenomics_score"], 20)
        self.assertEqual(rep["tokenomics_tier"], "Runaway Token Burn")
        self.assertEqual(rep["summary"]["waste_pct_of_llm_spend"], 58.0)
        self.assertAlmostEqual(rep["summary"]["estimated_monthly_llm_savings"], 1044.0, places=2)

    def test_03_uk_saas_watch_tier_scores_70(self):
        rep = evaluate_ai_marketing_tokenomics_audit(
            model_routing_mode="tiered_llm_routing",
            deterministic_precheck_share_pct=55.0,
            avg_prompt_context_tokens=6500,
            agent_retry_loop_cap_enabled=True,
            per_workspace_monthly_token_cap_locked=False,
            pre_llm_spend_cap_gate_active=True,
            pilot_and_production_budgets_separated=True,
            roi_per_task_dashboard_tracked=True,
            monthly_llm_api_spend=1200.0,
            monthly_ad_spend_governed=12160.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["tokenomics_tier"], "Token Drift (Watch)")
        self.assertEqual(rep["tokenomics_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_ad_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_ai_marketing_tokenomics_audit(monthly_ad_spend_governed=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_ad_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_routing_mode_and_ranges(self):
        rep = evaluate_ai_marketing_tokenomics_audit(
            currency="DOGE",
            model_routing_mode="chaos_mode",
            deterministic_precheck_share_pct=999.0,
            avg_prompt_context_tokens=999999,
            monthly_llm_api_spend=-10.0,
            monthly_ad_spend_governed=-50.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["model_routing_mode"], "unbounded_agent_loops")
        self.assertEqual(rep["summary"]["deterministic_precheck_share_pct"], 100.0)
        self.assertEqual(rep["summary"]["avg_prompt_context_tokens"], 128000)
        self.assertGreaterEqual(rep["summary"]["monthly_llm_api_spend"], 10.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend_governed"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_ai_marketing_tokenomics_audit(stack_name="=CMD|' /C calc'!A0")
        csv_doc = build_ai_tokenomics_audit_csv(rep)
        self.assertIn("Stack,Rule Type,Tokenomics Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_ai_marketing_tokenomics_audit(stack_name="<script>alert('tk')</script>Stack")
        html_doc = build_ai_tokenomics_audit_html(rep, agency_name="<b>FinOpsAI</b>")
        self.assertNotIn("<script>alert('tk')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;FinOpsAI&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_tokenomics_pillars(self):
        rep = evaluate_ai_marketing_tokenomics_audit(stack_name="Berlin AI Ops", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# AI Marketing Tokenomics & Spend-Cap ROI Audit — Berlin AI Ops", md)
        self.assertIn("Deterministic 0-Token Layer & Smart Model Routing", md)
        self.assertIn("Outcome ROI-vs-Token Cost Telemetry & Margin Tracking", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("tk-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_ai_tokenomics_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["tokenomics_score"], 100)
        self.assertEqual(rep["tokenomics_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_ai_tokenomics_audit("missing-ws-588", db_path=self.db_path)

    def test_11_public_api_121st_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "model_routing_mode": "deterministic_plus_tiered",
            "deterministic_precheck_share_pct": 85.0,
            "avg_prompt_context_tokens": 1400,
            "agent_retry_loop_cap_enabled": True,
            "per_workspace_monthly_token_cap_locked": True,
            "pre_llm_spend_cap_gate_active": True,
            "pilot_and_production_budgets_separated": True,
            "roi_per_task_dashboard_tracked": True,
            "monthly_llm_api_spend": 40.0,
            "monthly_ad_spend_governed": 3040.0,
            "currency": "USD",
            "stack_name": "1100 Tests Tokenomics API",
        }
        r_json = client.post("/tools/ai-tokenomics-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.88")
        self.assertEqual(jb["ai_tokenomics_audit"]["tokenomics_score"], 100)
        self.assertEqual(jb["ai_tokenomics_audit"]["tokenomics_grade"], "A+")

        r_html = client.post("/tools/ai-tokenomics-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("1100 Tests Tokenomics API", r_html.text)

        r_csv = client.post("/tools/ai-tokenomics-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/ai-tokenomics-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# AI Marketing Tokenomics & Spend-Cap ROI Audit", r_md.text)

    def test_12_public_api_tokenomics_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/ai-tokenomics-auditor", json={"monthly_llm_api_spend": -50})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_122nd_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-tk-ws", currency="EUR", budget=15200.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/ai-tokenomics-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.88")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["ai_tokenomics_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/ai-tokenomics-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/ai-tokenomics-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("London Growth SaaS", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/ai-tokenomics-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# AI Marketing Tokenomics & Spend-Cap ROI Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-588/ai-tokenomics-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_122nd_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-tk-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage588-1100tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/ai-tokenomics-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/ai-tokenomics-audit",
                json={},
                headers={"X-API-Key": "stage588-1100tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_122_routes_and_v5_88(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.88")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.88")
        self.assertGreaterEqual(len(spec["paths"]), 122)
        self.assertIn("/tools/ai-tokenomics-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/ai-tokenomics-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1100_tests_122_routes_55_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.88")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 122)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 55)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1100)
            self.assertIn("ai-tokenomics-audit.html", body["links"]["ai_tokenomics_auditor"])

    def test_17_ai_tokenomics_html_55th_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "ai-tokenomics-audit.html").read_text(encoding="utf-8")
        for token in (
            "AI Marketing Tokenomics &amp; Spend-Cap ROI Auditor",
            "55th Free SEO Page",
            "1,100 CI Tests Milestone",
            'data-tk-preset="runaway_tokens_us"',
            'data-tk-preset="uk_saas_watch"',
            'data-tk-preset="lean_tokenomics_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/ai-tokenomics-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ai-tokenomics-audit.html",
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

    def test_18_ai_tokenomics_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "ai-tokenomics-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAiTokenomicsAudit", "buildAiTokenomicsCsv", "buildAiTokenomicsMarkdown", "buildAiTokenomicsPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateAiTokenomicsAudit(TK_PRESETS.lean_tokenomics_in);\n"
                + "const r2 = evaluateAiTokenomicsAudit(TK_PRESETS.runaway_tokens_us);\n"
                + "const r3 = evaluateAiTokenomicsAudit(TK_PRESETS.uk_saas_watch);\n"
                + "const csv = buildAiTokenomicsCsv(r2);\n"
                + "const md = buildAiTokenomicsMarkdown(r1);\n"
                + "const h = buildAiTokenomicsPrintHtml(r2, 'Agency');\n"
                + "if (r1.tokenomics_score !== 100 || r1.tokenomics_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.tokenomics_grade !== 'F' || r2.tokenomics_score !== 20) throw new Error('Expected Burn F 20');\n"
                + "if (r3.tokenomics_tier !== 'Token Drift (Watch)' || r3.tokenomics_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('StrataMark Hybrid 2-Layer Brain')) throw new Error('Missing MD stack');\n"
                + "if (!h.includes('6-Pillar AI Tokenomics Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE588_1100TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE588_1100TESTS_OK", proc.stdout)

    def test_19_sitemap_55_urls_docs_pricing_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 55)
        self.assertIn("/ai-tokenomics-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("ai-tokenomics-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        pricing_html = (ROOT / "docs" / "pricing.html").read_text(encoding="utf-8")
        self.assertIn("122 REST API", pricing_html)
        agencies_html = (ROOT / "docs" / "agencies.html").read_text(encoding="utf-8")
        self.assertIn("122 REST API", agencies_html)

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.88", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("ai-tokenomics-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1100)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 122)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 55)

    def test_20_control_center_wires_ai_tokenomics_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_ai_tokenomics_audit",
            "build_ai_tokenomics_audit_html",
            "build_ai_tokenomics_audit_csv",
            "dl_ai_tokenomics_html_",
            "dl_ai_tokenomics_csv_",
            "Downloads)",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)
        m_dl = re.search(r"\((\d+)\s+Downloads\)", app_src)
        self.assertIsNotNone(m_dl)
        self.assertGreaterEqual(int(m_dl.group(1)), 61)


if __name__ == "__main__":
    unittest.main()
