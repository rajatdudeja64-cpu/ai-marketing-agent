"""Commercial SaaS Pricing Catalog & Multi-Gateway Billing Webhook Engine (Stage 5.13).

Zero upfront cost: natively supports Lemon Squeezy (Global US/UK/EU Merchant of Record),
Stripe Checkout, Razorpay (India UPI/Cards), and normalized StrataMark webhook payloads
using Python's built-in `hmac` + `hashlib` (HMAC-SHA256) with zero extra dependencies.
Works identically on local SQLite and cloud Neon PostgreSQL with idempotent replay protection.
"""

from datetime import datetime, timezone
import hashlib
import hmac
import os
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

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


def _clean_secret_or_url(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"'):
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _read_config_value(key: str) -> str:
    env_val = _clean_secret_or_url(os.getenv(key) or "")
    if env_val:
        return env_val
    try:
        import streamlit as st
        sec_val = st.secrets.get(key)
        cleaned = _clean_secret_or_url(str(sec_val)) if sec_val is not None else ""
        if cleaned:
            return cleaned
    except Exception:
        pass
    return ""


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
                currency TEXT NOT NULL DEFAULT 'USD',
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def compute_webhook_signature(raw_body: bytes, secret: str) -> str:
    """Compute hex HMAC-SHA256 signature (compatible with Lemon Squeezy, Razorpay & custom)."""
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_webhook_signature(raw_body: bytes, signature: str, secret: str) -> bool:
    """Verify an incoming hex HMAC-SHA256 webhook signature in constant time."""
    cleaned_sig = _clean_secret_or_url(str(signature or ""))
    cleaned_sec = _clean_secret_or_url(str(secret or ""))
    if not cleaned_sig or not cleaned_sec:
        return False
    expected = compute_webhook_signature(raw_body, cleaned_sec)
    return hmac.compare_digest(cleaned_sig, expected)


def compute_stripe_signature(raw_body: bytes, secret: str, timestamp: int | str = 1700000000) -> str:
    """Compute a Stripe-Signature header value (`t=<ts>,v1=<hex>`)."""
    ts = str(timestamp).strip()
    signed_payload = f"{ts}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def verify_stripe_signature(raw_body: bytes, stripe_header: str, secret: str) -> bool:
    """Verify a Stripe-Signature header (`t=...,v1=...`) in constant time."""
    cleaned_sec = _clean_secret_or_url(str(secret or ""))
    cleaned_hdr = str(stripe_header or "").strip()
    if not cleaned_sec or not cleaned_hdr:
        return False
    timestamp = ""
    v1_sigs: list[str] = []
    for part in cleaned_hdr.split(","):
        k, sep, v = part.strip().partition("=")
        if not sep:
            continue
        if k == "t":
            timestamp = v.strip()
        elif k == "v1":
            v1_sigs.append(v.strip())
    if not timestamp or not v1_sigs:
        return False
    signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
    expected = hmac.new(cleaned_sec.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(sig, expected) for sig in v1_sigs)


def verify_request_webhook_signature(raw_body: bytes, headers: dict[str, str], secret: str) -> bool:
    """Verify signature across Lemon Squeezy (X-Signature), Stripe (Stripe-Signature),
    Razorpay (X-Razorpay-Signature), and custom (X-Webhook-Signature) headers."""
    cleaned_sec = _clean_secret_or_url(str(secret or ""))
    if not cleaned_sec:
        return True
    lower_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    stripe_sig = lower_headers.get("stripe-signature", "").strip()
    if stripe_sig:
        return verify_stripe_signature(raw_body, stripe_sig, cleaned_sec)
    hmac_sig = (
        lower_headers.get("x-signature")
        or lower_headers.get("x-webhook-signature")
        or lower_headers.get("x-razorpay-signature")
        or ""
    ).strip()
    if not hmac_sig:
        return False
    return verify_webhook_signature(raw_body, hmac_sig, cleaned_sec)


def _infer_plan_tier(*candidates: Any) -> str:
    for item in candidates:
        text = str(item or "").strip().upper()
        if not text:
            continue
        if text in PLAN_RUN_LIMITS:
            return text
        if "AGENCY" in text:
            return "AGENCY"
        if "PRO" in text:
            return "PRO"
        if "FREE" in text:
            return "FREE"
    return ""


def parse_provider_webhook(payload: dict) -> dict:
    """Normalize Lemon Squeezy, Stripe, Razorpay, or direct StrataMark webhook JSON payloads."""
    if not isinstance(payload, dict):
        raise ValueError("Webhook payload must be a JSON object.")

    # 1. Direct normalized StrataMark payload
    if "event_id" in payload and "workspace_id" in payload and "plan_tier" in payload:
        return {
            "event_id": str(payload.get("event_id", "")).strip(),
            "workspace_id": str(payload.get("workspace_id", "")).strip(),
            "plan_tier": str(payload.get("plan_tier", "")).upper().strip(),
            "status": str(payload.get("status", "PAID")).upper().strip(),
            "provider": str(payload.get("provider", "custom")).strip().lower() or "custom",
            "amount_minor": max(0, int(payload.get("amount_minor", 0) or 0)),
            "currency": str(payload.get("currency", "USD")).upper().strip() or "USD",
        }

    # 2. Native Lemon Squeezy payload (Global US/UK/EU Merchant of Record)
    meta = payload.get("meta")
    if isinstance(meta, dict) and meta.get("event_name"):
        event_name = str(meta.get("event_name", "")).strip().lower()
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        attrs = data.get("attributes") if isinstance(data.get("attributes"), dict) else {}
        custom_data = meta.get("custom_data") if isinstance(meta.get("custom_data"), dict) else {}
        first_item = attrs.get("first_order_item") if isinstance(attrs.get("first_order_item"), dict) else {}

        if event_name in (
            "order_created",
            "subscription_created",
            "subscription_payment_success",
            "subscription_resumed",
        ):
            status = "PAID"
        elif event_name in ("order_refunded", "subscription_cancelled", "subscription_expired"):
            status = "REFUNDED"
        elif event_name in ("subscription_payment_failed",):
            status = "FAILED"
        else:
            raise ValueError(f"Unsupported Lemon Squeezy webhook event: {event_name!r}.")

        workspace_id = str(
            custom_data.get("workspace_id") or custom_data.get("workspace") or ""
        ).strip()
        plan_tier = _infer_plan_tier(
            custom_data.get("plan_tier"),
            first_item.get("variant_name"),
            first_item.get("product_name"),
            attrs.get("variant_name"),
            attrs.get("product_name"),
        )
        obj_id = str(data.get("id") or meta.get("webhook_id") or "").strip()
        if not obj_id:
            raise ValueError("Lemon Squeezy webhook missing data.id.")
        amount = attrs.get("total")
        if amount is None:
            amount = attrs.get("subtotal") or 0
        return {
            "event_id": f"ls_{event_name}_{obj_id}",
            "workspace_id": workspace_id,
            "plan_tier": plan_tier,
            "status": status,
            "provider": "lemonsqueezy",
            "amount_minor": max(0, int(amount or 0)),
            "currency": str(attrs.get("currency") or "USD").upper().strip(),
        }

    # 3. Native Stripe Checkout / Billing webhook payload
    stripe_type = str(payload.get("type") or "").strip().lower()
    if stripe_type and isinstance(payload.get("data"), dict) and isinstance(payload["data"].get("object"), dict):
        obj = payload["data"]["object"]
        metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        if stripe_type in ("checkout.session.completed", "invoice.paid"):
            status = "PAID"
        elif stripe_type in ("charge.refunded", "customer.subscription.deleted"):
            status = "REFUNDED"
        elif stripe_type in ("invoice.payment_failed", "checkout.session.expired"):
            status = "FAILED"
        else:
            raise ValueError(f"Unsupported Stripe webhook event: {stripe_type!r}.")

        workspace_id = str(
            obj.get("client_reference_id") or metadata.get("workspace_id") or ""
        ).strip()
        plan_tier = _infer_plan_tier(
            metadata.get("plan_tier"),
            metadata.get("plan"),
            obj.get("description"),
        )
        event_id = str(payload.get("id") or f"stripe_{stripe_type}_{obj.get('id', '')}").strip()
        amount = obj.get("amount_total")
        if amount is None:
            amount = obj.get("amount_refunded") if status == "REFUNDED" else obj.get("amount_paid")
        if amount is None:
            amount = obj.get("amount") or 0
        return {
            "event_id": event_id,
            "workspace_id": workspace_id,
            "plan_tier": plan_tier,
            "status": status,
            "provider": "stripe",
            "amount_minor": max(0, int(amount or 0)),
            "currency": str(obj.get("currency") or "USD").upper().strip(),
        }

    # 4. Native Razorpay webhook payload (India UPI / Cards)
    rzp_event = str(payload.get("event") or "").strip().lower()
    if rzp_event and isinstance(payload.get("payload"), dict):
        rzp_payload = payload["payload"]
        entity: dict = {}
        for branch in ("payment", "payment_link", "refund", "subscription", "order"):
            node = rzp_payload.get(branch)
            if isinstance(node, dict) and isinstance(node.get("entity"), dict):
                entity = node["entity"]
                break
        notes = entity.get("notes") if isinstance(entity.get("notes"), dict) else {}
        if rzp_event in ("payment.captured", "order.paid", "payment_link.paid", "subscription.charged"):
            status = "PAID"
        elif rzp_event in ("refund.processed", "subscription.cancelled"):
            status = "REFUNDED"
        elif rzp_event in ("payment.failed",):
            status = "FAILED"
        else:
            raise ValueError(f"Unsupported Razorpay webhook event: {rzp_event!r}.")

        workspace_id = str(notes.get("workspace_id") or notes.get("workspace") or "").strip()
        plan_tier = _infer_plan_tier(notes.get("plan_tier"), notes.get("plan"), entity.get("description"))
        entity_id = str(entity.get("id") or "").strip()
        if not entity_id:
            raise ValueError("Razorpay webhook missing entity.id.")
        return {
            "event_id": f"rzp_{rzp_event}_{entity_id}",
            "workspace_id": workspace_id,
            "plan_tier": plan_tier,
            "status": status,
            "provider": "razorpay",
            "amount_minor": max(0, int(entity.get("amount") or 0)),
            "currency": str(entity.get("currency") or "INR").upper().strip(),
        }

    raise ValueError(
        "Unrecognized webhook payload format. Expected Lemon Squeezy, Stripe, Razorpay, "
        "or normalized {event_id, workspace_id, plan_tier} JSON."
    )


def get_checkout_url(plan_tier: str, region: str = "GLOBAL") -> str:
    """Return configured checkout link URL from env or Streamlit secrets.

    GLOBAL reads `<TIER>_CHECKOUT_URL` (e.g., Lemon Squeezy / Stripe for US, UK, EU, Global).
    INDIA reads `<TIER>_CHECKOUT_URL_INR` (optional Razorpay UPI/INR checkout link).
    """
    tier = str(plan_tier or "").upper().strip()
    reg = str(region or "GLOBAL").upper().strip()
    key = f"{tier}_CHECKOUT_URL_INR" if reg in ("IN", "INR", "INDIA") else f"{tier}_CHECKOUT_URL"
    return _read_config_value(key)


def build_checkout_url(
    plan_tier: str,
    workspace_id: str,
    user_email: str = "",
    region: str = "GLOBAL",
) -> str:
    """Attach workspace_id (and optional email) to the configured Checkout Link so webhooks
    automatically know which SaaS workspace to upgrade upon payment."""
    base_url = get_checkout_url(plan_tier, region=region)
    if not base_url:
        return ""
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    tier = str(plan_tier or "").upper().strip()
    email = str(user_email or "").strip()

    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))

    if "lemonsqueezy.com" in host:
        params["checkout[custom][workspace_id]"] = ws_id
        params["checkout[custom][plan_tier]"] = tier
        if email:
            params["checkout[email]"] = email
    elif "stripe.com" in host:
        params["client_reference_id"] = ws_id
        if email:
            params["prefilled_email"] = email
    else:
        params["workspace_id"] = ws_id
        params["plan_tier"] = tier
        if email:
            params["email"] = email

    new_query = urlencode(params)
    return urlunparse(parsed._replace(query=new_query))


def process_payment_webhook(
    event_id: str,
    workspace_id: str,
    plan_tier: str,
    status: str = "PAID",
    provider: str = "lemonsqueezy",
    amount_minor: int = 0,
    currency: str = "USD",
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
                    str(provider or "lemonsqueezy").strip().lower(),
                    tier,
                    max(0, int(amount_minor or 0)),
                    str(currency or "USD").upper().strip(),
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
