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
    build_workspace_onboarding_pack,
    create_workspace_api_key,
    ensure_workspace,
    list_public_utm_presets,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_workspace_onboarding_pack_html

ROOT = Path(__file__).resolve().parent.parent


class Stage555OnboardingUtmAndTemplatesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage555.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "onb-ws"):
        ws = ensure_workspace("Velocity Clinic", workspace_id=wid, plan_tier="PRO", max_monthly_budget=8000, max_daily_budget=300, db_path=self.db_path)
        update_workspace_settings(
            ws["id"],
            business_name="Velocity Clinic",
            product="Dental Implants",
            audience="Adults 35-65",
            goal="Book Consultations",
            currency="GBP",
            landing_url="https://velocity.example.co.uk/book",
            max_monthly_budget=8000,
            max_daily_budget=300,
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_ONB_SECRET_555",
            instagram_account_id="178414555000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T555/B555/SECRET555",
            signing_secret="whsec_onb_555",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Onb Secret Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_public_utm_presets_generates_6_channels_with_valuetrack_and_clean_slug(self):
        res = list_public_utm_presets(base_url="https://stratamark.example.com/tools", campaign="Launch Day 2026!")
        self.assertEqual(res["preset_count"], 6)
        self.assertEqual(res["campaign"], "launch-day-2026")
        gads = next(p for p in res["presets"] if p["id"] == "google_search")
        self.assertIn("utm_source=google", gads["tagged_url"])
        self.assertIn("utm_term={keyword}", gads["tagged_url"])
        ig = next(p for p in res["presets"] if p["id"] == "instagram_reels")
        self.assertIn("utm_medium=organic_reel", ig["tagged_url"])

    def test_public_utm_presets_filters_channel_and_falls_back_on_invalid_url(self):
        res = list_public_utm_presets(base_url="not-a-url", campaign="test", channel="product_hunt")
        self.assertEqual(res["base_url"], "https://example.com/")
        self.assertEqual(res["preset_count"], 1)
        self.assertEqual(res["presets"][0]["id"], "product_hunt")

    def test_public_utm_presets_preserves_existing_query_string_with_ampersand(self):
        res = list_public_utm_presets(base_url="https://example.com/offer?ref=ph", campaign="q1")
        self.assertTrue(all("?ref=ph&utm_source=" in p["tagged_url"] for p in res["presets"]))

    def test_onboarding_pack_combines_checklist_score_caps_and_30d_roadmap(self):
        ws, _ = self._seed_ws("onb-pack-1")
        pack = build_workspace_onboarding_pack(ws["id"], db_path=self.db_path)
        self.assertEqual(pack["pack_version"], "stratamark.onboarding.v1")
        self.assertEqual(pack["workspace_id"], "onb-pack-1")
        self.assertEqual(pack["currency"], "GBP")
        self.assertEqual(pack["hard_caps"]["max_monthly_budget"], 8000.0)
        self.assertTrue(pack["channels_connected"]["instagram"])
        self.assertEqual(len(pack["roadmap_30d"]), 4)
        self.assertTrue(pack["security_attestation"]["secrets_excluded"])
        self.assertEqual(pack["security_attestation"]["google_ads_default"], "PAUSED")
        self.assertEqual(pack["security_attestation"]["instagram_default"], "DRAFT")

    def test_onboarding_pack_strictly_excludes_all_tokens_webhooks_and_api_keys(self):
        ws, raw_key = self._seed_ws("onb-sec")
        pack = build_workspace_onboarding_pack(ws["id"], db_path=self.db_path)
        dumped = json.dumps(pack)
        for secret in ("IGAA_ONB_SECRET_555", "178414555000", "SECRET555", "whsec_onb_555", raw_key):
            self.assertNotIn(secret, dumped)

    def test_onboarding_pack_raises_for_unknown_workspace(self):
        with self.assertRaises(ValueError):
            build_workspace_onboarding_pack("missing-onb-555", db_path=self.db_path)

    def test_onboarding_pack_html_escapes_xss_and_renders_30d_roadmap(self):
        html_doc = build_workspace_onboarding_pack_html(
            {
                "workspace_id": "ws-onb-xss",
                "workspace_name": "<script>alert(555)</script> Clinic",
                "plan_tier": "PRO",
                "currency": "USD",
                "hard_caps": {"max_monthly_budget": 5000, "max_daily_budget": 200},
                "guardrail_score": {"score": 92, "grade": "A"},
                "onboarding_progress": {"percent": 75, "steps": [{"title": "Save brand", "done": True}]},
                "roadmap_30d": [{"week": "Week 1", "title": "Caps", "deliverable": "Lock caps"}],
            },
            agency_name="<img src=x onerror=alert(1)> Growth",
        )
        self.assertNotIn("<script>alert(555)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_doc)
        self.assertIn("&lt;script&gt;alert(555)&lt;/script&gt;", html_doc)
        self.assertIn("ONBOARDING: 75%", html_doc)
        self.assertIn("PAUSED / DRAFT", html_doc)

    def test_rest_public_utm_presets_endpoint_cors_and_no_auth_required(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "secret-555"}):
            client = TestClient(app)
            res = client.get(
                "/tools/utm-presets?url=https://stratamark.example.com/&campaign=ph-launch",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            self.assertNotIn("secret-555", res.text)
            body = res.json()
            self.assertEqual(body["version"], "5.55")
            self.assertEqual(body["preset_count"], 6)

    def test_rest_onboarding_pack_json_html_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, raw_key = self._seed_ws("rest-onb")
            client = TestClient(app)

            r_json = client.get(f"/workspaces/{ws['id']}/onboarding-pack?agency_name=Orbit+PPC")
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertIn("Orbit PPC", jb["html"])
            self.assertEqual(len(jb["onboarding_pack"]["roadmap_30d"]), 4)
            self.assertNotIn(raw_key, r_json.text)

            r_html = client.get(f"/workspaces/{ws['id']}/onboarding-pack?format=html")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("text/html", r_html.headers.get("content-type", ""))
            self.assertIn("client-onboarding-pack.html", r_html.headers.get("content-disposition", ""))

            self.assertEqual(client.get("/workspaces/missing-onb/onboarding-pack").status_code, 404)

    def test_rest_onboarding_pack_enforces_api_key_header(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "onb-key-555"}),
        ):
            ws, _ = self._seed_ws("auth-onb")
            client = TestClient(app)
            self.assertEqual(client.get(f"/workspaces/{ws['id']}/onboarding-pack").status_code, 401)
            self.assertEqual(
                client.get(f"/workspaces/{ws['id']}/onboarding-pack", headers={"X-API-Key": "onb-key-555"}).status_code,
                200,
            )

    def test_health_v5_55_and_openapi_reaches_55_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.55")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.55")
        self.assertGreaterEqual(len(spec["paths"]), 55)
        self.assertIn("/tools/utm-presets", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/onboarding-pack", spec["paths"])

    def test_public_metrics_summary_reports_55_routes_22_pages_and_440_tests(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.55")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 55)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 22)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 440)
            self.assertIn("templates.html", body["links"]["templates"])

    def test_templates_html_structure_6_verticals_schema_and_ph_badge(self):
        txt = (ROOT / "docs" / "templates.html").read_text(encoding="utf-8")
        for token in (
            "Local Clinics & Dental",
            "B2B SaaS & Software",
            "D2C E-Commerce Store",
            "Marketing & PPC Agencies",
            "Fitness & Personal Coaching",
            "Local Home Trades (HVAC)",
            "https://stratamark-ai-api.onrender.com/tools/utm-presets",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, txt)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("ItemList", types)
        self.assertIn("FAQPage", types)

    def test_templates_html_contains_zero_dm_spam_cta(self):
        txt = (ROOT / "docs" / "templates.html").read_text(encoding="utf-8")
        self.assertNotRegex(txt.lower(), r"dm\s+us\s+to|dm\s+me\s+for")

    def test_templates_html_js_syntax_and_node_vm_rsa_policy_and_paused_csv(self):
        txt = (ROOT / "docs" / "templates.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "templates_inline.js"
            js_file.write_text(js_match.group(1), encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitTemplatesPage\(\);\s*$/, "");
            const ctx = { Array, String, Object, RegExp };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const tpls = vm.runInContext("AD_TEMPLATES", ctx);
            const val = ctx.validateAllTemplates(tpls);
            const b2b = ctx.filterTemplates(tpls, "B2B");
            const csv = ctx.buildTemplatePausedCsv(tpls[0]);
            console.log(JSON.stringify({ val, b2bCount: b2b.length, csv }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertTrue(out["val"]["valid"], msg=f"Violations: {out['val']['violations']}")
            self.assertEqual(out["val"]["templateCount"], 6)
            self.assertEqual(out["b2bCount"], 2)
            self.assertIn('"Paused"', out["csv"])

    def test_sitemap_reaches_22_urls_including_templates_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/templates.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 22)

    def test_core_pages_link_to_templates_html(self):
        for fname in ("index.html", "tools.html", "negatives.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="templates.html"', txt, msg=f"Missing templates.html link in {fname}")

    def test_app_py_wires_onboarding_pack_download_and_v5_55(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.55")',
            "build_workspace_onboarding_pack",
            "build_workspace_onboarding_pack_html",
            "Download Client Onboarding Kickoff Pack (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

    def test_changelog_documents_v5_55_440_tests_55_routes_22_pages(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.55", "440 / 440", "55 (OpenAPI 3.0)", "templates.html", "/onboarding-pack", "/tools/utm-presets"):
            self.assertIn(token, chg)

    def test_readme_documents_v5_55_440_tests_55_endpoints_22_pages(self):
        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.55", "440 / 440", "55 Endpoints", "22 SEO-indexed pages", "templates.html", "/onboarding-pack", "/tools/utm-presets"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
