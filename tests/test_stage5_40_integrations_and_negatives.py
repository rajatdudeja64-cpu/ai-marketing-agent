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
    NEGATIVE_KEYWORD_PACKS,
    add_workspace_negative_keywords,
    delete_workspace_negative_keyword,
    ensure_workspace,
    list_workspace_negative_keywords,
)
from utils.exports import build_workspace_negative_library_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage540IntegrationsAndNegativeLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "neg_lib.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_negative_keyword_library_crud_dedupe_and_tenant_isolation(self):
        ws_a = ensure_workspace(name="Clinic Alpha", workspace_id="clinic-alpha", db_path=self.db_path)
        ws_b = ensure_workspace(name="Clinic Beta", workspace_id="clinic-beta", db_path=self.db_path)

        res1 = add_workspace_negative_keywords(
            workspace_id=ws_a["id"],
            keywords="free, [jobs], \"salary\", FREE\ncheap",
            match_type="PHRASE",
            category="Waste Blockers",
            db_path=self.db_path,
        )
        self.assertEqual(res1["added_count"], 4)
        self.assertEqual(res1["skipped_duplicates"], 0)
        self.assertEqual(res1["total_count"], 4)

        res2 = add_workspace_negative_keywords(
            workspace_id=ws_a["id"],
            keywords=["free", "torrent"],
            match_type="EXACT",
            category="Waste Blockers",
            db_path=self.db_path,
        )
        self.assertEqual(res2["added_count"], 1)
        self.assertEqual(res2["skipped_duplicates"], 1)
        self.assertEqual(res2["total_count"], 5)

        items_a = list_workspace_negative_keywords(ws_a["id"], db_path=self.db_path)
        items_b = list_workspace_negative_keywords(ws_b["id"], db_path=self.db_path)
        self.assertEqual(len(items_a), 5)
        self.assertEqual(len(items_b), 0)

        target_id = items_a[0]["id"]
        # Cross-tenant delete MUST fail
        self.assertFalse(delete_workspace_negative_keyword(ws_b["id"], target_id, db_path=self.db_path))
        self.assertEqual(len(list_workspace_negative_keywords(ws_a["id"], db_path=self.db_path)), 5)

        # Owning workspace delete succeeds
        self.assertTrue(delete_workspace_negative_keyword(ws_a["id"], target_id, db_path=self.db_path))
        self.assertEqual(len(list_workspace_negative_keywords(ws_a["id"], db_path=self.db_path)), 4)

    def test_negative_keyword_library_rejects_invalid_match_type_and_missing_workspace(self):
        ensure_workspace(name="Valid WS", workspace_id="valid-ws", db_path=self.db_path)
        with self.assertRaises(ValueError):
            add_workspace_negative_keywords("valid-ws", ["free"], match_type="INVALID", db_path=self.db_path)
        with self.assertRaises(ValueError):
            add_workspace_negative_keywords("valid-ws", "   ,  ", db_path=self.db_path)
        with self.assertRaises(ValueError):
            add_workspace_negative_keywords("missing-ws-404", ["free"], db_path=self.db_path)
        with self.assertRaises(ValueError):
            list_workspace_negative_keywords("missing-ws-404", db_path=self.db_path)

    def test_workspace_negative_library_csv_respects_match_types_and_sanitizes_formulas(self):
        items = [
            {"keyword": "free trial", "match_type": "PHRASE"},
            {"keyword": "competitor brand", "match_type": "EXACT"},
            {"keyword": "=CMD('calc')", "match_type": "BROAD"},
        ]
        csv_text = build_workspace_negative_library_csv("+EVIL Campaign", items)
        self.assertIn("Campaign,Keyword,Criterion Type", csv_text)
        self.assertIn("'+EVIL Campaign,free trial,Campaign Negative Phrase", csv_text)
        self.assertIn("competitor brand,Campaign Negative Exact", csv_text)
        self.assertIn("'=CMD('calc'),Campaign Negative Broad", csv_text)

    def test_negatives_rest_api_post_get_csv_delete_and_tenant_isolation(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace(name="Agency One", workspace_id="agency-one", db_path=self.db_path)
            ensure_workspace(name="Agency Two", workspace_id="agency-two", db_path=self.db_path)
            client = TestClient(app)

            r_post = client.post(
                "/workspaces/agency-one/negatives",
                json={"keywords": NEGATIVE_KEYWORD_PACKS["Free & Bargain Hunters"], "match_type": "PHRASE", "category": "Starter"},
            )
            self.assertEqual(r_post.status_code, 201)
            body = r_post.json()
            self.assertEqual(body["added_count"], len(NEGATIVE_KEYWORD_PACKS["Free & Bargain Hunters"]))
            first_id = body["added"][0]["id"]

            r_get = client.get("/workspaces/agency-one/negatives")
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.json()["count"], len(NEGATIVE_KEYWORD_PACKS["Free & Bargain Hunters"]))
            self.assertIn("Free & Bargain Hunters", r_get.json()["starter_packs"])

            r_csv = client.get("/workspaces/agency-one/negatives?format=csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("agency-one-negative-library.csv", r_csv.headers.get("content-disposition", ""))
            self.assertIn("Campaign Negative Phrase", r_csv.text)

            # Cross-tenant delete blocked (404)
            r_cross_del = client.delete(f"/workspaces/agency-two/negatives/{first_id}")
            self.assertEqual(r_cross_del.status_code, 404)

            # Owner delete succeeds (200)
            r_del = client.delete(f"/workspaces/agency-one/negatives/{first_id}")
            self.assertEqual(r_del.status_code, 200)
            self.assertTrue(r_del.json()["deleted"])

            # Missing workspace -> 404
            self.assertEqual(client.get("/workspaces/no-such-ws/negatives").status_code, 404)

    def test_negatives_rest_api_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "neg-key-540"}),
        ):
            ensure_workspace(name="Protected WS", workspace_id="protected-ws", db_path=self.db_path)
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/protected-ws/negatives").status_code, 401)
            self.assertEqual(
                client.post("/workspaces/protected-ws/negatives", json={"keywords": ["free"]}).status_code,
                401,
            )
            ok = client.post(
                "/workspaces/protected-ws/negatives",
                json={"keywords": ["free"]},
                headers={"X-API-Key": "neg-key-540"},
            )
            self.assertEqual(ok.status_code, 201)

    def test_health_v5_40_and_openapi_documents_28_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.40")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 28)
        self.assertIn("/workspaces/{workspace_id}/negatives", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/negatives/{item_id}", spec["paths"])
        docs_html = client.get("/docs").text
        self.assertIn("integrations.html", docs_html)

    def test_integrations_html_has_canonical_valid_faq_jsonld_and_curl_switcher(self):
        html = (ROOT / "docs" / "integrations.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/integrations.html" />',
            html,
        )
        for token in [
            "Google Ads API v26",
            "Instagram Graph API v24.0",
            'id="intCurlCode"',
            'id="intCopyCurlBtn"',
            'data-tab="negatives"',
            'data-tab="clone"',
            "28 Endpoints",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "FAQPage")
        self.assertEqual(len(payload["mainEntity"]), 4)

    def test_sitemap_includes_integrations_html_with_11_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/integrations.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 11)

    def test_navigation_links_integrations_html_across_core_pages_and_changelog_v5_40(self):
        for fname in (
            "index.html",
            "tools.html",
            "agencies.html",
            "compare.html",
            "security.html",
            "changelog.html",
            "status.html",
        ):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="integrations.html"', html, msg=f"Missing integrations.html link in {fname}")

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.40", chg)
        self.assertIn("250 / 250", chg)
        self.assertIn("28 (OpenAPI 3.0)", chg)

    def test_app_py_and_readme_wire_negative_library_and_v5_40_250_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Reusable Workspace Negative Keyword Library", app_src)
        self.assertIn("add_workspace_negative_keywords", app_src)
        self.assertIn("build_workspace_negative_library_csv", app_src)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.40", rd)
        self.assertIn("250 / 250", rd)
        self.assertIn("integrations.html", rd)
        self.assertIn("28 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
