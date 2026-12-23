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
from database.auth import invite_workspace_member
from database.db import (
    BLUEPRINT_SCHEMA_VERSION,
    add_workspace_negative_keywords,
    create_workspace_api_key,
    ensure_workspace,
    export_workspace_guardrail_blueprint,
    get_workspace_alert_rules,
    get_workspace_digest_schedule,
    get_workspace_settings,
    import_workspace_guardrail_blueprint,
    list_workspace_api_keys,
    list_workspace_negative_keywords,
    list_workspace_strategy_templates,
    save_workspace_strategy_template,
    update_workspace_alert_rules,
    update_workspace_digest_schedule,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import get_workspace_integrations_status, save_workspace_integrations

ROOT = Path(__file__).resolve().parent.parent


class Stage552BlueprintsAndEmbedWidgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage552.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_rich_workspace(self, workspace_id: str = "agency-src"):
        ws = ensure_workspace("Apex Source Clinic", workspace_id=workspace_id, plan_tier="AGENCY", max_monthly_budget=18000, max_daily_budget=650, db_path=self.db_path)
        update_workspace_settings(
            ws["id"],
            business_name="Apex Source Clinic",
            product="Cosmetic Dental Implants",
            audience="UK homeowners aged 35-65",
            goal="Book Consultations",
            monthly_budget=9000,
            currency="GBP",
            landing_url="https://apexclinic.example.co.uk/implants",
            max_monthly_budget=18000,
            max_daily_budget=650,
            db_path=self.db_path,
        )
        update_workspace_alert_rules(
            ws["id"],
            budget_warn_pct=75.0,
            budget_critical_pct=92.0,
            min_ctr_pct=3.5,
            min_health_score=80,
            max_cpa=42.0,
            auto_freeze_on_critical=True,
            db_path=self.db_path,
        )
        update_workspace_digest_schedule(
            ws["id"],
            enabled=True,
            day_of_week="WEDNESDAY",
            send_hour_utc=14,
            recipients=["cfo@apexclinic.example.co.uk", "owner@agency.example.co.uk"],
            include_spend_leaks=True,
            include_cap_history=False,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(ws["id"], ["free", "nhs jobs", "diy kit"], match_type="PHRASE", category="Dental Waste", db_path=self.db_path)
        save_workspace_strategy_template(
            ws["id"],
            name="Dental High-Intent Search",
            vertical="Local Clinics",
            goal="Book Consultations",
            google_ads_share=75,
            positioning="Transparent implant pricing with 0% finance",
            offer="Free 3D scan consult",
            db_path=self.db_path,
        )
        # Sensitive data that MUST NEVER appear in exported blueprints
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_TOP_SECRET_552",
            instagram_account_id="178414552000",
            google_ads_refresh_token="1//GADS_SECRET_552",
            google_ads_customer_id="555-222-1111",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T552/B552/SECRETPATH552",
            channel_type="slack",
            signing_secret="whsec_blueprint_secret_552",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Secret CI Key", scope="ADMIN", db_path=self.db_path)
        invite_workspace_member(ws["id"], "private.member@apex.example.co.uk", "Private Member", "SecurePass552!", role="EDITOR", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_export_blueprint_includes_caps_brand_alerts_negatives_and_templates(self):
        ws, _ = self._seed_rich_workspace("bp-src-1")
        bp = export_workspace_guardrail_blueprint(ws["id"], db_path=self.db_path)

        self.assertEqual(bp["schema_version"], BLUEPRINT_SCHEMA_VERSION)
        self.assertEqual(bp["source_workspace_id"], "bp-src-1")
        self.assertTrue(bp["security_attestation"]["secrets_excluded"])
        self.assertEqual(bp["guardrail_caps"]["currency"], "GBP")
        self.assertEqual(bp["guardrail_caps"]["max_monthly_budget"], 18000.0)
        self.assertEqual(bp["guardrail_caps"]["max_daily_budget"], 650.0)
        self.assertEqual(bp["alert_rules"]["budget_warn_pct"], 75.0)
        self.assertEqual(bp["digest_preferences"]["day_of_week"], "WEDNESDAY")
        self.assertEqual(bp["digest_preferences"]["send_hour_utc"], 14)
        self.assertEqual(bp["summary"]["negative_keywords_count"], 3)
        self.assertEqual(bp["summary"]["strategy_templates_count"], 1)

    def test_export_blueprint_strictly_excludes_all_tokens_webhooks_keys_and_emails(self):
        ws, raw_api_key = self._seed_rich_workspace("bp-src-sec")
        bp = export_workspace_guardrail_blueprint(ws["id"], db_path=self.db_path)
        dumped = json.dumps(bp)
        for forbidden in (
            "IGAA_TOP_SECRET_552",
            "178414552000",
            "GADS_SECRET_552",
            "555-222-1111",
            "SECRETPATH552",
            "whsec_blueprint_secret_552",
            raw_api_key,
            "cfo@apexclinic.example.co.uk",
            "owner@agency.example.co.uk",
            "private.member@apex.example.co.uk",
        ):
            self.assertNotIn(forbidden, dumped, msg=f"Blueprint leaked sensitive value: {forbidden}")

    def test_export_blueprint_raises_for_unknown_workspace(self):
        with self.assertRaises(ValueError):
            export_workspace_guardrail_blueprint("missing-bp-ws", db_path=self.db_path)

    def test_import_blueprint_creates_isolated_workspace_with_all_guardrails_and_zero_secrets(self):
        ws, _ = self._seed_rich_workspace("bp-src-imp")
        bp = export_workspace_guardrail_blueprint(ws["id"], db_path=self.db_path)

        imp = import_workspace_guardrail_blueprint(
            blueprint=bp,
            new_name="Harbor Dental London",
            new_workspace_id="harbor-dental",
            plan_tier="PRO",
            db_path=self.db_path,
        )
        self.assertFalse(imp["credentials_imported"])
        self.assertEqual(imp["workspace"]["id"], "harbor-dental")
        self.assertEqual(imp["workspace"]["plan_tier"], "PRO")
        self.assertEqual(imp["imported_counts"]["negative_keywords"], 3)
        self.assertEqual(imp["imported_counts"]["strategy_templates"], 1)
        self.assertTrue(imp["imported_counts"]["alert_rules_applied"])
        self.assertTrue(imp["imported_counts"]["digest_preferences_applied"])

        settings = get_workspace_settings("harbor-dental", db_path=self.db_path)
        self.assertEqual(settings["currency"], "GBP")
        self.assertEqual(settings["max_monthly_budget"], 18000.0)
        self.assertEqual(settings["max_daily_budget"], 650.0)
        self.assertEqual(settings["product"], "Cosmetic Dental Implants")

        alerts = get_workspace_alert_rules("harbor-dental", db_path=self.db_path)
        self.assertEqual(alerts["budget_warn_pct"], 75.0)
        self.assertEqual(alerts["min_health_score"], 80)

        self.assertEqual(len(list_workspace_negative_keywords("harbor-dental", db_path=self.db_path)), 3)
        self.assertEqual(len(list_workspace_strategy_templates("harbor-dental", db_path=self.db_path)), 1)

        # Zero credentials & zero API keys carried over
        vault = get_workspace_integrations_status("harbor-dental", db_path=self.db_path)
        self.assertFalse(vault["has_instagram_token"])
        self.assertFalse(vault["has_google_ads_token"])
        self.assertEqual(list_workspace_api_keys("harbor-dental", db_path=self.db_path), [])

    def test_import_blueprint_keeps_digest_disabled_with_zero_recipients(self):
        ws, _ = self._seed_rich_workspace("bp-src-dig")
        bp = export_workspace_guardrail_blueprint(ws["id"], db_path=self.db_path)
        import_workspace_guardrail_blueprint(bp, new_name="Digest Safe Client", new_workspace_id="dig-safe", db_path=self.db_path)

        sched = get_workspace_digest_schedule("dig-safe", db_path=self.db_path)
        self.assertFalse(sched["enabled"])
        self.assertEqual(sched["recipients"], [])
        self.assertEqual(sched["day_of_week"], "WEDNESDAY")
        self.assertEqual(sched["send_hour_utc"], 14)

    def test_import_blueprint_can_skip_brand_defaults_while_keeping_guardrails(self):
        ws, _ = self._seed_rich_workspace("bp-src-nobrand")
        bp = export_workspace_guardrail_blueprint(ws["id"], db_path=self.db_path)
        import_workspace_guardrail_blueprint(
            bp,
            new_name="Blank Brand Client",
            new_workspace_id="blank-brand",
            apply_brand_defaults=False,
            db_path=self.db_path,
        )
        s = get_workspace_settings("blank-brand", db_path=self.db_path)
        self.assertEqual(s["product"], "")
        self.assertEqual(s["landing_url"], "")
        self.assertEqual(s["max_monthly_budget"], 18000.0)

    def test_import_blueprint_rejects_bad_schema_empty_name_and_duplicate_id(self):
        with self.assertRaises(ValueError):
            import_workspace_guardrail_blueprint({"schema_version": "unknown.v0"}, new_name="Bad Schema", db_path=self.db_path)
        with self.assertRaises(ValueError):
            import_workspace_guardrail_blueprint({"schema_version": BLUEPRINT_SCHEMA_VERSION}, new_name="   ", db_path=self.db_path)

        ensure_workspace("Existing Co", workspace_id="dup-bp", db_path=self.db_path)
        with self.assertRaises(ValueError):
            import_workspace_guardrail_blueprint(
                {"schema_version": BLUEPRINT_SCHEMA_VERSION},
                new_name="Duplicate",
                new_workspace_id="dup-bp",
                db_path=self.db_path,
            )

    def test_rest_blueprint_export_json_download_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, _ = self._seed_rich_workspace("rest-bp-src")
            client = TestClient(app)

            r_json = client.get(f"/workspaces/{ws['id']}/blueprint")
            self.assertEqual(r_json.status_code, 200)
            self.assertEqual(r_json.json()["blueprint"]["schema_version"], BLUEPRINT_SCHEMA_VERSION)

            r_dl = client.get(f"/workspaces/{ws['id']}/blueprint?format=download")
            self.assertEqual(r_dl.status_code, 200)
            self.assertIn("attachment; filename=", r_dl.headers.get("content-disposition", ""))
            self.assertIn("guardrail-blueprint.json", r_dl.headers.get("content-disposition", ""))

            self.assertEqual(client.get("/workspaces/unknown-552/blueprint").status_code, 404)

    def test_rest_blueprint_import_201_409_and_400(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            ok = client.post(
                "/workspaces/import-blueprint",
                json={
                    "blueprint": {
                        "schema_version": BLUEPRINT_SCHEMA_VERSION,
                        "guardrail_caps": {"currency": "EUR", "max_monthly_budget": 12000, "max_daily_budget": 450},
                    },
                    "new_name": "Berlin SaaS",
                    "new_workspace_id": "berlin-saas",
                    "plan_tier": "PRO",
                },
            )
            self.assertEqual(ok.status_code, 201)
            self.assertEqual(ok.json()["workspace"]["id"], "berlin-saas")

            dup = client.post(
                "/workspaces/import-blueprint",
                json={
                    "blueprint": {"schema_version": BLUEPRINT_SCHEMA_VERSION},
                    "new_name": "Berlin Duplicate",
                    "new_workspace_id": "berlin-saas",
                },
            )
            self.assertEqual(dup.status_code, 409)

            bad = client.post(
                "/workspaces/import-blueprint",
                json={"blueprint": {"schema_version": "bad"}, "new_name": "Bad Blueprint"},
            )
            self.assertEqual(bad.status_code, 400)

    def test_rest_blueprint_endpoints_enforce_api_key_and_zero_secret_leak(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "master-bp-552"}),
        ):
            ws, raw_key = self._seed_rich_workspace("auth-bp-src")
            client = TestClient(app)

            self.assertEqual(client.get(f"/workspaces/{ws['id']}/blueprint").status_code, 401)
            self.assertEqual(
                client.post(
                    "/workspaces/import-blueprint",
                    json={"blueprint": {"schema_version": BLUEPRINT_SCHEMA_VERSION}, "new_name": "Unauth"},
                ).status_code,
                401,
            )
            res = client.get(f"/workspaces/{ws['id']}/blueprint", headers={"X-API-Key": "master-bp-552"})
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("IGAA_TOP_SECRET_552", res.text)
            self.assertNotIn(raw_key, res.text)

    def test_rest_blueprint_full_export_then_import_roundtrip(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, _ = self._seed_rich_workspace("rt-src")
            client = TestClient(app)

            exp = client.get(f"/workspaces/{ws['id']}/blueprint").json()["blueprint"]
            imp = client.post(
                "/workspaces/import-blueprint",
                json={"blueprint": exp, "new_name": "Roundtrip Target", "new_workspace_id": "rt-dst"},
            )
            self.assertEqual(imp.status_code, 201)
            body = imp.json()
            self.assertEqual(body["imported_counts"]["negative_keywords"], 3)
            self.assertEqual(body["imported_counts"]["strategy_templates"], 1)
            self.assertFalse(body["credentials_imported"])

    def test_health_v5_52_and_openapi_documents_47_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.52")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.52")
        self.assertGreaterEqual(len(spec["paths"]), 47)
        self.assertIn("/workspaces/{workspace_id}/blueprint", spec["paths"])
        self.assertIn("/workspaces/import-blueprint", spec["paths"])

    def test_readiness_endpoint_reports_19_seo_pages_and_385_ci_tests(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/readiness/launch-checklist").json()
            self.assertEqual(body["version"], "5.52")
            self.assertGreaterEqual(body["openapi_endpoints_count"], 47)
            self.assertGreaterEqual(body["counts"]["seo_pages_count"], 19)
            self.assertGreaterEqual(body["counts"]["automated_ci_tests_count"], 385)

    def test_embed_html_structure_widget_mode_schema_and_ph_badge(self):
        txt = (ROOT / "docs" / "embed.html").read_text(encoding="utf-8")
        for token in (
            "body.widget-only",
            "mode=widget",
            "computeWidgetRoi",
            "buildEmbedIframeSnippet",
            "Powered by",
            "StrataMark AI Guardrails",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, txt)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("WebApplication", types)
        self.assertIn("FAQPage", types)

    def test_embed_html_js_syntax_and_node_vm_roi_math(self):
        txt = (ROOT / "docs" / "embed.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_code = js_match.group(1)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "embed_inline.js"
            js_file.write_text(js_code, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitEmbedWidget\(\);\s*$/, "");
            const ctx = { URLSearchParams, Math, Number, String, Object };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const usd = ctx.computeWidgetRoi({ currency: "USD", monthlySpend: 3000, monthlyRetainer: 2500, wastePct: 25 });
            const gbp = ctx.computeWidgetRoi({ currency: "GBP", monthlySpend: 2000, monthlyRetainer: 1500, wastePct: 20 });
            const sn = ctx.buildEmbedIframeSnippet(gbp);
            console.log(JSON.stringify({ usd, gbp, sn }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["usd"]["annualRetainerSaved"], (2500 - 24) * 12)
            self.assertEqual(out["usd"]["annualWasteRecovered"], 9000)
            self.assertEqual(out["usd"]["totalAnnualImpact"], (2500 - 24) * 12 + 9000)
            self.assertEqual(out["gbp"]["symbol"], "£")
            self.assertIn("mode=widget", out["sn"]["src"])
            self.assertIn("<iframe ", out["sn"]["html"])

    def test_sitemap_has_19_urls_including_embed_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/embed.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 19)

    def test_core_pages_link_to_embed_html(self):
        for fname in ("index.html", "agencies.html", "tools.html", "integrations.html", "sandbox.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="embed.html"', txt, msg=f"Missing embed.html link in {fname}")

    def test_app_py_wires_blueprint_studio_and_v5_52_release(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.52")',
            "export_workspace_guardrail_blueprint",
            "import_workspace_guardrail_blueprint",
            "Guardrail Blueprint (Export / Import JSON)",
            "Download Secret-Free Blueprint JSON",
        ):
            self.assertIn(token, app_src)

    def test_changelog_documents_v5_52_385_tests_and_47_endpoints(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.52", "385 / 385", "47 (OpenAPI 3.0)", "embed.html", "/blueprint", "/import-blueprint"):
            self.assertIn(token, chg)

    def test_readme_documents_v5_52_385_tests_47_endpoints_and_19_pages(self):
        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.52", "385 / 385", "47 Endpoints", "19 SEO-indexed pages", "embed.html", "/blueprint", "/import-blueprint"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
