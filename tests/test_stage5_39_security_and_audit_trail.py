import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.auth import invite_workspace_member
from database.db import (
    ensure_workspace,
    get_workspace_compliance_audit_trail,
    save_activity_event,
    update_workspace_settings,
)
from database.vault import save_workspace_integrations
from utils.exports import build_compliance_audit_trail_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage539SecurityTrustCenterAndAuditTrailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "compliance_trail.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_compliance_audit_trail_aggregates_posture_rbac_and_strips_all_secrets(self):
        ws = ensure_workspace(
            name="Northstar PPC Agency",
            workspace_id="northstar-ppc",
            plan_tier="AGENCY",
            max_monthly_budget=15000.0,
            max_daily_budget=500.0,
            monthly_budget=3000.0,
            currency="USD",
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=ws["id"],
            product="Google Ads + Instagram Growth",
            audience="B2B Founders",
            db_path=self.db_path,
        )
        secret_ig = "EAAB_ULTRA_SECRET_IG_TOKEN_98765"
        secret_pw = "SuperStrongPass123!"
        save_workspace_integrations(
            workspace_id=ws["id"],
            instagram_account_id="178414555",
            instagram_access_token=secret_ig,
            db_path=self.db_path,
        )
        invite_workspace_member(
            workspace_id=ws["id"],
            email="owner@northstar.test",
            full_name="Alex Owner",
            password=secret_pw,
            role="OWNER",
            db_path=self.db_path,
        )
        invite_workspace_member(
            workspace_id=ws["id"],
            email="client@northstar.test",
            full_name="Jamie Viewer",
            password=secret_pw,
            role="VIEWER",
            db_path=self.db_path,
        )
        save_activity_event(
            timestamp="2026-12-21T10:00:00+00:00",
            status="BLOCKED",
            action="BUDGET_CAP_GUARDRAIL",
            details={"requested": 20000, "access_token": "LEAKED_IF_NOT_REDACTED"},
            workspace_id=ws["id"],
            db_path=self.db_path,
        )

        trail = get_workspace_compliance_audit_trail(ws["id"], limit=20, db_path=self.db_path)
        self.assertEqual(trail["workspace_id"], "northstar-ppc")
        self.assertEqual(trail["compliance_score"], 100)
        self.assertEqual(trail["compliance_grade"], "A+")
        self.assertTrue(trail["guardrail_posture"]["within_monthly_cap"])
        self.assertEqual(trail["guardrail_posture"]["google_ads_default_status"], "PAUSED")
        self.assertEqual(trail["guardrail_posture"]["instagram_default_status"], "DRAFT")
        self.assertTrue(trail["guardrail_posture"]["zero_credential_clone_policy"])
        self.assertEqual(trail["vault_status"]["connected_channels"], 1)
        self.assertEqual(trail["access_control"]["total_members"], 2)
        self.assertEqual(trail["access_control"]["role_counts"]["OWNER"], 1)
        self.assertEqual(trail["access_control"]["role_counts"]["VIEWER"], 1)
        self.assertEqual(trail["activity_summary"]["blocked_events"], 1)

        serialized = json.dumps(trail)
        self.assertNotIn(secret_ig, serialized)
        self.assertNotIn(secret_pw, serialized)
        self.assertNotIn("LEAKED_IF_NOT_REDACTED", serialized)
        self.assertNotIn("fernet:", serialized)
        self.assertIn("[REDACTED]", serialized)

    def test_compliance_audit_trail_rejects_missing_workspace(self):
        with self.assertRaises(ValueError):
            get_workspace_compliance_audit_trail("nonexistent-ws-999", db_path=self.db_path)

    def test_compliance_audit_trail_csv_sanitizes_formulas_and_excludes_secrets(self):
        ws = ensure_workspace(
            name="=CMD('calc')",
            workspace_id="formula-safe-ws",
            plan_tier="PRO",
            db_path=self.db_path,
        )
        save_activity_event(
            timestamp="2026-12-21T10:10:00+00:00",
            status="COMPLETED",
            action="+HYPERLINK(\"http://evil\")",
            details={"note": "@SUM(A1:A2)", "refresh_token": "SECRET_SHOULD_VANISH"},
            workspace_id=ws["id"],
            db_path=self.db_path,
        )
        trail = get_workspace_compliance_audit_trail(ws["id"], db_path=self.db_path)
        csv_out = build_compliance_audit_trail_csv(trail)
        self.assertIn("Section,Control / Timestamp,Status,Value / Details", csv_out)
        self.assertIn("'+HYPERLINK", csv_out)
        self.assertNotIn("SECRET_SHOULD_VANISH", csv_out)
        self.assertIn("Fernet AES-128-CBC", csv_out)

    def test_get_workspace_audit_trail_endpoint_json_csv_and_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace(
                name="Summit Digital",
                workspace_id="summit-digital",
                plan_tier="AGENCY",
                db_path=self.db_path,
            )
            client = TestClient(app)

            res_json = client.get("/workspaces/summit-digital/audit-trail?limit=15")
            self.assertEqual(res_json.status_code, 200)
            payload = res_json.json()["audit_trail"]
            self.assertEqual(payload["workspace_id"], "summit-digital")
            self.assertIn("compliance_score", payload)

            res_csv = client.get("/workspaces/summit-digital/audit-trail?format=csv")
            self.assertEqual(res_csv.status_code, 200)
            self.assertIn("text/csv", res_csv.headers.get("content-type", ""))
            self.assertIn("summit-digital-compliance-audit-trail.csv", res_csv.headers.get("content-disposition", ""))
            self.assertIn("Guardrail Compliance Score", res_csv.text)

            res_404 = client.get("/workspaces/missing-ws-404/audit-trail")
            self.assertEqual(res_404.status_code, 404)

    def test_get_workspace_audit_trail_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "test-compliance-key-539"}),
        ):
            ensure_workspace(name="Locked WS", workspace_id="locked-ws", db_path=self.db_path)
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/locked-ws/audit-trail").status_code, 401)
            ok = client.get(
                "/workspaces/locked-ws/audit-trail",
                headers={"X-API-Key": "test-compliance-key-539"},
            )
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_39_and_openapi_documents_26_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.39")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 26)
        self.assertIn("/workspaces/{workspace_id}/audit-trail", spec["paths"])
        docs_html = client.get("/docs").text
        self.assertIn("security.html", docs_html)

    def test_security_html_has_canonical_valid_faq_jsonld_and_threat_simulator(self):
        html = (ROOT / "docs" / "security.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/security.html" />',
            html,
        )
        for token in [
            "Zero Unauthorized Ad Spend",
            'id="secSimTitle"',
            'id="secSimBadge"',
            'data-sc="budget"',
            'data-sc="clone"',
            'data-sc="csv"',
            "Fernet AES-128",
            "/workspaces/{id}/audit-trail",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "FAQPage")
        self.assertEqual(len(payload["mainEntity"]), 4)

    def test_sitemap_includes_security_html_with_10_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/security.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 10)

    def test_navigation_links_security_html_across_core_pages_and_changelog_v5_39(self):
        for fname in ("index.html", "tools.html", "agencies.html", "compare.html", "changelog.html", "status.html"):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="security.html"', html, msg=f"Missing security.html link in {fname}")

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.39", chg)
        self.assertIn("240 / 240", chg)
        self.assertIn("26 (OpenAPI 3.0)", chg)

    def test_app_py_and_readme_wire_compliance_audit_trail_and_v5_39(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("get_workspace_compliance_audit_trail", app_src)
        self.assertIn("Download Compliance Audit Trail (JSON)", app_src)
        self.assertIn("Download Compliance Audit Trail (CSV)", app_src)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.39", rd)
        self.assertIn("240 / 240", rd)
        self.assertIn("security.html", rd)
        self.assertIn("26 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
