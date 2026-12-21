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
    delete_workspace_strategy_template,
    ensure_workspace,
    list_activity_events,
    list_workspace_strategy_templates,
    save_workspace_strategy_template,
)

ROOT = Path(__file__).resolve().parent.parent


class Stage543FaqAndStrategyTemplatesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "templates.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_strategy_templates_crud_vertical_filter_and_tenant_isolation(self):
        ws_a = ensure_workspace(name="Clinic A", workspace_id="clinic-a", db_path=self.db_path)
        ws_b = ensure_workspace(name="SaaS B", workspace_id="saas-b", db_path=self.db_path)

        t1 = save_workspace_strategy_template(
            workspace_id=ws_a["id"],
            name="Dental Implants Search",
            vertical="Local Services",
            goal="Book Consultations",
            google_ads_share=70,
            positioning="Same-week specialist care",
            offer="Free consultation",
            default_negative_pack="Free & Bargain Hunters",
            db_path=self.db_path,
        )
        t2 = save_workspace_strategy_template(
            workspace_id=ws_a["id"],
            name="SaaS Pricing Capture",
            vertical="B2B SaaS",
            google_ads_share=65,
            db_path=self.db_path,
        )
        self.assertEqual(t1["instagram_share"], 30)
        self.assertEqual(t2["instagram_share"], 35)

        all_a = list_workspace_strategy_templates(ws_a["id"], db_path=self.db_path)
        only_saas = list_workspace_strategy_templates(ws_a["id"], vertical="b2b saas", db_path=self.db_path)
        all_b = list_workspace_strategy_templates(ws_b["id"], db_path=self.db_path)
        self.assertEqual(len(all_a), 2)
        self.assertEqual(len(only_saas), 1)
        self.assertEqual(only_saas[0]["name"], "SaaS Pricing Capture")
        self.assertEqual(len(all_b), 0)

        # Cross-tenant delete MUST fail
        self.assertFalse(delete_workspace_strategy_template(ws_b["id"], t1["id"], db_path=self.db_path))
        self.assertTrue(delete_workspace_strategy_template(ws_a["id"], t1["id"], db_path=self.db_path))
        self.assertEqual(len(list_workspace_strategy_templates(ws_a["id"], db_path=self.db_path)), 1)

    def test_strategy_templates_validation_rejects_bad_share_and_missing_workspace(self):
        ensure_workspace(name="Valid WS", workspace_id="valid-ws", db_path=self.db_path)
        with self.assertRaises(ValueError):
            save_workspace_strategy_template("valid-ws", "", db_path=self.db_path)
        with self.assertRaises(ValueError):
            save_workspace_strategy_template("valid-ws", "Bad Split", google_ads_share=95, db_path=self.db_path)
        with self.assertRaises(ValueError):
            save_workspace_strategy_template("missing-ws", "Ghost", db_path=self.db_path)
        with self.assertRaises(ValueError):
            list_workspace_strategy_templates("missing-ws", db_path=self.db_path)

    def test_templates_rest_api_post_get_filter_delete_and_cross_tenant_block(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch("safety.guardrails.get_default_db_path", return_value=self.db_path),
        ):
            ensure_workspace(name="WS One", workspace_id="ws-one", db_path=self.db_path)
            ensure_workspace(name="WS Two", workspace_id="ws-two", db_path=self.db_path)
            client = TestClient(app)

            r_post = client.post(
                "/workspaces/ws-one/templates",
                json={
                    "name": "Ecom ROAS Launch",
                    "vertical": "E-Commerce",
                    "goal": "Online Sales",
                    "google_ads_share": 50,
                    "positioning": "Direct-to-consumer quality",
                    "offer": "Free shipping over $50",
                },
            )
            self.assertEqual(r_post.status_code, 201)
            tpl_id = r_post.json()["template"]["id"]
            self.assertEqual(r_post.json()["template"]["instagram_share"], 50)

            r_get = client.get("/workspaces/ws-one/templates?vertical=E-Commerce")
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.json()["count"], 1)

            # Cross-tenant delete blocked (404)
            self.assertEqual(client.delete(f"/workspaces/ws-two/templates/{tpl_id}").status_code, 404)
            # Owning delete succeeds (200)
            r_del = client.delete(f"/workspaces/ws-one/templates/{tpl_id}")
            self.assertEqual(r_del.status_code, 200)
            self.assertTrue(r_del.json()["deleted"])

            self.assertEqual(client.get("/workspaces/missing-404/templates").status_code, 404)

    def test_templates_rest_api_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "tpl-key-543"}),
        ):
            ensure_workspace(name="Auth WS", workspace_id="auth-ws", db_path=self.db_path)
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/auth-ws/templates").status_code, 401)
            ok = client.get("/workspaces/auth-ws/templates", headers={"X-API-Key": "tpl-key-543"})
            self.assertEqual(ok.status_code, 200)

    def test_templates_rest_api_logs_audit_event_on_save(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch("safety.guardrails.get_default_db_path", return_value=self.db_path),
        ):
            ensure_workspace(name="Audit WS", workspace_id="audit-ws", db_path=self.db_path)
            client = TestClient(app)
            r = client.post("/workspaces/audit-ws/templates", json={"name": "Q2 Agency Preset", "vertical": "Agency"})
            self.assertEqual(r.status_code, 201)
            events = list_activity_events(limit=10, workspace_id="audit-ws", db_path=self.db_path)
            self.assertIn("STRATEGY_TEMPLATE_SAVED", [e["action"] for e in events])

    def test_health_v5_43_and_openapi_documents_33_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.43")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 33)
        self.assertIn("/workspaces/{workspace_id}/templates", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/templates/{template_id}", spec["paths"])

    def test_faq_html_has_canonical_valid_12_item_faq_jsonld_and_live_search(self):
        html = (ROOT / "docs" / "faq.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/faq.html" />',
            html,
        )
        for token in [
            'id="faqSearchInput"',
            'id="faqMatchCount"',
            'data-cat="SAFETY"',
            'data-cat="CHANNELS"',
            'data-cat="AGENCY"',
            'data-cat="BILLING"',
            "33 documented OpenAPI 3.0.3",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "FAQPage")
        self.assertEqual(len(payload["mainEntity"]), 12)

    def test_sitemap_includes_faq_html_with_14_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/faq.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 14)

    def test_navigation_links_faq_html_across_all_10_core_pages(self):
        for fname in (
            "index.html",
            "pricing.html",
            "tools.html",
            "playbooks.html",
            "agencies.html",
            "integrations.html",
            "security.html",
            "compare.html",
            "changelog.html",
            "status.html",
        ):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="faq.html"', html, msg=f"Missing faq.html link in {fname}")

    def test_app_py_changelog_and_readme_wire_templates_and_v5_43_280_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Saved Campaign Strategy Templates", app_src)
        self.assertIn("save_workspace_strategy_template", app_src)
        self.assertIn("delete_workspace_strategy_template", app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.43", chg)
        self.assertIn("280 / 280", chg)
        self.assertIn("33 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.43", rd)
        self.assertIn("280 / 280", rd)
        self.assertIn("faq.html", rd)
        self.assertIn("33 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
