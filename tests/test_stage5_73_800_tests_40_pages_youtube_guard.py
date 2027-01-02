"""Stage 5.73 (v5.73) tests — DOUBLE HISTORIC MILESTONE: 800/800 CI Tests + 40 SEO Pages + 92 OpenAPI Routes (YouTube & Demand Gen Placement Waste Auditor)."""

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
    add_workspace_negative_keywords,
    ensure_workspace,
    evaluate_google_ads_youtube_guard,
    init_db,
    run_workspace_youtube_guard_audit,
    update_workspace_settings,
)
from utils.exports import build_youtube_guard_csv, build_youtube_guard_html

ROOT = Path(__file__).resolve().parents[1]


class TestStage573YoutubeGuard800Tests40Pages(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage573.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "yt-ws", currency: str = "GBP", budget: float = 4800.0) -> str:
        ensure_workspace(
            name="LondonClinic Video UK",
            workspace_id=wid,
            plan_tier="AGENCY",
            max_monthly_budget=budget,
            monthly_budget=budget,
            currency=currency,
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=wid,
            business_name="LondonClinic Video UK",
            currency=currency,
            monthly_budget=budget,
            max_monthly_budget=budget,
            db_path=self.db_path,
        )
        return wid

    def test_01_strict_locked_youtube_scores_100_a_plus(self):
        rep = evaluate_google_ads_youtube_guard(
            kids_channels_excluded=True,
            kids_placement_spend_pct=0.0,
            tv_screens_excluded=True,
            tv_spend_pct=0.0,
            mobile_apps_excluded=True,
            video_partners_disabled=True,
            inventory_type="limited",
            frequency_cap_per_week=3,
            skippable_hook_under_5s=True,
            has_vertical_9_16_shorts=True,
            has_landscape_16_9_video=True,
            cta_overlay_configured=True,
            existing_customers_excluded=True,
            excluded_placements_count=180,
            monthly_ad_spend=6080.0,
            currency="USD",
            campaign_name="Strict YouTube Direct",
        )
        self.assertEqual(rep["youtube_score"], 100)
        self.assertEqual(rep["youtube_grade"], "A+")
        self.assertEqual(rep["brand_safety_tier"], "Strict Lock")
        self.assertEqual(rep["summary"]["estimated_monthly_waste"], 0.0)
        self.assertEqual(rep["summary"]["pillars_passed"], 6)

    def test_02_unprotected_kids_tv_gvp_bleed_scores_grade_f(self):
        rep = evaluate_google_ads_youtube_guard(
            kids_channels_excluded=False,
            kids_placement_spend_pct=32.0,
            tv_screens_excluded=False,
            tv_spend_pct=25.0,
            mobile_apps_excluded=False,
            video_partners_disabled=False,
            inventory_type="expanded",
            frequency_cap_per_week=0,
            skippable_hook_under_5s=False,
            has_vertical_9_16_shorts=False,
            has_landscape_16_9_video=False,
            cta_overlay_configured=False,
            existing_customers_excluded=False,
            excluded_placements_count=0,
            monthly_ad_spend=10000.0,
            currency="USD",
            campaign_name="Unprotected Kids Bleed",
        )
        self.assertEqual(rep["youtube_grade"], "F")
        self.assertLess(rep["youtube_score"], 30)
        self.assertIn("Exposed", rep["brand_safety_tier"])
        self.assertGreater(rep["summary"]["estimated_monthly_waste"], 4000.0)
        self.assertLessEqual(rep["summary"]["waste_pct_of_spend"], 58.0)

    def test_03_partial_demand_gen_shield_moderate_tier(self):
        rep = evaluate_google_ads_youtube_guard(
            kids_channels_excluded=True,
            kids_placement_spend_pct=3.5,
            tv_screens_excluded=True,
            tv_spend_pct=5.0,
            mobile_apps_excluded=False,
            video_partners_disabled=False,
            inventory_type="standard",
            frequency_cap_per_week=5,
            skippable_hook_under_5s=True,
            has_vertical_9_16_shorts=False,
            has_landscape_16_9_video=True,
            cta_overlay_configured=True,
            existing_customers_excluded=True,
            excluded_placements_count=30,
            monthly_ad_spend=3500.0,
            currency="GBP",
        )
        self.assertEqual(rep["symbol"], "£")
        self.assertIn(rep["brand_safety_tier"], ("Moderate Shield", "Exposed — Placement Bleed"))
        self.assertGreaterEqual(rep["youtube_score"], 55)
        self.assertLess(rep["youtube_score"], 95)

    def test_04_multi_currency_symbols_and_safe_30_4x_cap(self):
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            rep = evaluate_google_ads_youtube_guard(monthly_ad_spend=3040.0, currency=cur)
            self.assertEqual(rep["currency"], cur)
            self.assertEqual(rep["symbol"], sym)
            self.assertAlmostEqual(rep["summary"]["safe_daily_cap_30_4x"], 100.0, places=2)

    def test_05_clamping_invalid_inventory_currency_and_negative_spend(self):
        rep = evaluate_google_ads_youtube_guard(
            kids_placement_spend_pct=999.0,
            tv_spend_pct=-20.0,
            inventory_type="bogus",
            currency="XYZ",
            monthly_ad_spend=-500.0,
        )
        self.assertEqual(rep["currency"], "USD")
        self.assertEqual(rep["summary"]["inventory_type"], "expanded")
        self.assertEqual(rep["summary"]["kids_placement_spend_pct"], 80.0)
        self.assertEqual(rep["summary"]["tv_spend_pct"], 0.0)
        self.assertGreaterEqual(rep["summary"]["monthly_ad_spend"], 100.0)

    def test_06_csv_export_paused_review_and_formula_injection_safe(self):
        rep = evaluate_google_ads_youtube_guard(campaign_name="=SUM(A1:A5)")
        csv_doc = build_youtube_guard_csv(rep)
        self.assertIn("Campaign,Rule Type,Placement / Target,Scope,Recommended Remediation,Status", csv_doc)
        self.assertIn(",Paused Review", csv_doc)
        self.assertIn("'=SUM", csv_doc)

    def test_07_html_export_xss_escaping_and_secret_free(self):
        rep = evaluate_google_ads_youtube_guard(campaign_name="<script>alert('yt')</script>Video")
        html_doc = build_youtube_guard_html(rep, agency_name="<b>Agency</b>")
        self.assertNotIn("<script>alert('yt')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert", html_doc)
        self.assertIn("&lt;b&gt;Agency&lt;/b&gt;", html_doc)
        self.assertIn("PAUSED Review Default", html_doc)

    def test_08_markdown_report_contains_all_6_pillars(self):
        rep = evaluate_google_ads_youtube_guard(campaign_name="BerlinSaaS Video", currency="EUR")
        md = rep["markdown_report"]
        self.assertIn("# Google Ads YouTube & Demand Gen Placement Waste Audit — BerlinSaaS Video", md)
        self.assertIn("Kids Channel & Nursery-Rhyme Placement Shield", md)
        self.assertIn("Customer Exclusions & Placement Blocklist", md)

    def test_09_workspace_audit_grounds_currency_budget_and_saved_exclusions(self):
        ws_id = self._seed_ws("yt-excl-ws", currency="INR", budget=240000.0)
        add_workspace_negative_keywords(
            ws_id,
            [f"kids rhyme {i}" for i in range(60)],
            match_type="PHRASE",
            db_path=self.db_path,
        )
        rep = run_workspace_youtube_guard_audit(
            ws_id,
            kids_placement_spend_pct=0.0,
            tv_spend_pct=0.0,
            inventory_type="limited",
            db_path=self.db_path,
        )
        self.assertEqual(rep["workspace_id"], ws_id)
        self.assertEqual(rep["currency"], "INR")
        self.assertEqual(rep["symbol"], "₹")
        self.assertEqual(rep["saved_workspace_negatives_count"], 60)
        self.assertEqual(rep["youtube_score"], 100)
        self.assertEqual(rep["youtube_grade"], "A+")

    def test_10_workspace_audit_missing_workspace_raises(self):
        with self.assertRaises(ValueError):
            run_workspace_youtube_guard_audit("missing-ws-573", db_path=self.db_path)

    def test_11_public_api_91st_route_all_four_formats(self):
        client = TestClient(app)
        payload = {
            "kids_channels_excluded": True,
            "kids_placement_spend_pct": 0.0,
            "tv_screens_excluded": True,
            "tv_spend_pct": 0.0,
            "mobile_apps_excluded": True,
            "video_partners_disabled": True,
            "inventory_type": "limited",
            "frequency_cap_per_week": 3,
            "skippable_hook_under_5s": True,
            "has_vertical_9_16_shorts": True,
            "has_landscape_16_9_video": True,
            "cta_overlay_configured": True,
            "existing_customers_excluded": True,
            "excluded_placements_count": 120,
            "monthly_ad_spend": 6080.0,
            "currency": "USD",
            "campaign_name": "Locked YouTube API",
        }
        r_json = client.post("/tools/youtube-placement-auditor", json=payload)
        self.assertEqual(r_json.status_code, 200)
        jb = r_json.json()
        self.assertEqual(jb["version"], "5.93")
        self.assertEqual(jb["youtube_guard_audit"]["youtube_score"], 100)
        self.assertEqual(jb["youtube_guard_audit"]["youtube_grade"], "A+")

        r_html = client.post("/tools/youtube-placement-auditor?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("Locked YouTube API", r_html.text)

        r_csv = client.post("/tools/youtube-placement-auditor?format=csv", json=payload)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])
        self.assertIn(",Paused Review", r_csv.text)

        r_md = client.post("/tools/youtube-placement-auditor?format=markdown", json=payload)
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("text/markdown", r_md.headers["content-type"])
        self.assertIn("# Google Ads YouTube & Demand Gen", r_md.text)

    def test_12_public_api_youtube_auditor_rejects_negative_spend_422(self):
        client = TestClient(app)
        r = client.post("/tools/youtube-placement-auditor", json={"monthly_ad_spend": -50})
        self.assertEqual(r.status_code, 422)

    def test_13_workspace_api_92nd_route_all_formats_and_404(self):
        ws_id = self._seed_ws("api-yt-ws", currency="EUR", budget=5000.0)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r_json = client.post(f"/workspaces/{ws_id}/youtube-placement-audit", json={})
            self.assertEqual(r_json.status_code, 200)
            jb = r_json.json()
            self.assertEqual(jb["version"], "5.93")
            self.assertEqual(jb["workspace_id"], ws_id)
            self.assertEqual(jb["youtube_guard_audit"]["currency"], "EUR")

            r_csv = client.post(f"/workspaces/{ws_id}/youtube-placement-audit?format=csv", json={})
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn(",Paused Review", r_csv.text)

            r_html = client.post(f"/workspaces/{ws_id}/youtube-placement-audit?format=html", json={})
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("LondonClinic Video UK", r_html.text)

            r_md = client.post(f"/workspaces/{ws_id}/youtube-placement-audit?format=markdown", json={})
            self.assertEqual(r_md.status_code, 200)
            self.assertIn("# Google Ads YouTube & Demand Gen", r_md.text)

            r_404 = client.post("/workspaces/missing-ws-573/youtube-placement-audit", json={})
            self.assertEqual(r_404.status_code, 404)

    def test_14_workspace_api_92nd_route_enforces_api_key_auth(self):
        ws_id = self._seed_ws("auth-yt-ws", currency="USD")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage573-800tests-key"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws_id}/youtube-placement-audit", json={}).status_code, 401)
            r_ok = client.post(
                f"/workspaces/{ws_id}/youtube-placement-audit",
                json={},
                headers={"X-API-Key": "stage573-800tests-key"},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_15_openapi_spec_reaches_92_routes_and_v5_73(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.93")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.93")
        self.assertGreaterEqual(len(spec["paths"]), 92)
        self.assertIn("/tools/youtube-placement-auditor", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/youtube-placement-audit", spec["paths"])

    def test_16_public_metrics_summary_smashes_800_tests_40_pages_92_routes(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.93")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 92)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 40)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 800)
            self.assertIn("youtube-guard.html", body["links"]["youtube_placement_auditor"])

    def test_17_youtube_guard_html_structure_presets_schema_ph_badge_no_dm_spam(self):
        txt = (ROOT / "docs" / "youtube-guard.html").read_text(encoding="utf-8")
        for token in (
            "Google Ads YouTube &amp; Demand Gen Placement Waste Auditor",
            'data-yt-preset="kids_tv_bleed_us"',
            'data-yt-preset="uk_demand_gen_partial"',
            'data-yt-preset="locked_shorts_in"',
            "https://stratamark-ai-api.onrender.com/tools/youtube-placement-auditor",
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/youtube-guard.html",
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

    def test_18_youtube_guard_html_js_syntax_and_node_vm_execution(self):
        txt = (ROOT / "docs" / "youtube-guard.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateYoutubeGuard", "buildYoutubeGuardCsv", "buildYoutubeGuardMarkdown", "buildYoutubeGuardPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            probe = (
                js_src
                + "\n"
                + "const r1 = evaluateYoutubeGuard(YT_PRESETS.locked_shorts_in);\n"
                + "const r2 = evaluateYoutubeGuard(YT_PRESETS.kids_tv_bleed_us);\n"
                + "const csv = buildYoutubeGuardCsv(r2);\n"
                + "const md = buildYoutubeGuardMarkdown(r1);\n"
                + "const h = buildYoutubeGuardPrintHtml(r2, 'Agency');\n"
                + "if (r1.youtube_score !== 100 || r1.youtube_grade !== 'A+') throw new Error('Expected 100 A+');\n"
                + "if (r2.youtube_grade !== 'F' || !r2.brand_safety_tier.includes('Exposed')) throw new Error('Expected Exposed F');\n"
                + "if (!csv.includes(',Paused Review')) throw new Error('Missing Paused Review');\n"
                + "if (!md.includes('KalaCraft')) throw new Error('Missing MD campaign');\n"
                + "if (!h.includes('6-Pillar Breakdown')) throw new Error('Missing print HTML');\n"
                + "console.log('NODE_VM_STAGE573_OK');\n"
            )
            proc = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=True)
            self.assertIn("NODE_VM_STAGE573_OK", proc.stdout)

    def test_19_sitemap_40_urls_milestone_nav_changelog_and_readme_synced(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreaterEqual(sitemap.count("<loc>"), 40)
        self.assertIn("/youtube-guard.html</loc>", sitemap)

        for rel in ("docs/index.html", "docs/tools.html", "docs/changelog.html"):
            self.assertIn("youtube-guard.html", (ROOT / rel).read_text(encoding="utf-8"))

        changelog = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.73", changelog)
        self.assertIn("DOUBLE MILESTONE", changelog)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("youtube-guard.html", readme)
        m_tests = re.search(r"`(\d+)\s*/\s*\1`\s*Tests", readme)
        self.assertIsNotNone(m_tests)
        self.assertGreaterEqual(int(m_tests.group(1)), 800)
        m_routes = re.search(r"`(\d+)`\s*OpenAPI Routes", readme)
        self.assertIsNotNone(m_routes)
        self.assertGreaterEqual(int(m_routes.group(1)), 92)
        m_pages = re.search(r"`(\d+)`\s*SEO Pages", readme)
        self.assertIsNotNone(m_pages)
        self.assertGreaterEqual(int(m_pages.group(1)), 40)

    def test_20_control_center_app_py_wires_youtube_guard_downloads_and_sentry(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            "run_workspace_youtube_guard_audit",
            "build_youtube_guard_html",
            "build_youtube_guard_csv",
            "dl_youtube_guard_html_",
            "dl_youtube_guard_csv_",
            'init_sentry_telemetry(release="stratamark-ai@5.',
        ):
            self.assertIn(token, app_src)


if __name__ == "__main__":
    unittest.main()
