import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database import auth
from safety import guardrails


class AuthTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "marketing_agent.db"
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_salted_pbkdf2_hashing_never_stores_plaintext(self):
        h1 = auth.hash_password("SuperSafePass123!")
        h2 = auth.hash_password("SuperSafePass123!")
        self.assertNotEqual(h1, h2)
        self.assertNotIn("SuperSafePass123!", h1)
        self.assertTrue(auth.verify_password("SuperSafePass123!", h1))
        self.assertFalse(auth.verify_password("WrongPass123!", h1))

    def test_register_and_authenticate_creates_isolated_workspace(self):
        user = auth.register_user(
            email="Founder@Acme.com",
            password="StrongPassword99",
            full_name="Asha Mehta",
            business_name="Acme Studio",
            plan_tier="FREE",
            db_path=self.db_path,
        )
        self.assertEqual(user["email"], "founder@acme.com")
        self.assertNotIn("password_hash", user)
        self.assertTrue(user["workspace_id"].startswith("acme-studio-"))
        self.assertEqual(user["plan_tier"], "FREE")

        # Duplicate email rejected
        with self.assertRaises(ValueError):
            auth.register_user(
                email="founder@acme.com",
                password="AnotherPassword88",
                full_name="Asha 2",
                business_name="Acme 2",
                db_path=self.db_path,
            )

        # Verify plaintext password is not stored in SQLite
        conn = sqlite3.connect(str(self.db_path))
        stored = conn.execute("SELECT password_hash FROM users WHERE email = ?", ("founder@acme.com",)).fetchone()[0]
        conn.close()
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        self.assertNotIn("StrongPassword99", stored)

        # Auth succeeds with right password, fails with wrong
        authed = auth.authenticate_user("FOUNDER@ACME.COM", "StrongPassword99", db_path=self.db_path)
        self.assertIsNotNone(authed)
        self.assertEqual(authed["workspace_id"], user["workspace_id"])
        self.assertIsNone(auth.authenticate_user("founder@acme.com", "BadPassword", db_path=self.db_path))

    def test_register_validates_email_and_password_length(self):
        with self.assertRaises(ValueError):
            auth.register_user("not-an-email", "StrongPass123", "Test", "Biz", db_path=self.db_path)
        with self.assertRaises(ValueError):
            auth.register_user("ok@example.com", "short", "Test", "Biz", db_path=self.db_path)

    def test_api_auth_register_and_login_endpoints(self):
        r_reg = self.client.post(
            "/auth/register",
            json={
                "email": "owner@bloomcafe.in",
                "password": "CoffeePassword2026",
                "full_name": "Rohan Kapoor",
                "business_name": "Bloom Cafe",
            },
        )
        self.assertEqual(r_reg.status_code, 201)
        body = r_reg.json()["user"]
        self.assertEqual(body["email"], "owner@bloomcafe.in")
        self.assertNotIn("password_hash", body)

        # Duplicate returns 409
        r_dup = self.client.post(
            "/auth/register",
            json={
                "email": "owner@bloomcafe.in",
                "password": "CoffeePassword2026",
                "full_name": "Rohan Kapoor",
                "business_name": "Bloom Cafe",
            },
        )
        self.assertEqual(r_dup.status_code, 409)

        # Wrong password returns 401
        r_bad = self.client.post(
            "/auth/login",
            json={"email": "owner@bloomcafe.in", "password": "wrong"},
        )
        self.assertEqual(r_bad.status_code, 401)

        # Right password returns 200 with workspace_id
        r_ok = self.client.post(
            "/auth/login",
            json={"email": "owner@bloomcafe.in", "password": "CoffeePassword2026"},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.json()["user"]["workspace_id"], body["workspace_id"])


if __name__ == "__main__":
    unittest.main()
