import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database import db, vault
from safety import guardrails


class VaultAndPlansTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self.db_path = self.log_path.with_name("marketing_agent.db")
        self._log_patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._log_patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._log_patcher.stop()
        self._tmp.cleanup()

    def test_fernet_vault_encrypts_at_rest_and_detects_tampering(self):
        secret = "EAA_SUPER_PRIVATE_CUSTOMER_TOKEN_9988"
        enc = vault.encrypt_secret(secret)
        self.assertTrue(enc.startswith("fernet:"))
        self.assertNotIn(secret, enc)
        self.assertEqual(vault.decrypt_secret(enc), secret)
        self.assertEqual(vault.mask_secret(secret), "••••9988")

        # Tampering with ciphertext must fail authentication
        tampered = enc[:-4] + "AAAA"
        with self.assertRaises(ValueError):
            vault.decrypt_secret(tampered)

    def test_workspace_integrations_isolated_encrypted_and_clearable(self):
        ws_a = db.ensure_workspace("Alpha Studio", plan_tier="FREE", db_path=self.db_path)
        ws_b = db.ensure_workspace("Beta Studio", plan_tier="FREE", db_path=self.db_path)
        raw_tok = "EAA_ALPHA_ONLY_SECRET_4321"

        status = vault.save_workspace_integrations(
            workspace_id=ws_a["id"],
            instagram_account_id="17841400000000001",
            instagram_access_token=raw_tok,
            db_path=self.db_path,
        )
        self.assertTrue(status["has_instagram_token"])
        self.assertEqual(status["instagram_token_masked"], "••••4321")
        self.assertNotIn(raw_tok, str(status))

        # Raw database file must NEVER contain the plaintext token
        conn = sqlite3.connect(str(self.db_path))
        row = conn.execute(
            "SELECT instagram_token_enc FROM workspace_integrations WHERE workspace_id = ?",
            (ws_a["id"],),
        ).fetchone()
        conn.close()
        self.assertTrue(row[0].startswith("fernet:"))
        self.assertNotIn(raw_tok, row[0])

        # Internal decryption returns exact token for Alpha, None for Beta
        tok_a, acc_a = vault.get_workspace_instagram_credentials(ws_a["id"], db_path=self.db_path)
        tok_b, acc_b = vault.get_workspace_instagram_credentials(ws_b["id"], db_path=self.db_path)
        self.assertEqual(tok_a, raw_tok)
        self.assertEqual(acc_a, "17841400000000001")
        self.assertIsNone(tok_b)
        self.assertIsNone(acc_b)

        # Disconnect clears encrypted token
        cleared = vault.clear_workspace_instagram_token(ws_a["id"], db_path=self.db_path)
        self.assertFalse(cleared["has_instagram_token"])
        self.assertEqual(cleared["instagram_token_masked"], "")

    def test_plan_tier_upgrade_and_api_endpoints_never_leak_tokens(self):
        r_ws = self.client.post("/workspaces", json={"name": "Growth Co", "plan_tier": "FREE"})
        self.assertEqual(r_ws.status_code, 201)
        wid = r_ws.json()["workspace"]["id"]
        self.assertEqual(r_ws.json()["workspace"]["monthly_run_limit"], 10)

        # Upgrade FREE -> PRO -> AGENCY
        r_pro = self.client.put(f"/workspaces/{wid}/plan", json={"plan_tier": "PRO"})
        self.assertEqual(r_pro.status_code, 200)
        self.assertEqual(r_pro.json()["workspace"]["monthly_run_limit"], 100)

        r_ag = self.client.put(f"/workspaces/{wid}/plan", json={"plan_tier": "AGENCY"})
        self.assertEqual(r_ag.status_code, 200)
        self.assertEqual(r_ag.json()["workspace"]["monthly_run_limit"], 500)

        r_bad = self.client.put(f"/workspaces/{wid}/plan", json={"plan_tier": "UNLIMITED"})
        self.assertEqual(r_bad.status_code, 400)

        # Save encrypted integration via API -> response must only show masked token
        secret = "EAA_API_TEST_TOKEN_7777"
        r_put = self.client.put(
            f"/workspaces/{wid}/integrations",
            json={"instagram_account_id": "17841499999999999", "instagram_access_token": secret},
        )
        self.assertEqual(r_put.status_code, 200)
        self.assertNotIn(secret, r_put.text)
        self.assertEqual(r_put.json()["integrations"]["instagram_token_masked"], "••••7777")

        r_get = self.client.get(f"/workspaces/{wid}/integrations")
        self.assertEqual(r_get.status_code, 200)
        self.assertTrue(r_get.json()["integrations"]["has_instagram_token"])
        self.assertNotIn(secret, r_get.text)

    def test_google_ads_vault_encrypted_isolated_api_safe_and_clearable(self):
        ws_a = db.ensure_workspace("London Ads Studio", plan_tier="PRO", db_path=self.db_path)
        ws_b = db.ensure_workspace("NYC Retail Co", plan_tier="FREE", db_path=self.db_path)
        gads_secret = "1//0g_SUPER_PRIVATE_GADS_REFRESH_8844"

        status = vault.save_workspace_integrations(
            workspace_id=ws_a["id"],
            instagram_account_id="17841400000000099",
            instagram_access_token="EAA_KEEP_IG_INTACT_1122",
            google_ads_customer_id="731-579-5729",
            google_ads_login_customer_id="520-130-1135",
            google_ads_refresh_token=gads_secret,
            db_path=self.db_path,
        )
        self.assertTrue(status["has_google_ads_token"])
        self.assertEqual(status["google_ads_token_masked"], "••••8844")
        self.assertEqual(status["google_ads_customer_id"], "731-579-5729")
        self.assertNotIn(gads_secret, str(status))

        # Raw SQLite row must never contain plaintext Google Ads token
        conn = sqlite3.connect(str(self.db_path))
        row = conn.execute(
            "SELECT google_ads_token_enc FROM workspace_integrations WHERE workspace_id = ?",
            (ws_a["id"],),
        ).fetchone()
        conn.close()
        self.assertTrue(row[0].startswith("fernet:"))
        self.assertNotIn(gads_secret, row[0])

        # Tenant isolation: Workspace A decrypts exact credentials, Workspace B gets None
        tok_a, cid_a, lcid_a = vault.get_workspace_google_ads_credentials(ws_a["id"], db_path=self.db_path)
        tok_b, cid_b, lcid_b = vault.get_workspace_google_ads_credentials(ws_b["id"], db_path=self.db_path)
        self.assertEqual(tok_a, gads_secret)
        self.assertEqual(cid_a, "731-579-5729")
        self.assertEqual(lcid_a, "520-130-1135")
        self.assertIsNone(tok_b)
        self.assertEqual(cid_b, "")
        self.assertEqual(lcid_b, "")

        # API PUT/GET must store encrypted and NEVER return plaintext token
        api_secret = "ya29.API_CUSTOMER_GADS_TOKEN_6633"
        r_put = self.client.put(
            f"/workspaces/{ws_a['id']}/integrations",
            json={
                "google_ads_customer_id": "999-888-7777",
                "google_ads_refresh_token": api_secret,
            },
        )
        self.assertEqual(r_put.status_code, 200)
        self.assertNotIn(api_secret, r_put.text)
        self.assertTrue(r_put.json()["integrations"]["has_google_ads_token"])
        self.assertEqual(r_put.json()["integrations"]["google_ads_token_masked"], "••••6633")

        # Disconnect Google Ads clears Google Ads fields while keeping Instagram untouched
        cleared = vault.clear_workspace_google_ads_credentials(ws_a["id"], db_path=self.db_path)
        self.assertFalse(cleared["has_google_ads_token"])
        self.assertEqual(cleared["google_ads_customer_id"], "")
        self.assertEqual(cleared["google_ads_token_masked"], "")
        self.assertTrue(cleared["has_instagram_token"])

    def test_init_vault_db_non_destructively_upgrades_legacy_table(self):
        legacy_db = Path(self._tmp.name) / "legacy_vault.db"
        db.init_db(legacy_db)
        conn = sqlite3.connect(str(legacy_db))
        conn.execute(
            """
            CREATE TABLE workspace_integrations (
                workspace_id TEXT PRIMARY KEY,
                instagram_account_id TEXT NOT NULL DEFAULT '',
                instagram_token_enc TEXT NOT NULL DEFAULT '',
                instagram_token_masked TEXT NOT NULL DEFAULT '',
                google_ads_customer_id TEXT NOT NULL DEFAULT '',
                google_ads_login_customer_id TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO workspace_integrations VALUES ('default', '17841400', '', '', '1234567890', '', '2026-12-01T00:00:00Z')"
        )
        conn.commit()
        conn.close()

        status = vault.get_workspace_integrations_status("default", db_path=legacy_db)
        self.assertEqual(status["instagram_account_id"], "17841400")
        self.assertEqual(status["google_ads_customer_id"], "1234567890")
        self.assertFalse(status["has_google_ads_token"])


if __name__ == "__main__":
    unittest.main()
