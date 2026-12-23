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
from database.billing import process_payment_webhook
from database.db import (
    add_workspace_negative_keywords,
    build_workspace_handover_bundle,
    create_workspace_api_key,
    ensure_workspace,
    save_content_calendar_drafts,
    update_workspace_settings,
    update_workspace_webhook_config,
    verify_workspace_campaign_guardrails,
)
from database.vault import save_workspace_integrations

ROOT = Path(__file__).resolve().parent.parent


class Stage553TripleMilestone400Tests50Routes20Pages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "milestone_400.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_workspace(self, wid: str = "ws-400"):
        ws = ensure_workspace("Summit Dental Group", workspace_id=wid, plan_tier="PRO", max_monthly_budget=4000, max_daily_budget=150, db_path=self.db_path)
        update_workspace_settings(
            ws["id"],
            business_name="Summit Dental Group",
            currency="USD",
            landing_url="https://summitdental.example.com/book",
            max_monthly_budget=4000,
            max_daily_budget=150,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(ws["id"], ["free", "jobs", "diy"], match_type="PHRASE", category="Waste", db_path=self.db_path)
        save_content_calendar_drafts(
            business_name="Summit Dental Group",
            posts=[{"format": "Reel", "visual_idea": "Clinic tour", "caption": "Book online via link in bio."}],
            workspace_id=ws["id"],
            db_path=self.db_path,
        )
        process_payment_webhook(
            event_id=f"evt_{wid}_1",
            workspace_id=ws["id"],
            provider="dodopayments",
            plan_tier="PRO",
            amount_minor=2400,
            currency="USD",
            status="PAID",
            db_path=self.db_path,
        )
        # Secrets that must NEVER leak
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_SECRET_400",
            instagram_account_id="178414400000",
            google_ads_refresh_token="1//GADS_SECRET_400",
            google_ads_customer_id="400-111-2222",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T400/B400/SECRET400",
            signing_secret="whsec_secret_400",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Secret 400 Key", scope="ADMIN", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_verify_workspace_guardrails_passes_valid_campaign_locked_to_paused_and_draft(self):
        ws, _ = self._seed_workspace("ver-ok")
        res = verify_workspace_campaign_guardrails(
            ws["id"],
            requested_monthly=3000.0,
            landing_url="https://summitdental.example.com/implants",
            rsa_headline="Book Trusted Dental Implants",
            target_keywords=["dental implants near me", "cosmetic dentist london"],
            db_path=self.db_path,
        )
        self.assertTrue(res["approved_for_paused_staging"])
        self.assertEqual(res["auto_spend_risk"], 0)
        self.assertEqual(res["google_ads_launch_status"], "PAUSED")
        self.assertEqual(res["instagram_queue_status"], "DRAFT")
        self.assertEqual(res["conflicts"], [])
        self.assertEqual(res["blocked_count"], 0)

    def test_verify_workspace_guardrails_blocks_stored_cap_breach_and_negative_conflicts(self):
        ws, _ = self._seed_workspace("ver-block")
        res = verify_workspace_campaign_guardrails(
            ws["id"],
            requested_monthly=9000.0,
            rsa_headline="Best Free Dental Deal Overnight!",
            target_keywords=["free dental clinic", "dental jobs near me", "emergency dentist"],
            db_path=self.db_path,
        )
        self.assertFalse(res["approved_for_paused_staging"])
        self.assertEqual(res["google_ads_launch_status"], "BLOCKED")
        self.assertEqual(len(res["conflicts"]), 2)
        by_key = {c["key"]: c for c in res["checks"]}
        self.assertEqual(by_key["workspace_spend_caps"]["status"], "BLOCKED")
        self.assertEqual(by_key["negative_keyword_conflicts"]["status"], "BLOCKED")
        self.assertEqual(by_key["policy_and_url"]["status"], "BLOCKED")

    def test_verify_workspace_guardrails_blocks_emergency_stop_and_unknown_workspace(self):
        ws, _ = self._seed_workspace("ver-stop")
        res = verify_workspace_campaign_guardrails(
            ws["id"],
            requested_monthly=1500.0,
            emergency_stop=True,
            instagram_human_approved=True,
            db_path=self.db_path,
        )
        self.assertFalse(res["approved_for_paused_staging"])
        self.assertEqual(res["instagram_queue_status"], "BLOCKED")
        with self.assertRaises(ValueError):
            verify_workspace_campaign_guardrails("unknown-400", requested_monthly=1000.0, db_path=self.db_path)

    def test_handover_bundle_packages_blueprint_calendar_negatives_with_zero_secrets(self):
        ws, raw_key = self._seed_workspace("bnd-sec")
        bundle = build_workspace_handover_bundle(ws["id"], db_path=self.db_path)
        self.assertEqual(bundle["bundle_version"], "stratamark.handover.v1")
        self.assertTrue(bundle["security_attestation"]["secrets_excluded"])
        self.assertEqual(bundle["security_attestation"]["google_ads_default_status"], "PAUSED")
        self.assertEqual(bundle["security_attestation"]["instagram_default_status"], "DRAFT")
        self.assertEqual(bundle["summary"]["negative_keywords_count"], 3)
        self.assertEqual(bundle["summary"]["calendar_items_count"], 1)

        dumped = json.dumps(bundle)
        for secret in ("IGAA_SECRET_400", "GADS_SECRET_400", "SECRET400", "whsec_secret_400", raw_key):
            self.assertNotIn(secret, dumped)

    def test_rest_export_bundle_returns_json_csvs_download_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, raw_key = self._seed_workspace("rest-bnd")
            client = TestClient(app)

            r_json = client.get(f"/workspaces/{ws['id']}/campaigns/export-bundle")
            self.assertEqual(r_json.status_code, 200)
            b = r_json.json()["bundle"]
            self.assertIn("negatives_google_ads_csv", b["exports"])
            self.assertIn("billing_ledger_csv", b["exports"])
            self.assertIn("evt_rest-bnd_1", b["exports"]["billing_ledger_csv"])
            self.assertNotIn(raw_key, r_json.text)

            r_dl = client.get(f"/workspaces/{ws['id']}/campaigns/export-bundle?format=download")
            self.assertEqual(r_dl.status_code, 200)
            self.assertIn("client-handover-bundle.json", r_dl.headers.get("content-disposition", ""))
            self.assertEqual(client.get("/workspaces/missing-bnd/campaigns/export-bundle").status_code, 404)

    def test_rest_workspace_guardrails_verify_endpoint_and_auth(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "key-400"}),
        ):
            ws, _ = self._seed_workspace("rest-ver")
            client = TestClient(app)
            self.assertEqual(
                client.post(f"/workspaces/{ws['id']}/guardrails/verify", json={"requested_monthly": 2000}).status_code,
                401,
            )
            ok = client.post(
                f"/workspaces/{ws['id']}/guardrails/verify",
                headers={"X-API-Key": "key-400"},
                json={"requested_monthly": 2000, "target_keywords": ["dental implant cost"]},
            )
            self.assertEqual(ok.status_code, 200)
            self.assertTrue(ok.json()["verification"]["approved_for_paused_staging"])
            self.assertEqual(
                client.post(
                    "/workspaces/missing-ver/guardrails/verify",
                    headers={"X-API-Key": "key-400"},
                    json={"requested_monthly": 2000},
                ).status_code,
                404,
            )

    def test_public_metrics_summary_endpoint_cors_no_auth_and_triple_milestone_counts(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "secret-master-400"}),
        ):
            client = TestClient(app)
            res = client.get("/metrics/public-summary", headers={"Origin": "https://rajatdudeja64-cpu.github.io"})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            self.assertNotIn("secret-master-400", res.text)
            body = res.json()
            self.assertEqual(body["version"], "5.53")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 50)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 20)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 400)
            self.assertEqual(body["milestones"]["monthly_cloud_infra_usd"], 0)
            self.assertEqual(body["guardrails_locked"]["google_ads_default_status"], "PAUSED")
            self.assertEqual(body["guardrails_locked"]["instagram_default_status"], "DRAFT")

    def test_health_v5_53_and_openapi_reaches_50_documented_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.53")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.53")
        self.assertGreaterEqual(len(spec["paths"]), 50)
        for path in (
            "/metrics/public-summary",
            "/workspaces/{workspace_id}/campaigns/export-bundle",
            "/workspaces/{workspace_id}/guardrails/verify",
        ):
            self.assertIn(path, spec["paths"])

    def test_benchmarks_html_10_verticals_schema_and_ph_badge(self):
        txt = (ROOT / "docs" / "benchmarks.html").read_text(encoding="utf-8")
        for token in (
            "https://stratamark-ai-api.onrender.com/metrics/public-summary",
            "Dental & Medical Clinics",
            "B2B SaaS & Software",
            "D2C E-Commerce",
            "Legal & Advisory Firms",
            "Beauty, Aesthetics & MedSpa",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, txt)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("Dataset", types)
        self.assertIn("FAQPage", types)

    def test_benchmarks_html_js_syntax_and_node_vm_currency_and_filter(self):
        txt = (ROOT / "docs" / "benchmarks.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "benchmarks_inline.js"
            js_file.write_text(js_match.group(1), encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitBenchmarksPage\(\);\s*$/, "");
            const ctx = { Math, Number, String, Object, Array };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const benchRows = vm.runInContext("INDUSTRY_BENCHMARKS", ctx);
            const allRows = ctx.filterBenchmarks(benchRows, "ALL");
            const localRows = ctx.filterBenchmarks(benchRows, "LOCAL");
            const inr = ctx.convertBenchmarksForCurrency(allRows, "INR");
            console.log(JSON.stringify({ total: allRows.length, localCount: localRows.length, firstInr: inr[0] }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["total"], 10)
            self.assertEqual(out["localCount"], 4)
            self.assertEqual(out["firstInr"]["symbol"], "₹")
            self.assertGreater(out["firstInr"]["safeDailyLocal"], 1000)

    def test_sitemap_reaches_20_urls_including_benchmarks_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/benchmarks.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 20)

    def test_core_pages_link_to_benchmarks_html(self):
        for fname in ("index.html", "tools.html", "case-studies.html", "sandbox.html", "embed.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="benchmarks.html"', txt, msg=f"Missing benchmarks.html link in {fname}")

    def test_app_py_wires_handover_bundle_download_and_v5_53_release(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.53")',
            "build_workspace_handover_bundle",
            "Download Client Handover Bundle JSON",
        ):
            self.assertIn(token, app_src)

    def test_changelog_documents_v5_53_400_tests_50_routes_20_pages(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.53", "400 / 400", "50 (OpenAPI 3.0)", "benchmarks.html", "/export-bundle", "/guardrails/verify", "/metrics/public-summary"):
            self.assertIn(token, chg)

    def test_readme_documents_v5_53_400_tests_50_endpoints_20_pages(self):
        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.53", "400 / 400", "50 Endpoints", "20 SEO-indexed pages", "benchmarks.html", "/metrics/public-summary", "/guardrails/verify"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
