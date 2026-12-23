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
    compute_workspace_guardrail_score,
    create_workspace_api_key,
    ensure_workspace,
    list_public_negative_packs,
    save_workspace_strategy_template,
    update_workspace_alert_rules,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_workspace_compliance_certificate_html

ROOT = Path(__file__).resolve().parent.parent


class Stage554ComplianceCertScoreAndNegativesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage554.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_hardened_workspace(self, wid: str = "hard-ws"):
        ws = ensure_workspace("Hardened Agency Client", workspace_id=wid, plan_tier="AGENCY", max_monthly_budget=15000, max_daily_budget=500, db_path=self.db_path)
        update_workspace_settings(
            ws["id"],
            business_name="Hardened Agency Client",
            currency="USD",
            landing_url="https://hardened.example.com/offer",
            max_monthly_budget=15000,
            max_daily_budget=500,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(
            ws["id"],
            ["free", "cheap", "jobs", "salary", "diy", "torrent", "login", "refund", "coupon", "pdf"],
            match_type="PHRASE",
            category="Core Waste",
            db_path=self.db_path,
        )
        update_workspace_alert_rules(ws["id"], budget_warn_pct=80.0, budget_critical_pct=92.0, auto_freeze_on_critical=True, db_path=self.db_path)
        save_workspace_strategy_template(ws["id"], name="Core Search Guard", vertical="B2B SaaS", db_path=self.db_path)
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_SECRET_554_NEVER_LEAK",
            instagram_account_id="178414554000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T554/B554/SECRET554",
            signing_secret="whsec_secret_554",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Read Only Metrics", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_hardened_workspace_reaches_100_score_grade_a_plus_with_sha256_seal(self):
        ws, _ = self._seed_hardened_workspace("score-100")
        res = compute_workspace_guardrail_score(ws["id"], db_path=self.db_path)
        self.assertEqual(res["score"], 100)
        self.assertEqual(res["grade"], "A+")
        self.assertEqual(len(res["pillars"]), 7)
        self.assertEqual(res["recommendations"], [])
        self.assertTrue(res["certificate_id"].startswith("SMK-CERT-"))
        self.assertEqual(len(res["verification_fingerprint_sha256"]), 16)

    def test_minimal_workspace_gets_lower_score_and_actionable_recommendations(self):
        ws = ensure_workspace("Fresh Starter Co", workspace_id="fresh-554", db_path=self.db_path)
        res = compute_workspace_guardrail_score(ws["id"], db_path=self.db_path)
        self.assertLess(res["score"], 85)
        self.assertGreaterEqual(len(res["recommendations"]), 3)
        self.assertIn(res["grade"], ("B", "C", "D"))

    def test_guardrail_score_never_leaks_vault_webhook_or_api_key_secrets(self):
        ws, raw_key = self._seed_hardened_workspace("sec-score")
        res = compute_workspace_guardrail_score(ws["id"], db_path=self.db_path)
        dumped = json.dumps(res)
        for secret in ("IGAA_SECRET_554_NEVER_LEAK", "178414554000", "SECRET554", "whsec_secret_554", raw_key):
            self.assertNotIn(secret, dumped)

    def test_guardrail_score_raises_value_error_for_unknown_workspace(self):
        with self.assertRaises(ValueError):
            compute_workspace_guardrail_score("unknown-score-554", db_path=self.db_path)

    def test_compliance_certificate_html_escapes_xss_and_embeds_sha256_seal(self):
        html_doc = build_workspace_compliance_certificate_html(
            {
                "workspace_id": "ws-cert",
                "workspace_name": "<script>alert(9)</script> Dental",
                "plan_tier": "AGENCY",
                "currency": "GBP",
                "max_monthly_budget": 10000,
                "max_daily_budget": 400,
                "score": 96,
                "grade": "A+",
                "certificate_id": "SMK-CERT-ABCDEF12",
                "verification_fingerprint_sha256": "ABCDEF1234567890",
                "pillars": [{"label": "Hard Spend Caps", "score": 25, "max_score": 25, "status": "PASS", "detail": "OK"}],
                "recommendations": [],
            },
            agency_name="<img src=x onerror=alert(1)> Digital",
        )
        self.assertNotIn("<script>alert(9)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_doc)
        self.assertIn("&lt;script&gt;alert(9)&lt;/script&gt;", html_doc)
        self.assertIn("SMK-CERT-ABCDEF12", html_doc)
        self.assertIn("ABCDEF1234567890", html_doc)
        self.assertIn("100/100 Guardrail Hygiene Achieved", html_doc)

    def test_public_negative_packs_catalog_has_6_packs_and_100_plus_unique_terms(self):
        cat = list_public_negative_packs()
        self.assertEqual(cat["pack_count"], 6)
        self.assertGreaterEqual(cat["total_unique_keywords"], 100)
        saas_only = list_public_negative_packs(vertical="saas")
        self.assertEqual(saas_only["pack_count"], 1)
        self.assertEqual(saas_only["packs"][0]["id"], "b2b_saas")

    def test_rest_public_negative_packs_json_csv_cors_and_formula_safety(self):
        with mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "master-554"}):
            client = TestClient(app)
            r_json = client.get("/tools/negative-packs", headers={"Origin": "https://rajatdudeja64-cpu.github.io"})
            self.assertEqual(r_json.status_code, 200)
            self.assertEqual(r_json.headers.get("access-control-allow-origin"), "https://rajatdudeja64-cpu.github.io")
            self.assertEqual(r_json.json()["pack_count"], 6)

            r_csv = client.get("/tools/negative-packs?format=csv&vertical=free_diy&campaign_name=%3DSUM(A1)&match_type=EXACT")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("'=SUM(A1)", r_csv.text)
            self.assertIn("Campaign Negative Exact", r_csv.text)

    def test_rest_guardrail_score_endpoint_returns_200_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, _ = self._seed_hardened_workspace("rest-score")
            client = TestClient(app)
            ok = client.get(f"/workspaces/{ws['id']}/guardrail-score")
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()["guardrail_score"]["score"], 100)
            self.assertEqual(client.get("/workspaces/missing-score-554/guardrail-score").status_code, 404)

    def test_rest_compliance_certificate_json_html_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ws, raw_key = self._seed_hardened_workspace("rest-cert")
            client = TestClient(app)

            r_json = client.get(f"/workspaces/{ws['id']}/compliance-certificate?agency_name=Northstar+Media")
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["guardrail_score"]["grade"], "A+")
            self.assertIn("Northstar Media", jb["html"])
            self.assertNotIn(raw_key, r_json.text)

            r_html = client.get(f"/workspaces/{ws['id']}/compliance-certificate?format=html")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("text/html", r_html.headers.get("content-type", ""))
            self.assertIn("guardrail-compliance-certificate.html", r_html.headers.get("content-disposition", ""))
            self.assertEqual(client.get("/workspaces/missing-cert-554/compliance-certificate").status_code, 404)

    def test_rest_score_and_certificate_enforce_api_key_header(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "cert-key-554"}),
        ):
            ws, _ = self._seed_hardened_workspace("auth-cert")
            client = TestClient(app)
            self.assertEqual(client.get(f"/workspaces/{ws['id']}/guardrail-score").status_code, 401)
            self.assertEqual(client.get(f"/workspaces/{ws['id']}/compliance-certificate").status_code, 401)
            self.assertEqual(
                client.get(f"/workspaces/{ws['id']}/guardrail-score", headers={"X-API-Key": "cert-key-554"}).status_code,
                200,
            )
            self.assertEqual(
                client.get(f"/workspaces/{ws['id']}/compliance-certificate", headers={"X-API-Key": "cert-key-554"}).status_code,
                200,
            )

    def test_health_v5_54_and_openapi_documents_53_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.54")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.54")
        self.assertGreaterEqual(len(spec["paths"]), 53)
        for path in (
            "/tools/negative-packs",
            "/workspaces/{workspace_id}/guardrail-score",
            "/workspaces/{workspace_id}/compliance-certificate",
        ):
            self.assertIn(path, spec["paths"])

    def test_public_metrics_summary_reports_53_routes_21_pages_and_420_tests(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.54")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 53)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 21)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 420)
            self.assertIn("negatives.html", body["links"]["negative_packs"])

    def test_negatives_html_structure_6_packs_schema_and_ph_badge(self):
        txt = (ROOT / "docs" / "negatives.html").read_text(encoding="utf-8")
        for token in (
            "Free, Cheap & DIY Click Traps",
            "Job Seekers, Salaries & Students",
            "B2B SaaS & Software Waste Blockers",
            "Local Clinics, Dental & MedSpa Waste",
            "D2C E-Commerce & Retail Waste",
            "Customer Support, Refunds & Info Seekers",
            "https://stratamark-ai-api.onrender.com/tools/negative-packs",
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

    def test_negatives_html_js_syntax_and_node_vm_dedupe_and_csv_formula_shield(self):
        txt = (ROOT / "docs" / "negatives.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "negatives_inline.js"
            js_file.write_text(js_match.group(1), encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitNegativePacksPage\(\);\s*$/, "");
            const ctx = { Set, Array, String, Object };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const packs = vm.runInContext("CURATED_PACKS", ctx);
            const sel = ctx.buildNegativePackSelection(["free_diy", "jobs_students"], "EXACT");
            const csv = ctx.buildNegativePacksEditorCsv("=SUM(A1)", sel.terms.slice(0, 3), "EXACT");
            console.log(JSON.stringify({ packCount: packs.length, selCount: sel.count, firstFmt: sel.formatted[0], csv }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["packCount"], 6)
            self.assertGreaterEqual(out["selCount"], 40)
            self.assertTrue(out["firstFmt"].startswith("[") and out["firstFmt"].endswith("]"))
            self.assertIn("\"'=SUM(A1)\"", out["csv"])
            self.assertIn("Campaign Negative Exact", out["csv"])

    def test_sitemap_reaches_21_urls_including_negatives_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/negatives.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 21)

    def test_core_pages_link_to_negatives_html(self):
        for fname in ("index.html", "tools.html", "sandbox.html", "benchmarks.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="negatives.html"', txt, msg=f"Missing negatives.html link in {fname}")

    def test_app_py_wires_hygiene_score_compliance_certificate_and_v5_54(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@5.54")',
            "compute_workspace_guardrail_score",
            "build_workspace_compliance_certificate_html",
            "Download Guardrail Compliance Certificate (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

    def test_guardrail_score_fingerprint_changes_when_caps_change(self):
        ws = ensure_workspace("Fingerprint Co", workspace_id="fp-554", max_monthly_budget=5000, max_daily_budget=200, db_path=self.db_path)
        r1 = compute_workspace_guardrail_score(ws["id"], db_path=self.db_path)
        update_workspace_settings(ws["id"], max_monthly_budget=9000, max_daily_budget=300, db_path=self.db_path)
        r2 = compute_workspace_guardrail_score(ws["id"], db_path=self.db_path)
        self.assertNotEqual(r1["verification_fingerprint_sha256"], r2["verification_fingerprint_sha256"])

    def test_changelog_documents_v5_54_420_tests_53_routes_21_pages(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.54", "420 / 420", "53 (OpenAPI 3.0)", "negatives.html", "/guardrail-score", "/compliance-certificate", "/tools/negative-packs"):
            self.assertIn(token, chg)

    def test_readme_documents_v5_54_420_tests_53_endpoints_21_pages(self):
        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.54", "420 / 420", "53 Endpoints", "21 SEO-indexed pages", "negatives.html", "/guardrail-score", "/compliance-certificate", "/tools/negative-packs"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
