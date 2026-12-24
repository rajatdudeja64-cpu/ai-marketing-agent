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
from streamlit.testing.v1 import AppTest

from api.server import app
from database.db import (
    add_workspace_negative_keywords,
    build_public_guardrail_status_preview,
    build_workspace_guardrail_status,
    create_workspace_api_key,
    ensure_workspace,
    update_workspace_alert_rules,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from safety import guardrails as safety_guardrails
from utils.exports import (
    build_guardrail_status_badge_svg,
    build_workspace_guardrail_status_html,
)

ROOT = Path(__file__).resolve().parent.parent


class Stage560LiveGuardrailRibbon540Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage560.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "ribbon-ws-560"):
        ws = ensure_workspace(
            "BrightSmile Dental",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=3500,
            max_daily_budget=100,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws["id"],
            business_name="BrightSmile Dental",
            currency="USD",
            landing_url="https://brightsmile.example.com/",
            max_monthly_budget=3500,
            max_daily_budget=100,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(
            ws["id"],
            keywords=[f"free dental {i}" for i in range(18)],
            match_type="PHRASE",
            category="Free Seekers",
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_RIBBON_SECRET_560",
            instagram_account_id="178414560000",
            google_ads_customer_id="123-456-7890",
            google_ads_refresh_token="1//0g_RIBBON_GADS_SECRET_560",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T560/B560/SECRET560",
            signing_secret="whsec_ribbon_560",
            enabled=True,
            db_path=self.db_path,
        )
        update_workspace_alert_rules(
            ws["id"],
            auto_freeze_on_critical=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Ribbon Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_public_ribbon_preview_reports_active_protected_a_plus_when_safe(self):
        rep = build_public_guardrail_status_preview(
            workspace_name="BrightSmile Dental",
            currency="USD",
            max_monthly_budget=3000,
            max_daily_budget=95,
            emergency_stop=False,
            connected_channels=2,
            negative_keywords_count=42,
            auto_freeze_on_critical=True,
        )
        self.assertEqual(rep["protection_state"], "ACTIVE_PROTECTED")
        self.assertEqual(rep["grade"], "A+")
        self.assertFalse(rep["emergency_stop_engaged"])
        self.assertTrue(rep["caps"]["pacing_30_4x_safe"])
        self.assertEqual(len(rep["pills"]), 6)
        self.assertEqual(rep["defaults"]["google_ads_status"], "PAUSED")
        self.assertEqual(rep["defaults"]["instagram_status"], "DRAFT")

    def test_public_ribbon_preview_flags_30_4x_daily_overdelivery_warning_grade_b(self):
        rep = build_public_guardrail_status_preview(
            workspace_name="Overdelivery Risk",
            currency="USD",
            max_monthly_budget=3000,
            max_daily_budget=180,
            emergency_stop=False,
        )
        self.assertEqual(rep["protection_state"], "CAP_PACING_WARNING")
        self.assertEqual(rep["grade"], "B")
        self.assertFalse(rep["caps"]["pacing_30_4x_safe"])
        self.assertGreater(rep["caps"]["projected_30_4x_ceiling"], 3000)

    def test_public_ribbon_preview_switches_to_frozen_when_emergency_stop_engaged(self):
        rep = build_public_guardrail_status_preview(
            workspace_name="Frozen Account",
            currency="GBP",
            max_monthly_budget=2500,
            max_daily_budget=80,
            emergency_stop=True,
        )
        self.assertEqual(rep["protection_state"], "EMERGENCY_STOP_FROZEN")
        self.assertEqual(rep["grade"], "FROZEN")
        self.assertTrue(rep["emergency_stop_engaged"])
        estop_pill = next(p for p in rep["pills"] if p["key"] == "emergency_stop")
        self.assertEqual(estop_pill["status"], "CRITICAL")
        self.assertIn("ENGAGED", estop_pill["value"])

    def test_public_ribbon_preview_supports_all_four_currencies_and_defaults_invalid(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = build_public_guardrail_status_preview(currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
        fallback = build_public_guardrail_status_preview(currency="XYZ")
        self.assertEqual(fallback["currency"], "USD")
        self.assertEqual(fallback["symbol"], "$")

    def test_workspace_guardrail_status_reads_stored_caps_channels_and_never_leaks_secrets(self):
        ws, api_key = self._seed_ws("ribbon-secret-560")
        st = build_workspace_guardrail_status(ws["id"], emergency_stop=False, db_path=self.db_path)
        self.assertEqual(st["workspace_id"], ws["id"])
        self.assertEqual(st["plan_tier"], "PRO")
        self.assertEqual(st["protection_state"], "ACTIVE_PROTECTED")
        self.assertEqual(st["grade"], "A+")
        self.assertEqual(st["channels"]["connected_count"], 2)
        self.assertTrue(st["channels"]["google_ads_connected"])
        self.assertTrue(st["channels"]["instagram_connected"])
        self.assertTrue(st["security_attestation"]["secrets_excluded"])

        dumped = json.dumps(st)
        for secret in ("IGAA_RIBBON_SECRET_560", "1//0g_RIBBON_GADS_SECRET_560", "whsec_ribbon_560", "SECRET560", api_key):
            self.assertNotIn(secret, dumped)

    def test_workspace_guardrail_status_reflects_emergency_stop_and_missing_workspace_raises(self):
        ws, _ = self._seed_ws("ribbon-estop-560")
        st = build_workspace_guardrail_status(ws["id"], emergency_stop=True, db_path=self.db_path)
        self.assertEqual(st["protection_state"], "EMERGENCY_STOP_FROZEN")
        self.assertEqual(st["grade"], "FROZEN")
        self.assertTrue(st["emergency_stop_engaged"])
        with self.assertRaises(ValueError):
            build_workspace_guardrail_status("does-not-exist-560", db_path=self.db_path)

    def test_guardrail_badge_svg_renders_safe_warn_and_frozen_states_xss_safely(self):
        safe_svg = build_guardrail_status_badge_svg(build_public_guardrail_status_preview(max_daily_budget=95, max_monthly_budget=3000))
        self.assertIn("<svg", safe_svg)
        self.assertIn("#059669", safe_svg)
        self.assertIn("PAUSED/DRAFT", safe_svg)

        warn_svg = build_guardrail_status_badge_svg(build_public_guardrail_status_preview(max_daily_budget=180, max_monthly_budget=3000))
        self.assertIn("#b45309", warn_svg)
        self.assertIn("30.4x WARN", warn_svg)

        frozen_doc = build_public_guardrail_status_preview(emergency_stop=True)
        frozen_doc["grade"] = "<script>alert(1)</script>"
        frozen_svg = build_guardrail_status_badge_svg(frozen_doc)
        self.assertIn("#be123c", frozen_svg)
        self.assertIn("EMERGENCY STOP", frozen_svg)
        self.assertNotIn("<script>", frozen_svg)

    def test_guardrail_status_html_card_escapes_xss_payloads_and_excludes_secrets(self):
        ws, api_key = self._seed_ws("ribbon-xss-560")
        st = build_workspace_guardrail_status(ws["id"], db_path=self.db_path)
        st["workspace_name"] = 'Clinic <script>alert("xss")</script>'
        doc = build_workspace_guardrail_status_html(st, agency_name='<b>Agency</b><img src=x onerror=alert(1)>')
        self.assertNotIn('<script>alert("xss")</script>', doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("Always-Visible Workspace Guardrail Status Card", doc)
        for secret in ("IGAA_RIBBON_SECRET_560", "whsec_ribbon_560", api_key):
            self.assertNotIn(secret, doc)

    def test_api_public_guardrail_status_preview_returns_json_svg_and_html_formats(self):
        client = TestClient(app)
        r_json = client.get(
            "/tools/guardrail-status-preview?currency=GBP&max_daily_budget=80&max_monthly_budget=2500&emergency_stop=false"
        )
        self.assertEqual(r_json.status_code, 200)
        body = r_json.json()
        self.assertEqual(body["version"], "5.60")
        self.assertEqual(body["guardrail_status"]["currency"], "GBP")
        self.assertEqual(body["guardrail_status"]["grade"], "A+")
        self.assertIn("<svg", body["badge_svg"])

        r_svg = client.get("/tools/guardrail-status-preview?format=svg&emergency_stop=true")
        self.assertEqual(r_svg.status_code, 200)
        self.assertIn("image/svg+xml", r_svg.headers.get("content-type", ""))
        self.assertIn("EMERGENCY STOP", r_svg.text)

        r_html = client.get("/tools/guardrail-status-preview?format=html&workspace_name=TestBiz")
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers.get("content-type", ""))
        self.assertIn("TestBiz", r_html.text)

    def test_api_public_guardrail_status_preview_rejects_non_numeric_budget_with_422(self):
        client = TestClient(app)
        res = client.get("/tools/guardrail-status-preview?max_daily_budget=not-a-number")
        self.assertEqual(res.status_code, 422)

    def test_api_workspace_guardrail_status_returns_json_html_and_svg_secret_free(self):
        ws, api_key = self._seed_ws("ribbon-api-560")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            rj = client.get(f"/workspaces/{ws['id']}/guardrail-status?agency_name=Apex%20Growth")
            self.assertEqual(rj.status_code, 200)
            jb = rj.json()
            self.assertEqual(jb["version"], "5.60")
            self.assertEqual(jb["guardrail_status"]["grade"], "A+")
            self.assertIn("Apex Growth", jb["html"])
            self.assertIn("<svg", jb["badge_svg"])
            for secret in ("IGAA_RIBBON_SECRET_560", "whsec_ribbon_560", api_key):
                self.assertNotIn(secret, rj.text)

            rh = client.get(f"/workspaces/{ws['id']}/guardrail-status?format=html&emergency_stop=true")
            self.assertEqual(rh.status_code, 200)
            self.assertIn("text/html", rh.headers.get("content-type", ""))
            self.assertIn("EMERGENCY STOP ENGAGED", rh.text)

            rs = client.get(f"/workspaces/{ws['id']}/guardrail-status?format=svg")
            self.assertEqual(rs.status_code, 200)
            self.assertIn("image/svg+xml", rs.headers.get("content-type", ""))
            self.assertIn("PAUSED/DRAFT", rs.text)

    def test_api_workspace_guardrail_status_enforces_api_key_and_404_unknown_workspace(self):
        ws, _ = self._seed_ws("ribbon-auth-560")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "ribbon-key-560"}):
            client = TestClient(app)
            self.assertEqual(client.get(f"/workspaces/{ws['id']}/guardrail-status").status_code, 401)
            self.assertEqual(
                client.get(
                    "/workspaces/nonexistent-560/guardrail-status",
                    headers={"X-API-Key": "ribbon-key-560"},
                ).status_code,
                404,
            )
            self.assertEqual(
                client.get(
                    f"/workspaces/{ws['id']}/guardrail-status",
                    headers={"X-API-Key": "ribbon-key-560"},
                ).status_code,
                200,
            )

    def test_health_v5_60_reaches_66_openapi_endpoints(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.60")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.60")
        self.assertGreaterEqual(len(spec["paths"]), 66)
        self.assertIn("/tools/guardrail-status-preview", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/guardrail-status", spec["paths"])

    def test_public_metrics_summary_reports_540_tests_66_routes_27_pages_and_guardrails_link(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.60")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 66)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 27)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 540)
            self.assertIn("guardrails.html", body["links"]["guardrails_ribbon"])

    def test_streamlit_app_renders_always_visible_guardrail_ribbon_and_reacts_to_emergency_stop(self):
        log_path = Path(self.tmp.name) / "activity_ribbon.jsonl"
        with mock.patch.object(safety_guardrails, "LOG_FILE", log_path):
            at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15)
            at.run()
            self.assertEqual(len(at.exception), 0)
            joined = "\n".join(m.value for m in at.markdown)
            self.assertIn("LIVE GUARDRAIL RIBBON", joined)
            self.assertIn("PAUSED by Default", joined)
            self.assertIn("DRAFT (Human Approval)", joined)

            at.sidebar.toggle[0].set_value(True).run()
            self.assertEqual(len(at.exception), 0)
            joined_frozen = "\n".join(m.value for m in at.markdown)
            self.assertIn("EMERGENCY STOP ENGAGED", joined_frozen)

    def test_guardrails_html_structure_3_presets_schema_ph_badge_and_zero_dm_spam(self):
        txt = (ROOT / "docs" / "guardrails.html").read_text(encoding="utf-8")
        for token in (
            "Always-Visible Workspace Guardrail Status Ribbon",
            'data-gr-preset="safe"',
            'data-gr-preset="warning"',
            'data-gr-preset="frozen"',
            "https://stratamark-ai-api.onrender.com/tools/guardrail-status-preview",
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

    def test_guardrails_html_js_syntax_and_node_vm_safe_warn_frozen_svg_and_xss_safe_print(self):
        txt = (ROOT / "docs" / "guardrails.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateGuardrailRibbon", "buildGuardrailBadgeSvg", "buildGuardrailMarkdown", "buildGuardrailPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "guardrails_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitGuardrailsPage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp, Boolean, parseInt };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const presets = vm.runInContext("GR_PRESETS", ctx);
            const safeRep = ctx.evaluateGuardrailRibbon(presets.safe);
            const warnRep = ctx.evaluateGuardrailRibbon(presets.warning);
            const frozenRep = ctx.evaluateGuardrailRibbon(presets.frozen);
            const svg = ctx.buildGuardrailBadgeSvg(safeRep);
            const md = ctx.buildGuardrailMarkdown(frozenRep);
            const html = ctx.buildGuardrailPrintHtml({ ...safeRep, workspace_name: "<script>bad</script>" });
            console.log(JSON.stringify({ presetKeys: Object.keys(presets).length, safeRep, warnRep, frozenRep, svg, md, html }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["presetKeys"], 3)
            self.assertEqual(out["safeRep"]["grade"], "A+")
            self.assertEqual(out["warnRep"]["protection_state"], "CAP_PACING_WARNING")
            self.assertEqual(out["frozenRep"]["grade"], "FROZEN")
            self.assertIn("<svg", out["svg"])
            self.assertIn("EMERGENCY_STOP_FROZEN", out["md"])
            self.assertNotIn("<script>bad</script>", out["html"])

    def test_sitemap_reaches_27_urls_including_guardrails_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/guardrails.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 27)

    def test_core_pages_link_to_guardrails_html(self):
        for fname in ("index.html", "tools.html", "demo.html", "anomaly.html", "checklist.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="guardrails.html"', txt, msg=f"Missing guardrails.html link in {fname}")

    def test_app_py_changelog_and_readme_document_v5_60_540_tests_66_routes_27_pages(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.60")',
            "build_workspace_guardrail_status",
            "build_workspace_guardrail_status_html",
            "build_guardrail_status_badge_svg",
            "Download Live Guardrail Status Card (HTML/PDF)",
            "Download Live Guardrail Shield Badge (SVG)",
            "LIVE GUARDRAIL RIBBON",
        ):
            self.assertIn(token, app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.60", "540 / 540", "66 (OpenAPI 3.0)", "guardrails.html", "/tools/guardrail-status-preview", "/guardrail-status"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.60", "540 / 540", "66 Endpoints", "27 SEO-indexed pages", "guardrails.html", "/tools/guardrail-status-preview", "/guardrail-status"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
