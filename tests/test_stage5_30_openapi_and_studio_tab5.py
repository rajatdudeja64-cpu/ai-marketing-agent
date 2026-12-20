import unittest
from pathlib import Path
from unittest import mock
from starlette.testclient import TestClient

from api.openapi_docs import API_VERSION, build_openapi_spec
from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage530OpenApiAndStudioTests(unittest.TestCase):
    def test_openapi_json_schema_is_valid_3_0_3_and_documents_all_audit_routes(self):
        client = TestClient(app)
        res = client.get("/openapi.json")
        self.assertEqual(res.status_code, 200)
        spec = res.json()
        self.assertEqual(spec["openapi"], "3.0.3")
        self.assertEqual(spec["info"]["version"], API_VERSION)
        for route in [
            "/health",
            "/pricing",
            "/audit/spend-leak",
            "/audit/budget-pacing",
            "/audit/landing-page",
            "/audit/rsa-copy",
            "/audit/keywords-clean",
            "/proposals/generate",
            "/workflows/run",
            "/billing/webhook",
        ]:
            self.assertIn(route, spec["paths"])

    def test_interactive_api_docs_html_renders_all_endpoints_and_live_runner(self):
        client = TestClient(app)
        res = client.get("/docs")
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/html", res.headers.get("content-type", ""))
        html = res.text
        for token in [
            "StrataMark AI",
            f"v{API_VERSION}",
            "/openapi.json",
            "/audit/keywords-clean",
            "/audit/rsa-copy",
            "tryHealthBtn",
        ]:
            self.assertIn(token, html)

    def test_docs_and_openapi_remain_public_when_api_key_is_set(self):
        client = TestClient(app)
        with mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "super-secret-test-key"}):
            self.assertEqual(client.get("/openapi.json").status_code, 200)
            self.assertEqual(client.get("/docs").status_code, 200)
            self.assertEqual(client.get("/workspaces").status_code, 401)

    def test_status_page_links_to_interactive_api_docs(self):
        status_html = (ROOT / "docs" / "status.html").read_text(encoding="utf-8")
        self.assertIn("https://stratamark-ai-api.onrender.com/docs", status_html)

    def test_openapi_helper_matches_health_version(self):
        spec = build_openapi_spec()
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], spec["info"]["version"])


if __name__ == "__main__":
    unittest.main()
