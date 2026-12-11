import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from database import auth, backend, db
from database.migrate_to_postgres import migrate_sqlite_to_postgres
from safety import guardrails


class _FakePostgresIntegrityError(Exception):
    pass


class _FakePostgresCursor:
    """Simulates a PostgreSQL DB-API cursor backed by SQLite to verify PG SQL syntax."""

    def __init__(self, sqlite_conn: sqlite3.Connection, recorded_sql: list[str]):
        self._conn = sqlite_conn
        self._recorded = recorded_sql
        self._cur = sqlite_conn.cursor()
        self.description = None
        self.rowcount = -1

    def execute(self, sql: str, params=()):
        self._recorded.append(sql)
        # Verify PostgreSQL dialect rules: never raw `?` placeholders outside quotes
        self._assert_no_sqlite_placeholders(sql)
        # Translate Postgres syntax back to SQLite for in-memory execution
        adapted = sql.replace("BIGSERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
        adapted = adapted.replace("%s", "?")
        if "ADD COLUMN IF NOT EXISTS" in adapted:
            # SQLite doesn't support ADD COLUMN IF NOT EXISTS; emulate idempotently
            parts = adapted.split()
            tbl = parts[2]
            col = parts[8]
            existing = {r[1] for r in self._conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if col in existing:
                self.description = None
                self.rowcount = 0
                return self
            adapted = adapted.replace("ADD COLUMN IF NOT EXISTS", "ADD COLUMN")
        try:
            self._cur.execute(adapted, params)
        except sqlite3.IntegrityError as exc:
            raise _FakePostgresIntegrityError(f"duplicate key value violates unique constraint: {exc}") from exc
        self.description = self._cur.description
        self.rowcount = self._cur.rowcount
        return self

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    @staticmethod
    def _assert_no_sqlite_placeholders(sql: str):
        in_single = False
        for ch in sql:
            if ch == "'":
                in_single = not in_single
            elif ch == "?" and not in_single:
                raise AssertionError(f"Found untranslated SQLite '?' placeholder in Postgres query: {sql}")


class _FakePostgresConnection:
    def __init__(self, sqlite_conn: sqlite3.Connection, recorded_sql: list[str]):
        self._conn = sqlite_conn
        self._recorded = recorded_sql

    def cursor(self):
        return _FakePostgresCursor(self._conn, self._recorded)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        # Keep shared in-memory SQLite open across simulated connections in the test
        pass


class DatabaseBackendTests(unittest.TestCase):
    def test_translate_sql_preserves_question_marks_in_string_literals(self):
        sql = "SELECT * FROM users WHERE note = 'why?' AND email = ? AND role = ?"
        translated = backend.translate_sql_for_postgres(sql)
        self.assertEqual(
            translated,
            "SELECT * FROM users WHERE note = 'why?' AND email = %s AND role = %s",
        )

    def test_storage_status_never_leaks_credentials(self):
        secret_dsn = "postgresql://postgres:SuperSecretPass99@db.abcd.supabase.co:5432/postgres?sslmode=require"
        status = backend.get_storage_status(secret_dsn)
        self.assertEqual(status["backend"], "postgres")
        self.assertTrue(status["persistent"])
        self.assertEqual(status["host"], "db.abcd.supabase.co")
        self.assertNotIn("SuperSecretPass99", str(status))

    def test_quoted_database_url_strips_accidental_quotes(self):
        quoted = '"postgresql://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require"'
        with mock.patch.dict("os.environ", {"DATABASE_URL": quoted}):
            self.assertEqual(
                backend.get_database_url(),
                "postgresql://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require",
            )
            kind, dsn = backend.resolve_backend()
            self.assertEqual(kind, "postgres")
            self.assertTrue(dsn.startswith("postgresql://"))

    def test_default_db_path_uses_postgres_in_prod_but_isolates_tests(self):
        dsn = "postgresql://user:pass@db.example.com:5432/stratamark"
        with mock.patch.dict("os.environ", {"DATABASE_URL": dsn}):
            # Unpatched LOG_FILE -> production mode routes to PostgreSQL
            self.assertEqual(guardrails.get_default_db_path(), dsn)
            # Patched LOG_FILE -> unit tests ALWAYS stay isolated in local temp SQLite
            with tempfile.TemporaryDirectory() as tmp:
                temp_log = Path(tmp) / "activity_log.jsonl"
                with mock.patch.object(guardrails, "LOG_FILE", temp_log):
                    resolved = guardrails.get_default_db_path()
                    self.assertIsInstance(resolved, Path)
                    self.assertEqual(resolved, temp_log.with_name("marketing_agent.db"))

    def test_full_postgres_workflow_and_auth_and_migration(self):
        pg_mem = sqlite3.connect(":memory:")
        recorded_sql: list[str] = []
        fake_dsn = "postgresql://postgres:pw@db.supabase.co:5432/postgres"

        def fake_open(_dsn):
            return _FakePostgresConnection(pg_mem, recorded_sql)

        try:
            with mock.patch.object(backend, "_open_postgres_connection", side_effect=fake_open):
                # 1. Initialize schema + register customer + authenticate on simulated PostgreSQL
                user = auth.register_user(
                    email="founder@cloudbrand.io",
                    password="CloudPassword!42",
                    full_name="Aarav Shah",
                    business_name="CloudBrand",
                    plan_tier="FREE",
                    db_path=fake_dsn,
                )
                self.assertEqual(user["email"], "founder@cloudbrand.io")
                self.assertGreaterEqual(user["id"], 1)

                # Duplicate email raises clean ValueError via unified DBIntegrityError
                with self.assertRaises(ValueError):
                    auth.register_user(
                        email="founder@cloudbrand.io",
                        password="AnotherPassword!99",
                        full_name="Dup",
                        business_name="DupBiz",
                        db_path=fake_dsn,
                    )

                authed = auth.authenticate_user("founder@cloudbrand.io", "CloudPassword!42", db_path=fake_dsn)
                self.assertIsNotNone(authed)
                self.assertEqual(authed["workspace_id"], user["workspace_id"])

                # 2. Save workflow run & content calendar drafts using RETURNING id
                run_id = db.save_workflow_run(
                    business={"name": "CloudBrand", "currency": "INR", "monthly_budget": 12000},
                    strategy={"strategy_name": "Launch", "google_ads_monthly_budget": 6000, "instagram_monthly_budget": 6000},
                    research={"high_intent_keywords": [{"keyword": "cloud crm"}]},
                    content={"instagram_posts": [{"format": "Reel", "caption": "Hi"}]},
                    workspace_id=user["workspace_id"],
                    db_path=fake_dsn,
                )
                self.assertEqual(run_id, 1)

                cal_ids = db.save_content_calendar_drafts(
                    business_name="CloudBrand",
                    posts=[{"format": "Single Image", "caption": "Post 1", "hashtags": ["#AI"]}],
                    workspace_id=user["workspace_id"],
                    db_path=fake_dsn,
                )
                self.assertEqual(cal_ids, [1])

                # Assert PostgreSQL dialect features were actually generated
                joined = "\n".join(recorded_sql)
                self.assertIn("BIGSERIAL PRIMARY KEY", joined)
                self.assertIn("RETURNING id", joined)
                self.assertIn("ADD COLUMN IF NOT EXISTS", joined)
                self.assertIn("ON CONFLICT (id) DO NOTHING", joined)

                # 3. Verify idempotent SQLite -> PostgreSQL migration
                with tempfile.TemporaryDirectory() as tmp:
                    local_sqlite = Path(tmp) / "local.db"
                    auth.register_user(
                        email="local@shop.in",
                        password="LocalPass!123",
                        full_name="Meera Nair",
                        business_name="Local Shop",
                        db_path=local_sqlite,
                    )
                    first_pass = migrate_sqlite_to_postgres(local_sqlite, fake_dsn)
                    self.assertGreaterEqual(first_pass["users"], 1)
                    self.assertGreaterEqual(first_pass["workspaces"], 2)

                    # Running a second time must not duplicate users
                    migrate_sqlite_to_postgres(local_sqlite, fake_dsn)
                    all_users = auth.list_users(db_path=fake_dsn)
                    emails = [u["email"] for u in all_users]
                    self.assertEqual(emails.count("local@shop.in"), 1)
                    self.assertEqual(emails.count("founder@cloudbrand.io"), 1)
        finally:
            pg_mem.close()


if __name__ == "__main__":
    unittest.main()
