"""Dual-backend database connection adapter (SQLite local + PostgreSQL cloud).

Stage 5.4: Enables persistent cloud storage (Supabase / Neon / any PostgreSQL)
via a single `DATABASE_URL` environment variable or Streamlit secret, while
keeping $0 local SQLite as the automatic default for local runs and unit tests.
"""

from contextlib import contextmanager
import os
from pathlib import Path
from queue import Empty, Full, LifoQueue
import sqlite3
import threading
import time
from typing import Any
from urllib.parse import urlparse

DB_FILE = Path("marketing_agent.db")
_PG_PREFIXES = ("postgres://", "postgresql://")
_PG_POOL_LOCK = threading.Lock()
_PG_POOLS: dict[str, LifoQueue] = {}
_PG_POOL_MAXSIZE = 4
_PG_POOL_MAX_IDLE_SECONDS = 60.0
_PG_POOL_PING_AFTER_SECONDS = 10.0
_PG_SCHEMA_READY: set[tuple[str, str]] = set()


def _is_poolable_pg_conn(raw: Any) -> bool:
    mod_root = type(raw).__module__.split(".", 1)[0]
    return mod_root in ("psycopg", "psycopg2", "pg8000")


def is_pg_schema_ready(namespace: str, db_path: Path | str | None = None) -> bool:
    """Return True if a real PostgreSQL target already ran DDL init for `namespace`."""
    backend, target = resolve_backend(db_path)
    return backend == "postgres" and (namespace, target) in _PG_SCHEMA_READY


def mark_pg_schema_ready(namespace: str, db_path: Path | str | None, raw_conn: Any) -> None:
    """Cache DDL completion only for real pooled PostgreSQL drivers (never unit-test mocks)."""
    backend, target = resolve_backend(db_path)
    if backend == "postgres" and _is_poolable_pg_conn(raw_conn):
        _PG_SCHEMA_READY.add((namespace, target))


def _get_pg_pool(dsn: str) -> LifoQueue:
    with _PG_POOL_LOCK:
        pool = _PG_POOLS.get(dsn)
        if pool is None:
            pool = LifoQueue(maxsize=_PG_POOL_MAXSIZE)
            _PG_POOLS[dsn] = pool
        return pool


def _acquire_pg_connection(dsn: str):
    pool = _get_pg_pool(dsn)
    now = time.monotonic()
    while True:
        try:
            raw, ts = pool.get_nowait()
        except Empty:
            break
        if (now - ts) > _PG_POOL_MAX_IDLE_SECONDS or getattr(raw, "closed", False):
            try:
                raw.close()
            except Exception:
                pass
            continue
        if (now - ts) > _PG_POOL_PING_AFTER_SECONDS:
            try:
                cur = raw.cursor()
                cur.execute("SELECT 1")
                raw.commit()
            except Exception:
                try:
                    raw.close()
                except Exception:
                    pass
                continue
        return raw
    return _open_postgres_connection(dsn)


def _release_pg_connection(dsn: str, raw: Any, healthy: bool) -> None:
    if healthy and _is_poolable_pg_conn(raw) and not getattr(raw, "closed", False):
        try:
            _get_pg_pool(dsn).put_nowait((raw, time.monotonic()))
            return
        except Full:
            pass
    try:
        raw.close()
    except Exception:
        pass


class DBIntegrityError(Exception):
    """Unified uniqueness/constraint violation error across SQLite and PostgreSQL."""


def _clean_dsn(value: Any) -> str:
    """Trim whitespace and accidental wrapping quotes from a pasted DATABASE_URL."""
    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"'):
        cleaned = cleaned[1:-1].strip()
    return cleaned


def is_postgres_url(value: Any) -> bool:
    return _clean_dsn(value).lower().startswith(_PG_PREFIXES)


def get_database_url() -> str:
    """Read DATABASE_URL from env or Streamlit secrets (strips whitespace & accidental quotes)."""
    env_url = _clean_dsn(os.getenv("DATABASE_URL") or "")
    if env_url:
        return env_url
    try:
        import streamlit as st
        secret_url = st.secrets.get("DATABASE_URL")
        cleaned_secret = _clean_dsn(str(secret_url)) if secret_url is not None else ""
        if cleaned_secret:
            return cleaned_secret
    except Exception:
        pass
    return ""


def resolve_backend(db_path: Path | str | None = None) -> tuple[str, str]:
    """Return ('postgres', dsn) or ('sqlite', filepath).

    Rules:
    - If `db_path` is a postgres:// or postgresql:// URI, use PostgreSQL.
    - If `db_path` is an explicit local Path/string, always use SQLite (keeps tests isolated).
    - If `db_path` is None, use DATABASE_URL when configured, else local SQLite DB_FILE.
    """
    if is_postgres_url(db_path):
        return "postgres", _clean_dsn(db_path)
    if db_path is not None:
        return "sqlite", str(db_path)
    url = get_database_url()
    if is_postgres_url(url):
        return "postgres", url
    return "sqlite", str(DB_FILE)


def get_storage_status(db_path: Path | str | None = None) -> dict:
    """Return a secret-safe summary of the active storage backend."""
    backend, target = resolve_backend(db_path)
    if backend == "postgres":
        parsed = urlparse(target)
        safe_host = parsed.hostname or "postgres-host"
        return {
            "backend": "postgres",
            "persistent": True,
            "label": "PostgreSQL (Cloud Persistent)",
            "host": safe_host,
        }
    return {
        "backend": "sqlite",
        "persistent": False,
        "label": "SQLite (Local File)",
        "path": str(target),
    }


def translate_sql_for_postgres(sql: str) -> str:
    """Convert SQLite `?` parameter placeholders to PostgreSQL `%s` safely."""
    out = []
    in_single = False
    i = 0
    length = len(sql)
    while i < length:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < length and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _open_postgres_connection(dsn: str):
    """Connect using whichever PostgreSQL DB-API driver is installed."""
    normalized_dsn = dsn
    if normalized_dsn.startswith("postgres://"):
        normalized_dsn = "postgresql://" + normalized_dsn[len("postgres://"):]

    try:
        import psycopg
        return psycopg.connect(normalized_dsn)
    except ImportError:
        pass

    try:
        import psycopg2
        return psycopg2.connect(normalized_dsn)
    except ImportError:
        pass

    try:
        import pg8000.dbapi
        parsed = urlparse(normalized_dsn)
        ssl_context = None
        if "sslmode=require" in (parsed.query or "").lower() or (parsed.hostname and parsed.hostname not in ("localhost", "127.0.0.1")):
            import ssl
            ssl_context = ssl.create_default_context()
        return pg8000.dbapi.connect(
            user=parsed.username or "",
            password=parsed.password or "",
            host=parsed.hostname or "localhost",
            port=parsed.port or 5432,
            database=(parsed.path or "").lstrip("/") or "postgres",
            ssl_context=ssl_context,
        )
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL DATABASE_URL is configured, but no Postgres driver is installed. "
            "Install `psycopg[binary]` (or `pg8000`) via requirements.txt."
        ) from exc


def _is_integrity_exception(exc: Exception) -> bool:
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    cls_names = {c.__name__.lower() for c in type(exc).__mro__}
    if any(name in cls_names for name in ("integrityerror", "uniqueviolation")):
        return True
    msg = str(exc).lower()
    return "unique constraint" in msg or "duplicate key value" in msg


class CursorResult:
    """Thin DB-API result wrapper returning plain dict rows across SQLite and Postgres."""

    def __init__(self, cursor: Any, is_postgres: bool):
        self._cursor = cursor
        self._is_postgres = is_postgres
        self.lastrowid = getattr(cursor, "lastrowid", None)
        self.rowcount = getattr(cursor, "rowcount", -1)

    def _to_dict(self, row: Any) -> dict | None:
        if row is None:
            return None
        if isinstance(row, dict):
            return dict(row)
        if isinstance(row, sqlite3.Row):
            return dict(row)
        desc = getattr(self._cursor, "description", None) or []
        cols = [col[0] for col in desc]
        return {cols[idx]: row[idx] for idx in range(min(len(cols), len(row)))}

    def fetchone(self) -> dict | None:
        return self._to_dict(self._cursor.fetchone())

    def fetchall(self) -> list[dict]:
        return [self._to_dict(r) for r in self._cursor.fetchall()]


class DBSession:
    """Unified SQLite / PostgreSQL session wrapper with automatic parameter translation."""

    def __init__(self, raw_conn: Any, dialect: str):
        self.raw_conn = raw_conn
        self.dialect = dialect
        self.is_postgres = dialect == "postgres"

    def execute(self, sql: str, params: tuple | list = ()) -> CursorResult:
        query = translate_sql_for_postgres(sql) if self.is_postgres else sql
        try:
            cur = self.raw_conn.cursor()
            if params:
                cur.execute(query, tuple(params))
            else:
                cur.execute(query)
            return CursorResult(cur, self.is_postgres)
        except Exception as exc:
            if _is_integrity_exception(exc):
                raise DBIntegrityError(str(exc)) from exc
            raise

    def insert_returning_id(self, sql: str, params: tuple | list = ()) -> int:
        if self.is_postgres:
            trimmed = sql.strip().rstrip(";")
            if "returning " not in trimmed.lower():
                trimmed = f"{trimmed} RETURNING id"
            res = self.execute(trimmed, params)
            row = res.fetchone()
            return int(row["id"]) if row and "id" in row else 0
        res = self.execute(sql, params)
        return int(res.lastrowid or 0)

    def ensure_column(self, table: str, column: str, definition: str) -> None:
        if self.is_postgres:
            self.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {definition}")
        else:
            rows = self.execute(f"PRAGMA table_info({table})").fetchall()
            cols = {row["name"] for row in rows}
            if column not in cols:
                self.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


@contextmanager
def connect_db(db_path: Path | str | None = None):
    """Open a transactional SQLite or pooled PostgreSQL DBSession cleanly."""
    backend, target = resolve_backend(db_path)
    if backend == "postgres":
        raw = _acquire_pg_connection(target)
        session = DBSession(raw, "postgres")
        healthy = False
        try:
            yield session
            raw.commit()
            healthy = True
        except Exception:
            try:
                raw.rollback()
            except Exception:
                pass
            raise
        finally:
            _release_pg_connection(target, raw, healthy=healthy)
    else:
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(str(path))
        raw.row_factory = sqlite3.Row
        session = DBSession(raw, "sqlite")
        try:
            with raw:
                yield session
        finally:
            raw.close()
