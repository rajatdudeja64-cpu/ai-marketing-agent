import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    create_workspace_api_key,
    ensure_workspace,
    get_launch_readiness_checklist,
    update_workspace_webhook_config,
)
from database.vault import save_workspace_integrations

ROOT = Path(__file__).resolve().parent.parent


class Stage550LaunchReadinessMilestoneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "launch_350.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_launch_readiness_checklist_reports_100_score_and_all_8_guardrails(self):
        ensure_workspace("Launch Ready Org", workspace_id="launch-ws", db_path=self.db_path)
        res = get_launch_readiness_checklist(db_path=self.db_path)

        self.assertEqual(res["launch_status"], "READY")
        self.assertEqual(res["readiness_score"], 100)
        self.assertEqual(res["guardrails_passed"], 8)
        self.assertEqual(res["guardrails_total"], 8)
        self.assertEqual(len(res["checks"]), 8)

        g = res["guardrails"]
        self.assertTrue(g["hard_spend_caps_enforced"])
        self.assertTrue(g["google_ads_paused_default"])
        self.assertTrue(g["instagram_draft_default"])
        self.assertTrue(g["fernet_vault_enabled"])
        self.assertTrue(g["ssrf_webhook_guard_active"])
        self.assertTrue(g["scoped_api_keys_sha256"])
        self.assertEqual(g["storage_backend"], "sqlite")
        self.assertEqual(res["counts"]["total_workspaces"], 2)
        self.assertEqual(res["counts"]["seo_pages_count"], 17)
        self.assertEqual(res["counts"]["free_tools_count"], 12)
        self.assertEqual(res["counts"]["automated_ci_tests_count"], 350)
        self.assertEqual(res["product_hunt_url"], "https://www.producthunt.com/products/stratamark-ai")

    def test_launch_readiness_checklist_never_leaks_vault_webhook_or_api_key_secrets(self):
        ws = ensure_workspace("Secret Vault Org", workspace_id="sec-ws-550", db_path=self.db_path)
        save_workspace_integrations(
            ws["id"],
            instagram_access_token="IGAA_SUPER_SECRET_TOKEN_550",
            instagram_account_id="178414000000550",
            google_ads_refresh_token="1//GADS_SECRET_REFRESH_550",
            google_ads_customer_id="123-456-7890",
            db_path=self.db_path,
        )
        update_workspace_webhook_config(
            ws["id"],
            endpoint_url="https://hooks.slack.com/services/T000/B000/SECRETWEBHOOK550",
            channel_type="slack",
            signing_secret="whsec_super_secret_550",
            enabled=True,
            db_path=self.db_path,
        )
        minted = create_workspace_api_key(ws["id"], label="Launch CI Reader", scope="READ_ONLY", db_path=self.db_path)

        checklist = get_launch_readiness_checklist(db_path=self.db_path)
        dumped = json.dumps(checklist)
        for sensitive in (
            "IGAA_SUPER_SECRET_TOKEN_550",
            "GADS_SECRET_REFRESH_550",
            "SECRETWEBHOOK550",
            "whsec_super_secret_550",
            minted["api_key"],
            "178414000000550",
        ):
            self.assertNotIn(sensitive, dumped)

    def test_launch_readiness_reflects_billing_webhook_signature_env_without_exposing_value(self):
        with mock.patch.dict(os.environ, {"BILLING_WEBHOOK_SECRET": "whsec_live_dodo_99999"}):
            res = get_launch_readiness_checklist(db_path=self.db_path)
        self.assertEqual(res["guardrails"]["billing_webhook_signature_mode"], "ENFORCED_HMAC_STANDARD_WEBHOOKS")
        self.assertNotIn("whsec_live_dodo_99999", json.dumps(res))

    def test_public_readiness_endpoint_returns_200_with_cors_and_43_openapi_count(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace("API Ready Co", workspace_id="api-ready-550", db_path=self.db_path)
            client = TestClient(app)
            res = client.get(
                "/readiness/launch-checklist",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(
                res.headers.get("access-control-allow-origin"),
                "https://rajatdudeja64-cpu.github.io",
            )
            body = res.json()
            self.assertEqual(body["launch_status"], "READY")
            self.assertEqual(body["readiness_score"], 100)
            self.assertEqual(body["version"], "5.50")
            self.assertGreaterEqual(body["openapi_endpoints_count"], 43)
            self.assertIn("storage", body)
            self.assertIn("telemetry", body)

    def test_public_readiness_endpoint_remains_accessible_when_master_api_key_is_set(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "master-secret-550"}),
        ):
            client = TestClient(app)
            res = client.get("/readiness/launch-checklist")
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("master-secret-550", res.text)
            # Protected routes still require X-API-Key
            self.assertEqual(client.get("/workspaces").status_code, 401)

    def test_health_v5_50_and_openapi_documents_43_paths_including_readiness(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.50")
        spec = client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "5.50")
        self.assertGreaterEqual(len(spec["paths"]), 43)
        self.assertIn("/readiness/launch-checklist", spec["paths"])

    def test_status_html_wires_live_readiness_check_and_product_hunt_dark_badge(self):
        html = (ROOT / "docs" / "status.html").read_text(encoding="utf-8")
        for token in (
            "https://stratamark-ai-api.onrender.com/readiness/launch-checklist",
            'id="readinessBadge"',
            'id="readinessMeta"',
            'id="rawReadinessJson"',
            "Product Hunt Launch Readiness (v5.50)",
            "https://www.producthunt.com/products/stratamark-ai",
            "post_id=1376259",
            "theme=dark",
        ):
            self.assertIn(token, html)

    def test_changelog_and_readme_document_v5_50_350_tests_and_43_endpoints(self):
        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        for token in ("v5.50", "350 / 350", "43 (OpenAPI 3.0)", "/readiness/launch-checklist"):
            self.assertIn(token, chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("v5.50", "350 / 350", "43 Endpoints", "/readiness/launch-checklist"):
            self.assertIn(token, rd)

    def test_app_py_sentry_release_updated_to_v5_50(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('init_sentry_telemetry(release="stratamark-ai@5.50")', app_src)

    def test_launch_day_story_7_asset_exists_and_is_valid_jpeg(self):
        story_path = ROOT / "docs" / "assets" / "stories" / "story-7-product-hunt-launch.jpg"
        self.assertTrue(story_path.exists(), msg="Missing Launch Day Story #7 JPEG")
        raw = story_path.read_bytes()
        self.assertGreater(len(raw), 50_000)
        self.assertEqual(raw[:2], b"\xff\xd8")


if __name__ == "__main__":
    unittest.main()
