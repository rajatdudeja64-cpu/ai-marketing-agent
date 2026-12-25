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
    QUALITY_SCORE_CPC_MULTIPLIERS,
    create_workspace_api_key,
    ensure_workspace,
    evaluate_google_ads_quality_score,
    run_workspace_quality_score_audit,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_quality_score_action_plan_html

ROOT = Path(__file__).resolve().parent.parent


class Stage562QualityScore70Routes580Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage562.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "qs-ws-562", landing_url: str = "https://brightsmile.example.com/"):
        ws = ensure_workspace(
            "BrightSmile Dental",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=3600,
            max_daily_budget=115,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws["id"],
            business_name="BrightSmile Dental",
            currency="USD",
            landing_url=landing_url,
            max_monthly_budget=3600,
            max_daily_budget=115,
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_QS_SECRET_562",
            instagram_account_id="178414562000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T562/B562/SECRET562",
            signing_secret="whsec_qs_562",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="QS Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_quality_score_table_covers_1_to_10_and_low_qs_flags_critical_cpc_tax(self):
        self.assertEqual(len(QUALITY_SCORE_CPC_MULTIPLIERS), 10)
        rep = evaluate_google_ads_quality_score(
            campaign_name="Core Search",
            currency="USD",
            monthly_ad_spend=3000,
            current_cpc=4.20,
            conversion_rate_pct=4.5,
            expected_ctr="below_average",
            ad_relevance="average",
            landing_page_experience="below_average",
            target_quality_score=8,
        )
        self.assertEqual(rep["current_quality_score"], 2)
        self.assertEqual(rep["target_quality_score"], 8)
        self.assertEqual(rep["efficiency_band"], "CRITICAL_CPC_TAX")
        self.assertEqual(rep["economics"]["cpc_reduction_pct"], 75.0)
        self.assertEqual(rep["economics"]["projected_cpc"], 1.05)
        self.assertGreater(rep["economics"]["annual_cpc_savings"], 25000)
        self.assertGreater(rep["economics"]["extra_monthly_clicks_same_cap"], 2000)
        self.assertEqual(len(rep["priority_fixes"]), 3)

    def test_quality_score_all_above_average_reaches_10_and_high_efficiency(self):
        rep = evaluate_google_ads_quality_score(
            expected_ctr="above_average",
            ad_relevance="above_average",
            landing_page_experience="above_average",
            target_quality_score=10,
        )
        self.assertEqual(rep["current_quality_score"], 10)
        self.assertEqual(rep["efficiency_band"], "HIGH_EFFICIENCY")
        self.assertEqual(rep["economics"]["cpc_reduction_pct"], 0.0)
        self.assertEqual(rep["priority_fixes"][0]["component"], "Auction Defense")

    def test_quality_score_override_and_four_currencies_work(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_quality_score(currency=cur, current_quality_score_override=4, target_quality_score=8)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertEqual(rep["current_quality_score"], 4)
            self.assertEqual(rep["economics"]["cpc_reduction_pct"], 50.0)
        fb = evaluate_google_ads_quality_score(currency="INVALID")
        self.assertEqual(fb["currency"], "USD")

    def test_workspace_quality_score_audit_uses_stored_cap_https_and_excludes_secrets(self):
        ws, api_key = self._seed_ws("qs-secret-562", landing_url="https://brightsmile.example.com/")
        rep = run_workspace_quality_score_audit(ws["id"], db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws["id"])
        self.assertEqual(rep["economics"]["monthly_ad_spend"], 3600.0)
        self.assertTrue(rep["https_landing_configured"])
        self.assertEqual(rep["components"]["landing_page_experience"], "average")
        dumped = json.dumps(rep)
        for secret in ("IGAA_QS_SECRET_562", "whsec_qs_562", "SECRET562", api_key):
            self.assertNotIn(secret, dumped)

    def test_workspace_quality_score_flags_missing_https_and_missing_workspace_raises(self):
        ws, _ = self._seed_ws("qs-nohttps-562", landing_url="")
        rep = run_workspace_quality_score_audit(ws["id"], db_path=self.db_path)
        self.assertFalse(rep["https_landing_configured"])
        self.assertEqual(rep["components"]["landing_page_experience"], "below_average")
        with self.assertRaises(ValueError):
            run_workspace_quality_score_audit("missing-ws-562", db_path=self.db_path)

    def test_quality_score_html_escapes_xss_payloads_and_excludes_secrets(self):
        ws, api_key = self._seed_ws("qs-xss-562")
        rep = run_workspace_quality_score_audit(ws["id"], campaign_name='<script>alert("qs")</script>', db_path=self.db_path)
        doc = build_quality_score_action_plan_html(rep, agency_name='<b>Ag</b><img src=x onerror=alert(1)>')
        self.assertNotIn('<script>alert("qs")</script>', doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("3-Pillar Quality Score Fix Playbook", doc)
        for secret in ("IGAA_QS_SECRET_562", "whsec_qs_562", api_key):
            self.assertNotIn(secret, doc)

    def test_api_public_quality_score_audit_returns_json_html_and_markdown_formats(self):
        client = TestClient(app)
        payload = {
            "campaign_name": "Dental Implants Search",
            "currency": "GBP",
            "monthly_ad_spend": 4000,
            "current_cpc": 3.60,
            "expected_ctr": "below_average",
            "ad_relevance": "average",
            "landing_page_experience": "below_average",
            "target_quality_score": 8,
            "agency_name": "RankSafe Agency",
        }
        rj = client.post("/tools/quality-score-audit", json=payload)
        self.assertEqual(rj.status_code, 200)
        jb = rj.json()
        self.assertEqual(jb["version"], "5.62")
        self.assertEqual(jb["quality_score_audit"]["currency"], "GBP")
        self.assertIn("RankSafe Agency", jb["html"])

        rh = client.post("/tools/quality-score-audit?format=html", json=payload)
        self.assertEqual(rh.status_code, 200)
        self.assertIn("text/html", rh.headers.get("content-type", ""))
        self.assertIn("Dental Implants Search", rh.text)

        rm = client.post("/tools/quality-score-audit?format=markdown", json=payload)
        self.assertEqual(rm.status_code, 200)
        self.assertIn("text/markdown", rm.headers.get("content-type", ""))
        self.assertIn("Quality Score", rm.text)

    def test_api_public_quality_score_audit_rejects_invalid_target_qs_with_422(self):
        client = TestClient(app)
        res = client.post("/tools/quality-score-audit", json={"target_quality_score": 15})
        self.assertEqual(res.status_code, 422)

    def test_api_workspace_quality_score_audit_returns_json_html_and_markdown_secret_free(self):
        ws, api_key = self._seed_ws("qs-api-562")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            rj = client.post(
                f"/workspaces/{ws['id']}/quality-score-audit",
                json={"agency_name": "GrowthOps", "target_quality_score": 9},
            )
            self.assertEqual(rj.status_code, 200)
            jb = rj.json()
            self.assertEqual(jb["version"], "5.62")
            self.assertEqual(jb["quality_score_audit"]["target_quality_score"], 9)
            for secret in ("IGAA_QS_SECRET_562", "whsec_qs_562", api_key):
                self.assertNotIn(secret, rj.text)

            rh = client.post(f"/workspaces/{ws['id']}/quality-score-audit?format=html", json={})
            self.assertEqual(rh.status_code, 200)
            self.assertIn("text/html", rh.headers.get("content-type", ""))
            self.assertIn("BrightSmile Dental", rh.text)

            rm = client.post(f"/workspaces/{ws['id']}/quality-score-audit?format=markdown", json={})
            self.assertEqual(rm.status_code, 200)
            self.assertIn("text/markdown", rm.headers.get("content-type", ""))

    def test_api_workspace_quality_score_enforces_api_key_and_404_unknown_workspace(self):
        ws, _ = self._seed_ws("qs-auth-562")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "qs-key-562"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws['id']}/quality-score-audit", json={}).status_code, 401)
            self.assertEqual(
                client.post(
                    "/workspaces/nonexistent-562/quality-score-audit",
                    headers={"X-API-Key": "qs-key-562"},
                    json={},
                ).status_code,
                404,
            )
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/quality-score-audit",
                    headers={"X-API-Key": "qs-key-562"},
                    json={},
                ).status_code,
                200,
            )

    def test_api_workspace_quality_score_accepts_empty_body(self):
        ws, _ = self._seed_ws("qs-empty-562")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r = client.post(f"/workspaces/{ws['id']}/quality-score-audit")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["quality_score_audit"]["workspace_id"], ws["id"])

    def test_health_v5_62_reaches_70_openapi_endpoints_milestone(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.62")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.62")
        self.assertGreaterEqual(len(spec["paths"]), 70)
        self.assertIn("/tools/quality-score-audit", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/quality-score-audit", spec["paths"])

    def test_public_metrics_summary_reports_580_tests_70_routes_29_pages_and_qs_link(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.62")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 70)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 29)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 580)
            self.assertIn("quality-score.html", body["links"]["quality_score_simulator"])

    def test_quality_score_html_structure_3_presets_schema_ph_badge_and_zero_dm_spam(self):
        txt = (ROOT / "docs" / "quality-score.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads Quality Score &amp; CPC Savings Simulator",
            'data-qs-preset="bleeding_qs3"',
            'data-qs-preset="average_qs5"',
            'data-qs-preset="optimized_qs9"',
            "https://stratamark-ai-api.onrender.com/tools/quality-score-audit",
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

    def test_quality_score_html_js_syntax_and_node_vm_presets_and_xss_safe_print(self):
        txt = (ROOT / "docs" / "quality-score.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateQualityScore", "buildQualityScoreMarkdown", "buildQualityScorePrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "qs_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitQualityScorePage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp, parseInt };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const presets = vm.runInContext("QS_PRESETS", ctx);
            const low = ctx.evaluateQualityScore(presets.bleeding_qs3);
            const high = ctx.evaluateQualityScore(presets.optimized_qs9);
            const md = ctx.buildQualityScoreMarkdown(low);
            const html = ctx.buildQualityScorePrintHtml({ ...low, campaign_name: "<script>bad</script>" });
            console.log(JSON.stringify({ presetKeys: Object.keys(presets).length, low, high, md, html }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["presetKeys"], 3)
            self.assertEqual(out["low"]["current_quality_score"], 2)
            self.assertEqual(out["low"]["efficiency_band"], "CRITICAL_CPC_TAX")
            self.assertEqual(out["high"]["current_quality_score"], 10)
            self.assertIn("CRITICAL_CPC_TAX", out["md"])
            self.assertNotIn("<script>bad</script>", out["html"])

    def test_quality_score_html_uses_scoped_qs_classes_without_global_roi_collision(self):
        txt = (ROOT / "docs" / "quality-score.html").read_text(encoding="utf-8")
        self.assertIn("qs-preset-btn", txt)
        self.assertNotIn("roi-plan-btn", txt)

    def test_sitemap_reaches_29_urls_including_quality_score_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/quality-score.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 29)

    def test_core_pages_link_to_quality_score_html(self):
        for fname in ("index.html", "tools.html", "proposal.html", "guardrails.html", "anomaly.html", "demo.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="quality-score.html"', txt, msg=f"Missing quality-score.html link in {fname}")

    def test_quality_score_markdown_includes_same_cap_clicks_and_playbook(self):
        rep = evaluate_google_ads_quality_score(monthly_ad_spend=3000, current_cpc=4.0, expected_ctr="below_average", ad_relevance="below_average", landing_page_experience="below_average")
        self.assertIn("Priority Fix Playbook", rep["markdown_report"])
        self.assertIn("Extra Clicks at Same Hard Spend Cap", rep["markdown_report"])

    def test_app_py_changelog_and_readme_document_v5_62_580_tests_70_routes_29_pages(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.62")',
            "run_workspace_quality_score_audit",
            "build_quality_score_action_plan_html",
            "Download Quality Score & CPC Savings Action Plan (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.62", "580 / 580", "70 (OpenAPI 3.0)", "quality-score.html", "/tools/quality-score-audit", "/quality-score-audit"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.62", "580 / 580", "70 Endpoints", "29 SEO-indexed pages", "quality-score.html", "/tools/quality-score-audit", "/quality-score-audit"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
