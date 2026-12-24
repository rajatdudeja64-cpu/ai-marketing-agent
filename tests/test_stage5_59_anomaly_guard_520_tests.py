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

from api.server import app
from database.db import (
    create_workspace_api_key,
    ensure_workspace,
    evaluate_ad_spend_anomaly,
    run_workspace_anomaly_audit,
    update_workspace_alert_rules,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_workspace_anomaly_audit_html

ROOT = Path(__file__).resolve().parent.parent


class Stage559AnomalyGuard520Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage559.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "anom-ws-559"):
        ws = ensure_workspace(
            "Vanguard HVAC",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=4500,
            max_daily_budget=150,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws["id"],
            business_name="Vanguard HVAC",
            currency="USD",
            landing_url="https://vanguardhvac.example.com/",
            max_monthly_budget=4500,
            max_daily_budget=150,
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_ANOM_SECRET_559",
            instagram_account_id="178414559000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T559/B559/SECRET559",
            signing_secret="whsec_anom_559",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Anom Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_anomaly_guard_reports_normal_when_all_metrics_healthy(self):
        rep = evaluate_ad_spend_anomaly(
            daily_budget_cap=100,
            today_spend=92,
            baseline_cpc=2.50,
            current_cpc=2.60,
            baseline_ctr_pct=4.5,
            current_ctr_pct=4.4,
            baseline_cvr_pct=5.0,
            current_cvr_pct=4.9,
            currency="USD",
        )
        self.assertEqual(rep["anomaly_version"], "stratamark.anomaly_guard.v1")
        self.assertEqual(rep["severity"], "NORMAL")
        self.assertFalse(rep["auto_pause_recommended"])
        self.assertEqual(rep["recommended_actions"], [])
        self.assertEqual(len(rep["signals"]), 4)

    def test_anomaly_guard_triggers_critical_auto_freeze_on_2x_spend_surge(self):
        rep = evaluate_ad_spend_anomaly(
            daily_budget_cap=150,
            today_spend=315,
            baseline_cpc=2.20,
            current_cpc=3.70,
            currency="GBP",
            campaign_name="Weekend Surge",
        )
        self.assertEqual(rep["severity"], "CRITICAL")
        self.assertTrue(rep["auto_pause_recommended"])
        self.assertEqual(rep["spend_ratio"], 2.1)
        self.assertEqual(rep["currency"], "GBP")
        self.assertEqual(rep["symbol"], "£")
        self.assertGreater(rep["seven_day_loss_prevented"], 1000.0)

    def test_anomaly_guard_triggers_critical_on_cpc_spike_and_cvr_crash(self):
        rep = evaluate_ad_spend_anomaly(
            daily_budget_cap=200,
            today_spend=190,
            baseline_cpc=3.0,
            current_cpc=5.7,
            baseline_ctr_pct=5.0,
            current_ctr_pct=2.2,
            baseline_cvr_pct=6.0,
            current_cvr_pct=1.5,
        )
        self.assertEqual(rep["severity"], "CRITICAL")
        self.assertTrue(rep["auto_pause_recommended"])
        self.assertEqual(rep["cpc_delta_pct"], 90.0)
        self.assertEqual(rep["cvr_delta_pct"], -75.0)
        self.assertGreaterEqual(len(rep["recommended_actions"]), 3)

    def test_anomaly_guard_triggers_watch_without_auto_freeze_on_moderate_drift(self):
        rep = evaluate_ad_spend_anomaly(
            daily_budget_cap=100,
            today_spend=125,
            baseline_cpc=2.0,
            current_cpc=2.8,
            baseline_ctr_pct=4.0,
            current_ctr_pct=3.5,
            baseline_cvr_pct=5.0,
            current_cvr_pct=4.5,
        )
        self.assertEqual(rep["severity"], "WATCH")
        self.assertFalse(rep["auto_pause_recommended"])
        self.assertGreaterEqual(len(rep["recommended_actions"]), 2)

    def test_anomaly_guard_generates_copy_paste_markdown_incident_alert(self):
        rep = evaluate_ad_spend_anomaly(
            daily_budget_cap=100,
            today_spend=200,
            campaign_name="Emergency HVAC Search",
        )
        md = rep["markdown_alert"]
        self.assertIn("Emergency HVAC Search", md)
        self.assertIn("YES (PAUSE IMMEDIATELY)", md)
        self.assertIn("### Immediate Containment Actions", md)

    def test_workspace_anomaly_audit_uses_stored_caps_currency_and_auto_freeze_policy(self):
        ws, _ = self._seed_ws("anom-1")
        audit = run_workspace_anomaly_audit(ws["id"], db_path=self.db_path)
        self.assertEqual(audit["audit_version"], "stratamark.workspace_anomaly_audit.v1")
        self.assertEqual(audit["stored_caps"]["max_daily_budget"], 150.0)
        self.assertTrue(audit["workspace_auto_freeze_enabled"])
        self.assertTrue(audit["would_trigger_auto_freeze"])
        self.assertEqual(audit["evaluation"]["severity"], "CRITICAL")
        self.assertTrue(audit["security_attestation"]["secrets_excluded"])

    def test_workspace_anomaly_audit_respects_disabled_auto_freeze_rule(self):
        ws, _ = self._seed_ws("anom-nofreeze")
        update_workspace_alert_rules(ws["id"], auto_freeze_on_critical=False, db_path=self.db_path)
        audit = run_workspace_anomaly_audit(ws["id"], db_path=self.db_path)
        self.assertEqual(audit["evaluation"]["severity"], "CRITICAL")
        self.assertFalse(audit["workspace_auto_freeze_enabled"])
        self.assertFalse(audit["would_trigger_auto_freeze"])

    def test_workspace_anomaly_audit_strictly_excludes_all_tokens_webhooks_and_keys(self):
        ws, raw_key = self._seed_ws("anom-sec")
        audit = run_workspace_anomaly_audit(ws["id"], db_path=self.db_path)
        dumped = json.dumps(audit)
        for secret in ("IGAA_ANOM_SECRET_559", "178414559000", "SECRET559", "whsec_anom_559", raw_key):
            self.assertNotIn(secret, dumped)

    def test_workspace_anomaly_audit_raises_for_unknown_workspace(self):
        with self.assertRaises(ValueError):
            run_workspace_anomaly_audit("missing-anom-559", db_path=self.db_path)

    def test_workspace_anomaly_audit_html_escapes_xss_in_workspace_campaign_and_agency(self):
        html_doc = build_workspace_anomaly_audit_html(
            {
                "workspace_id": "ws-anom-xss",
                "workspace_name": "<script>alert(559)</script> HVAC",
                "currency": "USD",
                "stored_caps": {"max_daily_budget": 150},
                "would_trigger_auto_freeze": True,
                "evaluation": {
                    "campaign_name": "<svg onload=alert(2)> Search",
                    "severity": "CRITICAL",
                    "currency": "USD",
                    "symbol": "$",
                    "spend_ratio": 2.1,
                    "seven_day_loss_prevented": 1155.0,
                    "signals": [{"label": "Daily Spend", "severity": "CRITICAL", "detail": "2.1x cap"}],
                    "recommended_actions": ["Pause campaign"],
                },
            },
            agency_name="<img src=x onerror=alert(1)> PPC",
        )
        self.assertNotIn("<script>alert(559)</script>", html_doc)
        self.assertNotIn("<svg onload=alert(2)>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_doc)
        self.assertIn("&lt;script&gt;alert(559)&lt;/script&gt;", html_doc)
        self.assertIn("AUTO-FREEZE TRIGGERED (PAUSED)", html_doc)

    def test_rest_public_anomaly_check_cors_validation_and_no_auth_required(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "secret-559"}):
            client = TestClient(app)
            res = client.post(
                "/tools/anomaly-check",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
                json={"daily_budget_cap": 100, "today_spend": 210, "currency": "EUR", "campaign_name": "EU Core"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            self.assertNotIn("secret-559", res.text)
            body = res.json()
            self.assertEqual(body["version"], "5.59")
            self.assertEqual(body["anomaly"]["severity"], "CRITICAL")
            self.assertTrue(body["anomaly"]["auto_pause_recommended"])

            self.assertEqual(client.post("/tools/anomaly-check", json={"daily_budget_cap": -10}).status_code, 422)

    def test_rest_workspace_anomaly_audit_json_html_empty_body_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, raw_key = self._seed_ws("rest-anom")
            client = TestClient(app)

            r_json = client.post(
                f"/workspaces/{ws['id']}/anomaly-audit",
                json={"today_spend": 300, "agency_name": "Peak Ads"},
            )
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.59")
            self.assertIn("Peak Ads", jb["html"])
            self.assertTrue(jb["anomaly_audit"]["would_trigger_auto_freeze"])
            self.assertNotIn(raw_key, r_json.text)

            r_html = client.post(f"/workspaces/{ws['id']}/anomaly-audit?format=html")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("text/html", r_html.headers.get("content-type", ""))
            self.assertIn("anomaly-freeze-report.html", r_html.headers.get("content-disposition", ""))

            self.assertEqual(client.post("/workspaces/missing-anom/anomaly-audit", json={}).status_code, 404)

    def test_rest_workspace_anomaly_audit_enforces_api_key_and_400_on_bad_json(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "anom-key-559"}),
        ):
            ws, _ = self._seed_ws("auth-anom")
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws['id']}/anomaly-audit", json={}).status_code, 401)
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/anomaly-audit",
                    headers={"X-API-Key": "anom-key-559", "Content-Type": "application/json"},
                    content="{not-json",
                ).status_code,
                400,
            )
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/anomaly-audit",
                    headers={"X-API-Key": "anom-key-559"},
                    json={},
                ).status_code,
                200,
            )

    def test_health_v5_59_reaches_64_openapi_endpoints(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.59")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.59")
        self.assertGreaterEqual(len(spec["paths"]), 64)
        self.assertIn("/tools/anomaly-check", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/anomaly-audit", spec["paths"])

    def test_public_metrics_summary_reports_520_tests_64_routes_26_pages_and_anomaly_link(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.59")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 64)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 26)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 520)
            self.assertIn("anomaly.html", body["links"]["anomaly_guard"])

    def test_anomaly_html_structure_3_presets_schema_ph_badge_and_zero_dm_spam(self):
        txt = (ROOT / "docs" / "anomaly.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Spend Anomaly &amp; CPC Spike Guard",
            'data-an-preset="healthy"',
            'data-an-preset="surge"',
            'data-an-preset="crash"',
            "https://stratamark-ai-api.onrender.com/tools/anomaly-check",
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

    def test_anomaly_html_js_syntax_and_node_vm_surge_crash_and_xss_safe_print(self):
        txt = (ROOT / "docs" / "anomaly.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateAnomalyMetrics", "buildAnomalyMarkdown", "buildAnomalyPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "anomaly_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitAnomalyPage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const presets = vm.runInContext("ANOMALY_PRESETS", ctx);
            const okRep = ctx.evaluateAnomalyMetrics({ ...presets.healthy, currency: "USD" });
            const crashRep = ctx.evaluateAnomalyMetrics({ ...presets.crash, currency: "USD" });
            const md = ctx.buildAnomalyMarkdown(crashRep);
            const html = ctx.buildAnomalyPrintHtml({ ...crashRep, campaign_name: "<script>bad</script>" });
            console.log(JSON.stringify({ presetKeys: Object.keys(presets).length, okRep, crashRep, md, html }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["presetKeys"], 3)
            self.assertEqual(out["okRep"]["severity"], "NORMAL")
            self.assertEqual(out["crashRep"]["severity"], "CRITICAL")
            self.assertTrue(out["crashRep"]["auto_pause_recommended"])
            self.assertIn("YES (PAUSE IMMEDIATELY)", out["md"])
            self.assertNotIn("<script>bad</script>", out["html"])

    def test_sitemap_reaches_26_urls_including_anomaly_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/anomaly.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 26)

    def test_core_pages_link_to_anomaly_html(self):
        for fname in ("index.html", "tools.html", "demo.html", "checklist.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="anomaly.html"', txt, msg=f"Missing anomaly.html link in {fname}")

    def test_app_py_changelog_and_readme_document_v5_59_520_tests_64_routes_26_pages(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.59")',
            "run_workspace_anomaly_audit",
            "build_workspace_anomaly_audit_html",
            "Download Spend Anomaly & Freeze Drill Report (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.59", "520 / 520", "64 (OpenAPI 3.0)", "anomaly.html", "/tools/anomaly-check", "/anomaly-audit"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.59", "520 / 520", "64 Endpoints", "26 SEO-indexed pages", "anomaly.html", "/tools/anomaly-check", "/anomaly-audit"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
