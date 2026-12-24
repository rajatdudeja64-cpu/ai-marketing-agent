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
    add_workspace_negative_keywords,
    build_workspace_safety_brief,
    create_workspace_api_key,
    ensure_workspace,
    list_public_guided_demo_steps,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_workspace_safety_brief_html

ROOT = Path(__file__).resolve().parent.parent


class Stage558FiveHundredTestsMilestoneAndGuidedDemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage558.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "brief-ws-558"):
        ws = ensure_workspace(
            "Meridian Ortho",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=9000,
            max_daily_budget=280,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws["id"],
            business_name="Meridian Ortho",
            currency="USD",
            landing_url="https://meridianortho.example.com/consult",
            max_monthly_budget=9000,
            max_daily_budget=280,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(
            ws["id"],
            ["free braces", "ortho jobs", "diy aligners"],
            category="Waste Blockers",
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_BRIEF_SECRET_558",
            instagram_account_id="178414558000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T558/B558/SECRET558",
            signing_secret="whsec_brief_558",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Brief Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_public_guided_demo_returns_4_steps_60_seconds_zero_auto_spend(self):
        res = list_public_guided_demo_steps(currency="USD")
        self.assertEqual(res["demo_version"], "stratamark.guided_demo.v1")
        self.assertEqual(res["step_count"], 4)
        self.assertEqual(res["total_duration_seconds"], 60)
        self.assertEqual(res["auto_spend_risk"], 0.0)
        self.assertIn("demo.html", res["interactive_url"])
        decisions = [s["expected_decision"] for s in res["steps"]]
        self.assertEqual(
            decisions,
            ["BLOCKED_PRE_RUN", "STAGED_PAUSED", "HELD_IN_DRAFT", "EMERGENCY_HALTED"],
        )

    def test_public_guided_demo_converts_gbp_eur_inr_and_falls_back_to_usd(self):
        gbp = list_public_guided_demo_steps(currency="GBP")
        self.assertEqual(gbp["currency"], "GBP")
        self.assertEqual(gbp["symbol"], "£")
        self.assertIn("£39,500", gbp["steps"][0]["title"])

        fallback = list_public_guided_demo_steps(currency="UNKNOWN")
        self.assertEqual(fallback["currency"], "USD")
        self.assertEqual(fallback["symbol"], "$")

    def test_workspace_safety_brief_includes_caps_score_seal_4_guarantees_and_markdown(self):
        ws, _ = self._seed_ws("brief-1")
        brief = build_workspace_safety_brief(
            ws["id"],
            client_contact="Dr. Priya Shah",
            agency_name="Signal Growth",
            db_path=self.db_path,
        )
        self.assertEqual(brief["brief_version"], "stratamark.safety_brief.v1")
        self.assertEqual(brief["workspace_name"], "Meridian Ortho")
        self.assertEqual(brief["client_contact"], "Dr. Priya Shah")
        self.assertEqual(brief["hard_caps"]["max_monthly_budget"], 9000.0)
        self.assertEqual(brief["active_negative_keywords"], 3)
        self.assertEqual(len(brief["guarantees"]), 4)
        self.assertIn("Signal Growth", brief["markdown"])
        self.assertIn("Dr. Priya Shah", brief["markdown"])
        self.assertTrue(brief["security_attestation"]["secrets_excluded"])

    def test_workspace_safety_brief_strictly_excludes_all_tokens_webhooks_and_api_keys(self):
        ws, raw_key = self._seed_ws("brief-sec")
        brief = build_workspace_safety_brief(ws["id"], db_path=self.db_path)
        dumped = json.dumps(brief)
        for secret in ("IGAA_BRIEF_SECRET_558", "178414558000", "SECRET558", "whsec_brief_558", raw_key):
            self.assertNotIn(secret, dumped)

    def test_workspace_safety_brief_raises_for_unknown_workspace(self):
        with self.assertRaises(ValueError):
            build_workspace_safety_brief("missing-brief-558", db_path=self.db_path)

    def test_workspace_safety_brief_html_escapes_xss_in_workspace_contact_and_agency(self):
        html_doc = build_workspace_safety_brief_html(
            {
                "workspace_id": "ws-sb-xss",
                "workspace_name": "<script>alert(558)</script> Clinic",
                "client_contact": "<svg onload=alert(2)> Owner",
                "plan_tier": "AGENCY",
                "currency": "USD",
                "symbol": "$",
                "hard_caps": {"max_monthly_budget": 9000, "max_daily_budget": 280},
                "active_negative_keywords": 45,
                "guardrail_score": {"score": 96, "grade": "A+", "certificate_id": "SMK-CERT-558", "fingerprint": "ABCD1234"},
                "guarantees": ["Hard caps locked", "PAUSED Google Ads"],
            },
            agency_name="<img src=x onerror=alert(1)> PPC",
        )
        self.assertNotIn("<script>alert(558)</script>", html_doc)
        self.assertNotIn("<svg onload=alert(2)>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_doc)
        self.assertIn("&lt;script&gt;alert(558)&lt;/script&gt;", html_doc)
        self.assertIn("96/100 (A+)", html_doc)

    def test_rest_public_guided_demo_cors_and_no_auth_required(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "secret-558"}):
            client = TestClient(app)
            res = client.get(
                "/tools/guided-demo?currency=EUR",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            self.assertNotIn("secret-558", res.text)
            body = res.json()
            self.assertEqual(body["version"], "5.58")
            self.assertEqual(body["step_count"], 4)
            self.assertEqual(body["currency"], "EUR")

    def test_rest_workspace_safety_brief_json_html_markdown_empty_body_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, raw_key = self._seed_ws("rest-sb")
            client = TestClient(app)

            r_json = client.post(
                f"/workspaces/{ws['id']}/safety-brief",
                json={"client_contact": "Alex Morgan", "agency_name": "Apex Media"},
            )
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.58")
            self.assertIn("Apex Media", jb["html"])
            self.assertIn("Alex Morgan", jb["safety_brief"]["markdown"])
            self.assertNotIn(raw_key, r_json.text)

            r_html = client.post(f"/workspaces/{ws['id']}/safety-brief?format=html")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("text/html", r_html.headers.get("content-type", ""))
            self.assertIn("client-safety-brief.html", r_html.headers.get("content-disposition", ""))

            r_md = client.post(f"/workspaces/{ws['id']}/safety-brief?format=markdown")
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("text/markdown", r_md.headers.get("content-type", ""))
            self.assertIn("4 Non-Negotiable Financial", r_md.text)

            self.assertEqual(client.post("/workspaces/missing-sb/safety-brief", json={}).status_code, 404)

    def test_rest_workspace_safety_brief_enforces_api_key_header(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "sb-key-558"}),
        ):
            ws, _ = self._seed_ws("auth-sb")
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws['id']}/safety-brief", json={}).status_code, 401)
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/safety-brief",
                    headers={"X-API-Key": "sb-key-558"},
                    json={},
                ).status_code,
                200,
            )

    def test_rest_workspace_safety_brief_rejects_invalid_json_body(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, _ = self._seed_ws("bad-json-sb")
            client = TestClient(app)
            res = client.post(
                f"/workspaces/{ws['id']}/safety-brief",
                content="{broken",
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(res.status_code, 400)

    def test_health_v5_58_reaches_62_openapi_endpoints(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.58")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.58")
        self.assertGreaterEqual(len(spec["paths"]), 62)
        self.assertIn("/tools/guided-demo", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/safety-brief", spec["paths"])

    def test_public_metrics_summary_reports_500_tests_62_routes_25_pages_and_demo_link(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.58")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 62)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 25)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 500)
            self.assertIn("demo.html", body["links"]["guided_demo"])

    def test_readiness_launch_checklist_reports_500_tests_and_25_seo_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/readiness/launch-checklist").json()
            self.assertEqual(body["version"], "5.58")
            self.assertEqual(body["counts"]["automated_ci_tests_count"], 500)
            self.assertEqual(body["counts"]["seo_pages_count"], 25)

    def test_demo_html_structure_4_steps_howto_faq_schema_and_ph_badge(self):
        txt = (ROOT / "docs" / "demo.html").read_text(encoding="utf-8")
        for token in (
            "See Every Financial Safety Guardrail Work Live in 60 Seconds",
            'data-step="overspend_block"',
            'data-step="paused_google_ads"',
            'data-step="draft_instagram_gate"',
            'data-step="emergency_stop_halt"',
            "https://stratamark-ai-api.onrender.com/tools/guided-demo",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, txt)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("HowTo", types)
        self.assertIn("FAQPage", types)

    def test_demo_html_contains_zero_dm_spam_cta(self):
        txt = (ROOT / "docs" / "demo.html").read_text(encoding="utf-8")
        self.assertNotRegex(txt.lower(), r"dm\s+us\s+to|dm\s+me\s+for")

    def test_demo_html_js_syntax_and_node_vm_full_4_step_safety_tour_and_markdown(self):
        txt = (ROOT / "docs" / "demo.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("simulateDemoStep", "runFullSafetyTour", "buildDemoSummaryMarkdown"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "demo_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitDemoPage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp, Set };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const steps = vm.runInContext("DEMO_STEPS", ctx);
            const tour = ctx.runFullSafetyTour("GBP");
            const md = ctx.buildDemoSummaryMarkdown(tour);
            console.log(JSON.stringify({ stepCount: steps.length, tour, md }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["stepCount"], 4)
            self.assertEqual(out["tour"]["steps_verified"], 4)
            self.assertEqual(out["tour"]["total_money_spent"], 0)
            self.assertTrue(out["tour"]["all_guardrails_passed"])
            self.assertIn("BLOCKED_PRE_RUN", out["md"])
            self.assertIn("EMERGENCY_HALTED", out["md"])

    def test_sitemap_reaches_25_urls_including_demo_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/demo.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 25)

    def test_core_pages_link_to_demo_html(self):
        for fname in ("index.html", "tools.html", "sandbox.html", "roi-proof.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="demo.html"', txt, msg=f"Missing demo.html link in {fname}")

    def test_app_py_wires_client_safety_brief_download_and_v5_58(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.58")',
            "build_workspace_safety_brief",
            "build_workspace_safety_brief_html",
            "Download 1-Page Client Safety & Trust Brief (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

    def test_changelog_and_readme_document_v5_58_500_tests_62_routes_25_pages(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.58", "500 / 500", "62 (OpenAPI 3.0)", "demo.html", "/tools/guided-demo", "/safety-brief"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.58", "500 / 500", "62 Endpoints", "25 SEO-indexed pages", "demo.html", "/tools/guided-demo", "/safety-brief"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
