import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    clone_workspace_template,
    create_workspace_api_key,
    ensure_workspace,
    get_workspace_compliance_audit_trail,
    list_workspace_api_keys,
    revoke_workspace_api_key,
    verify_workspace_api_key,
)

ROOT = Path(__file__).resolve().parent.parent


class Stage549ScopedApiKeysAndProductHuntBadgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "apikeys_340.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_workspace_api_key_returns_once_and_list_never_exposes_raw_or_hash(self):
        ws = ensure_workspace("Agency Key Co", workspace_id="ak-co", db_path=self.db_path)
        minted = create_workspace_api_key(ws["id"], label="Zapier Reporting", scope="READ_ONLY", db_path=self.db_path)

        raw = minted["api_key"]
        self.assertTrue(raw.startswith("smk_live_"))
        self.assertEqual(minted["scope"], "READ_ONLY")
        self.assertTrue(minted["masked_key"].endswith("••••"))

        listed = list_workspace_api_keys(ws["id"], db_path=self.db_path)
        self.assertEqual(len(listed), 1)
        dumped = json.dumps(listed)
        self.assertNotIn(raw, dumped)
        self.assertNotIn("key_hash", dumped)
        self.assertEqual(listed[0]["label"], "Zapier Reporting")

    def test_verify_workspace_api_key_enforces_scope_hierarchy_and_updates_last_used(self):
        ws = ensure_workspace("Scope Corp", workspace_id="scope-ws", db_path=self.db_path)
        k_ro = create_workspace_api_key(ws["id"], "Read Only Bot", scope="READ_ONLY", db_path=self.db_path)
        k_rw = create_workspace_api_key(ws["id"], "Editor Sync", scope="READ_WRITE", db_path=self.db_path)
        k_ad = create_workspace_api_key(ws["id"], "Admin Automation", scope="ADMIN", db_path=self.db_path)

        v_ro = verify_workspace_api_key(k_ro["api_key"], workspace_id=ws["id"], required_scope="READ_ONLY", db_path=self.db_path)
        self.assertIsNotNone(v_ro)
        self.assertTrue(bool(v_ro["last_used_at"]))
        self.assertIsNone(verify_workspace_api_key(k_ro["api_key"], workspace_id=ws["id"], required_scope="READ_WRITE", db_path=self.db_path))

        self.assertIsNotNone(verify_workspace_api_key(k_rw["api_key"], workspace_id=ws["id"], required_scope="READ_WRITE", db_path=self.db_path))
        self.assertIsNone(verify_workspace_api_key(k_rw["api_key"], workspace_id=ws["id"], required_scope="ADMIN", db_path=self.db_path))

        self.assertIsNotNone(verify_workspace_api_key(k_ad["api_key"], workspace_id=ws["id"], required_scope="ADMIN", db_path=self.db_path))
        self.assertIsNone(verify_workspace_api_key("smk_live_invalid_token_123", workspace_id=ws["id"], db_path=self.db_path))

    def test_api_key_strict_tenant_isolation_revocation_and_zero_credential_clone(self):
        ws_a = ensure_workspace("Alpha Key Tenant", workspace_id="ak-alpha", db_path=self.db_path)
        ws_b = ensure_workspace("Beta Key Tenant", workspace_id="ak-beta", db_path=self.db_path)

        minted_a = create_workspace_api_key(ws_a["id"], "Alpha CI", scope="ADMIN", db_path=self.db_path)

        # Alpha key rejected for Beta workspace
        self.assertIsNone(verify_workspace_api_key(minted_a["api_key"], workspace_id=ws_b["id"], db_path=self.db_path))
        # Beta cannot revoke Alpha's key
        self.assertFalse(revoke_workspace_api_key(ws_b["id"], minted_a["id"], db_path=self.db_path))

        # Cloning Alpha never copies API keys
        cloned = clone_workspace_template(ws_a["id"], "Gamma Cloned", new_workspace_id="ak-gamma", db_path=self.db_path)
        self.assertEqual(list_workspace_api_keys(cloned["workspace"]["id"], db_path=self.db_path), [])

        # Revoking Alpha key immediately invalidates verification
        self.assertTrue(revoke_workspace_api_key(ws_a["id"], minted_a["id"], db_path=self.db_path))
        self.assertIsNone(verify_workspace_api_key(minted_a["api_key"], workspace_id=ws_a["id"], db_path=self.db_path))
        self.assertEqual(list_workspace_api_keys(ws_a["id"], include_revoked=False, db_path=self.db_path), [])
        self.assertEqual(len(list_workspace_api_keys(ws_a["id"], include_revoked=True, db_path=self.db_path)), 1)

    def test_create_workspace_api_key_rejects_empty_label_and_invalid_scope(self):
        ws = ensure_workspace("Bad Key Co", workspace_id="bad-ak", db_path=self.db_path)
        with self.assertRaises(ValueError):
            create_workspace_api_key(ws["id"], label="   ", scope="READ_ONLY", db_path=self.db_path)
        with self.assertRaises(ValueError):
            create_workspace_api_key(ws["id"], label="Bad Scope", scope="SUPERUSER", db_path=self.db_path)

    def test_compliance_audit_trail_embeds_secret_safe_api_key_counts(self):
        ws = ensure_workspace("Trail Key Co", workspace_id="tr-ak", db_path=self.db_path)
        k1 = create_workspace_api_key(ws["id"], "Key 1", scope="READ_ONLY", db_path=self.db_path)
        k2 = create_workspace_api_key(ws["id"], "Key 2", scope="READ_WRITE", db_path=self.db_path)
        revoke_workspace_api_key(ws["id"], k2["id"], db_path=self.db_path)

        trail = get_workspace_compliance_audit_trail(ws["id"], db_path=self.db_path)
        ak_meta = trail["api_keys"]
        self.assertEqual(ak_meta["active_keys"], 1)
        self.assertEqual(ak_meta["revoked_keys"], 1)
        self.assertEqual(ak_meta["scope_counts"]["READ_ONLY"], 1)

        dumped = json.dumps(trail)
        self.assertNotIn(k1["api_key"], dumped)
        self.assertNotIn(k2["api_key"], dumped)

    def test_workspace_api_keys_rest_api_full_lifecycle(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace("REST Keys Org", workspace_id="rest-ak", db_path=self.db_path)
            client = TestClient(app)

            g0 = client.get("/workspaces/rest-ak/api-keys")
            self.assertEqual(g0.status_code, 200)
            self.assertEqual(g0.json()["count"], 0)

            p_ok = client.post(
                "/workspaces/rest-ak/api-keys",
                json={"label": "Looker Studio Reader", "scope": "READ_ONLY"},
            )
            self.assertEqual(p_ok.status_code, 201)
            minted = p_ok.json()["api_key"]
            self.assertTrue(minted["api_key"].startswith("smk_live_"))

            g1 = client.get("/workspaces/rest-ak/api-keys")
            self.assertEqual(g1.status_code, 200)
            self.assertEqual(g1.json()["count"], 1)
            self.assertNotIn(minted["api_key"], g1.text)

            d1 = client.delete(f"/workspaces/rest-ak/api-keys/{minted['id']}")
            self.assertEqual(d1.status_code, 200)
            self.assertTrue(d1.json()["revoked"])

            # Revoking again returns 404
            self.assertEqual(client.delete(f"/workspaces/rest-ak/api-keys/{minted['id']}").status_code, 404)
            # Unknown workspace returns 404
            self.assertEqual(client.get("/workspaces/unknown-ak-549/api-keys").status_code, 404)

    def test_workspace_api_keys_rest_api_enforces_api_key_header(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "master-549"}),
        ):
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/default/api-keys").status_code, 401)
            self.assertEqual(
                client.post("/workspaces/default/api-keys", json={"label": "Test", "scope": "READ_ONLY"}).status_code,
                401,
            )
            ok = client.get("/workspaces/default/api-keys", headers={"X-API-Key": "master-549"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_49_and_openapi_documents_42_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.49")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 42)
        self.assertIn("/workspaces/{workspace_id}/api-keys", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/api-keys/{key_id}", spec["paths"])

    def test_official_product_hunt_dark_badge_embedded_across_site_and_readme(self):
        for rel in ("docs/index.html", "docs/tools.html", "README.md"):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("https://www.producthunt.com/products/stratamark-ai", txt, msg=f"Missing PH link in {rel}")
            self.assertIn("post_id=1376259", txt, msg=f"Missing PH post_id in {rel}")
            self.assertIn("theme=dark", txt, msg=f"Missing dark PH badge in {rel}")

    def test_app_py_changelog_and_readme_wired_for_v5_49_42_endpoints_340_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Workspace Scoped API Keys Studio", app_src)
        self.assertIn("create_workspace_api_key", app_src)
        self.assertIn("revoke_workspace_api_key", app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.49", chg)
        self.assertIn("340 / 340", chg)
        self.assertIn("42 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.49", rd)
        self.assertIn("340 / 340", rd)
        self.assertIn("42 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
