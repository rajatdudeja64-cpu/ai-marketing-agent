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
    build_workspace_before_after_report,
    create_workspace_api_key,
    ensure_workspace,
    list_public_before_after_scenarios,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_before_after_impact_html

ROOT = Path(__file__).resolve().parent.parent


class Stage557BeforeAfterProofAnd60RoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage557.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "ba-ws-557"):
        ws = ensure_workspace(
            "BrightSmile Clinic",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=4000,
            max_daily_budget=130,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws["id"],
            business_name="BrightSmile Clinic",
            currency="GBP",
            landing_url="https://brightsmile.example.co.uk/book",
            max_monthly_budget=4000,
            max_daily_budget=130,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(
            ws["id"],
            ["free dental", "dental jobs", "diy whitening", "cheap dentures"],
            category="Free & Bargain",
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_BA_SECRET_557",
            instagram_account_id="178414557000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T557/B557/SECRET557",
            signing_secret="whsec_ba_557",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="BA Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_public_before_after_scenarios_returns_3_verticals_with_exact_usd_math(self):
        res = list_public_before_after_scenarios(currency="USD")
        self.assertEqual(res["model_version"], "stratamark.before_after.v1")
        self.assertEqual(res["currency"], "USD")
        self.assertEqual(res["symbol"], "$")
        self.assertEqual(res["scenario_count"], 3)
        dental = next(s for s in res["scenarios"] if s["id"] == "local_dental")
        self.assertEqual(dental["before"]["monthly_ad_spend"], 3000.0)
        self.assertEqual(dental["before"]["monthly_waste"], 840.0)
        self.assertEqual(dental["before"]["annual_waste"], 10080.0)
        self.assertEqual(dental["after"]["annual_retainer_saved"], 26112.0)
        self.assertEqual(dental["after"]["total_annual_impact"], 36192.0)
        self.assertTrue(dental["benchmark_model"])

    def test_public_before_after_scenarios_converts_gbp_eur_inr_and_filters_vertical(self):
        gbp = list_public_before_after_scenarios(currency="GBP", vertical="b2b_saas")
        self.assertEqual(gbp["currency"], "GBP")
        self.assertEqual(gbp["symbol"], "£")
        self.assertEqual(gbp["scenario_count"], 1)
        self.assertEqual(gbp["scenarios"][0]["id"], "b2b_saas")
        self.assertEqual(gbp["scenarios"][0]["before"]["monthly_ad_spend"], 3950.0)

        inr = list_public_before_after_scenarios(currency="INR", vertical="d2c_ecommerce")
        self.assertEqual(inr["symbol"], "₹")
        self.assertEqual(inr["scenarios"][0]["before"]["monthly_ad_spend"], 336000.0)

    def test_public_before_after_scenarios_falls_back_to_usd_and_includes_disclaimer(self):
        res = list_public_before_after_scenarios(currency="XYZ")
        self.assertEqual(res["currency"], "USD")
        self.assertIn("benchmark audit model", res["disclaimer"].lower())

    def test_workspace_before_after_report_uses_real_caps_currency_and_negatives(self):
        ws, _ = self._seed_ws("ba-real")
        rep = build_workspace_before_after_report(
            ws["id"],
            monthly_ad_spend=5000,
            waste_pct=30,
            agency_retainer=2000,
            db_path=self.db_path,
        )
        self.assertEqual(rep["report_version"], "stratamark.workspace_before_after.v1")
        self.assertEqual(rep["currency"], "GBP")
        self.assertEqual(rep["before"]["monthly_waste_leak"], 1500.0)
        self.assertEqual(rep["after"]["annual_waste_blocked"], 18000.0)
        self.assertEqual(rep["after"]["active_negative_keywords"], 4)
        self.assertEqual(rep["after"]["hard_monthly_cap"], 4000.0)
        self.assertTrue(rep["security_attestation"]["secrets_excluded"])

    def test_workspace_before_after_report_strictly_excludes_all_tokens_webhooks_and_keys(self):
        ws, raw_key = self._seed_ws("ba-sec")
        rep = build_workspace_before_after_report(ws["id"], db_path=self.db_path)
        dumped = json.dumps(rep)
        for secret in ("IGAA_BA_SECRET_557", "178414557000", "SECRET557", "whsec_ba_557", raw_key):
            self.assertNotIn(secret, dumped)

    def test_workspace_before_after_report_raises_for_unknown_workspace(self):
        with self.assertRaises(ValueError):
            build_workspace_before_after_report("missing-ba-557", db_path=self.db_path)

    def test_before_after_impact_html_escapes_xss_in_workspace_and_agency_names(self):
        html_doc = build_before_after_impact_html(
            {
                "workspace_id": "ws-ba-xss",
                "workspace_name": "<script>alert(557)</script> Dental",
                "plan_tier": "PRO",
                "currency": "USD",
                "symbol": "$",
                "guardrail_score": {"score": 91, "grade": "A", "certificate_id": "SMK-CERT-557"},
                "before": {
                    "monthly_ad_spend": 3000,
                    "estimated_waste_pct": 28,
                    "monthly_waste_leak": 840,
                    "annual_waste_leak": 10080,
                    "unaligned_30_4x_exposure": 5472,
                    "monthly_agency_retainer": 2200,
                    "launch_state": "Unprotected LIVE",
                },
                "after": {
                    "hard_monthly_cap": 3000,
                    "recommended_safe_daily_cap": 99,
                    "active_negative_keywords": 42,
                    "monthly_waste_blocked": 840,
                    "annual_waste_blocked": 10080,
                    "stratamark_monthly_cost": 24,
                    "annual_retainer_saved": 26112,
                    "total_annual_impact": 36192,
                    "launch_state": "PAUSED / DRAFT",
                },
            },
            agency_name="<img src=x onerror=alert(1)> Agency",
        )
        self.assertNotIn("<script>alert(557)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_doc)
        self.assertIn("&lt;script&gt;alert(557)&lt;/script&gt;", html_doc)
        self.assertIn("$36,192 / yr", html_doc)

    def test_rest_public_before_after_scenarios_cors_and_no_auth_required(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "secret-557"}):
            client = TestClient(app)
            res = client.get(
                "/tools/before-after-scenarios?currency=EUR",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            self.assertNotIn("secret-557", res.text)
            body = res.json()
            self.assertEqual(body["version"], "5.63")
            self.assertEqual(body["currency"], "EUR")
            self.assertEqual(body["scenario_count"], 3)

    def test_rest_workspace_before_after_report_json_html_empty_body_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, raw_key = self._seed_ws("rest-ba")
            client = TestClient(app)

            r_json = client.post(
                f"/workspaces/{ws['id']}/before-after-report",
                json={"monthly_ad_spend": 4500, "waste_pct": 25, "agency_retainer": 2500, "agency_name": "Summit PPC"},
            )
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.63")
            self.assertIn("Summit PPC", jb["html"])
            self.assertEqual(jb["report"]["before"]["monthly_waste_leak"], 1125.0)
            self.assertNotIn(raw_key, r_json.text)

            r_html = client.post(f"/workspaces/{ws['id']}/before-after-report?format=html")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("text/html", r_html.headers.get("content-type", ""))
            self.assertIn("before-after-impact-report.html", r_html.headers.get("content-disposition", ""))

            self.assertEqual(client.post("/workspaces/missing-ba/before-after-report", json={}).status_code, 404)

    def test_rest_workspace_before_after_report_enforces_api_key_and_422_validation(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "ba-key-557"}),
        ):
            ws, _ = self._seed_ws("auth-ba")
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws['id']}/before-after-report", json={}).status_code, 401)
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/before-after-report",
                    headers={"X-API-Key": "ba-key-557"},
                    json={"waste_pct": 99},
                ).status_code,
                422,
            )
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/before-after-report",
                    headers={"X-API-Key": "ba-key-557"},
                    json={},
                ).status_code,
                200,
            )

    def test_health_v5_57_reaches_60_openapi_endpoints_milestone(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.63")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.63")
        self.assertGreaterEqual(len(spec["paths"]), 60)
        self.assertIn("/tools/before-after-scenarios", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/before-after-report", spec["paths"])

    def test_public_metrics_summary_reports_60_routes_24_pages_480_tests_and_roi_proof_link(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.63")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 60)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 24)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 480)
            self.assertIn("roi-proof.html", body["links"]["roi_proof"])

    def test_index_html_places_before_after_proof_snapshot_above_pricing_fold(self):
        txt = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        hero_pos = txt.find('class="hero-card"')
        proof_pos = txt.find('id="beforeAfterProof"')
        pricing_pos = txt.find('id="pricing"')
        self.assertGreater(proof_pos, hero_pos)
        self.assertLess(proof_pos, pricing_pos)

    def test_index_html_before_after_snapshot_has_3_verticals_4_currencies_and_disclaimer(self):
        txt = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in (
            'class="ba-vert-btn active" data-ba-vert="local_dental"',
            'class="ba-vert-btn" data-ba-vert="b2b_saas"',
            'class="ba-vert-btn" data-ba-vert="d2c_ecommerce"',
            'class="ba-cur-btn active" data-ba-cur="USD"',
            'data-ba-cur="GBP"',
            'data-ba-cur="EUR"',
            'data-ba-cur="INR"',
            "Transparent benchmark audit model",
            'href="roi-proof.html"',
        ):
            self.assertIn(token, txt)
        proof_sec = txt[txt.find('id="beforeAfterProof"'):txt.find('id="pricing"')]
        self.assertNotIn("roi-plan-btn", proof_sec)
        self.assertNotIn("currency-btn", proof_sec)

    def test_roi_proof_html_structure_schema_presets_ph_badge_and_zero_dm_spam(self):
        txt = (ROOT / "docs" / "roi-proof.html").read_text(encoding="utf-8")
        for token in (
            "Before vs. After Spend-Leak &amp; Retainer ROI Proof",
            'data-rp-preset="local_dental"',
            'data-rp-preset="b2b_saas"',
            'data-rp-preset="d2c_ecommerce"',
            "https://stratamark-ai-api.onrender.com/tools/before-after-scenarios",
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

    def test_roi_proof_html_js_syntax_and_node_vm_impact_math_and_markdown(self):
        txt = (ROOT / "docs" / "roi-proof.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("computeBeforeAfterImpact", "buildBeforeAfterMarkdown", "buildBeforeAfterPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "roi_proof_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitRoiProofPage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const scenarios = vm.runInContext("BEFORE_AFTER_SCENARIOS", ctx);
            const rep = ctx.computeBeforeAfterImpact({
              business_name: "Harbor Dental",
              currency: "USD",
              monthly_ad_spend: 3000,
              waste_pct: 28,
              agency_retainer: 2200,
              plan: "PRO"
            });
            const md = ctx.buildBeforeAfterMarkdown(rep);
            const html = ctx.buildBeforeAfterPrintHtml({ ...rep, business_name: "<script>x</script>" });
            console.log(JSON.stringify({ scenarioCount: scenarios.length, rep, md, html }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["scenarioCount"], 3)
            self.assertEqual(out["rep"]["monthly_waste_blocked"], 840)
            self.assertEqual(out["rep"]["total_annual_impact"], 36192)
            self.assertIn("Harbor Dental", out["md"])
            self.assertNotIn("<script>x</script>", out["html"])

    def test_sitemap_reaches_24_urls_including_roi_proof_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/roi-proof.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 24)

    def test_core_pages_link_to_roi_proof_html(self):
        for fname in ("index.html", "tools.html", "case-studies.html", "agencies.html", "checklist.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="roi-proof.html"', txt, msg=f"Missing roi-proof.html link in {fname}")

    def test_app_py_wires_before_after_impact_download_and_v5_57(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.',
            "build_workspace_before_after_report",
            "build_before_after_impact_html",
            "Download Before vs. After Impact Report (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

    def test_changelog_and_readme_document_v5_57_60_routes_480_tests_24_pages(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.57", "480 CI Tests", "roi-proof.html", "/tools/before-after-scenarios", "/before-after-report"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("roi-proof.html", "/tools/before-after-scenarios", "/before-after-report", "Endpoints"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
