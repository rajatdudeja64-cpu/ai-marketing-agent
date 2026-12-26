"""Per-workspace encrypted credential vault (Stage 5.8).

Uses Fernet authenticated symmetric encryption (AES-128-CBC + HMAC-SHA256)
from `cryptography` ($0 cost, already installed via google-auth).
Plaintext customer API tokens are NEVER stored in SQLite/PostgreSQL,
NEVER logged, and NEVER returned by status or REST API endpoints.
"""

import base64
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from database.backend import connect_db, is_pg_schema_ready, mark_pg_schema_ready
from database.db import DEFAULT_WORKSPACE_ID, init_db

_VAULT_PREFIX = "fernet:"
_KEY_SALT = b"stratamark-ai-vault-v1-salt"
_FERNET_CACHE: dict[str, Fernet] = {}


def _get_secret_material() -> str:
    for key_name in ("STRATAMARK_ENCRYPTION_KEY", "APP_PASSCODE"):
        env_val = (os.getenv(key_name) or "").strip()
        if env_val:
            return env_val
        try:
            import streamlit as st
            sec_val = st.secrets.get(key_name)
            if sec_val and str(sec_val).strip():
                return str(sec_val).strip()
        except Exception:
            pass
    # Local development / automated test fallback when no passcode is configured
    return "stratamark-local-dev-vault-key"


def _get_fernet() -> Fernet:
    raw = _get_secret_material()
    cached = _FERNET_CACHE.get(raw)
    if cached is not None:
        return cached
    material = raw.encode("utf-8")
    derived = hashlib.pbkdf2_hmac("sha256", material, _KEY_SALT, 100_000, dklen=32)
    f = Fernet(base64.urlsafe_b64encode(derived))
    _FERNET_CACHE[raw] = f
    return f


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a non-empty secret string with authenticated Fernet encryption."""
    cleaned = str(plaintext or "").strip()
    if not cleaned:
        return ""
    token = _get_fernet().encrypt(cleaned.encode("utf-8")).decode("ascii")
    return f"{_VAULT_PREFIX}{token}"


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt and verify a Fernet-encrypted secret string."""
    raw = str(ciphertext or "").strip()
    if not raw:
        return ""
    if not raw.startswith(_VAULT_PREFIX):
        raise ValueError("Stored credential is not in valid encrypted vault format.")
    payload = raw[len(_VAULT_PREFIX):].encode("ascii")
    try:
        return _get_fernet().decrypt(payload).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Could not decrypt stored credential (encryption key mismatch or tampered data).") from exc


def mask_secret(plaintext: str) -> str:
    """Return a safe masked preview (e.g. '••••7x9Q') that never reveals the secret."""
    cleaned = str(plaintext or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 6:
        return "••••"
    return f"••••{cleaned[-4:]}"


def init_vault_db(db_path: Path | str | None = None) -> None:
    """Create or non-destructively upgrade the encrypted integrations table (SQLite & PostgreSQL)."""
    init_db(db_path)
    if is_pg_schema_ready("vault", db_path):
        return
    with connect_db(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workspace_integrations (
                workspace_id TEXT PRIMARY KEY,
                instagram_account_id TEXT NOT NULL DEFAULT '',
                instagram_token_enc TEXT NOT NULL DEFAULT '',
                instagram_token_masked TEXT NOT NULL DEFAULT '',
                google_ads_customer_id TEXT NOT NULL DEFAULT '',
                google_ads_login_customer_id TEXT NOT NULL DEFAULT '',
                google_ads_token_enc TEXT NOT NULL DEFAULT '',
                google_ads_token_masked TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )
        # Stage 5.15 non-destructive upgrade for existing SQLite & Cloud PostgreSQL databases
        conn.ensure_column("workspace_integrations", "google_ads_token_enc", "TEXT NOT NULL DEFAULT ''")
        conn.ensure_column("workspace_integrations", "google_ads_token_masked", "TEXT NOT NULL DEFAULT ''")
        mark_pg_schema_ready("vault", db_path, conn.raw_conn)


def save_workspace_integrations(
    workspace_id: str,
    instagram_account_id: str | None = None,
    instagram_access_token: str | None = None,
    google_ads_customer_id: str | None = None,
    google_ads_login_customer_id: str | None = None,
    google_ads_refresh_token: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Save or update a workspace's encrypted credentials and return secret-safe status."""
    init_vault_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    now = datetime.now(timezone.utc).isoformat()

    with connect_db(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM workspace_integrations WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()

        ig_acc = (
            str(instagram_account_id).strip()
            if instagram_account_id is not None
            else (existing["instagram_account_id"] if existing else "")
        )
        gads_cid = (
            str(google_ads_customer_id).strip()
            if google_ads_customer_id is not None
            else (existing["google_ads_customer_id"] if existing else "")
        )
        gads_login = (
            str(google_ads_login_customer_id).strip()
            if google_ads_login_customer_id is not None
            else (existing["google_ads_login_customer_id"] if existing else "")
        )

        if instagram_access_token is not None and str(instagram_access_token).strip():
            raw_tok = str(instagram_access_token).strip()
            tok_enc = encrypt_secret(raw_tok)
            tok_masked = mask_secret(raw_tok)
        else:
            tok_enc = existing["instagram_token_enc"] if existing else ""
            tok_masked = existing["instagram_token_masked"] if existing else ""

        if google_ads_refresh_token is not None and str(google_ads_refresh_token).strip():
            raw_gads_tok = str(google_ads_refresh_token).strip()
            gads_tok_enc = encrypt_secret(raw_gads_tok)
            gads_tok_masked = mask_secret(raw_gads_tok)
        else:
            gads_tok_enc = (existing.get("google_ads_token_enc") or "") if existing else ""
            gads_tok_masked = (existing.get("google_ads_token_masked") or "") if existing else ""

        conn.execute(
            """
            INSERT INTO workspace_integrations (
                workspace_id, instagram_account_id, instagram_token_enc,
                instagram_token_masked, google_ads_customer_id,
                google_ads_login_customer_id, google_ads_token_enc,
                google_ads_token_masked, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(workspace_id) DO UPDATE SET
                instagram_account_id = excluded.instagram_account_id,
                instagram_token_enc = excluded.instagram_token_enc,
                instagram_token_masked = excluded.instagram_token_masked,
                google_ads_customer_id = excluded.google_ads_customer_id,
                google_ads_login_customer_id = excluded.google_ads_login_customer_id,
                google_ads_token_enc = excluded.google_ads_token_enc,
                google_ads_token_masked = excluded.google_ads_token_masked,
                updated_at = excluded.updated_at
            """,
            (ws_id, ig_acc, tok_enc, tok_masked, gads_cid, gads_login, gads_tok_enc, gads_tok_masked, now),
        )

    return get_workspace_integrations_status(ws_id, db_path=db_path)


def clear_workspace_instagram_token(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Disconnect a workspace's stored Instagram token cleanly."""
    init_vault_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    now = datetime.now(timezone.utc).isoformat()
    with connect_db(db_path) as conn:
        conn.execute(
            """
            UPDATE workspace_integrations
            SET instagram_token_enc = '', instagram_token_masked = '', updated_at = ?
            WHERE workspace_id = ?
            """,
            (now, ws_id),
        )
    return get_workspace_integrations_status(ws_id, db_path=db_path)


def clear_workspace_google_ads_credentials(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Disconnect a workspace's stored Google Ads credentials cleanly."""
    init_vault_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    now = datetime.now(timezone.utc).isoformat()
    with connect_db(db_path) as conn:
        conn.execute(
            """
            UPDATE workspace_integrations
            SET google_ads_customer_id = '',
                google_ads_login_customer_id = '',
                google_ads_token_enc = '',
                google_ads_token_masked = '',
                updated_at = ?
            WHERE workspace_id = ?
            """,
            (now, ws_id),
        )
    return get_workspace_integrations_status(ws_id, db_path=db_path)


def get_workspace_integrations_status(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Return secret-safe integration status (never returns plaintext tokens)."""
    init_vault_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    with connect_db(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM workspace_integrations WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()
    if not row:
        return {
            "workspace_id": ws_id,
            "has_instagram_token": False,
            "instagram_token_masked": "",
            "instagram_account_id": "",
            "google_ads_customer_id": "",
            "google_ads_login_customer_id": "",
            "has_google_ads_token": False,
            "google_ads_token_masked": "",
            "updated_at": "",
        }
    return {
        "workspace_id": row["workspace_id"],
        "has_instagram_token": bool(row["instagram_token_enc"]),
        "instagram_token_masked": row["instagram_token_masked"] or "",
        "instagram_account_id": row["instagram_account_id"] or "",
        "google_ads_customer_id": row["google_ads_customer_id"] or "",
        "google_ads_login_customer_id": row["google_ads_login_customer_id"] or "",
        "has_google_ads_token": bool(row.get("google_ads_token_enc")),
        "google_ads_token_masked": row.get("google_ads_token_masked") or "",
        "updated_at": row["updated_at"] or "",
    }


def get_workspace_instagram_credentials(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> tuple[str | None, str | None]:
    """Internal helper: decrypt (access_token, account_id) for one workspace only."""
    init_vault_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    with connect_db(db_path) as conn:
        row = conn.execute(
            "SELECT instagram_account_id, instagram_token_enc FROM workspace_integrations WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()
    if not row or not row["instagram_token_enc"]:
        return None, (row["instagram_account_id"] or None) if row else None
    token = decrypt_secret(row["instagram_token_enc"])
    return token or None, (row["instagram_account_id"] or None)


def get_workspace_google_ads_credentials(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> tuple[str | None, str, str]:
    """Internal helper: decrypt (oauth_token, customer_id, login_customer_id) for one workspace only."""
    init_vault_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    with connect_db(db_path) as conn:
        row = conn.execute(
            """
            SELECT google_ads_customer_id, google_ads_login_customer_id, google_ads_token_enc
            FROM workspace_integrations
            WHERE workspace_id = ?
            """,
            (ws_id,),
        ).fetchone()
    if not row:
        return None, "", ""
    cid = (row.get("google_ads_customer_id") or "").strip()
    lcid = (row.get("google_ads_login_customer_id") or "").strip()
    enc = (row.get("google_ads_token_enc") or "").strip()
    if not enc:
        return None, cid, lcid
    token = decrypt_secret(enc)
    return (token or None), cid, lcid
