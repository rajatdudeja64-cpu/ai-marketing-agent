"""Secure customer account & workspace authentication (Stage 5.3).

Uses Python's built-in hashlib.pbkdf2_hmac + secrets + hmac ($0 cost, zero extra packages).
Plaintext passwords are never stored, returned, or logged.
"""

from datetime import datetime, timezone
import hashlib
import hmac
from pathlib import Path
import re
import secrets

from database.backend import DBIntegrityError, is_pg_schema_ready, mark_pg_schema_ready
from database.db import _connect, ensure_workspace, init_db, slugify_workspace_id

PBKDF2_ITERATIONS = 200_000
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

WORKSPACE_ROLES = ("OWNER", "EDITOR", "VIEWER")

ROLE_PERMISSIONS = {
    "ADMIN": {
        "run_workflow",
        "edit_settings",
        "manage_team",
        "manage_channels",
        "publish_live",
        "approve_calendar",
        "export_reports",
    },
    "OWNER": {
        "run_workflow",
        "edit_settings",
        "manage_team",
        "manage_channels",
        "publish_live",
        "approve_calendar",
        "export_reports",
    },
    "EDITOR": {
        "run_workflow",
        "approve_calendar",
        "export_reports",
    },
    "VIEWER": {
        "export_reports",
    },
}


def can_role_perform(role: str | None, permission: str) -> bool:
    """Return True if a workspace role (ADMIN / OWNER / EDITOR / VIEWER) permits `permission`."""
    norm = str(role or "").upper().strip()
    return permission in ROLE_PERMISSIONS.get(norm, set())


def init_auth_db(db_path: Path | str | None = None) -> None:
    """Ensure the users table exists alongside the workspace tables (SQLite & PostgreSQL)."""
    init_db(db_path)
    if is_pg_schema_ready("auth", db_path):
        return
    with _connect(db_path) as conn:
        pk = "BIGSERIAL PRIMARY KEY" if conn.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS users (
                id {pk},
                email TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'OWNER',
                created_at TEXT NOT NULL
            )
            """
        )
        mark_pg_schema_ready("auth", db_path, conn.raw_conn)


def hash_password(password: str, salt_hex: str | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a unique random 16-byte salt."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password in constant time against a stored PBKDF2 hash."""
    try:
        scheme, iter_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def _public_user(row: dict) -> dict:
    return {
        "id": int(row["id"]),
        "email": row["email"],
        "full_name": row["full_name"],
        "workspace_id": row["workspace_id"],
        "role": row["role"],
        "created_at": row["created_at"],
    }


def register_user(
    email: str,
    password: str,
    full_name: str,
    business_name: str,
    plan_tier: str = "FREE",
    db_path: Path | str | None = None,
) -> dict:
    """Create a new customer user and an isolated workspace for their business."""
    init_auth_db(db_path)
    clean_email = str(email or "").strip().lower()
    if not _EMAIL_RE.match(clean_email):
        raise ValueError("Please enter a valid email address.")
    if len(str(password or "")) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    clean_name = str(full_name or "").strip()
    if not clean_name:
        raise ValueError("Full name is required.")
    clean_biz = str(business_name or "").strip()
    if not clean_biz:
        raise ValueError("Business name is required.")

    # Create a unique, isolated workspace slug for this customer
    base_slug = slugify_workspace_id(clean_biz)
    unique_suffix = secrets.token_hex(2)
    ws_id = f"{base_slug}-{unique_suffix}"
    workspace = ensure_workspace(
        name=clean_biz,
        workspace_id=ws_id,
        plan_tier=plan_tier,
        db_path=db_path,
    )

    pw_hash = hash_password(password)
    now = datetime.now(timezone.utc).isoformat()
    try:
        with _connect(db_path) as conn:
            user_id = conn.insert_returning_id(
                """
                INSERT INTO users (email, full_name, password_hash, workspace_id, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clean_email, clean_name, pw_hash, workspace["id"], "OWNER", now),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    except DBIntegrityError as exc:
        raise ValueError("An account with this email already exists.") from exc

    user = _public_user(row)
    user["plan_tier"] = workspace["plan_tier"]
    user["business_name"] = workspace["name"]
    return user


def authenticate_user(
    email: str,
    password: str,
    db_path: Path | str | None = None,
) -> dict | None:
    """Authenticate an email + password and return safe public user info, or None."""
    init_auth_db(db_path)
    clean_email = str(email or "").strip().lower()
    if not clean_email or not password:
        return None
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        return None
    return _public_user(row)


def get_user_by_email(email: str, db_path: Path | str | None = None) -> dict | None:
    """Look up a safe public user record by email (never includes password hashes)."""
    init_auth_db(db_path)
    clean_email = str(email or "").strip().lower()
    if not clean_email:
        return None
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
    return _public_user(row) if row else None


def list_users(db_path: Path | str | None = None) -> list[dict]:
    """Return safe public user records (never includes password hashes)."""
    init_auth_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    return [_public_user(r) for r in rows]


def list_workspace_members(workspace_id: str, db_path: Path | str | None = None) -> list[dict]:
    """Return safe public team members strictly scoped to one workspace."""
    init_auth_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        return []
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM users WHERE workspace_id = ? ORDER BY id ASC",
            (ws_id,),
        ).fetchall()
    return [_public_user(r) for r in rows]


def invite_workspace_member(
    workspace_id: str,
    email: str,
    full_name: str,
    password: str,
    role: str = "EDITOR",
    db_path: Path | str | None = None,
) -> dict:
    """Add a role-scoped team member (OWNER / EDITOR / VIEWER) to an existing workspace."""
    init_auth_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("Workspace ID is required.")
    clean_email = str(email or "").strip().lower()
    if not _EMAIL_RE.match(clean_email):
        raise ValueError("Please enter a valid member email address.")
    clean_name = str(full_name or "").strip()
    if not clean_name:
        raise ValueError("Member full name is required.")
    if len(str(password or "")) < 8:
        raise ValueError("Temporary password must be at least 8 characters long.")
    clean_role = str(role or "EDITOR").upper().strip()
    if clean_role not in WORKSPACE_ROLES:
        raise ValueError(f"Unsupported role: {role!r}. Choose from {list(WORKSPACE_ROLES)}.")

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    pw_hash = hash_password(password)
    now = datetime.now(timezone.utc).isoformat()
    try:
        with _connect(db_path) as conn:
            user_id = conn.insert_returning_id(
                """
                INSERT INTO users (email, full_name, password_hash, workspace_id, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clean_email, clean_name, pw_hash, ws_id, clean_role, now),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    except DBIntegrityError as exc:
        raise ValueError("An account with this email already exists.") from exc
    return _public_user(row)


def update_workspace_member_role(
    workspace_id: str,
    email: str,
    role: str,
    db_path: Path | str | None = None,
) -> dict:
    """Change a workspace member's role while protecting the last remaining OWNER."""
    init_auth_db(db_path)
    ws_id = str(workspace_id or "").strip()
    clean_email = str(email or "").strip().lower()
    clean_role = str(role or "").upper().strip()
    if clean_role not in WORKSPACE_ROLES:
        raise ValueError(f"Unsupported role: {role!r}. Choose from {list(WORKSPACE_ROLES)}.")

    with _connect(db_path) as conn:
        target = conn.execute(
            "SELECT * FROM users WHERE workspace_id = ? AND email = ?",
            (ws_id, clean_email),
        ).fetchone()
        if not target:
            raise ValueError(f"Member '{clean_email}' not found in workspace '{ws_id}'.")

        if target["role"] == "OWNER" and clean_role != "OWNER":
            owner_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE workspace_id = ? AND role = 'OWNER'",
                (ws_id,),
            ).fetchone()["cnt"]
            if int(owner_cnt) <= 1:
                raise ValueError("Cannot demote the last remaining OWNER of a workspace.")

        conn.execute(
            "UPDATE users SET role = ? WHERE id = ?",
            (clean_role, target["id"]),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (target["id"],)).fetchone()
    return _public_user(updated)


def remove_workspace_member(
    workspace_id: str,
    email: str,
    db_path: Path | str | None = None,
) -> bool:
    """Remove a non-last-owner member from a workspace."""
    init_auth_db(db_path)
    ws_id = str(workspace_id or "").strip()
    clean_email = str(email or "").strip().lower()
    with _connect(db_path) as conn:
        target = conn.execute(
            "SELECT * FROM users WHERE workspace_id = ? AND email = ?",
            (ws_id, clean_email),
        ).fetchone()
        if not target:
            raise ValueError(f"Member '{clean_email}' not found in workspace '{ws_id}'.")
        if target["role"] == "OWNER":
            owner_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE workspace_id = ? AND role = 'OWNER'",
                (ws_id,),
            ).fetchone()["cnt"]
            if int(owner_cnt) <= 1:
                raise ValueError("Cannot remove the last remaining OWNER of a workspace.")
        conn.execute("DELETE FROM users WHERE id = ?", (target["id"],))
    return True
