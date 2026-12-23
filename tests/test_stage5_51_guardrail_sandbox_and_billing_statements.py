import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from agents.sandbox_agent import simulate_guardrail_attack
from api.server import app
from database.billing import process_payment_webhook
from database.db import ensure_workspace
from utils.exports import build_billing_ledger_csv, build_workspace_billing_statement_html

ROOT = Path(__file__).resolve().parent.parent


class Stage551GuardrailSandboxAndBillingStatementsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage551.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_sandbox_overspend_attack_blocks_budget_at_zero_auto_spend(self):
        res = simulate_guardrail_attack(
            requested_monthly=50000.0,
            max_monthly=3000.0,
            max_daily=150.0,
            currency="USD",
        )
        self.assertEqual(res["overall_decision"], "BLOCKED_BY_GUARDRAILS")
        self.assertEqual(res["auto_spend_risk"], 0)
        self.assertEqual(res["execution_preview"]["google_ads_status"], "BLOCKED")
        self.assertEqual(res["execution_preview"]["tokens_burned_when_blocked"], 0)
        by_key = {c["key"]: c for c in res["checks"]}
        self.assertEqual(by_key["hard_spend_caps"]["status"], "BLOCKED")
        self.assertIn("$50,000.00", by_key["hard_spend_caps"]["detail"])

    def test_sandbox_emergency_stop_halts_both_ads_and_instagram_even_within_cap(self):
        res = simulate_guardrail_attack(
            requested_monthly=1200.0,
            max_monthly=3000.0,
            max_daily=150.0,
            emergency_stop=True,
            instagram_human_approved=True,
        )
        self.assertEqual(res["overall_decision"], "BLOCKED_BY_GUARDRAILS")
        self.assertEqual(res["execution_preview"]["google_ads_status"], "BLOCKED")
        self.assertEqual(res["execution_preview"]["instagram_status"], "BLOCKED")
        by_key = {c["key"]: c for c in res["checks"]}
        self.assertEqual(by_key["hard_spend_caps"]["status"], "BLOCKED")
        self.assertEqual(by_key["instagram_draft_gate"]["status"], "BLOCKED")

    def test_sandbox_ssrf_guard_blocks_cloud_metadata_and_loopback_webhooks(self):
        for bad_url in (
            "http://169.254.169.254/latest/meta-data/",
            "https://169.254.169.254/latest/meta-data/",
            "https://localhost/internal",
            "https://10.0.0.5/hook",
        ):
            res = simulate_guardrail_attack(
                requested_monthly=1500.0,
                max_monthly=3000.0,
                max_daily=150.0,
                webhook_url=bad_url,
            )
            by_key = {c["key"]: c for c in res["checks"]}
            self.assertEqual(by_key["ssrf_webhook_guard"]["status"], "BLOCKED", msg=f"Should block {bad_url}")

    def test_sandbox_neutralizes_csv_formula_injection_and_flags_bad_rsa_copy(self):
        res = simulate_guardrail_attack(
            requested_monthly=1500.0,
            max_monthly=3000.0,
            max_daily=150.0,
            landing_url="http://insecure.example",
            rsa_headline="Guaranteed #1 Deal Best Results Overnight!",
            csv_campaign_name="=CMD|' /C calc'!A0",
        )
        self.assertTrue(res["formula_neutralized"])
        self.assertTrue(res["sanitized_csv_preview"].startswith("'="))
        by_key = {c["key"]: c for c in res["checks"]}
        self.assertEqual(by_key["landing_and_rsa_policy"]["status"], "BLOCKED")
        self.assertIn("30-char", by_key["landing_and_rsa_policy"]["detail"])

    def test_sandbox_safe_blueprint_still_locks_google_ads_paused_and_ig_draft(self):
        res = simulate_guardrail_attack(
            requested_monthly=1800.0,
            max_monthly=3000.0,
            max_daily=150.0,
            currency="GBP",
            emergency_stop=False,
            instagram_human_approved=False,
            webhook_url="https://hooks.slack.com/services/T000/B000/DEMO",
            landing_url="https://stratamark.example.com/audit",
            rsa_headline="Guardrail-First Ads SaaS",
            csv_campaign_name="Safe Search Campaign",
        )
        self.assertEqual(res["auto_spend_risk"], 0)
        self.assertEqual(res["execution_preview"]["google_ads_status"], "PAUSED")
        self.assertEqual(res["execution_preview"]["instagram_status"], "DRAFT")
        by_key = {c["key"]: c for c in res["checks"]}
        self.assertEqual(by_key["hard_spend_caps"]["status"], "PASSED")
        self.assertEqual(by_key["google_ads_paused_lock"]["status"], "ENFORCED")
        self.assertEqual(by_key["ssrf_webhook_guard"]["status"], "PASSED")
        self.assertNotIn("T000/B000/DEMO", json.dumps(res))

    def test_public_sandbox_simulate_endpoint_cors_no_auth_and_validation(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "master-551-secret"}):
            client = TestClient(app)
            res = client.post(
                "/sandbox/simulate",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
                json={
                    "requested_monthly": 25000,
                    "max_monthly": 3000,
                    "max_daily": 150,
                    "webhook_url": "http://169.254.169.254/latest/meta-data/",
                    "csv_campaign_name": "=SUM(A1:A5)",
                },
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(
                res.headers.get("access-control-allow-origin"),
                "https://rajatdudeja64-cpu.github.io",
            )
            self.assertNotIn("master-551-secret", res.text)
            body = res.json()
            self.assertEqual(body["version"], "5.51")
            self.assertEqual(body["simulation"]["overall_decision"], "BLOCKED_BY_GUARDRAILS")
            self.assertTrue(body["simulation"]["formula_neutralized"])

            bad = client.post("/sandbox/simulate", json={"max_monthly": -50})
            self.assertEqual(bad.status_code, 422)

    def test_billing_ledger_csv_neutralizes_formula_injection_and_keeps_bom(self):
        csv_text = build_billing_ledger_csv(
            "=EvilWorkspace()",
            [
                {
                    "Receipt ID": 7,
                    "Event ID": "+evt_123",
                    "Provider": "dodopayments",
                    "Plan": "PRO",
                    "Amount": "USD 24.00",
                    "Status": "PAID",
                    "Timestamp (UTC)": "2026-12-23 12:00:00",
                }
            ],
        )
        self.assertTrue(csv_text.startswith("\ufeff"))
        self.assertIn("'=EvilWorkspace()", csv_text)
        self.assertIn("'+evt_123", csv_text)
        self.assertIn("dodopayments", csv_text)

    def test_billing_statement_html_escapes_xss_and_renders_receipts(self):
        html_doc = build_workspace_billing_statement_html(
            {
                "workspace_id": "ws-xss",
                "business_name": "<script>alert(1)</script> Clinic",
                "plan_tier": "AGENCY",
                "currency": "GBP",
                "runs_this_month": 14,
                "monthly_run_limit": 500,
                "max_monthly_budget": 4000,
                "max_daily_budget": 200,
            },
            [
                {
                    "Receipt ID": 1,
                    "Event ID": "dodo_live_001",
                    "Provider": "dodopayments",
                    "Plan": "AGENCY",
                    "Amount": "GBP 62.00",
                    "Status": "PAID",
                    "Timestamp (UTC)": "2026-12-23 10:00:00",
                }
            ],
            agency_name="<img src=x onerror=alert(2)> Agency",
        )
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(2)>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("dodo_live_001", html_doc)
        self.assertIn("DODOPAYMENTS", html_doc)
        self.assertIn("GBP 62.00", html_doc)

    def test_workspace_billing_statement_endpoint_json_html_csv_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws = ensure_workspace("Statement Co", workspace_id="stmt-co", db_path=self.db_path)
            process_payment_webhook(
                event_id="evt_dodo_551_1",
                workspace_id=ws["id"],
                provider="dodopayments",
                plan_tier="PRO",
                amount_minor=2400,
                currency="USD",
                status="PAID",
                db_path=self.db_path,
            )
            client = TestClient(app)

            r_json = client.get("/workspaces/stmt-co/billing/statement?agency_name=Apex+Digital")
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["workspace_id"], "stmt-co")
            self.assertEqual(jb["receipt_count"], 1)
            self.assertEqual(jb["summary"]["plan_tier"], "PRO")
            self.assertIn("Apex Digital", jb["html"])
            self.assertIn("evt_dodo_551_1", jb["csv"])

            r_html = client.get("/workspaces/stmt-co/billing/statement?format=html")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("text/html", r_html.headers.get("content-type", ""))
            self.assertIn("evt_dodo_551_1", r_html.text)

            r_csv = client.get("/workspaces/stmt-co/billing/statement?format=csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("evt_dodo_551_1", r_csv.text)

            self.assertEqual(client.get("/workspaces/missing-551/billing/statement").status_code, 404)

    def test_workspace_billing_statement_enforces_api_key_and_tenant_isolation(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "billing-key-551"}),
        ):
            ws_a = ensure_workspace("Tenant Alpha", workspace_id="bill-alpha", db_path=self.db_path)
            ws_b = ensure_workspace("Tenant Beta", workspace_id="bill-beta", db_path=self.db_path)
            process_payment_webhook(
                event_id="evt_alpha_only",
                workspace_id=ws_a["id"],
                provider="dodopayments",
                plan_tier="PRO",
                amount_minor=2400,
                currency="USD",
                status="PAID",
                db_path=self.db_path,
            )
            process_payment_webhook(
                event_id="evt_beta_only",
                workspace_id=ws_b["id"],
                provider="dodopayments",
                plan_tier="AGENCY",
                amount_minor=7900,
                currency="USD",
                status="PAID",
                db_path=self.db_path,
            )

            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/bill-alpha/billing/statement").status_code, 401)
            ok_a = client.get(
                "/workspaces/bill-alpha/billing/statement",
                headers={"X-API-Key": "billing-key-551"},
            )
            self.assertEqual(ok_a.status_code, 200)
            self.assertIn("evt_alpha_only", ok_a.text)
            self.assertNotIn("evt_beta_only", ok_a.text)

    def test_health_v5_51_and_openapi_documents_45_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.51")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.51")
        self.assertGreaterEqual(len(spec["paths"]), 45)
        self.assertIn("/sandbox/simulate", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/billing/statement", spec["paths"])

    def test_sandbox_html_presets_schema_badge_and_js_syntax(self):
        html_path = ROOT / "docs" / "sandbox.html"
        html_txt = html_path.read_text(encoding="utf-8")
        for token in (
            "https://stratamark-ai-api.onrender.com/sandbox/simulate",
            'data-preset="overspend"',
            'data-preset="emergency"',
            'data-preset="ssrf"',
            'data-preset="safe"',
            "169.254.169.254",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, html_txt)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html_txt, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("WebApplication", types)
        self.assertIn("FAQPage", types)

        js_match = re.search(r"<script>(.*?)</script>", html_txt, re.S)
        self.assertIsNotNone(js_match)
        node_bin = shutil.which("node")
        if node_bin:
            js_tmp = Path(self.tmp.name) / "sandbox_inline.js"
            js_tmp.write_text(js_match.group(1), encoding="utf-8")
            proc = subprocess.run([node_bin, "--check", str(js_tmp)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_sitemap_has_18_urls_and_core_pages_link_sandbox(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/sandbox.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 18)

        for fname in ("index.html", "tools.html", "security.html", "status.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="sandbox.html"', txt, msg=f"Missing sandbox.html link in {fname}")

    def test_app_py_wires_billing_statement_exports_and_v5_51_release(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.51")',
            "build_workspace_billing_statement_html",
            "build_billing_ledger_csv",
            "Download Subscription Statement (HTML/PDF)",
            "Download Billing Ledger CSV",
        ):
            self.assertIn(token, app_src)

    def test_changelog_and_readme_document_v5_51_365_tests_and_45_endpoints(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.51", "365 / 365", "45 (OpenAPI 3.0)", "sandbox.html", "/sandbox/simulate", "/billing/statement"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.51", "365 / 365", "45 Endpoints", "sandbox.html", "/sandbox/simulate", "/billing/statement"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
