import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from starlette.testclient import TestClient

from api.server import app
from database.db import clone_workspace_template, ensure_workspace, update_workspace_settings
from database.vault import get_workspace_integrations_status, save_workspace_integrations

ROOT = Path(__file__).resolve().parent.parent


class Stage537CompareAndWorkspaceCloneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "clone_test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_clone_workspace_copies_brand_and_caps_with_zero_credentials_leaked(self):
        src = ensure_workspace(
            name="Master Dental Template",
            workspace_id="master-dental",
            plan_tier="AGENCY",
            max_monthly_budget=12000.0,
            max_daily_budget=450.0,
            monthly_budget=3500.0,
            currency="GBP",
            db_path=self.db_path,
        )
        update_workspace_settings(
            workspace_id=src["id"],
            product="Cosmetic Dentistry & Implants",
            audience="London homeowners 30-60",
            goal="Generate Leads",
            monthly_budget=3500.0,
            currency="GBP",
            landing_url="https://masterdental.co.uk/book",
            max_monthly_budget=12000.0,
            max_daily_budget=450.0,
            db_path=self.db_path,
        )
        save_workspace_integrations(
            workspace_id=src["id"],
            instagram_account_id="178414000999",
            instagram_access_token="EAA_SUPER_SECRET_SOURCE_TOKEN_12345",
            google_ads_customer_id="731-579-5729",
            google_ads_refresh_token="1//SECRET_GADS_REFRESH_999",
            db_path=self.db_path,
        )

        cloned = clone_workspace_template(
            source_workspace_id=src["id"],
            new_name="Bright Smile Manchester",
            copy_budget_caps=True,
            copy_brand_profile=True,
            db_path=self.db_path,
        )
        new_id = cloned["workspace"]["id"]
        self.assertEqual(new_id, "bright-smile-manchester")
        self.assertEqual(cloned["cloned_from"], "master-dental")
        self.assertFalse(cloned["credentials_copied"])
        self.assertFalse(cloned["history_copied"])
        self.assertEqual(cloned["settings"]["product"], "Cosmetic Dentistry & Implants")
        self.assertEqual(cloned["settings"]["currency"], "GBP")
        self.assertEqual(cloned["settings"]["max_monthly_budget"], 12000.0)
        self.assertEqual(cloned["settings"]["max_daily_budget"], 450.0)

        # CRITICAL SECURITY INVARIANT: Cloned workspace MUST have ZERO connected tokens or IDs!
        src_vault = get_workspace_integrations_status(src["id"], db_path=self.db_path)
        self.assertTrue(src_vault["has_instagram_token"])
        self.assertTrue(src_vault["has_google_ads_token"])
        new_vault = get_workspace_integrations_status(new_id, db_path=self.db_path)
        self.assertFalse(new_vault["has_instagram_token"])
        self.assertFalse(new_vault["has_google_ads_token"])
        self.assertEqual(new_vault["instagram_account_id"], "")
        self.assertEqual(new_vault["google_ads_customer_id"], "")

    def test_clone_workspace_without_caps_or_brand_uses_safe_defaults(self):
        ensure_workspace(
            name="Source Co",
            workspace_id="src-co",
            plan_tier="PRO",
            max_monthly_budget=50000.0,
            max_daily_budget=2500.0,
            db_path=self.db_path,
        )
        cloned = clone_workspace_template(
            source_workspace_id="src-co",
            new_name="Blank Client",
            copy_budget_caps=False,
            copy_brand_profile=False,
            db_path=self.db_path,
        )
        self.assertEqual(cloned["settings"]["max_monthly_budget"], 25000.0)
        self.assertEqual(cloned["settings"]["max_daily_budget"], 1000.0)
        self.assertEqual(cloned["settings"]["product"], "")
        self.assertEqual(cloned["settings"]["currency"], "USD")

    def test_clone_workspace_rejects_missing_source_and_duplicate_target(self):
        with self.assertRaises(ValueError):
            clone_workspace_template("non-existent-ws", "New Client", db_path=self.db_path)

        ensure_workspace(name="Alpha", workspace_id="alpha", db_path=self.db_path)
        clone_workspace_template("alpha", "Beta", db_path=self.db_path)
        with self.assertRaises(ValueError):
            clone_workspace_template("alpha", "Beta", db_path=self.db_path)

    def test_post_workspaces_clone_endpoint_201_404_409_422(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace(
                name="Agency Base",
                workspace_id="agency-base",
                plan_tier="AGENCY",
                max_monthly_budget=15000.0,
                max_daily_budget=500.0,
                db_path=self.db_path,
            )
            client = TestClient(app)
            r_ok = client.post(
                "/workspaces/agency-base/clone",
                json={"new_name": "Client One UK", "copy_budget_caps": True, "copy_brand_profile": True},
            )
            self.assertEqual(r_ok.status_code, 201)
            body = r_ok.json()
            self.assertEqual(body["workspace"]["id"], "client-one-uk")
            self.assertFalse(body["credentials_copied"])

            r_dup = client.post("/workspaces/agency-base/clone", json={"new_name": "Client One UK"})
            self.assertEqual(r_dup.status_code, 409)

            r_404 = client.post("/workspaces/does-not-exist/clone", json={"new_name": "Ghost Client"})
            self.assertEqual(r_404.status_code, 404)

            r_422 = client.post("/workspaces/agency-base/clone", json={"new_name": ""})
            self.assertEqual(r_422.status_code, 422)

    def test_health_v5_37_and_openapi_documents_24_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.37")
        spec = client.get("/openapi.json").json()
        self.assertEqual(len(spec["paths"]), 24)
        self.assertIn("/workspaces/{workspace_id}/clone", spec["paths"])

    def test_compare_html_has_canonical_valid_faq_jsonld_and_calculator(self):
        html = (ROOT / "docs" / "compare.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/compare.html" />',
            html,
        )
        for token in [
            "StrataMark AI vs. Traditional Agencies vs. Generic AI Wrappers",
            'id="cmpSpendSlider"',
            'id="cmpSavePro"',
            'id="cmpSaveAgency"',
            "10-Point Side-by-Side Guardrail",
            "Always PAUSED",
            "Always DRAFT",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "FAQPage")
        self.assertEqual(len(payload["mainEntity"]), 3)

    def test_sitemap_includes_compare_html_with_8_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/compare.html", sm)
        self.assertEqual(sm.count("<loc>"), 8)

    def test_navigation_links_compare_html_across_core_pages(self):
        for fname in ("index.html", "tools.html", "changelog.html"):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="compare.html"', html, msg=f"Missing compare.html link in {fname}")

    def test_changelog_includes_v5_37_and_220_tests(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.37", chg)
        self.assertIn("220 / 220", chg)
        self.assertIn("24 (OpenAPI 3.0)", chg)

    def test_app_py_wires_workspace_template_cloner(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("clone_workspace_template", app_src)
        self.assertIn("Clone Active Workspace as Client Template", app_src)
        self.assertIn("encrypted tokens & client history are never copied", app_src)


if __name__ == "__main__":
    unittest.main()
