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
    PROPOSAL_VERTICAL_PRESETS,
    add_workspace_negative_keywords,
    build_public_client_proposal_deck,
    build_workspace_proposal_deck,
    create_workspace_api_key,
    ensure_workspace,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations
from utils.exports import build_client_proposal_deck_html

ROOT = Path(__file__).resolve().parent.parent


class Stage561ProposalDeck560Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "stage561.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_ws(self, wid: str = "prop-ws-561"):
        ws = ensure_workspace(
            "BrightSmile Dental",
            workspace_id=wid,
            plan_tier="PRO",
            max_monthly_budget=4000,
            max_daily_budget=125,
            db_path=self.db_path,
        )
        update_workspace_settings(
            ws["id"],
            business_name="BrightSmile Dental",
            currency="USD",
            landing_url="https://brightsmile.example.com/",
            max_monthly_budget=4000,
            max_daily_budget=125,
            db_path=self.db_path,
        )
        add_workspace_negative_keywords(
            ws["id"],
            keywords=[f"free dental {i}" for i in range(15)],
            match_type="PHRASE",
            category="Free Seekers",
            db_path=self.db_path,
        )
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_PROP_SECRET_561",
            instagram_account_id="178414561000",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T561/B561/SECRET561",
            signing_secret="whsec_prop_561",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Proposal Key", scope="READ_ONLY", db_path=self.db_path)
        return ws, minted["api_key"]

    def test_public_proposal_deck_computes_safe_daily_cap_waste_and_roadmap(self):
        deck = build_public_client_proposal_deck(
            agency_name="Apex Digital",
            client_name="BrightSmile Dental",
            vertical="local_clinic",
            currency="USD",
            monthly_ad_spend=3000,
            current_waste_pct=28,
            proposed_retainer=1200,
            google_ads_share_pct=70,
        )
        self.assertEqual(deck["agency_name"], "Apex Digital")
        self.assertEqual(deck["client_name"], "BrightSmile Dental")
        self.assertAlmostEqual(deck["budget_plan"]["safe_daily_cap"], round(3000 / 30.4, 2), places=2)
        self.assertEqual(deck["budget_plan"]["google_ads_budget"], 2100.0)
        self.assertEqual(deck["budget_plan"]["instagram_budget"], 900.0)
        self.assertEqual(deck["roi_projection"]["monthly_waste_reclaimed"], 840.0)
        self.assertEqual(deck["roi_projection"]["annual_waste_reclaimed"], 10080.0)
        self.assertEqual(len(deck["four_week_rollout"]), 4)
        self.assertEqual(len(deck["safety_guarantees"]), 4)
        self.assertIn("PAUSED", deck["markdown_proposal"])

    def test_public_proposal_deck_supports_all_four_verticals_and_four_currencies(self):
        self.assertEqual(len(PROPOSAL_VERTICAL_PRESETS), 4)
        for v_key in PROPOSAL_VERTICAL_PRESETS:
            deck = build_public_client_proposal_deck(vertical=v_key)
            self.assertEqual(deck["vertical"], v_key)
        for cur, sym in (("USD", "$"), ("GBP", "£"), ("EUR", "€"), ("INR", "₹")):
            deck = build_public_client_proposal_deck(currency=cur)
            self.assertEqual(deck["currency"], cur)
            self.assertEqual(deck["symbol"], sym)
        fallback = build_public_client_proposal_deck(vertical="unknown", currency="ZZZ")
        self.assertEqual(fallback["vertical"], "local_clinic")
        self.assertEqual(fallback["currency"], "USD")

    def test_public_proposal_deck_handles_zero_retainer_safely(self):
        deck = build_public_client_proposal_deck(proposed_retainer=0, monthly_ad_spend=2000)
        self.assertEqual(deck["roi_projection"]["proposed_retainer"], 0.0)
        self.assertEqual(deck["roi_projection"]["estimated_payback_days"], 1)
        self.assertGreater(deck["roi_projection"]["waste_recovery_multiple"], 0)

    def test_workspace_proposal_deck_uses_stored_caps_and_excludes_secrets(self):
        ws, api_key = self._seed_ws("prop-secret-561")
        deck = build_workspace_proposal_deck(ws["id"], agency_name="NorthStar Ads", vertical="b2b_saas", db_path=self.db_path)
        self.assertEqual(deck["workspace_id"], ws["id"])
        self.assertEqual(deck["client_name"], "BrightSmile Dental")
        self.assertEqual(deck["budget_plan"]["monthly_ad_spend"], 4000.0)
        self.assertGreaterEqual(deck["saved_negatives_count"], 15)
        self.assertTrue(deck["security_attestation"]["secrets_excluded"])
        dumped = json.dumps(deck)
        for secret in ("IGAA_PROP_SECRET_561", "whsec_prop_561", "SECRET561", api_key):
            self.assertNotIn(secret, dumped)

    def test_workspace_proposal_deck_raises_for_missing_workspace(self):
        with self.assertRaises(ValueError):
            build_workspace_proposal_deck("missing-ws-561", db_path=self.db_path)

    def test_proposal_deck_html_escapes_xss_payloads_and_excludes_secrets(self):
        ws, api_key = self._seed_ws("prop-xss-561")
        deck = build_workspace_proposal_deck(
            ws["id"],
            agency_name='<script>alert("ag")</script>',
            db_path=self.db_path,
        )
        deck["client_name"] = 'Clinic <img src=x onerror=alert(1)>'
        doc = build_client_proposal_deck_html(deck)
        self.assertNotIn('<script>alert("ag")</script>', doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("30-Day Guardrail-Protected Rollout Plan", doc)
        for secret in ("IGAA_PROP_SECRET_561", "whsec_prop_561", api_key):
            self.assertNotIn(secret, doc)

    def test_api_public_proposal_deck_returns_json_html_and_markdown_formats(self):
        client = TestClient(app)
        payload = {
            "agency_name": "ScaleSafe Agency",
            "client_name": "Metro Ortho",
            "vertical": "local_clinic",
            "currency": "GBP",
            "monthly_ad_spend": 4000,
            "proposed_retainer": 1000,
        }
        rj = client.post("/tools/proposal-deck", json=payload)
        self.assertEqual(rj.status_code, 200)
        jb = rj.json()
        self.assertEqual(jb["version"], "5.63")
        self.assertEqual(jb["proposal_deck"]["currency"], "GBP")
        self.assertIn("ScaleSafe Agency", jb["html"])

        rh = client.post("/tools/proposal-deck?format=html", json=payload)
        self.assertEqual(rh.status_code, 200)
        self.assertIn("text/html", rh.headers.get("content-type", ""))
        self.assertIn("Metro Ortho", rh.text)

        rm = client.post("/tools/proposal-deck?format=markdown", json=payload)
        self.assertEqual(rm.status_code, 200)
        self.assertIn("text/markdown", rm.headers.get("content-type", ""))
        self.assertIn("# ScaleSafe Agency", rm.text)

    def test_api_public_proposal_deck_rejects_invalid_spend_with_422(self):
        client = TestClient(app)
        res = client.post("/tools/proposal-deck", json={"monthly_ad_spend": -50})
        self.assertEqual(res.status_code, 422)

    def test_api_workspace_proposal_deck_returns_json_html_and_markdown_secret_free(self):
        ws, api_key = self._seed_ws("prop-api-561")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            rj = client.post(
                f"/workspaces/{ws['id']}/proposal-deck",
                json={"agency_name": "Summit Growth", "proposed_retainer": 950},
            )
            self.assertEqual(rj.status_code, 200)
            jb = rj.json()
            self.assertEqual(jb["version"], "5.63")
            self.assertEqual(jb["proposal_deck"]["agency_name"], "Summit Growth")
            for secret in ("IGAA_PROP_SECRET_561", "whsec_prop_561", api_key):
                self.assertNotIn(secret, rj.text)

            rh = client.post(f"/workspaces/{ws['id']}/proposal-deck?format=html", json={})
            self.assertEqual(rh.status_code, 200)
            self.assertIn("text/html", rh.headers.get("content-type", ""))
            self.assertIn("BrightSmile Dental", rh.text)

            rm = client.post(f"/workspaces/{ws['id']}/proposal-deck?format=markdown", json={})
            self.assertEqual(rm.status_code, 200)
            self.assertIn("text/markdown", rm.headers.get("content-type", ""))

    def test_api_workspace_proposal_deck_enforces_api_key_and_404_unknown_workspace(self):
        ws, _ = self._seed_ws("prop-auth-561")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "prop-key-561"}):
            client = TestClient(app)
            self.assertEqual(client.post(f"/workspaces/{ws['id']}/proposal-deck", json={}).status_code, 401)
            self.assertEqual(
                client.post(
                    "/workspaces/nonexistent-561/proposal-deck",
                    headers={"X-API-Key": "prop-key-561"},
                    json={},
                ).status_code,
                404,
            )
            self.assertEqual(
                client.post(
                    f"/workspaces/{ws['id']}/proposal-deck",
                    headers={"X-API-Key": "prop-key-561"},
                    json={},
                ).status_code,
                200,
            )

    def test_api_workspace_proposal_deck_accepts_empty_body(self):
        ws, _ = self._seed_ws("prop-empty-561")
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            r = client.post(f"/workspaces/{ws['id']}/proposal-deck")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["proposal_deck"]["workspace_id"], ws["id"])

    def test_health_v5_61_reaches_68_openapi_endpoints(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.63")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.63")
        self.assertGreaterEqual(len(spec["paths"]), 68)
        self.assertIn("/tools/proposal-deck", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/proposal-deck", spec["paths"])

    def test_public_metrics_summary_reports_560_tests_68_routes_28_pages_and_proposal_link(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            client = TestClient(app)
            body = client.get("/metrics/public-summary").json()
            self.assertEqual(body["version"], "5.63")
            self.assertGreaterEqual(body["milestones"]["openapi_endpoints"], 68)
            self.assertGreaterEqual(body["milestones"]["seo_indexed_pages"], 28)
            self.assertGreaterEqual(body["milestones"]["automated_ci_tests"], 560)
            self.assertIn("proposal.html", body["links"]["proposal_builder"])

    def test_proposal_html_structure_4_presets_schema_ph_badge_and_zero_dm_spam(self):
        txt = (ROOT / "docs" / "proposal.html").read_text(encoding="utf-8")
        for token in (
            "10-Second Client Google Ads Proposal Deck",
            'data-pr-preset="local_clinic"',
            'data-pr-preset="b2b_saas"',
            'data-pr-preset="d2c_ecommerce"',
            'data-pr-preset="home_services"',
            "https://stratamark-ai-api.onrender.com/tools/proposal-deck",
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

    def test_proposal_html_js_syntax_and_node_vm_presets_share_url_and_xss_safe_print(self):
        txt = (ROOT / "docs" / "proposal.html").read_text(encoding="utf-8")
        js_match = re.search(r"<script>(.*?)</script>", txt, re.S)
        self.assertIsNotNone(js_match)
        js_src = js_match.group(1)
        for fn in ("evaluateProposalDeck", "buildProposalShareQuery", "buildProposalMarkdown", "buildProposalPrintHtml"):
            self.assertIn(f"function {fn}(", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            js_file = Path(self.tmp.name) / "proposal_inline.js"
            js_file.write_text(js_src, encoding="utf-8")
            chk = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
            const fs = require("fs");
            const vm = require("vm");
            const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binitProposalPage\(\);\s*$/, "");
            const ctx = { Array, String, Number, Math, Object, RegExp, parseInt, encodeURIComponent };
            vm.createContext(ctx);
            vm.runInContext(src, ctx);
            const presets = vm.runInContext("PR_PRESETS", ctx);
            const clinic = ctx.evaluateProposalDeck({ agency_name: "Apex", vertical: "local_clinic", currency: "USD", ...presets.local_clinic });
            const saas = ctx.evaluateProposalDeck({ agency_name: "Apex", vertical: "b2b_saas", currency: "GBP", ...presets.b2b_saas });
            const q = ctx.buildProposalShareQuery(clinic);
            const md = ctx.buildProposalMarkdown(saas);
            const html = ctx.buildProposalPrintHtml({ ...clinic, client_name: "<script>bad</script>" });
            console.log(JSON.stringify({ presetKeys: Object.keys(presets).length, clinic, saas, q, md, html }));
            """
            proc = subprocess.run([node_bin, "-e", harness, str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["presetKeys"], 4)
            self.assertEqual(out["clinic"]["annual_waste_reclaimed"], 10080)
            self.assertEqual(out["saas"]["symbol"], "£")
            self.assertIn("agency=Apex", out["q"])
            self.assertIn("MetricPulse Cloud", out["md"])
            self.assertNotIn("<script>bad</script>", out["html"])

    def test_proposal_html_uses_scoped_pr_classes_without_global_roi_collision(self):
        txt = (ROOT / "docs" / "proposal.html").read_text(encoding="utf-8")
        self.assertIn("pr-preset-btn", txt)
        self.assertNotIn("roi-plan-btn", txt)

    def test_sitemap_reaches_28_urls_including_proposal_html(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/proposal.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 28)

    def test_core_pages_link_to_proposal_html(self):
        for fname in ("index.html", "tools.html", "guardrails.html", "anomaly.html", "demo.html", "checklist.html", "changelog.html"):
            txt = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="proposal.html"', txt, msg=f"Missing proposal.html link in {fname}")

    def test_reel6_staged_assets_exist_for_proposal_launch(self):
        self.assertTrue((ROOT / "docs" / "assets" / "reels" / "reel-6-proposal.mp4").is_file())
        self.assertTrue((ROOT / "docs" / "assets" / "reels" / "reel-6-cover.jpg").is_file())

    def test_app_py_changelog_and_readme_document_v5_61_560_tests_68_routes_28_pages(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        for token in (
            'init_sentry_telemetry(release="stratamark-ai@',
            "build_workspace_proposal_deck",
            "build_client_proposal_deck_html",
            "Download 10-Second Client Proposal Deck (HTML/PDF)",
        ):
            self.assertIn(token, app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.61", "560 / 560", "68 OpenAPI 3.0.3 endpoints", "proposal.html", "/tools/proposal-deck", "/proposal-deck"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("proposal.html", "/tools/proposal-deck", "/proposal-deck"):
            self.assertIn(token, rd)


if __name__ == "__main__":
    unittest.main()
