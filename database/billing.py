"""Commercial SaaS Pricing Catalog & HMAC-Signed Billing Webhook Engine (Stage 5.9).

Zero upfront cost: supports Razorpay / Stripe / UPI payment link webhooks using
Python's built-in `hmac` + `hashlib` (HMAC-SHA256). Works identically on local
SQLite and cloud Neon PostgreSQL with idempotent event replay protection.
"""

from datetime import datetime, timezone
import hashlib
import hmac
import os
from pathlib import Path

from database.backend import DBIntegrityError, connect_db
from database.db import DEFAULT_WORKSPACE_ID, PLAN_RUN_LIMITS, init_db, update_workspace_plan
from safety.guardrails import log_activity

SAAS_PLANS = {
    "FREE": {
        "tier": "FREE",
        "name": "Free Beta",
        "price_usd": 0,
        "price_gbp": 0,
        "price_eur": 0,
        "price_inr": 0,
        "monthly_runs": PLAN_RUN_LIMITS["FREE"],
        "highlights": [
            "Isolated Cloud PostgreSQL Workspace",
            "10 multi-agent workflow runs / month",
            "7-day Instagram content calendar (DRAFT)",
            "Encrypted own-Instagram connection",
        ],
    },
    "PRO": {
        "tier": "PRO",
        "name": "Pro Growth",
        "price_usd": 24,
        "price_gbp": 19,
        "price_eur": 22,
        "price_inr": 1999,
        "monthly_runs": PLAN_RUN_LIMITS["PRO"],
        "highlights": [
            "100 multi-agent workflow runs / month",
            "Saved business profile & hard spend caps",
            "All 4 IG formats: Image, Carousel, Story, Reel",
            "Cross-channel KPI Performance Audits",
        ],
    },
    "AGENCY": {
        "tier": "AGENCY",
        "name": "Agency Scale",
        "price_usd": 79,
        "price_gbp": 62,
        "price_eur": 72,
        "price_inr": 6999,
        "monthly_runs": PLAN_RUN_LIMITS["AGENCY"],
        "highlights": [
            "500 multi-agent workflow runs / month",
            "Multi-client workspace management",
            "REST API access & webhook automation",
            "Priority guardrail & audit controls",
        ],
    },
}


def init_billing_db(db_path: Path | str | None = None) -> None:
    """Create the idempotent billing_events ledger table (SQLite & PostgreSQL)."""
    init_db(db_path)
    with connect_db(db_path) as conn:
        pk = "BIGSERIAL PRIMARY KEY" if conn.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS billing_events (
                id {pk},
                event_id TEXT NOT NULL UNIQUE,
                workspace_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                plan_tier TEXT NOT NULL,
                amount_minor INTEGER NOT NULL DEFAULT 0,
                currency TEXT NOT NULL DEFAULT 'INR',
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def compute_webhook_signature(raw_body: bytes, secret: str) -> str:
    """Compute hex HMAC-SHA256 signature (compatible with Razorpay X-Razorpay-Signature)."""
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_webhook_signature(raw_body: bytes, signature: str, secret: str) -> bool:
    """Verify an incoming webhook signature in constant time."""
    cleaned_sig = str(signature or "").strip()
    cleaned_sec = str(secret or "").strip()
    if not cleaned_sig or not cleaned_sec:
        return False
    expected = compute_webhook_signature(raw_body, cleaned_sec)
    return hmac.compare_digest(cleaned_sig, expected)


def get_checkout_url(plan_tier: str) -> str:
    """Optional payment link URL from env or Streamlit secrets (e.g. Razorpay/Stripe Payment Link)."""
    tier = str(plan_tier or "").upper().strip()
    key = f"{tier}_CHECKOUT_URL"
    env_val = (os.getenv(key) or "").strip()
    if env_val:
        return env_val
    try:
        import streamlit as st
        sec_val = st.secrets.get(key)
        if sec_val and str(sec_val).strip():
            return str(sec_val).strip()
    except Exception:
        pass
    return ""


def process_payment_webhook(
    event_id: str,
    workspace_id: str,
    plan_tier: str,
    status: str = "PAID",
    provider: str = "razorpay",
    amount_minor: int = 0,
    currency: str = "INR",
    db_path: Path | str | None = None,
) -> dict:
    """Idempotently record a payment webhook event and auto-update workspace plan tier."""
    init_billing_db(db_path)
    clean_event = str(event_id or "").strip()
    if not clean_event:
        raise ValueError("event_id is required.")
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    tier = str(plan_tier or "").upper().strip()
    if tier not in PLAN_RUN_LIMITS:
        raise ValueError(f"Unsupported plan tier: {plan_tier!r}.")
    clean_status = str(status or "").upper().strip()
    if clean_status not in ("PAID", "REFUNDED", "FAILED"):
        raise ValueError(f"Unsupported billing status: {status!r}.")

    now = datetime.now(timezone.utc).isoformat()
    try:
        with connect_db(db_path) as conn:
            conn.insert_returning_id(
                """
                INSERT INTO billing_events (
                    event_id, workspace_id, provider, plan_tier,
                    amount_minor, currency, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_event,
                    ws_id,
                    str(provider or "razorpay").strip().lower(),
                    tier,
                    max(0, int(amount_minor or 0)),
                    str(currency or "INR").upper().strip(),
                    clean_status,
                    now,
                ),
            )
    except DBIntegrityError:
        return {
            "processed": False,
            "already_processed": True,
            "event_id": clean_event,
            "workspace_id": ws_id,
        }

    updated_ws = None
    if clean_status == "PAID":
        updated_ws = update_workspace_plan(ws_id, tier, db_path=db_path)
    elif clean_status == "REFUNDED":
        updated_ws = update_workspace_plan(ws_id, "FREE", db_path=db_path)

    log_activity(
        "BILLING_WEBHOOK_PROCESSED",
        {
            "event_id": clean_event,
            "workspace_id": ws_id,
            "provider": provider,
            "plan_tier": updated_ws["plan_tier"] if updated_ws else tier,
            "status": clean_status,
        },
        status="COMPLETED",
    )
    return {
        "processed": True,
        "already_processed": False,
        "event_id": clean_event,
        "workspace_id": ws_id,
        "status": clean_status,
        "workspace": updated_ws,
    }


def list_billing_events(
    workspace_id: str | None = None,
    limit: int = 20,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return recent billing receipts (optionally scoped to one workspace)."""
    init_billing_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with connect_db(db_path) as conn:
        if workspace_id:
            rows = conn.execute(
                """
                SELECT id, event_id, workspace_id, provider, plan_tier,
                       amount_minor, currency, status, created_at
                FROM billing_events
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (workspace_id, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, event_id, workspace_id, provider, plan_tier,
                       amount_minor, currency, status, created_at
                FROM billing_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    return [
        {
            "Receipt ID": r["id"],
            "Event ID": r["event_id"],
            "Provider": r["provider"],
            "Plan": r["plan_tier"],
            "Amount": f"{r['currency']} {r['amount_minor'] / 100:,.2f}",
            "Status": r["status"],
            "Timestamp (UTC)": r["created_at"][:19].replace("T", " "),
        }
        for r in rows
    ]
