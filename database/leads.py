"""Persistent Early-Bird Waitlist & Website Lead Capture (SQLite + Neon PostgreSQL).

Stores optional visitor emails submitted from the public website tools or landing page
so StrataMark AI builds an owned global early-access audience at $0/month.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
from pathlib import Path
import re

from database.backend import connect_db, is_pg_schema_ready, mark_pg_schema_ready
from safety.guardrails import log_activity

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SUPPORTED_CURRENCIES = {"USD", "GBP", "EUR", "INR"}
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_csv_cell(val: object) -> str:
    txt = str(val if val is not None else "").strip()
    if txt and txt[0] in _FORMULA_PREFIXES:
        txt = f"'{txt}"
    return txt


def validate_lead_email(email: str) -> str:
    cleaned = str(email or "").strip().lower()
    if not cleaned or len(cleaned) > 160 or not _EMAIL_RE.match(cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


def init_leads_db(db_path: Path | str | None = None) -> None:
    """Create the early_access_leads table if it does not already exist."""
    if is_pg_schema_ready("leads", db_path):
        return
    with connect_db(db_path) as db:
        id_col = "SERIAL PRIMARY KEY" if db.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        db.execute(
            f"""
            CREATE TABLE IF NOT EXISTS early_access_leads (
                id {id_col},
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'public_site',
                currency TEXT NOT NULL DEFAULT 'USD',
                monthly_ad_spend REAL NOT NULL DEFAULT 0.0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        mark_pg_schema_ready("leads", db_path, db.raw_conn)


def capture_lead(
    email: str,
    name: str = "",
    source: str = "public_site",
    currency: str = "USD",
    monthly_ad_spend: float = 0.0,
    notes: str = "",
    db_path: Path | str | None = None,
) -> dict:
    """Validate and upsert a website early-access lead cleanly across SQLite and PostgreSQL."""
    clean_email = validate_lead_email(email)
    clean_name = str(name or "").strip()[:100]
    clean_source = str(source or "public_site").strip()[:64] or "public_site"
    clean_cur = str(currency or "USD").strip().upper()
    if clean_cur not in _SUPPORTED_CURRENCIES:
        clean_cur = "USD"
    try:
        spend_val = max(0.0, min(10_000_000.0, float(monthly_ad_spend or 0.0)))
    except (TypeError, ValueError):
        spend_val = 0.0
    clean_notes = str(notes or "").strip()[:400]
    now = _utc_now_iso()

    init_leads_db(db_path)
    with connect_db(db_path) as db:
        existing = db.execute(
            "SELECT id, created_at FROM early_access_leads WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if existing:
            lead_id = int(existing["id"])
            created_at = existing["created_at"]
            db.execute(
                """
                UPDATE early_access_leads
                SET name = CASE WHEN ? != '' THEN ? ELSE name END,
                    source = ?,
                    currency = ?,
                    monthly_ad_spend = CASE WHEN ? > 0 THEN ? ELSE monthly_ad_spend END,
                    notes = CASE WHEN ? != '' THEN ? ELSE notes END,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_name,
                    clean_name,
                    clean_source,
                    clean_cur,
                    spend_val,
                    spend_val,
                    clean_notes,
                    clean_notes,
                    now,
                    lead_id,
                ),
            )
            created = False
        else:
            lead_id = db.insert_returning_id(
                """
                INSERT INTO early_access_leads
                    (email, name, source, currency, monthly_ad_spend, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (clean_email, clean_name, clean_source, clean_cur, spend_val, clean_notes, now, now),
            )
            created_at = now
            created = True

    log_activity(
        "EARLY_ACCESS_LEAD_CAPTURED",
        {
            "lead_id": lead_id,
            "source": clean_source,
            "currency": clean_cur,
            "created": created,
        },
        status="COMPLETED",
    )

    return {
        "id": lead_id,
        "email": clean_email,
        "name": clean_name,
        "source": clean_source,
        "currency": clean_cur,
        "monthly_ad_spend": spend_val,
        "notes": clean_notes,
        "created_at": created_at,
        "updated_at": now,
        "created": created,
    }


def list_leads(limit: int = 100, db_path: Path | str | None = None) -> list[dict]:
    """Return captured early-access leads ordered newest first."""
    safe_limit = max(1, min(500, int(limit or 100)))
    init_leads_db(db_path)
    with connect_db(db_path) as db:
        rows = db.execute(
            """
            SELECT id, email, name, source, currency, monthly_ad_spend, notes, created_at, updated_at
            FROM early_access_leads
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def build_leads_csv(leads: list[dict]) -> str:
    """Build a formula-safe CSV export of captured early-access leads."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["ID", "Email", "Name", "Source", "Currency", "Monthly Ad Spend", "Notes", "Created At", "Updated At"])
    for row in leads or []:
        writer.writerow(
            [
                _safe_csv_cell(row.get("id", "")),
                _safe_csv_cell(row.get("email", "")),
                _safe_csv_cell(row.get("name", "")),
                _safe_csv_cell(row.get("source", "")),
                _safe_csv_cell(row.get("currency", "USD")),
                _safe_csv_cell(row.get("monthly_ad_spend", 0)),
                _safe_csv_cell(row.get("notes", "")),
                _safe_csv_cell(row.get("created_at", "")),
                _safe_csv_cell(row.get("updated_at", "")),
            ]
        )
    return buf.getvalue()
