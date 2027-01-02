"""Stage 5.84 (v5.84) tests — Instagram Reels, Hook & Bio-Link Funnel Guardrail Auditor (114 OpenAPI Routes, 51 SEO Pages, 1,020/1,020 CI Tests)."""

from __future__ import annotations

import json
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
    ensure_workspace,
    evaluate_instagram_funnel_guardrail_audit,
    init_db,
    run_workspace_instagram_funnel_audit,
    update_workspace_settings,
)
from utils.exports import build_instagram_funnel_audit_csv, build_instagram_funnel_audit_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage584InstagramFunnel114Routes1020Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage584.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "igf-ws", currency: str = "GBP", budget: float = 4000.0) -> str:
        ensure_workspace(
            name="LondonStudio UK",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonStudio UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_calm_48h_ig_engine_scores_100_a_plus(self):
        rep = evaluate_instagram_funnel_guardrail_audit(
            posts_per_week=3,
            min_hours_between_posts=48,
            reel_3s_hook_retention_pct=74.0,
            draft_approval_gate_enforced=True,
            cta_funnel_mode="bio_link_sticker",
            story_link_stickers_weekly=4,
            carousel_save_rate_pct=4.5,
            native_upload_no_watermarks=True,
            utm_bio_tracking_enabled=True,
            boosted_post_hard_cap_locked=True,
            retargeting_audience_synced=True,
            monthly_ig_boost_spend=3040.0,
            currency="USD",
            account_handle="@stratamark.ai",
        )
        self.assertEqual(rep["ig_funnel_score"], 100)
        self.assertEqual(rep["ig_funnel_grade"], "A+")
        self.assertEqual(rep["status_label"], "CALM IG FUNNEL LOCKED")
        self.assertEqual(rep["ig_funnel_tier"], "High-Converting Calm Engine")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_noisy_unattributed_feed_scores_grade_f_20(self):
        rep = evaluate_instagram_funnel_guardrail_audit(
            posts_per_week=12,
            min_hours_between_posts=6,
            reel_3s_hook_retention_pct=34.0,
            draft_approval_gate_enforced=False,
            cta_funnel_mode="none",
            story_link_stickers_weekly=0,
            carousel_save_rate_pct=0.8,
            native_upload_no_watermarks=False,
            utm_bio_tracking_enabled=False,
            boosted_post_hard_cap_locked=False,
            retargeting_audience_synced=False,
            monthly_ig_boost_spend=1500.0,
            currency="USD",
            account_handle="@unstructured.brand",
        )
        self.assertEqual(rep["ig_funnel_grade"], "F")
        self.assertEqual(rep["ig_funnel_score"], 20)
        self.assertEqual(rep["ig_funnel_tier"], "Noisy Unattributed Feed")
        self.assertEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_uk_creator_watch_tier_scores_70(self):
        rep = evaluate_instagram_funnel_guardrail_audit(
            posts_per_week=6,
            min_hours_between_posts=24,
            reel_3s_hook_retention_pct=52.0,
            draft_approval_gate_enforced=True,
            cta_funnel_mode="bio_link_only",
            story_link_stickers_weekly=1,
            carousel_save_rate_pct=2.0,
            native_upload_no_watermarks=False,
            utm_bio_tracking_enabled=True,
            boosted_post_hard_cap_locked=True,
            retargeting_audience_synced=True,
            monthly_ig_boost_spend=1216.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertEqual(rep["ig_funnel_tier"], "Growing Organic Funnel (Watch)")
        self.assertEqual(rep["ig_funnel_score"], 70)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_instagram_funnel_guardrail_audit(monthly_ig_boost_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_currency_cta_mode_rates_and_spend(self):
        rep = evaluate_instagram_funnel_guardrail_audit(
            currency="ADA",
            cta_funnel_mode="spam_mode",
            posts_per_week=999,
            min_hours_between_posts=999,
            reel_3s_hook_retention_pct=999.0,
            story_link_stickers_weekly=999,
            carousel_save_rate_pct=999.0,
            monthly_ig_boost_spend=-100.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["cta_funnel_mode"], "none")
        self.assertEqual(rep["summary"]["posts_per_week"], 42)
        self.assertEqual(rep["summary"]["min_hours_between_posts"], 168)
        self.assertEqual(rep["summary"]["reel_3s_hook_retention_pct"], 100.0)
        self.assertEqual(rep["summary"]["story_link_stickers_weekly"], 50)
        self.assertEqual(rep["summary"]["carousel_save_rate_pct"], 50.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ig_boost_spend"], 100.0)

    def test_06_csv_export_draft_review_and_formula_injection_safe(self):
        rep = evaluate_instagram_funnel_guardrail_audit(account_handle="=CMD|' /C calc'!A0")
        csv_doc = build_instagram_funnel_audit_csv(rep)
        self.assertIn("Instagram Handle,Rule Type,IG Funnel Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Draft Review", csv_doc)
        self.assertIn("'=CMD", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_instagram_funnel_guardrail_audit(account_handle="<script>alert('ig')</script>@brand")
        html_doc = build_instagram_funnel_audit_html(rep, agency_name="<b>ReelOps</b>")
        self.assertNotIn("<script>alert('ig')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;ReelOps&lt;/b&gt;", html_doc)
        self.assertIn("DRAFT Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_instagram_pillars(self):
        rep = evaluate_instagram_funnel_guardrail_audit(account_handle="@berlin.growth", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Instagram Reels, Hook & Bio-Link Funnel Guardrail Audit — @berlin.growth", md)
        self.assertIn("Calm 48h Cadence & Anti-Cannibalization Shield", md)
        self.assertIn("Boosted-Post Hard Spend Cap & Retargeting Sync", md)

    def test_09_workspace_audit_grounds_currency_budget_and_seal(self):
        ws_id = self._seed_ws("igf-cert-ws", currency="INR", budget=304000.0)
        rep = run_workspace_instagram_funnel_audit(ws_id, db_path=self.db_path)
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["ig_funnel_score"], 100)
        self.assertEqual(rep["ig_funnel_grade"], "A+")
        self.assertTrue(rep["certificate_id"])

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_instagram_funnel_audit("missing-ws-584", db_path=self.db_path)

    def test_11_public_api_113th_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "posts_per_week": 3,
            "min_hours_between_posts": 48,
            "reel_3s_hook_retention_pct": 74.0,
            "draft_approval_gate_enforced": True,
            "cta_funnel_mode": "bio_link_sticker",
            "story_link_stickers_weekly": 4,
            "carousel_save_rate_pct": 4.5,
            "native_upload_no_watermarks": True,
            "utm_bio_tracking_enabled": True,
            "boosted_post_hard_cap_locked": True,
            "retargeting_audience_synced": True,
            "monthly_ig_boost_spend": 3040.0,
            "currency": "USD",
            "account_handle": "@stratamark.ai",
        }
        r_json = client.post("/tools/instagram-funnel-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.90")
        self.assertEqual(jb["instagram_funnel_audit"]["ig_funnel_score"], 100)
        self.assertEqual(jb["instagram_funnel_audit"]["ig_funnel_grade"], "A+")

        r_html = client.post("/tools/instagram-funnel-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("@stratamark.ai", r_html.text)

        r_csv = client.post("/tools/instagram-funnel-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Draft Review", r_csv.text)

        r_md = client.post("/tools/instagram-funnel-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Instagram Reels, Hook & Bio-Link Funnel Guardrail Audit", r_md.text)

    def test_12_public_api_instagram_funnel_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/instagram-funnel-auditor", json={"monthly_ig_boost_spend": -100})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_114th_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-igf-ws", currency="EUR", budget=6080.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/instagram-funnel-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.90")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["instagram_funnel_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/instagram-funnel-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Draft Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/instagram-funnel-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("@londonstudiouk", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/instagram-funnel-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Instagram Reels, Hook & Bio-Link Funnel Guardrail Audit", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-584/instagram-funnel-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_114th_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-igf-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage584-1020tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/instagram-funnel-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/instagram-funnel-audit",
                json={},
                headers={"X-API-Key": "stage584-1020tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_114_routes_and_v5_84(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.90")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.90")
        self.assertGreaterEqual(len(spec["paths"]), 114)
        self.assertIn("/tools/instagram-funnel-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/instagram-funnel-audit", spec["paths"])

    def test_16_public_metrics_summary_reports_1020_tests_114_routes_51_pages(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.90")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 114)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 51)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 1020)
            self.assertIn("instagram-funnel-audit.html", body["links"]["instagram_funnel_auditor"])

    def test_17_instagram_funnel_html_51st_page_seo_safari_grid_and_schema(self):
        txt = (ROOT / "docs" / "instagram-funnel-audit.html").read_text(encoding="utf-8")
        for token in (
            "Instagram Reels, Hook &amp; Bio-Link Funnel Guardrail Auditor",
            "51st Free SEO Page",
            "1,020 CI Tests",
            'data-igf-preset="leaky_spam_ig_us"',
            'data-igf-preset="uk_creator_watch"',
            'data-igf-preset="calm_engine_in"',
            "align-items:end;",
            "https://stratamark-ai-api.onrender.com/tools/instagram-funnel-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/instagram-funnel-audit.html",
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

    def test_18_instagram_funnel_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "instagram-funnel-audit.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateInstagramFunnelAudit", "buildInstagramFunnelCsv", "buildInstagramFunnelMarkdown", "buildInstagramFunnelPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateInstagramFunnelAudit(IGF_PRESETS.calm_engine_in);\n"
                + "const r2 = evaluateInstagramFunnelAudit(IGF_PRESETS.leaky_spam_ig_us);\n"
                + "const r3 = evaluateInstagramFunnelAudit(IGF_PRESETS.uk_creator_watch);\n"
                + "const csv = buildInstagramFunnelCsv(r2);\n"
                + "const md = buildInstagramFunnelMarkdown(r1);\n"
                + "const h = buildInstagramFunnelPrintHtml(r2, 'Agency');\n"
                + "if (r1.ig_funnel_score !== 100 || r1.ig_funnel_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.ig_funnel_grade !== 'F' || r2.ig_funnel_score !== 20) throw new Error('Expected Feed F 20');\n"
                + "if (r3.ig_funnel_tier !== 'Growing Organic Funnel (Watch)' || r3.ig_funnel_score !== 70) throw new Error('Expected Watch 70');\n"
                + "if (!csv.includes(',Draft Review')) throw new Error('Missing Draft Review');\n"
                + "if (!md.includes('@stratamark.ai')) throw new Error('Missing MD handle');\n"
                + "if (!h.includes('6-Pillar Instagram Funnel Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE584_1020TESTS_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE584_1020TESTS_OK", proc.stdout)

    def test_19_sitemap_51_urls_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 51)
        self.assertIn("/instagram-funnel-audit.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("instagram-funnel-audit.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.84", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("instagram-funnel-audit.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 1020)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 114)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 51)

    def test_20_control_center_app_py_wires_instagram_funnel_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_instagram_funnel_audit",
            "build_instagram_funnel_audit_html",
            "build_instagram_funnel_audit_csv",
            "dl_instagram_funnel_html_",
            "dl_instagram_funnel_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
