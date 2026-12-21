import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    ensure_workspace,
    get_workspace_compliance_audit_trail,
    list_activity_events,
    list_campaign_signoffs,
    record_campaign_signoff,
)
from utils.exports import build_campaign_signoffs_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage542PlaybooksAndSignoffLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "signoffs.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_campaign_signoff_enforces_paused_draft_and_tenant_isolation(self):
        ws_a = ensure_workspace(
            name="Bright Smile Clinic",
            workspace_id="bright-smile",
            max_monthly_budget=6000.0,
            max_daily_budget=250.0,
            db_path=self.db_path,
        )
        ws_b = ensure_workspace(name="Other Client", workspace_id="other-client", db_path=self.db_path)

        r_gads = record_campaign_signoff(
            workspace_id=ws_a["id"],
            campaign_name="Dental Implants Search",
            approver_name="Dr. Maya Patel",
            channel="Google Ads",
            approver_role="OWNER",
            monthly_cap=3000.0,
            daily_cap=120.0,
            preflight_score=96,
            notes="Verified negative blockers.",
            db_path=self.db_path,
        )
        self.assertEqual(r_gads["launch_status"], "PAUSED")
        self.assertEqual(r_gads["approver_role"], "OWNER")

        r_ig = record_campaign_signoff(
            workspace_id=ws_a["id"],
            campaign_name="January Reels Sprint",
            approver_name="Sam Editor",
            channel="Instagram",
            approver_role="EDITOR",
            preflight_score=92,
            db_path=self.db_path,
        )
        self.assertEqual(r_ig["launch_status"], "DRAFT")
        self.assertEqual(r_ig["monthly_cap"], 6000.0)

        self.assertEqual(len(list_campaign_signoffs(ws_a["id"], db_path=self.db_path)), 2)
        self.assertEqual(len(list_campaign_signoffs(ws_b["id"], db_path=self.db_path)), 0)

    def test_record_campaign_signoff_blocks_viewer_role_and_over_cap_budgets(self):
        ws = ensure_workspace(
            name="Capped Brand",
            workspace_id="capped-brand",
            max_monthly_budget=4000.0,
            max_daily_budget=150.0,
            db_path=self.db_path,
        )
        with self.assertRaises(PermissionError):
            record_campaign_signoff(
                workspace_id=ws["id"],
                campaign_name="Unauthorized Launch",
                approver_name="Client Viewer",
                approver_role="VIEWER",
                db_path=self.db_path,
            )
        with self.assertRaises(ValueError):
            record_campaign_signoff(
                workspace_id=ws["id"],
                campaign_name="Over Cap Launch",
                approver_name="Owner",
                approver_role="OWNER",
                monthly_cap=9999.0,
                db_path=self.db_path,
            )
        with self.assertRaises(ValueError):
            record_campaign_signoff(
                workspace_id="missing-ws-404",
                campaign_name="Test",
                approver_name="Owner",
                db_path=self.db_path,
            )

    def test_compliance_audit_trail_includes_recorded_campaign_signoffs(self):
        ws = ensure_workspace(name="Audit Proof LLC", workspace_id="audit-proof", db_path=self.db_path)
        record_campaign_signoff(
            workspace_id=ws["id"],
            campaign_name="Q1 Search Launch",
            approver_name="Elena Owner",
            channel="Google Ads",
            approver_role="OWNER",
            preflight_score=98,
            db_path=self.db_path,
        )
        trail = get_workspace_compliance_audit_trail(ws["id"], db_path=self.db_path)
        self.assertEqual(trail["campaign_signoffs"]["total_signoffs"], 1)
        self.assertEqual(trail["campaign_signoffs"]["recent_signoffs"][0]["campaign_name"], "Q1 Search Launch")

    def test_campaign_signoffs_csv_sanitizes_spreadsheet_formulas(self):
        csv_text = build_campaign_signoffs_csv(
            "=EVIL_WS",
            [
                {
                    "id": 7,
                    "signed_at": "2026-12-21T15:00:00+00:00",
                    "campaign_name": "+HYPERLINK('http://bad')",
                    "channel": "Google Ads",
                    "approver_name": "@admin",
                    "approver_role": "OWNER",
                    "monthly_cap": 2000.0,
                    "daily_cap": 75.0,
                    "preflight_score": 95,
                    "launch_status": "PAUSED",
                    "notes": "-1+1",
                }
            ],
        )
        self.assertIn("'=EVIL_WS", csv_text)
        self.assertIn("'+HYPERLINK", csv_text)
        self.assertIn("'@admin", csv_text)
        self.assertIn("'-1+1", csv_text)
        self.assertIn("PAUSED", csv_text)

    def test_signoffs_rest_api_post_get_csv_viewer_403_and_missing_404(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch("safety.guardrails.get_default_db_path", return_value=self.db_path),
        ):
            ensure_workspace(
                name="Northstar Agency",
                workspace_id="northstar-ag",
                max_monthly_budget=8000.0,
                max_daily_budget=300.0,
                db_path=self.db_path,
            )
            client = TestClient(app)

            r_viewer = client.post(
                "/workspaces/northstar-ag/signoffs",
                json={"campaign_name": "Blocked Test", "approver_name": "Client", "approver_role": "VIEWER"},
            )
            self.assertEqual(r_viewer.status_code, 403)

            r_post = client.post(
                "/workspaces/northstar-ag/signoffs",
                json={
                    "campaign_name": "B2B SaaS Exact Search",
                    "approver_name": "Rajat Owner",
                    "channel": "Google Ads",
                    "approver_role": "OWNER",
                    "monthly_cap": 3500.0,
                    "daily_cap": 120.0,
                    "preflight_score": 97,
                    "notes": "All negatives verified",
                },
            )
            self.assertEqual(r_post.status_code, 201)
            self.assertEqual(r_post.json()["signoff"]["launch_status"], "PAUSED")

            r_get = client.get("/workspaces/northstar-ag/signoffs")
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.json()["count"], 1)

            r_csv = client.get("/workspaces/northstar-ag/signoffs?format=csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("northstar-agency-campaign-signoffs.csv", r_csv.headers.get("content-disposition", ""))
            self.assertIn("B2B SaaS Exact Search", r_csv.text)

            events = list_activity_events(limit=10, workspace_id="northstar-ag", db_path=self.db_path)
            self.assertIn("CAMPAIGN_LAUNCH_SIGNED_OFF", [e["action"] for e in events])

            self.assertEqual(client.get("/workspaces/missing-404/signoffs").status_code, 404)

    def test_signoffs_rest_api_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "signoff-key-542"}),
        ):
            ensure_workspace(name="Keyed WS", workspace_id="keyed-ws", db_path=self.db_path)
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/keyed-ws/signoffs").status_code, 401)
            ok = client.get("/workspaces/keyed-ws/signoffs", headers={"X-API-Key": "signoff-key-542"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_42_and_openapi_documents_31_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.42")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 31)
        self.assertIn("/workspaces/{workspace_id}/signoffs", spec["paths"])

    def test_playbooks_html_has_canonical_valid_faq_jsonld_and_vertical_filter(self):
        html = (ROOT / "docs" / "playbooks.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/playbooks.html" />',
            html,
        )
        for token in [
            'data-cat="LOCAL"',
            'data-cat="SAAS"',
            'data-cat="ECOM"',
            "Local Clinics",
            "B2B SaaS",
            "E-Commerce / D2C",
            "index.html#budgetSplitTool",
            "index.html#roasTool",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "FAQPage")
        self.assertEqual(len(payload["mainEntity"]), 3)

    def test_sitemap_includes_playbooks_html_with_13_urls_and_nav_links(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/playbooks.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 13)

        for fname in (
            "index.html",
            "pricing.html",
            "tools.html",
            "agencies.html",
            "integrations.html",
            "security.html",
            "compare.html",
            "changelog.html",
            "status.html",
        ):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="playbooks.html"', html, msg=f"Missing playbooks.html link in {fname}")

    def test_app_py_changelog_and_readme_wire_signoffs_and_v5_42_270_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Human Campaign Sign-Off & Approval Ledger", app_src)
        self.assertIn("record_campaign_signoff", app_src)
        self.assertIn("build_campaign_signoffs_csv", app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.42", chg)
        self.assertIn("270 / 270", chg)
        self.assertIn("31 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.42", rd)
        self.assertIn("270 / 270", rd)
        self.assertIn("playbooks.html", rd)
        self.assertIn("31 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
