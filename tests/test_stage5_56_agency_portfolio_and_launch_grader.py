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
    build_agency_portfolio_rollup,
    create_workspace_api_key,
    ensure_workspace,
    evaluate_public_launch_readiness,
    list_public_launch_rubric,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import (
    build_agency_portfolio_rollup_csv,
    build_agency_portfolio_rollup_html,
)

ROOT = Path(__file__).resolve().parent.parent


class Stage556AgencyPortfolioAndLaunchGraderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage556.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_portfolio(self):
        ws1 = ensure_workspace(
            "Apex Dental Clinic",
            workspace_id="port-usd",
            plan_tier="PRO",
            max_monthly_budget=6000,
            max_daily_budget=180,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws1["id"],
            business_name="Apex Dental Clinic",
            currency="USD",
            landing_url="https://apexdental.example.com/book",
            max_monthly_budget=6000,
            max_daily_budget=180,
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws1["id"],
            instagram_access_token="IGAA_PORT_SECRET_556",
            instagram_account_id="178414556001",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws1["id"],
            endpoint_url="https://hooks.slack.com/services/T556/B556/SECRET556",
            signing_secret="whsec_port_556",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws1["id"], label="Port Key", scope="READ_ONLY", db_path=self.db_path)

        ws2 = ensure_workspace(
            "London FinTech Co",
            workspace_id="port-gbp-risk",
            plan_tier="AGENCY",
            max_monthly_budget=3000,
            max_daily_budget=220,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws2["id"],
            business_name="London FinTech Co",
            currency="GBP",
            landing_url="https://fintech.example.co.uk/",
            max_monthly_budget=3000,
            max_daily_budget=220,
            db_path=self.db_path,
        )
        return ws1, ws2, minted["api_key"]

    def test_public_launch_rubric_has_10_criteria_summing_to_100_points(self):
        rubric = list_public_launch_rubric()
        self.assertEqual(rubric["rubric_version"], "stratamark.launch_rubric.v1")
        self.assertEqual(rubric["criteria_count"], 10)
        self.assertEqual(rubric["total_points"], 100)
        self.assertEqual(rubric["critical_count"], 4)
        self.assertEqual(sum(c["weight"] for c in rubric["criteria"]), 100)

    def test_launch_readiness_passes_100_grade_a_plus_when_all_guardrails_aligned(self):
        rep = evaluate_public_launch_readiness(
            monthly_budget=3000,
            daily_budget=95,
            currency="USD",
            landing_url="https://stratamark.example.com/demo",
            campaign_name="Q1 Search Launch",
        )
        self.assertEqual(rep["score"], 100)
        self.assertEqual(rep["grade"], "A+")
        self.assertEqual(rep["launch_verdict"], "READY_TO_LAUNCH_PAUSED")
        self.assertTrue(rep["ready_to_launch"])
        self.assertEqual(rep["critical_blockers"], [])
        self.assertTrue(rep["pacing_math"]["pacing_safe"])
        self.assertEqual(rep["pacing_math"]["projected_monthly_30_4x"], 2888.0)

    def test_launch_readiness_catches_30_4x_daily_vs_monthly_overspend_trap(self):
        rep = evaluate_public_launch_readiness(
            monthly_budget=3000,
            daily_budget=200,
            currency="GBP",
            landing_url="https://clinic.example.co.uk/book",
        )
        self.assertEqual(rep["score"], 85)
        self.assertEqual(rep["launch_verdict"], "BLOCKED_FIX_CRITICAL_GAPS")
        self.assertFalse(rep["ready_to_launch"])
        self.assertFalse(rep["pacing_math"]["pacing_safe"])
        self.assertEqual(rep["pacing_math"]["projected_monthly_30_4x"], 6080.0)
        self.assertEqual(rep["pacing_math"]["overspend_risk_amount"], 3080.0)
        self.assertTrue(any("Overspend trap" in blk for blk in rep["critical_blockers"]))

    def test_launch_readiness_blocks_ssrf_metadata_and_non_https_landing_urls(self):
        for bad_url in (
            "http://169.254.169.254/latest/meta-data/",
            "https://169.254.169.254/latest/meta-data/",
            "https://localhost:8080/admin",
            "https://127.0.0.1/internal",
            "http://example.com/no-ssl",
        ):
            rep = evaluate_public_launch_readiness(landing_url=bad_url)
            self.assertEqual(rep["launch_verdict"], "BLOCKED_FIX_CRITICAL_GAPS", msg=f"Failed to block {bad_url}")
            self.assertFalse(rep["ready_to_launch"])
            url_chk = next(c for c in rep["checks"] if c["id"] == "landing_url_safe")
            self.assertFalse(url_chk["passed"])

    def test_launch_readiness_blocks_unpaused_google_ads_or_non_draft_instagram(self):
        rep = evaluate_public_launch_readiness(starts_paused=False, ig_starts_draft=False)
        self.assertEqual(rep["score"], 75)
        self.assertEqual(rep["grade"], "B")
        self.assertEqual(rep["launch_verdict"], "BLOCKED_FIX_CRITICAL_GAPS")
        self.assertEqual(len(rep["critical_blockers"]), 2)

    def test_launch_readiness_generates_copy_paste_markdown_signoff_with_blockers(self):
        rep = evaluate_public_launch_readiness(
            monthly_budget=2000,
            daily_budget=150,
            campaign_name="Acme Spring PPC",
        )
        md = rep["markdown_signoff"]
        self.assertIn("Acme Spring PPC", md)
        self.assertIn("BLOCKED_FIX_CRITICAL_GAPS", md)
        self.assertIn("### Critical Blockers Before Unpausing", md)
        self.assertIn("- [x]", md)
        self.assertIn("- [ ]", md)

    def test_agency_portfolio_rollup_aggregates_multi_currency_caps_and_risk_flags(self):
        ws1, ws2, _ = self._seed_portfolio()
        rollup = build_agency_portfolio_rollup(db_path=self.db_path)
        self.assertEqual(rollup["rollup_version"], "stratamark.agency_portfolio.v1")
        self.assertGreaterEqual(rollup["workspace_count"], 3)
        by_cur = {c["currency"]: c for c in rollup["currency_cap_totals"]}
        self.assertIn("USD", by_cur)
        self.assertIn("GBP", by_cur)
        self.assertEqual(by_cur["GBP"]["total_monthly_cap"], 3000.0)
        self.assertEqual(by_cur["GBP"]["implied_monthly_pacing"], 6688.0)

        by_id = {w["workspace_id"]: w for w in rollup["workspaces"]}
        self.assertEqual(by_id[ws2["id"]]["risk_flag"], "CRITICAL")
        self.assertIn(by_id[ws1["id"]]["risk_flag"], ("HEALTHY", "WATCH"))
        self.assertTrue(rollup["security_attestation"]["secrets_excluded"])

    def test_agency_portfolio_rollup_supports_workspace_ids_filter(self):
        ws1, ws2, _ = self._seed_portfolio()
        filtered = build_agency_portfolio_rollup(workspace_ids=[ws1["id"], ws2["id"]], db_path=self.db_path)
        self.assertEqual(filtered["workspace_count"], 2)
        self.assertEqual({w["workspace_id"] for w in filtered["workspaces"]}, {ws1["id"], ws2["id"]})

    def test_agency_portfolio_rollup_strictly_excludes_all_tokens_webhooks_and_api_keys(self):
        _, _, raw_key = self._seed_portfolio()
        rollup = build_agency_portfolio_rollup(db_path=self.db_path)
        dumped = json.dumps(rollup)
        for secret in ("IGAA_PORT_SECRET_556", "178414556001", "SECRET556", "whsec_port_556", raw_key):
            self.assertNotIn(secret, dumped)

    def test_agency_portfolio_rollup_csv_neutralizes_spreadsheet_formulas(self):
        csv_doc = build_agency_portfolio_rollup_csv(
            {
                "workspaces": [
                    {
                        "workspace_id": "=cmd|' /C calc'!A0",
                        "workspace_name": "+SUM(A1:A10) Evil Agency",
                        "plan_tier": "AGENCY",
                        "currency": "USD",
                        "max_monthly_budget": 5000,
                        "max_daily_budget": 150,
                        "implied_monthly_pacing": 4560,
                        "guardrail_score": 92,
                        "guardrail_grade": "A",
                        "risk_flag": "HEALTHY",
                        "runs_this_month": 4,
                        "monthly_run_limit": 500,
                        "drafts_pending": 2,
                        "default_locks": "PAUSED/DRAFT",
                    }
                ]
            }
        )
        self.assertIn("'=cmd|", csv_doc)
        self.assertIn("'+SUM(A1:A10) Evil Agency", csv_doc)
        self.assertIn("PAUSED/DRAFT", csv_doc)

    def test_agency_portfolio_rollup_html_escapes_xss_in_workspace_and_agency_names(self):
        html_doc = build_agency_portfolio_rollup_html(
            {
                "workspace_count": 1,
                "avg_guardrail_score": 88.5,
                "portfolio_grade": "A",
                "risk_breakdown": {"healthy": 1, "watch": 0, "critical": 0},
                "total_runs_this_month": 3,
                "total_drafts_pending": 4,
                "currency_cap_totals": [
                    {
                        "currency": "USD",
                        "workspace_count": 1,
                        "total_monthly_cap": 5000.0,
                        "total_daily_cap": 150.0,
                        "implied_monthly_pacing": 4560.0,
                    }
                ],
                "workspaces": [
                    {
                        "workspace_id": "ws-xss",
                        "workspace_name": "<script>alert(556)</script> Dental",
                        "plan_tier": "PRO",
                        "currency": "USD",
                        "max_monthly_budget": 5000,
                        "max_daily_budget": 150,
                        "guardrail_score": 88,
                        "guardrail_grade": "A",
                        "risk_flag": "HEALTHY",
                        "runs_this_month": 3,
                        "monthly_run_limit": 100,
                        "drafts_pending": 4,
                    }
                ],
            },
            agency_name="<img src=x onerror=alert(1)> PPC",
        )
        self.assertNotIn("<script>alert(556)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_doc)
        self.assertIn("&lt;script&gt;alert(556)&lt;/script&gt;", html_doc)
        self.assertIn("PORTFOLIO GRADE: A (88.5/100)", html_doc)

    def test_rest_public_launch_rubric_cors_and_no_auth_required(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "secret-556"}):
            client = TestClient(app)
            res = client.get(
                "/tools/launch-rubric",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            self.assertNotIn("secret-556", res.text)
            body = res.json()
            self.assertEqual(body["version"], "5.56")
            self.assertEqual(body["criteria_count"], 10)
            self.assertEqual(body["total_points"], 100)

    def test_rest_public_audit_readiness_post_cors_validation_and_overspend_verdict(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "secret-556"}):
            client = TestClient(app)
            res = client.post(
                "/tools/audit-readiness",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
                json={
                    "monthly_budget": 3000,
                    "daily_budget": 200,
                    "currency": "USD",
                    "landing_url": "https://example.com/offer",
                    "campaign_name": "Launch Test",
                },
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            body = res.json()
            self.assertEqual(body["version"], "5.56")
            self.assertEqual(body["readiness"]["launch_verdict"], "BLOCKED_FIX_CRITICAL_GAPS")
            self.assertEqual(body["readiness"]["pacing_math"]["projected_monthly_30_4x"], 6080.0)

            bad = client.post("/tools/audit-readiness", json={"monthly_budget": -50})
            self.assertEqual(bad.status_code, 422)

    def test_rest_agency_portfolio_summary_json_html_csv_and_workspace_filter(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws1, ws2, raw_key = self._seed_portfolio()
            client = TestClient(app)

            r_json = client.get(f"/agency/portfolio-summary?workspace_ids={ws1['id']},{ws2['id']}&agency_name=Northstar+Media")
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.56")
            self.assertEqual(jb["portfolio"]["workspace_count"], 2)
            self.assertIn("Northstar Media", jb["html"])
            self.assertNotIn(raw_key, r_json.text)

            r_html = client.get(f"/agency/portfolio-summary?format=html&workspace_ids={ws1['id']}")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("text/html", r_html.headers.get("content-type", ""))
            self.assertIn("agency-portfolio-report.html", r_html.headers.get("content-disposition", ""))

            r_csv = client.get(f"/agency/portfolio-summary?format=csv&workspace_ids={ws2['id']}")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("CRITICAL", r_csv.text)

    def test_rest_agency_portfolio_summary_enforces_api_key_header(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "agency-key-556"}),
        ):
            self._seed_portfolio()
            client = TestClient(app)
            self.assertEqual(client.get("/agency/portfolio-summary").status_code, 401)
            self.assertEqual(
                client.get("/agency/portfolio-summary", headers={"X-API-Key": "agency-key-556"}).status_code,
                200,
            )

    def test_health_v5_56_openapi_58_paths_and_public_metrics_460_tests_23_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            self.assertEqual(client.get("/health").json()["version"], "5.56")
            spec = client.get("/openapi.json").json()
            self.assertEqual(spec["info"]["version"], "5.56")
            self.assertGreaterEqual(len(spec["paths"]), 58)
            for path in ("/tools/launch-rubric", "/tools/audit-readiness", "/agency/portfolio-summary"):
                self.assertIn(path, spec["paths"])

            metrics = client.get("/metrics/public-summary").json()
            self.assertEqual(metrics["version"], "5.56")
            self.assertGreaterEqual(metrics["milestones"]["openapi_endpoints"], 58)
            self.assertGreaterEqual(metrics["milestones"]["seo_indexed_pages"], 23)
            self.assertGreaterEqual(metrics["milestones"]["automated_ci_tests"], 460)
            self.assertIn("checklist.html", metrics["links"]["checklist"])

    def test_checklist_html_structure_schema_presets_ph_badge_and_zero_dm_spam(self):
        txt = (ROOT / "docs" / "checklist.html").read_text(encoding="utf-8")
        for token in (
            "10-Point Pre-Launch Safety Grader",
            "Preset: Safe Launch (100/100)",
            "Preset: 30.4x Overspend Trap",
            "Preset: Unpaused + SSRF Danger",
            "https://stratamark-ai-api.onrender.com/tools/audit-readiness",
            "https://stratamark-ai-api.onrender.com/tools/launch-rubric",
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

    def test_checklist_html_js_syntax_and_node_vm_rubric_overspend_ssrf_and_markdown(self):
        txt = (ROOT / "docs" / "checklist.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("isSafePublicHttpsUrl", "evaluateLaunchReadiness", "buildMarkdownSignoff", "buildPrintableSignoffHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "checklist_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitChecklistPage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const rubric = vm.runInContext("LAUNCH_RUBRIC", ctx);
            const safe = ctx.evaluateLaunchReadiness({
              campaign_name: "Safe Launch",
              currency: "USD",
              monthly_budget: 3000,
              daily_budget: 95,
              landing_url: "https://example.com/demo",
              starts_paused: true,
              ig_starts_draft: true,
              has_negative_keywords: true,
              has_utm_tracking: true,
              has_conversion_tracking: true,
              rsa_limits_verified: true,
              human_approval_gate: true,
              emergency_stop_tested: true
            });
            const trap = ctx.evaluateLaunchReadiness({
              campaign_name: "Trap Launch",
              currency: "USD",
              monthly_budget: 3000,
              daily_budget: 200,
              landing_url: "http://169.254.169.254/latest/meta-data/",
              starts_paused: false,
              ig_starts_draft: true,
              has_negative_keywords: true,
              has_utm_tracking: true,
              has_conversion_tracking: true,
              rsa_limits_verified: true,
              human_approval_gate: true,
              emergency_stop_tested: true
            });
            const md = ctx.buildMarkdownSignoff(trap);
            console.log(JSON.stringify({ rubricCount: rubric.length, safe, trap, md }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["rubricCount"], 10)
            self.assertEqual(out["safe"]["score"], 100)
            self.assertEqual(out["safe"]["launch_verdict"], "READY_TO_LAUNCH_PAUSED")
            self.assertEqual(out["trap"]["launch_verdict"], "BLOCKED_FIX_CRITICAL_GAPS")
            self.assertEqual(len(out["trap"]["critical_blockers"]), 3)
            self.assertIn("Trap Launch", out["md"])
            self.assertIn("Critical Blockers Before Unpausing", out["md"])

    def test_sitemap_reaches_23_urls_and_core_pages_link_to_checklist_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/checklist.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 23)
        for fname in ("index.html", "tools.html", "agencies.html", "templates.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="checklist.html"', txt, msg=f"Missing checklist.html link in {fname}")

    def test_app_py_changelog_and_readme_document_v5_56_460_tests_58_routes_23_pages(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.56")',
            "build_agency_portfolio_rollup",
            "build_agency_portfolio_rollup_html",
            "build_agency_portfolio_rollup_csv",
            "Download Agency Portfolio Pacing Report (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.56", "460 / 460", "58 (OpenAPI 3.0)", "checklist.html", "/agency/portfolio-summary", "/tools/audit-readiness"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.56", "460 / 460", "58 Endpoints", "23 SEO-indexed pages", "checklist.html", "/agency/portfolio-summary", "/tools/audit-readiness"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
