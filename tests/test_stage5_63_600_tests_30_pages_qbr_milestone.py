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
    build_public_qbr_scorecard,
    build_workspace_qbr_scorecard,
    create_workspace_api_key,
    ensure_workspace,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_qbr_scorecard_csv, build_qbr_scorecard_html

ROOT = Path(__file__).resolve().parent.parent


class Stage563QbrScorecard600TestsMilestone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage563.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "qbr-ws-563"):
        ws = ensure_workspace(
            "BrightSmile Dental",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=3000,
            max_daily_budget=100,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws["id"],
            business_name="BrightSmile Dental",
            currency="USD",
            landing_url="https://brightsmile.example.com/",
            max_monthly_budget=3000,
            max_daily_budget=100,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(
            ws["id"],
            keywords=[f"free clinic {i}" for i in range(12)],
            match_type="PHRASE",
            category="Waste Blockers",
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_QBR_SECRET_563",
            instagram_account_id="178414563000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T563/B563/SECRET563",
            signing_secret="whsec_qbr_563",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="QBR Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_public_qbr_awards_a_plus_for_under_cap_high_roas_quarter(self):
        qbr = build_public_qbr_scorecard(
            agency_name="Apex Growth",
            client_name="BrightSmile Dental",
            quarter_label="Q4 2026",
            currency="USD",
            quarterly_budget_cap=9000,
            quarterly_actual_spend=8450,
            quarterly_revenue=42250,
            quarterly_conversions=165,
            waste_blocked_amount=2520,
        )
        self.assertEqual(qbr["qbr_grade"], "A+")
        self.assertTrue(qbr["financials"]["under_cap_compliant"])
        self.assertEqual(qbr["financials"]["blended_roas"], 5.0)
        self.assertEqual(qbr["financials"]["total_protected_value"], 44770.0)
        self.assertEqual(len(qbr["next_quarter_priorities"]), 3)
        self.assertIn("Q4 2026", qbr["markdown_qbr"])

    def test_public_qbr_flags_grade_c_when_quarterly_spend_exceeds_hard_cap(self):
        qbr = build_public_qbr_scorecard(
            quarterly_budget_cap=9000,
            quarterly_actual_spend=11200,
            quarterly_revenue=19600,
            waste_blocked_amount=0,
        )
        self.assertEqual(qbr["qbr_grade"], "C")
        self.assertFalse(qbr["financials"]["under_cap_compliant"])
        self.assertEqual(qbr["financials"]["overcap_excess"], 2200.0)
        self.assertIn("OVER-CAP", qbr["status_label"])

    def test_public_qbr_supports_all_four_currencies_and_zero_spend_safely(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            qbr = build_public_qbr_scorecard(currency=cur)
            self.assertEqual(qbr["currency"], cur)
            self.assertEqual(qbr["symbol"], sym)
        zero = build_public_qbr_scorecard(currency="ZZZ", quarterly_actual_spend=0, quarterly_conversions=0)
        self.assertEqual(zero["currency"], "USD")
        self.assertEqual(zero["financials"]["blended_roas"], 0.0)
        self.assertEqual(zero["financials"]["blended_cpa"], 0.0)

    def test_workspace_qbr_uses_three_month_stored_cap_and_excludes_secrets(self):
        ws, api_key = self._seed_ws("qbr-secret-563")
        qbr = build_workspace_qbr_scorecard(ws["id"], quarter_label="Q4 2026", agency_name="NorthStar", db_path=self.db_path)
        self.assertEqual(qbr["workspace_id"], ws["id"])
        self.assertEqual(qbr["financials"]["quarterly_budget_cap"], 9000.0)
        self.assertTrue(qbr["financials"]["under_cap_compliant"])
        self.assertEqual(qbr["qbr_grade"], "A+")
        self.assertGreaterEqual(qbr["saved_negatives_count"], 12)
        dumped = json.dumps(qbr)
        for secret in ("IGAA_QBR_SECRET_563", "whsec_qbr_563", "SECRET563", api_key):
            self.assertNotIn(secret, dumped)

    def test_workspace_qbr_raises_for_missing_workspace(self):
        with self.assertRaises(ValueError):
            build_workspace_qbr_scorecard("missing-ws-563", db_path=self.db_path)

    def test_qbr_csv_neutralizes_spreadsheet_formula_injection_payloads(self):
        qbr = build_public_qbr_scorecard(
            agency_name="=CMD|' /C calc'!A0",
            client_name="+SUM(1,2)",
            quarter_label="@HYPERLINK",
        )
        csv_doc = build_qbr_scorecard_csv(qbr)
        self.assertIn("'=CMD", csv_doc)
        self.assertIn("'+SUM", csv_doc)
        self.assertIn("'@HYPERLINK", csv_doc)

    def test_qbr_html_escapes_xss_payloads_and_excludes_secrets(self):
        ws, api_key = self._seed_ws("qbr-xss-563")
        qbr = build_workspace_qbr_scorecard(ws["id"], agency_name='<script>alert("qbr")</script>', db_path=self.db_path)
        qbr["client_name"] = 'Clinic <img src=x onerror=alert(1)>'
        doc = build_qbr_scorecard_html(qbr)
        self.assertNotIn('<script>alert("qbr")</script>', doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("Next-Quarter Growth &amp; Guardrail Priorities", doc)
        for secret in ("IGAA_QBR_SECRET_563", "whsec_qbr_563", api_key):
            self.assertNotIn(secret, doc)

    def test_api_public_qbr_scorecard_returns_json_html_csv_and_markdown(self):
        client = TestClient(app)
        payload = {
            "agency_name": "Boardroom PPC",
            "client_name": "Metro Dental",
            "quarter_label": "Q4 2026",
            "currency": "GBP",
            "quarterly_budget_cap": 12000,
            "quarterly_actual_spend": 11000,
            "quarterly_revenue": 55000,
            "quarterly_conversions": 220,
            "waste_blocked_amount": 3100,
        }
        rj = client.post("/tools/qbr-scorecard", json=payload)
        self.assertEqual(rj.status_code, 200)
        jb = rj.json()
        self.assertEqual(jb["version"], "5.63")
        self.assertEqual(jb["qbr_scorecard"]["qbr_grade"], "A+")
        self.assertIn("Boardroom PPC", jb["html"])
        self.assertIn("Metro Dental", jb["csv"])

        rh = client.post("/tools/qbr-scorecard?format=html", json=payload)
        self.assertEqual(rh.status_code, 200)
        self.assertIn("text/html", rh.headers.get("content-type", ""))

        rc = client.post("/tools/qbr-scorecard?format=csv", json=payload)
        self.assertEqual(rc.status_code, 200)
        self.assertIn("text/csv", rc.headers.get("content-type", ""))

        rm = client.post("/tools/qbr-scorecard?format=markdown", json=payload)
        self.assertEqual(rm.status_code, 200)
        self.assertIn("text/markdown", rm.headers.get("content-type", ""))

    def test_api_public_qbr_rejects_negative_cap_with_422(self):
        client = TestClient(app)
        res = client.post("/tools/qbr-scorecard", json={"quarterly_budget_cap": -100})
        self.assertEqual(res.status_code, 422)

    def test_api_workspace_qbr_returns_json_html_csv_and_markdown_secret_free(self):
        ws, api_key = self._seed_ws("qbr-api-563")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            rj = client.post(f"/workspaces/{ws['id']}/qbr-scorecard", json={"agency_name": "Summit QBR"})
            self.assertEqual(rj.status_code, 200)
            jb = rj.json()
            self.assertEqual(jb["version"], "5.63")
            self.assertEqual(jb["qbr_scorecard"]["agency_name"], "Summit QBR")
            for secret in ("IGAA_QBR_SECRET_563", "whsec_qbr_563", api_key):
                self.assertNotIn(secret, rj.text)

            self.assertIn("text/html", client.post(f"/workspaces/{ws['id']}/qbr-scorecard?format=html", json={}).headers.get("content-type", ""))
            self.assertIn("text/csv", client.post(f"/workspaces/{ws['id']}/qbr-scorecard?format=csv", json={}).headers.get("content-type", ""))
            self.assertIn("text/markdown", client.post(f"/workspaces/{ws['id']}/qbr-scorecard?format=markdown", json={}).headers.get("content-type", ""))

    def test_api_workspace_qbr_enforces_api_key_and_404_unknown_workspace(self):
        ws, _ = self._seed_ws("qbr-auth-563")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "qbr-key-563"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws['id']}/qbr-scorecard", json={}).status_code, 401)
            self.assertEqual(
                client.post(
                    "/workspaces/nonexistent-563/qbr-scorecard",
                    headers={"X-API-Key": "qbr-key-563"},
                    json={},
                ).status_code,
                404,
            )
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/qbr-scorecard",
                    headers={"X-API-Key": "qbr-key-563"},
                    json={},
                ).status_code,
                200,
            )

    def test_api_workspace_qbr_accepts_empty_body(self):
        ws, _ = self._seed_ws("qbr-empty-563")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r = client.post(f"/workspaces/{ws['id']}/qbr-scorecard")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["qbr_scorecard"]["workspace_id"], ws["id"])

    def test_health_v5_63_reaches_72_openapi_endpoints(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.63")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.63")
        self.assertGreaterEqual(len(spec["paths"]), 72)
        self.assertIn("/tools/qbr-scorecard", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/qbr-scorecard", spec["paths"])

    def test_public_metrics_summary_reports_600_tests_72_routes_30_pages_and_qbr_link(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.63")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 72)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 30)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 600)
            self.assertIn("qbr.html", body["links"]["qbr_scorecard"])

    def test_qbr_html_structure_3_presets_schema_ph_badge_and_zero_dm_spam(self):
        txt = (ROOT / "docs" / "qbr.html").read_text(encoding="utf-8")
        for token in (
            "Client Quarterly Business Review (QBR) Scorecard",
            'data-qbr-preset="high_roas_clinic"',
            'data-qbr-preset="scaling_saas"',
            'data-qbr-preset="overcap_recovery"',
            "https://stratamark-ai-api.onrender.com/tools/qbr-scorecard",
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

    def test_qbr_html_js_syntax_and_node_vm_presets_csv_formula_and_xss_safe_print(self):
        txt = (ROOT / "docs" / "qbr.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateQbrScorecard", "buildQbrMarkdown", "buildQbrCsv", "buildQbrPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "qbr_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitQbrPage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp, parseInt };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const presets = vm.runInContext("QBR_PRESETS", ctx);
            const clinic = ctx.evaluateQbrScorecard(presets.high_roas_clinic);
            const over = ctx.evaluateQbrScorecard(presets.overcap_recovery);
            const csv = ctx.buildQbrCsv({ ...clinic, agency_name: "=CMD|calc" });
            const html = ctx.buildQbrPrintHtml({ ...clinic, client_name: "<script>bad</script>" });
            console.log(JSON.stringify({ presetKeys: Object.keys(presets).length, clinic, over, csv, html }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["presetKeys"], 3)
            self.assertEqual(out["clinic"]["qbr_grade"], "A+")
            self.assertEqual(out["over"]["qbr_grade"], "C")
            self.assertIn("'=CMD|calc", out["csv"])
            self.assertNotIn("<script>bad</script>", out["html"])

    def test_qbr_html_uses_scoped_qbr_classes_without_global_roi_collision(self):
        txt = (ROOT / "docs" / "qbr.html").read_text(encoding="utf-8")
        self.assertIn("qbr-preset-btn", txt)
        self.assertNotIn("roi-plan-btn", txt)

    def test_sitemap_reaches_30_urls_milestone_including_qbr_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/qbr.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 30)

    def test_core_pages_link_to_qbr_html(self):
        for fname in ("index.html", "tools.html", "quality-score.html", "proposal.html", "guardrails.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="qbr.html"', txt, msg=f"Missing qbr.html link in {fname}")

    def test_app_py_changelog_and_readme_document_v5_63_600_tests_72_routes_30_pages(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.63")',
            "build_workspace_qbr_scorecard",
            "build_qbr_scorecard_html",
            "build_qbr_scorecard_csv",
            "Download Quarterly QBR Executive Scorecard (HTML/PDF)",
            "Download Quarterly QBR Ledger CSV",
        ):
            self.assertIn(token, app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.63", "600 / 600", "72 (OpenAPI 3.0)", "30 SEO Pages", "qbr.html", "/tools/qbr-scorecard", "/qbr-scorecard"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.63", "600 / 600", "72 Endpoints", "30 SEO-indexed pages", "qbr.html", "/tools/qbr-scorecard", "/qbr-scorecard"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
