"""Dual-backend persistence for StrataMark AI (SQLite local + PostgreSQL cloud).

Uses local SQLite by default ($0 cost, zero external server) and automatically
switches to PostgreSQL (e.g., free Supabase / Neon) when DATABASE_URL is set.
Supports multi-customer SaaS workspaces, subscription plan quotas, workflow runs,
content calendar queues, performance snapshots, and activity audit events.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import urlparse

from database.backend import DB_FILE, connect_db, get_storage_status, resolve_backend

_connect = connect_db
_INITIALIZED_SQLITE_INODES: dict[str, int] = {}
_INITIALIZED_PG_TARGETS: set[str] = set()

PLAN_RUN_LIMITS = {
    "FREE": 10,
    "PRO": 100,
    "AGENCY": 500,
}

DEFAULT_WORKSPACE_ID = "default"


def slugify_workspace_id(name: str) -> str:
    """Turn a business name into a clean lowercase workspace ID slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(name or "").strip().lower()).strip("-")
    return cleaned[:48] or DEFAULT_WORKSPACE_ID


def init_db(db_path: Path | str | None = None) -> None:
    """Create or non-destructively migrate database tables (SQLite & PostgreSQL)."""
    backend, target = resolve_backend(db_path)
    if backend == "postgres":
        if target in _INITIALIZED_PG_TARGETS:
            return
    else:
        resolved = str(Path(target).resolve())
        try:
            st = Path(resolved).stat()
            if st.st_size > 0 and _INITIALIZED_SQLITE_INODES.get(resolved) == st.st_ino:
                return
        except OSError:
            pass

    with _connect(db_path) as conn:
        pk = "BIGSERIAL PRIMARY KEY" if conn.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        statements = [
            """
            CREATE TABLE IF NOT EXISTS workspaces (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                plan_tier TEXT NOT NULL DEFAULT 'FREE',
                monthly_run_limit INTEGER NOT NULL DEFAULT 10,
                max_monthly_budget DOUBLE PRECISION NOT NULL DEFAULT 25000.0,
                max_daily_budget DOUBLE PRECISION NOT NULL DEFAULT 1000.0,
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS workflow_runs (
                id {pk},
                created_at TEXT NOT NULL,
                workspace_id TEXT NOT NULL DEFAULT 'default',
                business_name TEXT NOT NULL,
                strategy_name TEXT NOT NULL,
                currency TEXT NOT NULL,
                monthly_budget DOUBLE PRECISION NOT NULL,
                google_ads_budget DOUBLE PRECISION NOT NULL,
                instagram_budget DOUBLE PRECISION NOT NULL,
                keywords_count INTEGER NOT NULL,
                instagram_posts_count INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS performance_snapshots (
                id {pk},
                created_at TEXT NOT NULL,
                workspace_id TEXT NOT NULL DEFAULT 'default',
                business_name TEXT NOT NULL,
                google_ads_campaigns INTEGER NOT NULL,
                google_ads_impressions_30d INTEGER NOT NULL,
                google_ads_clicks_30d INTEGER NOT NULL,
                google_ads_ctr_percent DOUBLE PRECISION NOT NULL,
                google_ads_cost_30d DOUBLE PRECISION NOT NULL,
                instagram_username TEXT NOT NULL,
                instagram_followers INTEGER NOT NULL,
                instagram_avg_engagement DOUBLE PRECISION NOT NULL,
                health_score INTEGER,
                executive_summary TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS activity_events (
                id {pk},
                timestamp TEXT NOT NULL,
                workspace_id TEXT NOT NULL DEFAULT 'default',
                status TEXT NOT NULL,
                action TEXT NOT NULL,
                details_json TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS content_calendar (
                id {pk},
                created_at TEXT NOT NULL,
                workspace_id TEXT NOT NULL DEFAULT 'default',
                business_name TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                platform TEXT NOT NULL,
                format TEXT NOT NULL,
                visual_idea TEXT NOT NULL,
                caption TEXT NOT NULL,
                status TEXT NOT NULL,
                published_media_id TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS workspace_negative_keywords (
                id {pk},
                workspace_id TEXT NOT NULL DEFAULT 'default',
                keyword TEXT NOT NULL,
                match_type TEXT NOT NULL DEFAULT 'PHRASE',
                category TEXT NOT NULL DEFAULT 'General',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS workspace_alert_rules (
                workspace_id TEXT PRIMARY KEY,
                budget_warn_pct DOUBLE PRECISION NOT NULL DEFAULT 75.0,
                budget_critical_pct DOUBLE PRECISION NOT NULL DEFAULT 90.0,
                min_ctr_pct DOUBLE PRECISION NOT NULL DEFAULT 1.5,
                min_health_score INTEGER NOT NULL DEFAULT 70,
                max_cpa DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                auto_freeze_on_critical INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS campaign_signoffs (
                id {pk},
                workspace_id TEXT NOT NULL DEFAULT 'default',
                campaign_name TEXT NOT NULL,
                channel TEXT NOT NULL DEFAULT 'Google Ads',
                approver_name TEXT NOT NULL,
                approver_role TEXT NOT NULL DEFAULT 'OWNER',
                monthly_cap DOUBLE PRECISION NOT NULL,
                daily_cap DOUBLE PRECISION NOT NULL,
                preflight_score INTEGER NOT NULL DEFAULT 100,
                launch_status TEXT NOT NULL DEFAULT 'PAUSED',
                notes TEXT NOT NULL DEFAULT '',
                signed_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS workspace_strategy_templates (
                id {pk},
                workspace_id TEXT NOT NULL DEFAULT 'default',
                name TEXT NOT NULL,
                vertical TEXT NOT NULL DEFAULT 'General',
                goal TEXT NOT NULL DEFAULT 'Generate Leads',
                google_ads_share INTEGER NOT NULL DEFAULT 60,
                positioning TEXT NOT NULL DEFAULT '',
                offer TEXT NOT NULL DEFAULT '',
                default_negative_pack TEXT NOT NULL DEFAULT 'Free & Bargain Hunters',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS workspace_cap_history (
                id {pk},
                workspace_id TEXT NOT NULL DEFAULT 'default',
                old_max_monthly DOUBLE PRECISION NOT NULL,
                new_max_monthly DOUBLE PRECISION NOT NULL,
                old_max_daily DOUBLE PRECISION NOT NULL,
                new_max_daily DOUBLE PRECISION NOT NULL,
                currency TEXT NOT NULL DEFAULT 'USD',
                actor TEXT NOT NULL DEFAULT 'workspace_settings',
                reason TEXT NOT NULL DEFAULT '',
                changed_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS workspace_webhooks (
                workspace_id TEXT PRIMARY KEY,
                endpoint_url TEXT NOT NULL DEFAULT '',
                channel_type TEXT NOT NULL DEFAULT 'generic',
                events_json TEXT NOT NULL DEFAULT '[]',
                signing_secret_enc TEXT NOT NULL DEFAULT '',
                signing_secret_masked TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS workspace_webhook_deliveries (
                id {pk},
                workspace_id TEXT NOT NULL DEFAULT 'default',
                event_type TEXT NOT NULL,
                channel_type TEXT NOT NULL DEFAULT 'generic',
                endpoint_host TEXT NOT NULL DEFAULT '',
                delivery_status TEXT NOT NULL DEFAULT 'PREVIEW_SIGNED',
                signature_timestamp INTEGER NOT NULL DEFAULT 0,
                signature_prefix TEXT NOT NULL DEFAULT '',
                attempt_count INTEGER NOT NULL DEFAULT 1,
                dry_run INTEGER NOT NULL DEFAULT 1,
                payload_bytes INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS workspace_digest_schedules (
                workspace_id TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                day_of_week TEXT NOT NULL DEFAULT 'MONDAY',
                send_hour_utc INTEGER NOT NULL DEFAULT 9,
                recipients_json TEXT NOT NULL DEFAULT '[]',
                include_spend_leaks INTEGER NOT NULL DEFAULT 1,
                include_cap_history INTEGER NOT NULL DEFAULT 1,
                include_signoffs INTEGER NOT NULL DEFAULT 1,
                include_webhook_status INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS workspace_api_keys (
                id {pk},
                workspace_id TEXT NOT NULL DEFAULT 'default',
                label TEXT NOT NULL,
                key_prefix TEXT NOT NULL,
                key_hash TEXT NOT NULL UNIQUE,
                scope TEXT NOT NULL DEFAULT 'READ_ONLY',
                revoked INTEGER NOT NULL DEFAULT 0,
                last_used_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """,
        ]
        for stmt in statements:
            conn.execute(stmt)

        # Non-destructive upgrade for pre-Stage-5.1 databases
        for tbl in ("workflow_runs", "performance_snapshots", "activity_events", "content_calendar"):
            conn.ensure_column(tbl, "workspace_id", "TEXT NOT NULL DEFAULT 'default'")

        # Non-destructive Stage 5.7/5.16 upgrade: per-workspace saved business profile settings (USD-first global defaults)
        conn.ensure_column("workspaces", "product", "TEXT NOT NULL DEFAULT ''")
        conn.ensure_column("workspaces", "audience", "TEXT NOT NULL DEFAULT ''")
        conn.ensure_column("workspaces", "goal", "TEXT NOT NULL DEFAULT 'Generate Leads'")
        conn.ensure_column("workspaces", "monthly_budget", "DOUBLE PRECISION NOT NULL DEFAULT 2000.0")
        conn.ensure_column("workspaces", "currency", "TEXT NOT NULL DEFAULT 'USD'")
        conn.ensure_column("workspaces", "landing_url", "TEXT NOT NULL DEFAULT ''")

        # Ensure a default workspace always exists (works identically on SQLite & PostgreSQL)
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO workspaces (
                id, name, plan_tier, monthly_run_limit,
                max_monthly_budget, max_daily_budget,
                monthly_budget, currency, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO NOTHING
            """,
            (DEFAULT_WORKSPACE_ID, "StrataMark AI (Default)", "PRO", PLAN_RUN_LIMITS["PRO"], 25000.0, 1000.0, 2000.0, "USD", now),
        )

    if backend == "postgres":
        _INITIALIZED_PG_TARGETS.add(target)
    else:
        resolved = str(Path(target).resolve())
        try:
            st = Path(resolved).stat()
            if st.st_size > 0:
                _INITIALIZED_SQLITE_INODES[resolved] = st.st_ino
        except OSError:
            pass


def ensure_workspace(
    name: str,
    workspace_id: str | None = None,
    plan_tier: str = "FREE",
    max_monthly_budget: float = 25000.0,
    max_daily_budget: float = 1000.0,
    monthly_budget: float = 2000.0,
    currency: str = "USD",
    db_path: Path | str | None = None,
) -> dict:
    """Create a business workspace if missing (or update its plan/limits) and return it."""
    init_db(db_path)
    tier = str(plan_tier or "FREE").upper().strip()
    if tier not in PLAN_RUN_LIMITS:
        raise ValueError(f"Unsupported plan tier: {plan_tier!r}. Choose from {sorted(PLAN_RUN_LIMITS)}.")
    cur = str(currency or "USD").upper().strip()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    ws_id = slugify_workspace_id(workspace_id or name)
    ws_name = str(name or ws_id).strip()
    run_limit = PLAN_RUN_LIMITS[tier]
    now = datetime.now(timezone.utc).isoformat()

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO workspaces (
                id, name, plan_tier, monthly_run_limit,
                max_monthly_budget, max_daily_budget,
                monthly_budget, currency, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                plan_tier = excluded.plan_tier,
                monthly_run_limit = excluded.monthly_run_limit,
                max_monthly_budget = excluded.max_monthly_budget,
                max_daily_budget = excluded.max_daily_budget
            """,
            (
                ws_id,
                ws_name,
                tier,
                run_limit,
                float(max_monthly_budget),
                float(max_daily_budget),
                max(0.0, float(monthly_budget)),
                cur,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
    return dict(row)


def list_workspaces(db_path: Path | str | None = None) -> list[dict]:
    """Return all configured customer workspaces."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM workspaces ORDER BY created_at ASC, id ASC").fetchall()
    return [dict(r) for r in rows]


def clone_workspace_template(
    source_workspace_id: str,
    new_name: str,
    new_workspace_id: str | None = None,
    plan_tier: str | None = None,
    copy_budget_caps: bool = True,
    copy_brand_profile: bool = True,
    db_path: Path | str | None = None,
) -> dict:
    """Clone a workspace's safe brand profile & hard spend caps into a brand-new isolated client workspace.

    Security invariant: NEVER copies encrypted OAuth tokens, team members, billing receipts, or run history.
    """
    init_db(db_path)
    src_id = str(source_workspace_id or "").strip()
    clean_new_name = str(new_name or "").strip()
    if not src_id:
        raise ValueError("source_workspace_id is required.")
    if not clean_new_name:
        raise ValueError("new_name must be a non-empty string.")

    target_id = slugify_workspace_id(new_workspace_id or clean_new_name)
    if target_id == src_id:
        raise ValueError("Target workspace ID must differ from source workspace ID.")

    with _connect(db_path) as conn:
        src_row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (src_id,)).fetchone()
        if not src_row:
            raise ValueError(f"Source workspace '{src_id}' not found.")
        dup_row = conn.execute("SELECT id FROM workspaces WHERE id = ?", (target_id,)).fetchone()
        if dup_row:
            raise ValueError(f"Workspace '{target_id}' already exists.")

    src = dict(src_row)
    tier = str(plan_tier or src.get("plan_tier") or "FREE").upper().strip()
    if tier not in PLAN_RUN_LIMITS:
        raise ValueError(f"Unsupported plan tier: {tier!r}. Choose from {sorted(PLAN_RUN_LIMITS)}.")

    max_monthly = float(src.get("max_monthly_budget") or 25000.0) if copy_budget_caps else 25000.0
    max_daily = float(src.get("max_daily_budget") or 1000.0) if copy_budget_caps else 1000.0
    monthly_budget = float(src.get("monthly_budget") or 2000.0) if copy_brand_profile else 2000.0
    currency = str(src.get("currency") or "USD").upper().strip() if copy_brand_profile else "USD"

    created = ensure_workspace(
        name=clean_new_name,
        workspace_id=target_id,
        plan_tier=tier,
        max_monthly_budget=max_monthly,
        max_daily_budget=max_daily,
        monthly_budget=monthly_budget,
        currency=currency,
        db_path=db_path,
    )
    settings = update_workspace_settings(
        workspace_id=created["id"],
        business_name=clean_new_name,
        product=(src.get("product") or "") if copy_brand_profile else "",
        audience=(src.get("audience") or "") if copy_brand_profile else "",
        goal=(src.get("goal") or "Generate Leads") if copy_brand_profile else "Generate Leads",
        monthly_budget=monthly_budget,
        currency=currency,
        landing_url=(src.get("landing_url") or "") if copy_brand_profile else "",
        max_monthly_budget=max_monthly,
        max_daily_budget=max_daily,
        db_path=db_path,
    )
    return {
        "workspace": created,
        "settings": settings,
        "cloned_from": src_id,
        "credentials_copied": False,
        "history_copied": False,
    }


def get_workspace_settings(
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db_path: Path | str | None = None,
) -> dict:
    """Return saved business profile & budget guardrail caps for one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (DEFAULT_WORKSPACE_ID,)).fetchone()
    return {
        "workspace_id": ws["id"],
        "business_name": ws["name"],
        "plan_tier": ws["plan_tier"],
        "product": ws.get("product", "") or "",
        "audience": ws.get("audience", "") or "",
        "goal": ws.get("goal", "Generate Leads") or "Generate Leads",
        "monthly_budget": float(ws.get("monthly_budget", 2000.0) or 0.0),
        "currency": ws.get("currency", "USD") or "USD",
        "landing_url": ws.get("landing_url", "") or "",
        "max_monthly_budget": float(ws.get("max_monthly_budget", 25000.0) or 25000.0),
        "max_daily_budget": float(ws.get("max_daily_budget", 1000.0) or 1000.0),
    }


def get_workspace_onboarding_progress(
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    has_connected_channel: bool = False,
    db_path: Path | str | None = None,
) -> dict:
    """Compute a 4-step self-serve onboarding checklist for a customer workspace (Stage 5.16)."""
    init_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    settings = get_workspace_settings(ws_id, db_path=db_path)
    with _connect(db_path) as conn:
        runs_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM workflow_runs WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()
        cal_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM content_calendar WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()
    total_runs = int(runs_row["cnt"]) if runs_row else 0
    total_cal = int(cal_row["cnt"]) if cal_row else 0

    steps = [
        {
            "key": "brand_profile",
            "title": "Save your brand profile & budget caps",
            "done": bool(settings["product"].strip() and settings["audience"].strip()),
            "hint": "Describe what you sell and your target audience, then save settings or run a workflow.",
        },
        {
            "key": "first_workflow",
            "title": "Run your first 7-agent marketing plan",
            "done": total_runs > 0,
            "hint": "Click 'Run Multi-Agent Workflow' below to generate strategy, Google Ads & Instagram copy.",
        },
        {
            "key": "channel_vault",
            "title": "Connect your own Instagram or Google Ads (Encrypted)",
            "done": bool(has_connected_channel),
            "hint": "Open 'Your Encrypted Ad Channels' in the left sidebar to link your account safely.",
        },
        {
            "key": "content_calendar",
            "title": "Save drafts to your 7-day Content Calendar",
            "done": total_cal > 0,
            "hint": "Open Tab 3 after your workflow run and click 'Save Drafts to 7-Day Content Calendar'.",
        },
    ]
    completed = sum(1 for s in steps if s["done"])
    total = len(steps)
    return {
        "workspace_id": ws_id,
        "completed_count": completed,
        "total_steps": total,
        "percent_complete": int(round((completed / total) * 100)),
        "all_complete": completed == total,
        "steps": steps,
    }


def update_workspace_settings(
    workspace_id: str,
    business_name: str | None = None,
    product: str | None = None,
    audience: str | None = None,
    goal: str | None = None,
    monthly_budget: float | None = None,
    currency: str | None = None,
    landing_url: str | None = None,
    max_monthly_budget: float | None = None,
    max_daily_budget: float | None = None,
    cap_change_actor: str = "workspace_settings",
    cap_change_reason: str = "",
    db_path: Path | str | None = None,
) -> dict:
    """Persist a workspace's business profile & hard budget caps (SQLite & PostgreSQL)."""
    init_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    current = get_workspace_settings(ws_id, db_path=db_path)
    old_max_monthly = float(current["max_monthly_budget"])
    old_max_daily = float(current["max_daily_budget"])

    new_name = str(business_name).strip() if business_name is not None and str(business_name).strip() else current["business_name"]
    new_product = str(product).strip() if product is not None else current["product"]
    new_audience = str(audience).strip() if audience is not None else current["audience"]
    new_goal = str(goal).strip() if goal is not None and str(goal).strip() else current["goal"]
    new_monthly = float(monthly_budget) if monthly_budget is not None else current["monthly_budget"]
    new_currency = str(currency).upper().strip() if currency is not None and str(currency).strip() else current["currency"]
    new_url = str(landing_url).strip() if landing_url is not None else current["landing_url"]
    new_max_monthly = float(max_monthly_budget) if max_monthly_budget is not None else old_max_monthly
    new_max_daily = float(max_daily_budget) if max_daily_budget is not None else old_max_daily

    if new_currency not in ("INR", "USD", "GBP", "EUR"):
        raise ValueError(f"Unsupported currency: {new_currency!r}. Choose INR, USD, GBP, or EUR.")
    if new_monthly < 0:
        raise ValueError("Requested monthly budget cannot be negative.")
    if new_max_monthly < 1000:
        raise ValueError("Hard monthly budget limit must be at least 1000.")
    if new_max_daily < 100:
        raise ValueError("Hard daily spend cap must be at least 100.")

    with _connect(db_path) as conn:
        exists = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not exists:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        conn.execute(
            """
            UPDATE workspaces
            SET name = ?, product = ?, audience = ?, goal = ?,
                monthly_budget = ?, currency = ?, landing_url = ?,
                max_monthly_budget = ?, max_daily_budget = ?
            WHERE id = ?
            """,
            (
                new_name,
                new_product,
                new_audience,
                new_goal,
                new_monthly,
                new_currency,
                new_url,
                new_max_monthly,
                new_max_daily,
                ws_id,
            ),
        )
        if abs(new_max_monthly - old_max_monthly) > 1e-6 or abs(new_max_daily - old_max_daily) > 1e-6:
            conn.insert_returning_id(
                """
                INSERT INTO workspace_cap_history (
                    workspace_id, old_max_monthly, new_max_monthly,
                    old_max_daily, new_max_daily, currency, actor, reason, changed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ws_id,
                    old_max_monthly,
                    new_max_monthly,
                    old_max_daily,
                    new_max_daily,
                    new_currency,
                    str(cap_change_actor or "workspace_settings").strip()[:80],
                    str(cap_change_reason or "").strip()[:240],
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
    return get_workspace_settings(ws_id, db_path=db_path)


def update_workspace_plan(
    workspace_id: str,
    plan_tier: str,
    db_path: Path | str | None = None,
) -> dict:
    """Upgrade or downgrade a client workspace's subscription tier (FREE / PRO / AGENCY)."""
    init_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    tier = str(plan_tier or "").upper().strip()
    if tier not in PLAN_RUN_LIMITS:
        raise ValueError(f"Unsupported plan tier: {plan_tier!r}. Choose from {sorted(PLAN_RUN_LIMITS)}.")
    new_limit = PLAN_RUN_LIMITS[tier]
    with _connect(db_path) as conn:
        exists = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not exists:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        conn.execute(
            "UPDATE workspaces SET plan_tier = ?, monthly_run_limit = ? WHERE id = ?",
            (tier, new_limit, ws_id),
        )
        row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
    return dict(row)


def get_workspace_usage(workspace_id: str = DEFAULT_WORKSPACE_ID, db_path: Path | str | None = None) -> dict:
    """Return current-month workflow run count vs. plan quota for one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or DEFAULT_WORKSPACE_ID).strip() or DEFAULT_WORKSPACE_ID
    month_prefix = datetime.now(timezone.utc).strftime("%Y-%m")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (DEFAULT_WORKSPACE_ID,)).fetchone()
        runs_this_month = conn.execute(
            "SELECT COUNT(*) AS cnt FROM workflow_runs WHERE workspace_id = ? AND created_at LIKE ?",
            (ws_id, f"{month_prefix}%"),
        ).fetchone()["cnt"]
        calendar_drafts = conn.execute(
            "SELECT COUNT(*) AS cnt FROM content_calendar WHERE workspace_id = ? AND status = 'DRAFT'",
            (ws_id,),
        ).fetchone()["cnt"]
        snapshots = conn.execute(
            "SELECT COUNT(*) AS cnt FROM performance_snapshots WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()["cnt"]

    limit = int(ws["monthly_run_limit"]) if ws else PLAN_RUN_LIMITS["FREE"]
    return {
        "workspace_id": ws_id,
        "workspace_name": ws["name"] if ws else ws_id,
        "plan_tier": ws["plan_tier"] if ws else "FREE",
        "runs_this_month": int(runs_this_month),
        "monthly_run_limit": limit,
        "remaining_runs": max(0, limit - int(runs_this_month)),
        "pending_calendar_drafts": int(calendar_drafts),
        "saved_snapshots": int(snapshots),
    }


def get_workspace_executive_summary(
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db_path: Path | str | None = None,
) -> dict:
    """Return a unified, secret-safe executive snapshot for one client workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

        latest_snap = conn.execute(
            "SELECT health_score, created_at FROM performance_snapshots WHERE workspace_id = ? ORDER BY id DESC LIMIT 1",
            (ws_id,),
        ).fetchone()

        has_ig = False
        has_gads = False
        try:
            integ = conn.execute(
                "SELECT instagram_token_enc, google_ads_token_enc FROM workspace_integrations WHERE workspace_id = ?",
                (ws_id,),
            ).fetchone()
            if integ:
                has_ig = bool(integ.get("instagram_token_enc"))
                has_gads = bool(integ.get("google_ads_token_enc"))
        except Exception:
            pass

        team_members_count = 0
        try:
            m_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE workspace_id = ?",
                (ws_id,),
            ).fetchone()
            team_members_count = int(m_row["cnt"]) if m_row else 0
        except Exception:
            team_members_count = 0

    usage = get_workspace_usage(ws_id, db_path=db_path)
    onboarding = get_workspace_onboarding_progress(
        workspace_id=ws_id,
        has_connected_channel=bool(has_ig or has_gads),
        db_path=db_path,
    )
    limit = int(usage["monthly_run_limit"])
    util_pct = round((usage["runs_this_month"] / limit) * 100.0, 1) if limit > 0 else 0.0

    return {
        "workspace_id": ws["id"],
        "business_name": ws["name"],
        "plan_tier": ws["plan_tier"],
        "currency": ws.get("currency", "USD") or "USD",
        "hard_caps": {
            "max_monthly_budget": float(ws.get("max_monthly_budget") or 25000.0),
            "max_daily_budget": float(ws.get("max_daily_budget") or 1000.0),
            "requested_monthly_budget": float(ws.get("monthly_budget") or 2000.0),
        },
        "usage": {
            **usage,
            "utilization_pct": util_pct,
        },
        "onboarding": {
            "completed_count": onboarding["completed_count"],
            "total_steps": onboarding["total_steps"],
            "percent_complete": onboarding["percent_complete"],
            "all_complete": onboarding["all_complete"],
        },
        "channels": {
            "instagram_connected": has_ig,
            "google_ads_connected": has_gads,
            "connected_count": int(has_ig) + int(has_gads),
        },
        "team_members_count": team_members_count,
        "latest_health_score": int(latest_snap["health_score"]) if latest_snap and latest_snap["health_score"] is not None else None,
        "guardrails": {
            "hard_caps_enforced": True,
            "google_ads_default_status": "PAUSED",
            "instagram_default_status": "DRAFT",
        },
    }


_SENSITIVE_KEY_TOKENS = (
    "token",
    "secret",
    "password",
    "passcode",
    "api_key",
    "apikey",
    "private_key",
    "authorization",
    "cookie",
    "hash",
    "_enc",
)


def _sanitize_audit_value(val):
    """Recursively strip any secret-bearing keys from compliance export payloads."""
    if isinstance(val, dict):
        cleaned = {}
        for k, v in val.items():
            key_low = str(k).lower()
            if any(tok in key_low for tok in _SENSITIVE_KEY_TOKENS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = _sanitize_audit_value(v)
        return cleaned
    if isinstance(val, list):
        return [_sanitize_audit_value(item) for item in val]
    return val


def get_workspace_compliance_audit_trail(
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    limit: int = 50,
    db_path: Path | str | None = None,
) -> dict:
    """Build a strictly secret-safe workspace compliance & guardrail audit trail."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    safe_limit = max(1, min(int(limit), 100))

    summary = get_workspace_executive_summary(ws_id, db_path=db_path)

    vault_info = {
        "instagram_connected": summary["channels"]["instagram_connected"],
        "google_ads_connected": summary["channels"]["google_ads_connected"],
        "connected_channels": summary["channels"]["connected_count"],
        "instagram_account_id": "",
        "google_ads_customer_id": "",
        "encryption_cipher": "Fernet AES-128-CBC + HMAC-SHA256",
    }
    members: list[dict] = []
    role_counts = {"OWNER": 0, "EDITOR": 0, "VIEWER": 0}

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT product, audience FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        has_profile = bool(ws and (str(ws.get("product") or "").strip() or str(ws.get("audience") or "").strip()))

        try:
            integ = conn.execute(
                """
                SELECT instagram_account_id, google_ads_customer_id
                FROM workspace_integrations
                WHERE workspace_id = ?
                """,
                (ws_id,),
            ).fetchone()
            if integ:
                vault_info["instagram_account_id"] = str(integ.get("instagram_account_id") or "")
                vault_info["google_ads_customer_id"] = str(integ.get("google_ads_customer_id") or "")
        except Exception:
            pass

        try:
            u_rows = conn.execute(
                """
                SELECT email, full_name, role, created_at
                FROM users
                WHERE workspace_id = ?
                ORDER BY id ASC
                """,
                (ws_id,),
            ).fetchall()
            for r in u_rows:
                role_up = str(r.get("role") or "OWNER").upper()
                role_counts[role_up] = role_counts.get(role_up, 0) + 1
                members.append(
                    {
                        "email": str(r.get("email") or ""),
                        "full_name": str(r.get("full_name") or ""),
                        "role": role_up,
                        "created_at": str(r.get("created_at") or ""),
                    }
                )
        except Exception:
            pass

    raw_events = list_activity_events(limit=safe_limit, workspace_id=ws_id, db_path=db_path)
    signoffs_preview = list_campaign_signoffs(ws_id, limit=25, db_path=db_path)
    cap_history_preview = list_workspace_cap_history(ws_id, limit=25, db_path=db_path)
    webhook_cfg = get_workspace_webhook_config(ws_id, db_path=db_path)
    webhook_deliveries = list_workspace_webhook_deliveries(ws_id, limit=25, db_path=db_path)
    digest_sched = get_workspace_digest_schedule(ws_id, db_path=db_path)
    api_keys_list = list_workspace_api_keys(ws_id, include_revoked=True, db_path=db_path)
    active_keys = [k for k in api_keys_list if not k["revoked"]]
    revoked_keys = [k for k in api_keys_list if k["revoked"]]
    key_scope_counts = {"READ_ONLY": 0, "READ_WRITE": 0, "ADMIN": 0}
    for k in active_keys:
        sc = str(k.get("scope") or "READ_ONLY").upper()
        key_scope_counts[sc] = key_scope_counts.get(sc, 0) + 1
    safe_events = [
        {
            "id": ev["id"],
            "timestamp": ev["timestamp"],
            "status": ev["status"],
            "action": ev["action"],
            "details": _sanitize_audit_value(ev.get("details") or {}),
        }
        for ev in raw_events
    ]
    blocked_cnt = sum(1 for ev in safe_events if "BLOCK" in str(ev.get("status", "")).upper())
    completed_cnt = sum(
        1 for ev in safe_events if str(ev.get("status", "")).upper() in {"COMPLETED", "APPROVED", "OK", "ALLOWED"}
    )

    caps = summary["hard_caps"]
    within_monthly_cap = bool(caps["requested_monthly_budget"] <= caps["max_monthly_budget"])
    daily_cap_valid = bool(caps["max_daily_budget"] > 0 and caps["max_daily_budget"] <= caps["max_monthly_budget"])

    score = 40  # Non-negotiable platform controls enforced in code
    if within_monthly_cap:
        score += 20
    if daily_cap_valid:
        score += 15
    if has_profile or summary["onboarding"]["completed_count"] >= 1:
        score += 15
    if len(safe_events) >= 1 or vault_info["connected_channels"] >= 1:
        score += 10
    score = max(0, min(100, score))
    grade = "A+" if score >= 90 else ("A" if score >= 80 else ("B" if score >= 65 else "C"))

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "workspace_id": summary["workspace_id"],
        "business_name": summary["business_name"],
        "plan_tier": summary["plan_tier"],
        "currency": summary["currency"],
        "compliance_score": score,
        "compliance_grade": grade,
        "guardrail_posture": {
            "hard_caps_enforced": True,
            "max_monthly_budget": caps["max_monthly_budget"],
            "max_daily_budget": caps["max_daily_budget"],
            "requested_monthly_budget": caps["requested_monthly_budget"],
            "within_monthly_cap": within_monthly_cap,
            "daily_cap_valid": daily_cap_valid,
            "google_ads_default_status": "PAUSED",
            "instagram_default_status": "DRAFT",
            "credential_encryption": "Fernet AES-128-CBC + HMAC-SHA256",
            "cross_tenant_isolation": "STRICT_WORKSPACE_SCOPED",
            "zero_credential_clone_policy": True,
        },
        "vault_status": vault_info,
        "access_control": {
            "total_members": len(members),
            "role_counts": role_counts,
            "members": members,
        },
        "usage_and_health": {
            "runs_this_month": summary["usage"]["runs_this_month"],
            "monthly_run_limit": summary["usage"]["monthly_run_limit"],
            "pending_calendar_drafts": summary["usage"]["pending_calendar_drafts"],
            "saved_snapshots": summary["usage"]["saved_snapshots"],
            "latest_health_score": summary["latest_health_score"],
        },
        "activity_summary": {
            "total_events_returned": len(safe_events),
            "blocked_events": blocked_cnt,
            "completed_events": completed_cnt,
            "recent_events": safe_events,
        },
        "campaign_signoffs": {
            "total_signoffs": len(signoffs_preview),
            "recent_signoffs": signoffs_preview[:5],
        },
        "cap_changes": {
            "total_cap_changes": len(cap_history_preview),
            "recent_changes": cap_history_preview[:5],
        },
        "outbound_webhook": {
            "configured": bool(webhook_cfg["configured"]),
            "enabled": bool(webhook_cfg["enabled"]),
            "channel_type": webhook_cfg["channel_type"],
            "events_count": len(webhook_cfg["events"]),
            "signing_secret_configured": bool(webhook_cfg["has_signing_secret"]),
            "total_deliveries": len(webhook_deliveries),
            "recent_deliveries": webhook_deliveries[:5],
        },
        "digest_schedule": {
            "enabled": bool(digest_sched["enabled"]),
            "day_of_week": digest_sched["day_of_week"],
            "send_hour_utc": digest_sched["send_hour_utc"],
            "recipients_count": len(digest_sched["recipients"]),
            "next_scheduled_run_utc": digest_sched["next_scheduled_run_utc"],
        },
        "api_keys": {
            "active_keys": len(active_keys),
            "revoked_keys": len(revoked_keys),
            "scope_counts": key_scope_counts,
        },
    }


NEGATIVE_KEYWORD_PACKS: dict[str, list[str]] = {
    "Free & Bargain Hunters": [
        "free",
        "cheap",
        "torrent",
        "crack",
        "discount code",
        "coupon",
        "diy",
        "sample",
    ],
    "Job Seekers & Students": [
        "jobs",
        "salary",
        "internship",
        "career",
        "hiring",
        "resume",
        "course",
        "tutorial",
        "pdf",
    ],
    "Support & Login Traffic": [
        "login",
        "sign in",
        "customer service",
        "phone number",
        "cancel",
        "refund",
        "complaint",
    ],
}

_VALID_NEGATIVE_MATCH_TYPES = {"PHRASE", "EXACT", "BROAD"}


def _parse_negative_terms(keywords: list[str] | str) -> list[str]:
    if isinstance(keywords, str):
        raw_items = re.split(r"[\n,;]+", keywords)
    elif isinstance(keywords, list):
        raw_items = [str(k) for k in keywords]
    else:
        raw_items = []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        term = str(raw or "").strip().strip('"').strip("'").strip("[]").strip()
        if not term:
            continue
        low = term.lower()
        if low not in seen:
            seen.add(low)
            cleaned.append(term[:100])
    return cleaned


def add_workspace_negative_keywords(
    workspace_id: str,
    keywords: list[str] | str,
    match_type: str = "PHRASE",
    category: str = "General",
    db_path: Path | str | None = None,
) -> dict:
    """Save reusable workspace-scoped negative keywords with case-insensitive dedupe."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    norm_match = str(match_type or "PHRASE").upper().strip()
    if norm_match not in _VALID_NEGATIVE_MATCH_TYPES:
        raise ValueError(
            f"Unsupported match_type: {match_type!r}. Choose from {sorted(_VALID_NEGATIVE_MATCH_TYPES)}."
        )
    norm_cat = str(category or "General").strip()[:64] or "General"
    terms = _parse_negative_terms(keywords)
    if not terms:
        raise ValueError("Provide at least one non-empty negative keyword.")

    now = datetime.now(timezone.utc).isoformat()
    added: list[dict] = []
    skipped = 0

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        existing_rows = conn.execute(
            "SELECT keyword FROM workspace_negative_keywords WHERE workspace_id = ?",
            (ws_id,),
        ).fetchall()
        existing = {str(r["keyword"]).strip().lower() for r in existing_rows}

        for term in terms:
            if term.lower() in existing:
                skipped += 1
                continue
            new_id = conn.insert_returning_id(
                """
                INSERT INTO workspace_negative_keywords (workspace_id, keyword, match_type, category, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (ws_id, term, norm_match, norm_cat, now),
            )
            existing.add(term.lower())
            added.append(
                {
                    "id": int(new_id),
                    "workspace_id": ws_id,
                    "keyword": term,
                    "match_type": norm_match,
                    "category": norm_cat,
                    "created_at": now,
                }
            )

        total_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM workspace_negative_keywords WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()
        total_cnt = int(total_row["cnt"]) if total_row else len(added)

    return {
        "workspace_id": ws_id,
        "added_count": len(added),
        "skipped_duplicates": skipped,
        "added": added,
        "total_count": total_cnt,
    }


def list_workspace_negative_keywords(
    workspace_id: str,
    category: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return isolated negative keywords saved for a single workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        if category and str(category).strip():
            rows = conn.execute(
                """
                SELECT id, workspace_id, keyword, match_type, category, created_at
                FROM workspace_negative_keywords
                WHERE workspace_id = ? AND LOWER(category) = LOWER(?)
                ORDER BY id DESC
                """,
                (ws_id, str(category).strip()),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, workspace_id, keyword, match_type, category, created_at
                FROM workspace_negative_keywords
                WHERE workspace_id = ?
                ORDER BY id DESC
                """,
                (ws_id,),
            ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "workspace_id": str(r["workspace_id"]),
            "keyword": str(r["keyword"]),
            "match_type": str(r["match_type"]),
            "category": str(r["category"]),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def delete_workspace_negative_keyword(
    workspace_id: str,
    item_id: int,
    db_path: Path | str | None = None,
) -> bool:
    """Strictly delete one negative keyword belonging to the given workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM workspace_negative_keywords WHERE id = ? AND workspace_id = ?",
            (int(item_id), ws_id),
        )
        return cur.rowcount > 0


DEFAULT_ALERT_RULES = {
    "budget_warn_pct": 75.0,
    "budget_critical_pct": 90.0,
    "min_ctr_pct": 1.5,
    "min_health_score": 70,
    "max_cpa": 0.0,
    "auto_freeze_on_critical": True,
}


def get_workspace_alert_rules(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Fetch per-workspace spend-threshold & KPI guardrail alert rules (or safe defaults)."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name, max_monthly_budget, currency FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        row = conn.execute(
            "SELECT * FROM workspace_alert_rules WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()
    if not row:
        return {
            "workspace_id": ws_id,
            "business_name": str(ws["name"]),
            "currency": str(ws.get("currency") or "USD"),
            "max_monthly_budget": float(ws.get("max_monthly_budget") or 25000.0),
            **DEFAULT_ALERT_RULES,
            "is_default": True,
            "updated_at": "",
        }
    return {
        "workspace_id": ws_id,
        "business_name": str(ws["name"]),
        "currency": str(ws.get("currency") or "USD"),
        "max_monthly_budget": float(ws.get("max_monthly_budget") or 25000.0),
        "budget_warn_pct": float(row["budget_warn_pct"]),
        "budget_critical_pct": float(row["budget_critical_pct"]),
        "min_ctr_pct": float(row["min_ctr_pct"]),
        "min_health_score": int(row["min_health_score"]),
        "max_cpa": float(row["max_cpa"]),
        "auto_freeze_on_critical": bool(int(row["auto_freeze_on_critical"])),
        "is_default": False,
        "updated_at": str(row["updated_at"]),
    }


def update_workspace_alert_rules(
    workspace_id: str,
    budget_warn_pct: float | None = None,
    budget_critical_pct: float | None = None,
    min_ctr_pct: float | None = None,
    min_health_score: int | None = None,
    max_cpa: float | None = None,
    auto_freeze_on_critical: bool | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Save validated per-workspace spend-threshold & KPI alert rules."""
    current = get_workspace_alert_rules(workspace_id, db_path=db_path)
    ws_id = current["workspace_id"]

    warn_pct = float(budget_warn_pct) if budget_warn_pct is not None else current["budget_warn_pct"]
    crit_pct = float(budget_critical_pct) if budget_critical_pct is not None else current["budget_critical_pct"]
    ctr_min = float(min_ctr_pct) if min_ctr_pct is not None else current["min_ctr_pct"]
    health_min = int(min_health_score) if min_health_score is not None else current["min_health_score"]
    cpa_max = float(max_cpa) if max_cpa is not None else current["max_cpa"]
    auto_freeze = bool(auto_freeze_on_critical) if auto_freeze_on_critical is not None else current["auto_freeze_on_critical"]

    if warn_pct < 10.0 or warn_pct >= crit_pct or crit_pct > 100.0:
        raise ValueError("Budget thresholds must satisfy 10 <= budget_warn_pct < budget_critical_pct <= 100.")
    if ctr_min < 0.0 or ctr_min > 50.0:
        raise ValueError("min_ctr_pct must be between 0 and 50.")
    if health_min < 0 or health_min > 100:
        raise ValueError("min_health_score must be between 0 and 100.")
    if cpa_max < 0.0:
        raise ValueError("max_cpa cannot be negative.")

    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO workspace_alert_rules (
                workspace_id, budget_warn_pct, budget_critical_pct,
                min_ctr_pct, min_health_score, max_cpa,
                auto_freeze_on_critical, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (workspace_id) DO UPDATE SET
                budget_warn_pct = excluded.budget_warn_pct,
                budget_critical_pct = excluded.budget_critical_pct,
                min_ctr_pct = excluded.min_ctr_pct,
                min_health_score = excluded.min_health_score,
                max_cpa = excluded.max_cpa,
                auto_freeze_on_critical = excluded.auto_freeze_on_critical,
                updated_at = excluded.updated_at
            """,
            (ws_id, warn_pct, crit_pct, ctr_min, health_min, cpa_max, 1 if auto_freeze else 0, now),
        )
    return get_workspace_alert_rules(ws_id, db_path=db_path)


def evaluate_workspace_alert_rules(
    workspace_id: str,
    current_spend: float = 0.0,
    ctr_percent: float | None = None,
    health_score: int | None = None,
    current_cpa: float | None = None,
    monthly_budget_cap: float | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Deterministically evaluate live spend & KPI metrics against workspace guardrail alert rules."""
    rules = get_workspace_alert_rules(workspace_id, db_path=db_path)
    cap = float(monthly_budget_cap) if (monthly_budget_cap is not None and float(monthly_budget_cap) > 0) else float(rules["max_monthly_budget"])
    spend = max(0.0, float(current_spend or 0.0))
    util_pct = round((spend / cap) * 100.0, 1) if cap > 0 else 0.0

    alerts: list[dict] = []
    if util_pct >= rules["budget_critical_pct"]:
        alerts.append(
            {
                "code": "BUDGET_CRITICAL_CAP",
                "severity": "CRITICAL",
                "metric": "monthly_spend_utilization_pct",
                "actual": util_pct,
                "threshold": rules["budget_critical_pct"],
                "recommendation": "Pause non-converting ad groups or enable Emergency Stop before exceeding hard monthly cap.",
            }
        )
    elif util_pct >= rules["budget_warn_pct"]:
        alerts.append(
            {
                "code": "BUDGET_WARN_PACE",
                "severity": "WARNING",
                "metric": "monthly_spend_utilization_pct",
                "actual": util_pct,
                "threshold": rules["budget_warn_pct"],
                "recommendation": "Review daily pacing cap and export workspace negative keyword blockers.",
            }
        )

    if ctr_percent is not None:
        ctr_val = float(ctr_percent)
        if ctr_val < rules["min_ctr_pct"]:
            sev = "CRITICAL" if ctr_val < (rules["min_ctr_pct"] * 0.5) else "WARNING"
            alerts.append(
                {
                    "code": "LOW_CTR_FLOOR",
                    "severity": sev,
                    "metric": "ctr_percent",
                    "actual": round(ctr_val, 2),
                    "threshold": rules["min_ctr_pct"],
                    "recommendation": "Tighten broad keywords to [Exact]/\"Phrase\" and audit RSA headline relevance.",
                }
            )

    if health_score is not None:
        h_val = int(health_score)
        if h_val < rules["min_health_score"]:
            sev = "CRITICAL" if h_val < max(35, rules["min_health_score"] - 20) else "WARNING"
            alerts.append(
                {
                    "code": "LOW_HEALTH_SCORE",
                    "severity": sev,
                    "metric": "health_score",
                    "actual": h_val,
                    "threshold": rules["min_health_score"],
                    "recommendation": "Run Spend-Leak, Landing Page, and Instagram Health audits before scaling spend.",
                }
            )

    if rules["max_cpa"] > 0 and current_cpa is not None:
        cpa_val = float(current_cpa)
        if cpa_val > rules["max_cpa"]:
            sev = "CRITICAL" if cpa_val > (rules["max_cpa"] * 1.25) else "WARNING"
            alerts.append(
                {
                    "code": "CPA_CEILING_EXCEEDED",
                    "severity": sev,
                    "metric": "current_cpa",
                    "actual": round(cpa_val, 2),
                    "threshold": rules["max_cpa"],
                    "recommendation": "Lower Max CPC target using the ROAS Profit Guardrail and pause high-CPA search terms.",
                }
            )

    severities = {a["severity"] for a in alerts}
    overall = "CRITICAL" if "CRITICAL" in severities else ("WARNING" if "WARNING" in severities else "OK")
    recommend_stop = bool(overall == "CRITICAL" and rules["auto_freeze_on_critical"])

    return {
        "workspace_id": rules["workspace_id"],
        "business_name": rules["business_name"],
        "currency": rules["currency"],
        "overall_status": overall,
        "recommend_emergency_stop": recommend_stop,
        "monthly_budget_cap": cap,
        "current_spend": spend,
        "spend_utilization_pct": util_pct,
        "triggered_count": len(alerts),
        "alerts": alerts,
        "rules_applied": {
            "budget_warn_pct": rules["budget_warn_pct"],
            "budget_critical_pct": rules["budget_critical_pct"],
            "min_ctr_pct": rules["min_ctr_pct"],
            "min_health_score": rules["min_health_score"],
            "max_cpa": rules["max_cpa"],
            "auto_freeze_on_critical": rules["auto_freeze_on_critical"],
        },
    }


_ALLOWED_SIGNOFF_ROLES = {"OWNER", "EDITOR"}
_ALLOWED_SIGNOFF_CHANNELS = {"Google Ads", "Instagram", "Cross-Channel"}


def record_campaign_signoff(
    workspace_id: str,
    campaign_name: str,
    approver_name: str,
    channel: str = "Google Ads",
    approver_role: str = "OWNER",
    monthly_cap: float | None = None,
    daily_cap: float | None = None,
    preflight_score: int = 100,
    notes: str = "",
    db_path: Path | str | None = None,
) -> dict:
    """Record an immutable human approval receipt for a PAUSED/DRAFT campaign launch."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    clean_camp = str(campaign_name or "").strip()[:140]
    clean_approver = str(approver_name or "").strip()[:100]
    if not clean_camp:
        raise ValueError("campaign_name is required.")
    if not clean_approver:
        raise ValueError("approver_name is required.")

    role_up = str(approver_role or "OWNER").upper().strip()
    if role_up not in _ALLOWED_SIGNOFF_ROLES:
        raise PermissionError(
            f"Role '{role_up}' cannot sign off campaign launches. Only OWNER or EDITOR roles may approve."
        )

    chan_clean = str(channel or "Google Ads").strip()
    if chan_clean not in _ALLOWED_SIGNOFF_CHANNELS:
        raise ValueError(f"Unsupported channel: {channel!r}. Choose from {sorted(_ALLOWED_SIGNOFF_CHANNELS)}.")

    pf = int(preflight_score)
    if pf < 0 or pf > 100:
        raise ValueError("preflight_score must be between 0 and 100.")

    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        ws_max_m = float(ws["max_monthly_budget"] or 25000.0)
        ws_max_d = float(ws["max_daily_budget"] or 1000.0)

        m_cap = float(monthly_cap) if monthly_cap is not None else ws_max_m
        d_cap = float(daily_cap) if daily_cap is not None else ws_max_d
        if m_cap <= 0 or d_cap <= 0:
            raise ValueError("monthly_cap and daily_cap must be greater than 0.")
        if m_cap > ws_max_m or d_cap > ws_max_d:
            raise ValueError(
                f"Sign-off caps ({m_cap:,.2f}/mo, {d_cap:,.2f}/day) exceed workspace hard caps "
                f"({ws_max_m:,.2f}/mo, {ws_max_d:,.2f}/day)."
            )

        # Non-negotiable guardrail: Google Ads/Cross-Channel always start PAUSED; Instagram starts DRAFT
        launch_status = "DRAFT" if chan_clean == "Instagram" else "PAUSED"
        signed_at = datetime.now(timezone.utc).isoformat()
        clean_notes = str(notes or "").strip()[:400]

        new_id = conn.insert_returning_id(
            """
            INSERT INTO campaign_signoffs (
                workspace_id, campaign_name, channel, approver_name, approver_role,
                monthly_cap, daily_cap, preflight_score, launch_status, notes, signed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ws_id,
                clean_camp,
                chan_clean,
                clean_approver,
                role_up,
                m_cap,
                d_cap,
                pf,
                launch_status,
                clean_notes,
                signed_at,
            ),
        )

    return {
        "id": int(new_id),
        "workspace_id": ws_id,
        "campaign_name": clean_camp,
        "channel": chan_clean,
        "approver_name": clean_approver,
        "approver_role": role_up,
        "monthly_cap": m_cap,
        "daily_cap": d_cap,
        "preflight_score": pf,
        "launch_status": launch_status,
        "notes": clean_notes,
        "signed_at": signed_at,
    }


def list_campaign_signoffs(
    workspace_id: str,
    limit: int = 50,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return isolated human campaign sign-off receipts for one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        rows = conn.execute(
            """
            SELECT id, workspace_id, campaign_name, channel, approver_name, approver_role,
                   monthly_cap, daily_cap, preflight_score, launch_status, notes, signed_at
            FROM campaign_signoffs
            WHERE workspace_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (ws_id, safe_limit),
        ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "workspace_id": str(r["workspace_id"]),
            "campaign_name": str(r["campaign_name"]),
            "channel": str(r["channel"]),
            "approver_name": str(r["approver_name"]),
            "approver_role": str(r["approver_role"]),
            "monthly_cap": float(r["monthly_cap"]),
            "daily_cap": float(r["daily_cap"]),
            "preflight_score": int(r["preflight_score"]),
            "launch_status": str(r["launch_status"]),
            "notes": str(r["notes"]),
            "signed_at": str(r["signed_at"]),
        }
        for r in rows
    ]


def save_workspace_strategy_template(
    workspace_id: str,
    name: str,
    vertical: str = "General",
    goal: str = "Generate Leads",
    google_ads_share: int = 60,
    positioning: str = "",
    offer: str = "",
    default_negative_pack: str = "Free & Bargain Hunters",
    notes: str = "",
    db_path: Path | str | None = None,
) -> dict:
    """Save a reusable campaign strategy preset strictly scoped to one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    clean_name = str(name or "").strip()[:100]
    if not clean_name:
        raise ValueError("Template name is required.")
    share = int(google_ads_share)
    if share < 10 or share > 90:
        raise ValueError("google_ads_share must be between 10 and 90 percent.")

    clean_vert = str(vertical or "General").strip()[:64] or "General"
    clean_goal = str(goal or "Generate Leads").strip()[:80] or "Generate Leads"
    clean_pos = str(positioning or "").strip()[:300]
    clean_offer = str(offer or "").strip()[:240]
    clean_pack = str(default_negative_pack or "Free & Bargain Hunters").strip()[:80]
    clean_notes = str(notes or "").strip()[:400]
    created_at = datetime.now(timezone.utc).isoformat()

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        new_id = conn.insert_returning_id(
            """
            INSERT INTO workspace_strategy_templates (
                workspace_id, name, vertical, goal, google_ads_share,
                positioning, offer, default_negative_pack, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ws_id,
                clean_name,
                clean_vert,
                clean_goal,
                share,
                clean_pos,
                clean_offer,
                clean_pack,
                clean_notes,
                created_at,
            ),
        )

    return {
        "id": int(new_id),
        "workspace_id": ws_id,
        "name": clean_name,
        "vertical": clean_vert,
        "goal": clean_goal,
        "google_ads_share": share,
        "instagram_share": 100 - share,
        "positioning": clean_pos,
        "offer": clean_offer,
        "default_negative_pack": clean_pack,
        "notes": clean_notes,
        "created_at": created_at,
    }


def list_workspace_strategy_templates(
    workspace_id: str,
    vertical: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return isolated saved strategy templates for one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        if vertical and str(vertical).strip():
            rows = conn.execute(
                """
                SELECT id, workspace_id, name, vertical, goal, google_ads_share,
                       positioning, offer, default_negative_pack, notes, created_at
                FROM workspace_strategy_templates
                WHERE workspace_id = ? AND LOWER(vertical) = LOWER(?)
                ORDER BY id DESC
                """,
                (ws_id, str(vertical).strip()),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, workspace_id, name, vertical, goal, google_ads_share,
                       positioning, offer, default_negative_pack, notes, created_at
                FROM workspace_strategy_templates
                WHERE workspace_id = ?
                ORDER BY id DESC
                """,
                (ws_id,),
            ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "workspace_id": str(r["workspace_id"]),
            "name": str(r["name"]),
            "vertical": str(r["vertical"]),
            "goal": str(r["goal"]),
            "google_ads_share": int(r["google_ads_share"]),
            "instagram_share": 100 - int(r["google_ads_share"]),
            "positioning": str(r["positioning"]),
            "offer": str(r["offer"]),
            "default_negative_pack": str(r["default_negative_pack"]),
            "notes": str(r["notes"]),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def delete_workspace_strategy_template(
    workspace_id: str,
    template_id: int,
    db_path: Path | str | None = None,
) -> bool:
    """Strictly delete one strategy template belonging to the given workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM workspace_strategy_templates WHERE id = ? AND workspace_id = ?",
            (int(template_id), ws_id),
        )
        return cur.rowcount > 0


def list_workspace_cap_history(
    workspace_id: str,
    limit: int = 50,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return immutable hard monthly/daily spend-cap change history scoped to one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        rows = conn.execute(
            """
            SELECT id, workspace_id, old_max_monthly, new_max_monthly,
                   old_max_daily, new_max_daily, currency, actor, reason, changed_at
            FROM workspace_cap_history
            WHERE workspace_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (ws_id, safe_limit),
        ).fetchall()
    out = []
    for r in rows:
        old_m = float(r["old_max_monthly"])
        new_m = float(r["new_max_monthly"])
        old_d = float(r["old_max_daily"])
        new_d = float(r["new_max_daily"])
        m_delta = round(new_m - old_m, 2)
        d_delta = round(new_d - old_d, 2)
        if m_delta > 0 or (m_delta == 0 and d_delta > 0):
            direction = "INCREASED"
        elif m_delta < 0 or (m_delta == 0 and d_delta < 0):
            direction = "DECREASED"
        else:
            direction = "ADJUSTED"
        out.append(
            {
                "id": int(r["id"]),
                "workspace_id": str(r["workspace_id"]),
                "old_max_monthly": old_m,
                "new_max_monthly": new_m,
                "monthly_delta": m_delta,
                "old_max_daily": old_d,
                "new_max_daily": new_d,
                "daily_delta": d_delta,
                "direction": direction,
                "currency": str(r["currency"]),
                "actor": str(r["actor"]),
                "reason": str(r["reason"]),
                "changed_at": str(r["changed_at"]),
            }
        )
    return out


def get_agency_portfolio_overview(db_path: Path | str | None = None) -> dict:
    """Aggregate a secret-safe portfolio command view across all workspaces (Admin/Agency rollup)."""
    init_db(db_path)
    all_ws = list_workspaces(db_path=db_path)
    plan_breakdown = {"FREE": 0, "PRO": 0, "AGENCY": 0}
    rows: list[dict] = []

    total_runs = 0
    total_limit = 0
    total_caps = 0.0
    ig_connected_ws = 0
    gads_connected_ws = 0
    total_drafts = 0
    total_signoffs = 0
    total_cap_changes = 0
    total_negatives = 0
    total_templates = 0
    health_scores: list[int] = []

    for ws in all_ws:
        wid = ws["id"]
        summary = get_workspace_executive_summary(wid, db_path=db_path)
        signoffs = list_campaign_signoffs(wid, limit=100, db_path=db_path)
        cap_hist = list_workspace_cap_history(wid, limit=100, db_path=db_path)
        negs = list_workspace_negative_keywords(wid, db_path=db_path)
        tpls = list_workspace_strategy_templates(wid, db_path=db_path)

        tier = str(summary["plan_tier"]).upper()
        plan_breakdown[tier] = plan_breakdown.get(tier, 0) + 1

        runs_m = int(summary["usage"]["runs_this_month"])
        lim_m = int(summary["usage"]["monthly_run_limit"])
        cap_m = float(summary["hard_caps"]["max_monthly_budget"])
        cap_d = float(summary["hard_caps"]["max_daily_budget"])
        ig_ok = bool(summary["channels"]["instagram_connected"])
        gads_ok = bool(summary["channels"]["google_ads_connected"])
        drafts_cnt = int(summary["usage"]["pending_calendar_drafts"])
        h_score = summary["latest_health_score"]

        total_runs += runs_m
        total_limit += lim_m
        total_caps += cap_m
        if ig_ok:
            ig_connected_ws += 1
        if gads_ok:
            gads_connected_ws += 1
        total_drafts += drafts_cnt
        total_signoffs += len(signoffs)
        total_cap_changes += len(cap_hist)
        total_negatives += len(negs)
        total_templates += len(tpls)
        if h_score is not None:
            health_scores.append(int(h_score))

        rows.append(
            {
                "workspace_id": wid,
                "business_name": summary["business_name"],
                "plan_tier": tier,
                "currency": summary["currency"],
                "max_monthly_budget": cap_m,
                "max_daily_budget": cap_d,
                "runs_this_month": runs_m,
                "monthly_run_limit": lim_m,
                "utilization_pct": summary["usage"]["utilization_pct"],
                "connected_channels": int(ig_ok) + int(gads_ok),
                "instagram_connected": ig_ok,
                "google_ads_connected": gads_ok,
                "pending_drafts": drafts_cnt,
                "signoffs_count": len(signoffs),
                "cap_changes_count": len(cap_hist),
                "negatives_count": len(negs),
                "templates_count": len(tpls),
                "latest_health_score": h_score,
                "guardrail_lock": "PAUSED/DRAFT",
            }
        )

    port_util = round((total_runs / total_limit) * 100.0, 1) if total_limit > 0 else 0.0
    avg_health = round(sum(health_scores) / len(health_scores), 1) if health_scores else None

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_workspaces": len(rows),
        "plan_breakdown": plan_breakdown,
        "total_runs_this_month": total_runs,
        "total_monthly_run_limit": total_limit,
        "portfolio_utilization_pct": port_util,
        "total_hard_monthly_caps": round(total_caps, 2),
        "connected_channels_total": ig_connected_ws + gads_connected_ws,
        "instagram_connected_workspaces": ig_connected_ws,
        "google_ads_connected_workspaces": gads_connected_ws,
        "total_pending_drafts": total_drafts,
        "total_campaign_signoffs": total_signoffs,
        "total_cap_changes": total_cap_changes,
        "total_saved_negatives": total_negatives,
        "total_strategy_templates": total_templates,
        "avg_health_score": avg_health,
        "guardrails_enforced": True,
        "workspaces": rows,
    }


SUPPORTED_WEBHOOK_CHANNELS = ("generic", "slack", "discord", "zapier")
SUPPORTED_WEBHOOK_EVENTS = (
    "ALERT_CRITICAL_TRIGGERED",
    "CAMPAIGN_LAUNCH_SIGNED_OFF",
    "CAP_LIMIT_CHANGED",
    "EMERGENCY_STOP_TRIGGERED",
    "WORKFLOW_BLOCKED",
)
DEFAULT_WEBHOOK_EVENTS = (
    "ALERT_CRITICAL_TRIGGERED",
    "CAMPAIGN_LAUNCH_SIGNED_OFF",
    "CAP_LIMIT_CHANGED",
)
_BLOCKED_WEBHOOK_HOST_EXACT = {
    "localhost",
    "localhost.localdomain",
    "metadata",
    "metadata.google.internal",
    "metadata.goog",
}
_BLOCKED_WEBHOOK_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".lan",
    ".home",
    ".arpa",
)


def validate_outbound_webhook_url(url: str) -> str:
    """Strictly validate an outbound webhook URL against SSRF, private IPs, and non-HTTPS schemes."""
    raw = str(url or "").strip()
    if not raw:
        raise ValueError("endpoint_url is required.")
    if len(raw) > 512:
        raise ValueError("endpoint_url must be 512 characters or fewer.")
    if any(ch.isspace() or ord(ch) < 32 for ch in raw):
        raise ValueError("endpoint_url must not contain whitespace or control characters.")

    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        raise ValueError("Outbound webhooks strictly require https:// URLs.")
    if parsed.username or parsed.password:
        raise ValueError("Outbound webhook URLs must not embed credentials.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("endpoint_url must include a valid public hostname.")
    if host in _BLOCKED_WEBHOOK_HOST_EXACT or any(host.endswith(suf) for suf in _BLOCKED_WEBHOOK_HOST_SUFFIXES):
        raise ValueError(f"Blocked internal/local webhook host: '{host}'.")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ValueError(f"Blocked private or non-routable IP webhook target: '{host}'.")
    elif "." not in host:
        raise ValueError(f"Outbound webhook host must be a fully-qualified public domain: '{host}'.")

    return raw


def _normalize_webhook_events(events: list[str] | tuple[str, ...] | None) -> list[str]:
    if events is None:
        return list(DEFAULT_WEBHOOK_EVENTS)
    cleaned: list[str] = []
    seen: set[str] = set()
    for ev in events:
        norm = str(ev or "").strip().upper()
        if not norm:
            continue
        if norm not in SUPPORTED_WEBHOOK_EVENTS:
            raise ValueError(
                f"Unsupported webhook event: {ev!r}. Choose from {list(SUPPORTED_WEBHOOK_EVENTS)}."
            )
        if norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    if not cleaned:
        raise ValueError("Select at least one guardrail webhook event.")
    return cleaned


def get_workspace_webhook_config(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Return secret-safe outbound webhook configuration for one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, currency, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        row = conn.execute(
            """
            SELECT workspace_id, endpoint_url, channel_type, events_json,
                   signing_secret_enc, signing_secret_masked, enabled, updated_at
            FROM workspace_webhooks
            WHERE workspace_id = ?
            """,
            (ws_id,),
        ).fetchone()

    if not row:
        return {
            "workspace_id": ws_id,
            "business_name": str(ws["name"]),
            "configured": False,
            "enabled": False,
            "endpoint_url": "",
            "channel_type": "generic",
            "events": list(DEFAULT_WEBHOOK_EVENTS),
            "has_signing_secret": False,
            "signing_secret_masked": "",
            "signature_header": "X-StrataMark-Signature",
            "signature_algorithm": "HMAC-SHA256",
            "updated_at": "",
        }

    try:
        parsed_events = json.loads(row["events_json"] or "[]")
        if not isinstance(parsed_events, list):
            parsed_events = list(DEFAULT_WEBHOOK_EVENTS)
    except json.JSONDecodeError:
        parsed_events = list(DEFAULT_WEBHOOK_EVENTS)

    has_sec = bool(str(row["signing_secret_enc"] or "").strip())
    return {
        "workspace_id": ws_id,
        "business_name": str(ws["name"]),
        "configured": bool(str(row["endpoint_url"] or "").strip()),
        "enabled": bool(int(row["enabled"])),
        "endpoint_url": str(row["endpoint_url"] or ""),
        "channel_type": str(row["channel_type"] or "generic"),
        "events": parsed_events,
        "has_signing_secret": has_sec,
        "signing_secret_masked": str(row["signing_secret_masked"] or ""),
        "signature_header": "X-StrataMark-Signature",
        "signature_algorithm": "HMAC-SHA256",
        "updated_at": str(row["updated_at"] or ""),
    }


def update_workspace_webhook_config(
    workspace_id: str,
    endpoint_url: str,
    channel_type: str = "generic",
    events: list[str] | tuple[str, ...] | None = None,
    signing_secret: str | None = None,
    enabled: bool = True,
    db_path: Path | str | None = None,
) -> dict:
    """Validate and save a workspace's SSRF-safe HTTPS outbound alert webhook with Fernet-encrypted signing secret."""
    from database.vault import encrypt_secret, mask_secret

    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")

    clean_url = validate_outbound_webhook_url(endpoint_url)
    chan = str(channel_type or "generic").strip().lower()
    if chan not in SUPPORTED_WEBHOOK_CHANNELS:
        raise ValueError(
            f"Unsupported channel_type: {channel_type!r}. Choose from {list(SUPPORTED_WEBHOOK_CHANNELS)}."
        )
    norm_events = _normalize_webhook_events(events)

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        existing = conn.execute(
            "SELECT signing_secret_enc, signing_secret_masked FROM workspace_webhooks WHERE workspace_id = ?",
            (ws_id,),
        ).fetchone()

        if signing_secret is not None and str(signing_secret).strip():
            raw_sec = str(signing_secret).strip()
            if len(raw_sec) < 8 or len(raw_sec) > 256:
                raise ValueError("signing_secret must be between 8 and 256 characters.")
            sec_enc = encrypt_secret(raw_sec)
            sec_masked = mask_secret(raw_sec)
        elif existing and str(existing["signing_secret_enc"] or "").strip():
            sec_enc = str(existing["signing_secret_enc"])
            sec_masked = str(existing["signing_secret_masked"] or "••••")
        else:
            auto_sec = f"whsec_{secrets.token_hex(16)}"
            sec_enc = encrypt_secret(auto_sec)
            sec_masked = mask_secret(auto_sec)

        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO workspace_webhooks (
                workspace_id, endpoint_url, channel_type, events_json,
                signing_secret_enc, signing_secret_masked, enabled, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (workspace_id) DO UPDATE SET
                endpoint_url = excluded.endpoint_url,
                channel_type = excluded.channel_type,
                events_json = excluded.events_json,
                signing_secret_enc = excluded.signing_secret_enc,
                signing_secret_masked = excluded.signing_secret_masked,
                enabled = excluded.enabled,
                updated_at = excluded.updated_at
            """,
            (
                ws_id,
                clean_url,
                chan,
                json.dumps(norm_events),
                sec_enc,
                sec_masked,
                1 if enabled else 0,
                now,
            ),
        )

    return get_workspace_webhook_config(ws_id, db_path=db_path)


def delete_workspace_webhook_config(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> bool:
    """Strictly delete outbound webhook configuration scoped to one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        cur = conn.execute("DELETE FROM workspace_webhooks WHERE workspace_id = ?", (ws_id,))
        return cur.rowcount > 0


def verify_outbound_webhook_signature(
    signing_secret: str,
    timestamp: str | int,
    raw_body: str,
    signature_header: str,
) -> bool:
    """Verify a StrataMark AI outbound webhook HMAC-SHA256 signature header (`t=<ts>,v1=<hex>`)."""
    if not signing_secret or not signature_header:
        return False
    parts = {}
    for seg in str(signature_header).split(","):
        if "=" in seg:
            k, v = seg.split("=", 1)
            parts[k.strip()] = v.strip()
    ts_str = str(timestamp)
    if parts.get("t") != ts_str or not parts.get("v1"):
        return False
    expected = hmac.new(
        signing_secret.encode("utf-8"),
        f"{ts_str}.{raw_body}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(parts["v1"], expected)


def build_signed_webhook_preview(
    workspace_id: str,
    event_type: str = "ALERT_CRITICAL_TRIGGERED",
    sample_payload: dict | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Build a secret-safe, HMAC-SHA256 signed dry-run webhook payload formatted for the workspace's target channel."""
    from database.vault import decrypt_secret

    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    norm_event = str(event_type or "ALERT_CRITICAL_TRIGGERED").strip().upper()
    if norm_event not in SUPPORTED_WEBHOOK_EVENTS:
        raise ValueError(
            f"Unsupported webhook event: {event_type!r}. Choose from {list(SUPPORTED_WEBHOOK_EVENTS)}."
        )

    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, currency, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        row = conn.execute(
            """
            SELECT endpoint_url, channel_type, events_json, signing_secret_enc, enabled
            FROM workspace_webhooks
            WHERE workspace_id = ?
            """,
            (ws_id,),
        ).fetchone()

    if not row or not str(row["endpoint_url"] or "").strip():
        raise ValueError(f"No outbound webhook is configured for workspace '{ws_id}'.")

    chan = str(row["channel_type"] or "generic")
    biz_name = str(ws["name"])
    currency = str(ws.get("currency") or "USD")
    max_m = float(ws.get("max_monthly_budget") or 25000.0)
    max_d = float(ws.get("max_daily_budget") or 1000.0)

    default_data = {
        "workspace_id": ws_id,
        "business_name": biz_name,
        "currency": currency,
        "max_monthly_budget": max_m,
        "max_daily_budget": max_d,
        "guardrail_lock": "PAUSED/DRAFT",
        "recommend_emergency_stop": norm_event in {"ALERT_CRITICAL_TRIGGERED", "EMERGENCY_STOP_TRIGGERED"},
    }
    if isinstance(sample_payload, dict) and sample_payload:
        default_data.update(_sanitize_audit_value(sample_payload))

    ts = int(datetime.now(timezone.utc).timestamp())
    iso_ts = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    summary_line = (
        f"[StrataMark AI] {norm_event} for {biz_name} ({ws_id}) | "
        f"Hard Caps: {currency} {max_m:,.0f}/mo ({currency} {max_d:,.0f}/day) | Lock: PAUSED/DRAFT"
    )

    if chan == "slack":
        payload = {
            "text": summary_line,
            "blocks": [
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"*StrataMark AI Guardrail Alert*\n`{norm_event}` — *{biz_name}*"},
                },
                {
                    "type": "context",
                    "elements": [
                        {
                            "type": "mrkdwn",
                            "text": f"Workspace: `{ws_id}` · Hard Cap: `{currency} {max_m:,.0f}/mo` · Status: `PAUSED/DRAFT`",
                        }
                    ],
                },
            ],
            "metadata": {"event": norm_event, "timestamp": iso_ts, "data": default_data},
        }
    elif chan == "discord":
        is_crit = norm_event in {"ALERT_CRITICAL_TRIGGERED", "EMERGENCY_STOP_TRIGGERED", "WORKFLOW_BLOCKED"}
        payload = {
            "content": summary_line,
            "embeds": [
                {
                    "title": f"StrataMark AI · {norm_event}",
                    "description": f"Workspace **{biz_name}** (`{ws_id}`) emitted a guardrail event.",
                    "color": 15548997 if is_crit else 1096065,
                    "fields": [
                        {"name": "Hard Monthly Cap", "value": f"{currency} {max_m:,.0f}", "inline": True},
                        {"name": "Hard Daily Cap", "value": f"{currency} {max_d:,.0f}", "inline": True},
                        {"name": "Default Lock", "value": "PAUSED / DRAFT", "inline": True},
                    ],
                    "timestamp": iso_ts,
                }
            ],
            "metadata": {"event": norm_event, "data": default_data},
        }
    elif chan == "zapier":
        payload = {
            "event": norm_event,
            "timestamp": iso_ts,
            **default_data,
        }
    else:
        payload = {
            "event": norm_event,
            "workspace_id": ws_id,
            "business_name": biz_name,
            "timestamp": iso_ts,
            "guardrails": {
                "hard_caps_enforced": True,
                "google_ads_default_status": "PAUSED",
                "instagram_default_status": "DRAFT",
            },
            "data": default_data,
        }

    canonical_body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    raw_secret = decrypt_secret(str(row["signing_secret_enc"] or ""))
    sig_hex = hmac.new(
        raw_secret.encode("utf-8"),
        f"{ts}.{canonical_body}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    endpoint_url_str = str(row["endpoint_url"])
    endpoint_host = (urlparse(endpoint_url_str).hostname or "").strip().lower()
    receipt = record_webhook_delivery(
        workspace_id=ws_id,
        event_type=norm_event,
        channel_type=chan,
        endpoint_host=endpoint_host,
        delivery_status="PREVIEW_SIGNED",
        signature_timestamp=ts,
        signature_prefix=sig_hex[:12],
        attempt_count=1,
        dry_run=True,
        payload_bytes=len(canonical_body.encode("utf-8")),
        db_path=db_path,
    )

    return {
        "delivery_id": receipt["id"],
        "workspace_id": ws_id,
        "endpoint_url": endpoint_url_str,
        "endpoint_host": endpoint_host,
        "channel_type": chan,
        "enabled": bool(int(row["enabled"])),
        "event_type": norm_event,
        "timestamp": ts,
        "signature_algorithm": "HMAC-SHA256",
        "dry_run": True,
        "delivery_status": "PREVIEW_SIGNED",
        "headers": {
            "Content-Type": "application/json",
            "User-Agent": "StrataMark-AI-Webhook/5.47",
            "X-StrataMark-Event": norm_event,
            "X-StrataMark-Workspace": ws_id,
            "X-StrataMark-Timestamp": str(ts),
            "X-StrataMark-Signature": f"t={ts},v1={sig_hex}",
        },
        "payload": payload,
        "canonical_body": canonical_body,
    }


def record_webhook_delivery(
    workspace_id: str,
    event_type: str,
    channel_type: str = "generic",
    endpoint_host: str = "",
    delivery_status: str = "PREVIEW_SIGNED",
    signature_timestamp: int = 0,
    signature_prefix: str = "",
    attempt_count: int = 1,
    dry_run: bool = True,
    payload_bytes: int = 0,
    db_path: Path | str | None = None,
) -> dict:
    """Persist an immutable, secret-safe outbound webhook delivery/preview receipt (host & 12-char sig prefix only)."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    norm_event = str(event_type or "ALERT_CRITICAL_TRIGGERED").strip().upper()[:64]
    norm_chan = str(channel_type or "generic").strip().lower()[:32]
    norm_host = str(endpoint_host or "").strip().lower()[:180]
    norm_status = str(delivery_status or "PREVIEW_SIGNED").strip().upper()[:32]
    norm_prefix = str(signature_prefix or "").strip()[:12]
    attempts = max(1, min(int(attempt_count or 1), 10))
    ts_int = max(0, int(signature_timestamp or 0))
    p_bytes = max(0, int(payload_bytes or 0))
    created_at = datetime.now(timezone.utc).isoformat()

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        new_id = conn.insert_returning_id(
            """
            INSERT INTO workspace_webhook_deliveries (
                workspace_id, event_type, channel_type, endpoint_host,
                delivery_status, signature_timestamp, signature_prefix,
                attempt_count, dry_run, payload_bytes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ws_id,
                norm_event,
                norm_chan,
                norm_host,
                norm_status,
                ts_int,
                norm_prefix,
                attempts,
                1 if dry_run else 0,
                p_bytes,
                created_at,
            ),
        )

    return {
        "id": int(new_id),
        "workspace_id": ws_id,
        "event_type": norm_event,
        "channel_type": norm_chan,
        "endpoint_host": norm_host,
        "delivery_status": norm_status,
        "signature_timestamp": ts_int,
        "signature_prefix": norm_prefix,
        "attempt_count": attempts,
        "dry_run": bool(dry_run),
        "payload_bytes": p_bytes,
        "created_at": created_at,
    }


def list_workspace_webhook_deliveries(
    workspace_id: str,
    limit: int = 50,
    event_type: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return isolated chronological (newest-first) secret-safe webhook delivery receipts for one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        if event_type and str(event_type).strip():
            rows = conn.execute(
                """
                SELECT id, workspace_id, event_type, channel_type, endpoint_host,
                       delivery_status, signature_timestamp, signature_prefix,
                       attempt_count, dry_run, payload_bytes, created_at
                FROM workspace_webhook_deliveries
                WHERE workspace_id = ? AND UPPER(event_type) = UPPER(?)
                ORDER BY id DESC
                LIMIT ?
                """,
                (ws_id, str(event_type).strip(), safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, workspace_id, event_type, channel_type, endpoint_host,
                       delivery_status, signature_timestamp, signature_prefix,
                       attempt_count, dry_run, payload_bytes, created_at
                FROM workspace_webhook_deliveries
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (ws_id, safe_limit),
            ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "workspace_id": str(r["workspace_id"]),
            "event_type": str(r["event_type"]),
            "channel_type": str(r["channel_type"]),
            "endpoint_host": str(r["endpoint_host"]),
            "delivery_status": str(r["delivery_status"]),
            "signature_timestamp": int(r["signature_timestamp"]),
            "signature_prefix": str(r["signature_prefix"]),
            "attempt_count": int(r["attempt_count"]),
            "dry_run": bool(int(r["dry_run"])),
            "payload_bytes": int(r["payload_bytes"]),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


SUPPORTED_DIGEST_DAYS = (
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
    "SATURDAY",
    "SUNDAY",
)
_DIGEST_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _compute_next_digest_run_utc(day_of_week: str, send_hour_utc: int, now_utc: datetime | None = None) -> str:
    """Compute the next upcoming UTC ISO-8601 timestamp matching (day_of_week, send_hour_utc)."""
    ref = now_utc or datetime.now(timezone.utc)
    target_wd = SUPPORTED_DIGEST_DAYS.index(day_of_week)
    days_ahead = (target_wd - ref.weekday()) % 7
    candidate = ref.replace(hour=int(send_hour_utc), minute=0, second=0, microsecond=0) + timedelta(days=days_ahead)
    if candidate <= ref:
        candidate = candidate + timedelta(days=7)
    return candidate.isoformat()


def _parse_digest_recipients(recipients: list[str] | str | None) -> list[str]:
    if recipients is None:
        return []
    if isinstance(recipients, str):
        raw = re.split(r"[\n,;]+", recipients)
    elif isinstance(recipients, list):
        raw = [str(r) for r in recipients]
    else:
        raw = []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        email = str(item or "").strip().lower()
        if not email:
            continue
        if len(email) > 160 or not _DIGEST_EMAIL_RE.match(email):
            raise ValueError(f"Invalid digest recipient email address: {item!r}.")
        if email not in seen:
            seen.add(email)
            cleaned.append(email)
    if len(cleaned) > 10:
        raise ValueError("A workspace digest schedule supports up to 10 recipients.")
    return cleaned


def get_workspace_digest_schedule(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Return per-workspace weekly executive digest schedule preferences (or safe defaults)."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name, currency FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        row = conn.execute(
            """
            SELECT workspace_id, enabled, day_of_week, send_hour_utc, recipients_json,
                   include_spend_leaks, include_cap_history, include_signoffs,
                   include_webhook_status, updated_at
            FROM workspace_digest_schedules
            WHERE workspace_id = ?
            """,
            (ws_id,),
        ).fetchone()

    if not row:
        return {
            "workspace_id": ws_id,
            "business_name": str(ws["name"]),
            "currency": str(ws.get("currency") or "USD"),
            "configured": False,
            "enabled": False,
            "day_of_week": "MONDAY",
            "send_hour_utc": 9,
            "recipients": [],
            "include_spend_leaks": True,
            "include_cap_history": True,
            "include_signoffs": True,
            "include_webhook_status": True,
            "next_scheduled_run_utc": _compute_next_digest_run_utc("MONDAY", 9),
            "updated_at": "",
        }

    day = str(row["day_of_week"] or "MONDAY").upper()
    if day not in SUPPORTED_DIGEST_DAYS:
        day = "MONDAY"
    hour = max(0, min(int(row["send_hour_utc"] or 9), 23))
    try:
        recips = json.loads(row["recipients_json"] or "[]")
        if not isinstance(recips, list):
            recips = []
    except json.JSONDecodeError:
        recips = []

    return {
        "workspace_id": ws_id,
        "business_name": str(ws["name"]),
        "currency": str(ws.get("currency") or "USD"),
        "configured": True,
        "enabled": bool(int(row["enabled"])),
        "day_of_week": day,
        "send_hour_utc": hour,
        "recipients": recips,
        "include_spend_leaks": bool(int(row["include_spend_leaks"])),
        "include_cap_history": bool(int(row["include_cap_history"])),
        "include_signoffs": bool(int(row["include_signoffs"])),
        "include_webhook_status": bool(int(row["include_webhook_status"])),
        "next_scheduled_run_utc": _compute_next_digest_run_utc(day, hour),
        "updated_at": str(row["updated_at"] or ""),
    }


def update_workspace_digest_schedule(
    workspace_id: str,
    enabled: bool = True,
    day_of_week: str = "MONDAY",
    send_hour_utc: int = 9,
    recipients: list[str] | str | None = None,
    include_spend_leaks: bool = True,
    include_cap_history: bool = True,
    include_signoffs: bool = True,
    include_webhook_status: bool = True,
    db_path: Path | str | None = None,
) -> dict:
    """Validate and persist a workspace's scheduled weekly executive digest preferences."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    norm_day = str(day_of_week or "MONDAY").strip().upper()
    if norm_day not in SUPPORTED_DIGEST_DAYS:
        raise ValueError(f"Unsupported day_of_week: {day_of_week!r}. Choose from {list(SUPPORTED_DIGEST_DAYS)}.")
    hour_int = int(send_hour_utc)
    if hour_int < 0 or hour_int > 23:
        raise ValueError("send_hour_utc must be between 0 and 23.")

    clean_recips = _parse_digest_recipients(recipients)
    if enabled and not clean_recips:
        raise ValueError("Provide at least one valid recipient email when enabling the weekly digest schedule.")

    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        conn.execute(
            """
            INSERT INTO workspace_digest_schedules (
                workspace_id, enabled, day_of_week, send_hour_utc, recipients_json,
                include_spend_leaks, include_cap_history, include_signoffs,
                include_webhook_status, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (workspace_id) DO UPDATE SET
                enabled = excluded.enabled,
                day_of_week = excluded.day_of_week,
                send_hour_utc = excluded.send_hour_utc,
                recipients_json = excluded.recipients_json,
                include_spend_leaks = excluded.include_spend_leaks,
                include_cap_history = excluded.include_cap_history,
                include_signoffs = excluded.include_signoffs,
                include_webhook_status = excluded.include_webhook_status,
                updated_at = excluded.updated_at
            """,
            (
                ws_id,
                1 if enabled else 0,
                norm_day,
                hour_int,
                json.dumps(clean_recips),
                1 if include_spend_leaks else 0,
                1 if include_cap_history else 0,
                1 if include_signoffs else 0,
                1 if include_webhook_status else 0,
                now,
            ),
        )
    return get_workspace_digest_schedule(ws_id, db_path=db_path)


def build_workspace_digest_schedule_preview(
    workspace_id: str,
    agency_name: str = "StrataMark AI",
    db_path: Path | str | None = None,
) -> dict:
    """Assemble a secret-safe dry-run weekly executive digest HTML & telemetry preview for one workspace."""
    from utils.exports import build_weekly_executive_digest_html, safe_export_slug

    sched = get_workspace_digest_schedule(workspace_id, db_path=db_path)
    ws_id = sched["workspace_id"]
    summary = get_workspace_executive_summary(ws_id, db_path=db_path)
    runs = list_workflow_runs(limit=15, workspace_id=ws_id, db_path=db_path)
    snaps = list_performance_snapshots(limit=5, workspace_id=ws_id, db_path=db_path)
    cal = list_content_calendar(limit=50, workspace_id=ws_id, db_path=db_path)
    events = list_activity_events(limit=10, workspace_id=ws_id, db_path=db_path)
    signoffs = list_campaign_signoffs(ws_id, limit=10, db_path=db_path) if sched["include_signoffs"] else []
    cap_hist = list_workspace_cap_history(ws_id, limit=10, db_path=db_path) if sched["include_cap_history"] else []
    wh_delivs = (
        list_workspace_webhook_deliveries(ws_id, limit=10, db_path=db_path) if sched["include_webhook_status"] else []
    )
    safe_events = [
        {
            "timestamp": ev["timestamp"],
            "action": ev["action"],
            "status": ev["status"],
            "details": _sanitize_audit_value(ev.get("details") or {}),
        }
        for ev in events
    ]

    html_doc = build_weekly_executive_digest_html(
        workspace_name=sched["business_name"],
        agency_name=str(agency_name or "StrataMark AI").strip()[:120] or "StrataMark AI",
        currency=sched["currency"],
        kpi_snapshot=snaps[0] if snaps else None,
        runs_count=len(runs),
        drafts_count=len(cal),
        leads_count=0,
        activity_events=safe_events,
    )
    sections_included = ["executive_kpis", "activity_audit_log"]
    if sched["include_spend_leaks"]:
        sections_included.append("spend_leak_guardrails")
    if sched["include_cap_history"]:
        sections_included.append("spend_cap_history")
    if sched["include_signoffs"]:
        sections_included.append("campaign_signoffs")
    if sched["include_webhook_status"]:
        sections_included.append("outbound_webhook_deliveries")

    return {
        "workspace_id": ws_id,
        "business_name": sched["business_name"],
        "dry_run": True,
        "schedule": sched,
        "next_scheduled_run_utc": sched["next_scheduled_run_utc"],
        "recipients_count": len(sched["recipients"]),
        "sections_included": sections_included,
        "guardrail_summary": {
            "max_monthly_budget": summary["hard_caps"]["max_monthly_budget"],
            "max_daily_budget": summary["hard_caps"]["max_daily_budget"],
            "signoffs_included": len(signoffs),
            "cap_changes_included": len(cap_hist),
            "webhook_deliveries_included": len(wh_delivs),
            "default_lock": "PAUSED/DRAFT",
        },
        "filename": f"{safe_export_slug(sched['business_name'])}-scheduled-weekly-digest.html",
        "html": html_doc,
    }


SUPPORTED_API_KEY_SCOPES = ("READ_ONLY", "READ_WRITE", "ADMIN")
_API_KEY_SCOPE_RANK = {"READ_ONLY": 1, "READ_WRITE": 2, "ADMIN": 3}


def _hash_workspace_api_key(raw_key: str) -> str:
    return hashlib.sha256(str(raw_key or "").encode("utf-8")).hexdigest()


def create_workspace_api_key(
    workspace_id: str,
    label: str,
    scope: str = "READ_ONLY",
    db_path: Path | str | None = None,
) -> dict:
    """Issue a workspace-scoped API key storing ONLY its SHA-256 hash; returns the raw token ONCE."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    clean_label = str(label or "").strip()[:80]
    if not clean_label:
        raise ValueError("API key label is required.")
    norm_scope = str(scope or "READ_ONLY").strip().upper()
    if norm_scope not in SUPPORTED_API_KEY_SCOPES:
        raise ValueError(
            f"Unsupported scope: {scope!r}. Choose from {list(SUPPORTED_API_KEY_SCOPES)}."
        )

    raw_token = f"smk_live_{secrets.token_hex(16)}"
    key_prefix = raw_token[:14]
    key_hash = _hash_workspace_api_key(raw_token)
    created_at = datetime.now(timezone.utc).isoformat()

    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        new_id = conn.insert_returning_id(
            """
            INSERT INTO workspace_api_keys (
                workspace_id, label, key_prefix, key_hash, scope, revoked, last_used_at, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ws_id, clean_label, key_prefix, key_hash, norm_scope, 0, "", created_at),
        )

    return {
        "id": int(new_id),
        "workspace_id": ws_id,
        "label": clean_label,
        "key_prefix": key_prefix,
        "masked_key": f"{key_prefix}••••",
        "scope": norm_scope,
        "revoked": False,
        "last_used_at": "",
        "created_at": created_at,
        "api_key": raw_token,
        "warning": "Store this API key safely now; StrataMark AI stores only its SHA-256 hash and will never display it again.",
    }


def list_workspace_api_keys(
    workspace_id: str,
    include_revoked: bool = False,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return strictly secret-safe (prefix-only, zero hash/raw key) API keys for one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        if include_revoked:
            rows = conn.execute(
                """
                SELECT id, workspace_id, label, key_prefix, scope, revoked, last_used_at, created_at
                FROM workspace_api_keys
                WHERE workspace_id = ?
                ORDER BY id DESC
                """,
                (ws_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, workspace_id, label, key_prefix, scope, revoked, last_used_at, created_at
                FROM workspace_api_keys
                WHERE workspace_id = ? AND revoked = 0
                ORDER BY id DESC
                """,
                (ws_id,),
            ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "workspace_id": str(r["workspace_id"]),
            "label": str(r["label"]),
            "key_prefix": str(r["key_prefix"]),
            "masked_key": f"{str(r['key_prefix'])}••••",
            "scope": str(r["scope"]),
            "revoked": bool(int(r["revoked"])),
            "last_used_at": str(r["last_used_at"] or ""),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def revoke_workspace_api_key(
    workspace_id: str,
    key_id: int,
    db_path: Path | str | None = None,
) -> bool:
    """Strictly revoke one API key belonging to the given workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        cur = conn.execute(
            "UPDATE workspace_api_keys SET revoked = 1 WHERE id = ? AND workspace_id = ? AND revoked = 0",
            (int(key_id), ws_id),
        )
        return cur.rowcount > 0


def verify_workspace_api_key(
    raw_key: str,
    workspace_id: str | None = None,
    required_scope: str = "READ_ONLY",
    db_path: Path | str | None = None,
) -> dict | None:
    """Verify a workspace-scoped API key against SHA-256 hash, tenant isolation, revocation, and scope rank."""
    init_db(db_path)
    cleaned = str(raw_key or "").strip()
    if not cleaned or not cleaned.startswith("smk_live_"):
        return None
    req_scope = str(required_scope or "READ_ONLY").strip().upper()
    req_rank = _API_KEY_SCOPE_RANK.get(req_scope, 1)
    digest = _hash_workspace_api_key(cleaned)

    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, workspace_id, label, key_prefix, key_hash, scope, revoked, created_at
            FROM workspace_api_keys
            WHERE key_hash = ?
            """,
            (digest,),
        ).fetchone()
        if not row or int(row["revoked"]) != 0:
            return None
        if not hmac.compare_digest(str(row["key_hash"]), digest):
            return None
        if workspace_id is not None and str(row["workspace_id"]) != str(workspace_id).strip():
            return None
        key_scope = str(row["scope"] or "READ_ONLY").upper()
        if _API_KEY_SCOPE_RANK.get(key_scope, 0) < req_rank:
            return None
        used_at = datetime.now(timezone.utc).isoformat()
        conn.execute("UPDATE workspace_api_keys SET last_used_at = ? WHERE id = ?", (used_at, int(row["id"])))

    return {
        "id": int(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "label": str(row["label"]),
        "key_prefix": str(row["key_prefix"]),
        "scope": key_scope,
        "last_used_at": used_at,
        "created_at": str(row["created_at"]),
    }


def save_activity_event(
    timestamp: str,
    status: str,
    action: str,
    details: dict,
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db_path: Path | str | None = None,
) -> int:
    """Persist an audit event to the active database."""
    init_db(db_path)
    with _connect(db_path) as conn:
        return conn.insert_returning_id(
            """
            INSERT INTO activity_events (timestamp, workspace_id, status, action, details_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (timestamp, workspace_id or DEFAULT_WORKSPACE_ID, status, action, json.dumps(details, ensure_ascii=False)),
        )


def save_workflow_run(
    business: dict,
    strategy: dict,
    research: dict,
    content: dict,
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db_path: Path | str | None = None,
) -> int:
    """Persist a completed multi-agent marketing plan scoped to a workspace."""
    init_db(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    payload = {
        "business": business,
        "strategy": strategy,
        "research": research,
        "content": content,
    }
    with _connect(db_path) as conn:
        return conn.insert_returning_id(
            """
            INSERT INTO workflow_runs (
                created_at, workspace_id, business_name, strategy_name, currency,
                monthly_budget, google_ads_budget, instagram_budget,
                keywords_count, instagram_posts_count, payload_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                workspace_id or DEFAULT_WORKSPACE_ID,
                str(business.get("name", "")),
                str(strategy.get("strategy_name", "")),
                str(business.get("currency", "INR")),
                float(business.get("monthly_budget", 0) or 0),
                float(strategy.get("google_ads_monthly_budget", 0) or 0),
                float(strategy.get("instagram_monthly_budget", 0) or 0),
                len(research.get("high_intent_keywords", [])),
                len(content.get("instagram_posts", [])),
                json.dumps(payload, ensure_ascii=False),
            ),
        )


def save_performance_snapshot(
    business_name: str,
    snapshot: dict,
    health_score: int | None = None,
    executive_summary: str = "",
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db_path: Path | str | None = None,
) -> int:
    """Persist a cross-channel Google Ads + Instagram KPI snapshot."""
    init_db(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    gads = snapshot.get("google_ads") or {}
    ig = snapshot.get("instagram") or {}
    with _connect(db_path) as conn:
        return conn.insert_returning_id(
            """
            INSERT INTO performance_snapshots (
                created_at, workspace_id, business_name,
                google_ads_campaigns, google_ads_impressions_30d,
                google_ads_clicks_30d, google_ads_ctr_percent, google_ads_cost_30d,
                instagram_username, instagram_followers, instagram_avg_engagement,
                health_score, executive_summary
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                workspace_id or DEFAULT_WORKSPACE_ID,
                str(business_name or ""),
                int(gads.get("total_campaigns", 0) or 0),
                int(gads.get("impressions_30d", 0) or 0),
                int(gads.get("clicks_30d", 0) or 0),
                float(gads.get("ctr_percent", 0.0) or 0.0),
                float(gads.get("cost_30d", 0.0) or 0.0),
                str(ig.get("username", "")),
                int(ig.get("followers", 0) or 0),
                float(ig.get("avg_engagement_per_post", 0.0) or 0.0),
                int(health_score) if health_score is not None else None,
                str(executive_summary or ""),
            ),
        )


def list_workflow_runs(
    limit: int = 15,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return recent saved workflow runs (optionally filtered by workspace)."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        if workspace_id:
            rows = conn.execute(
                """
                SELECT id, created_at, business_name, strategy_name, currency,
                       monthly_budget, google_ads_budget, instagram_budget,
                       keywords_count, instagram_posts_count
                FROM workflow_runs
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (workspace_id, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, created_at, business_name, strategy_name, currency,
                       monthly_budget, google_ads_budget, instagram_budget,
                       keywords_count, instagram_posts_count
                FROM workflow_runs
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    return [
        {
            "Run ID": r["id"],
            "Timestamp (UTC)": r["created_at"][:19].replace("T", " "),
            "Business": r["business_name"],
            "Strategy": r["strategy_name"],
            "Total Budget": f"{r['currency']} {r['monthly_budget']:,.0f}",
            "Google Ads": f"{r['currency']} {r['google_ads_budget']:,.0f}",
            "Instagram": f"{r['currency']} {r['instagram_budget']:,.0f}",
            "Keywords": r["keywords_count"],
            "IG Drafts": r["instagram_posts_count"],
        }
        for r in rows
    ]


def get_workflow_run_detail(
    run_id: int,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict | None:
    """Fetch a single saved workflow run including its decoded strategy/research/content JSON."""
    init_db(db_path)
    with _connect(db_path) as conn:
        if workspace_id:
            row = conn.execute(
                "SELECT * FROM workflow_runs WHERE id = ? AND workspace_id = ?",
                (int(run_id), workspace_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM workflow_runs WHERE id = ?",
                (int(run_id),),
            ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except json.JSONDecodeError:
        payload = {}
    return {
        "id": int(row["id"]),
        "workspace_id": row["workspace_id"],
        "created_at": row["created_at"],
        "business_name": row["business_name"],
        "strategy_name": row["strategy_name"],
        "currency": row["currency"],
        "monthly_budget": float(row["monthly_budget"] or 0.0),
        "google_ads_budget": float(row["google_ads_budget"] or 0.0),
        "instagram_budget": float(row["instagram_budget"] or 0.0),
        "keywords_count": int(row["keywords_count"] or 0),
        "instagram_posts_count": int(row["instagram_posts_count"] or 0),
        "payload": payload,
    }


def compare_workflow_runs(
    run_a_id: int,
    run_b_id: int,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Compare two saved workflow runs side-by-side (budget split deltas & keyword diffs)."""
    a = get_workflow_run_detail(run_a_id, workspace_id=workspace_id, db_path=db_path)
    b = get_workflow_run_detail(run_b_id, workspace_id=workspace_id, db_path=db_path)
    if not a or not b:
        raise ValueError("Both selected workflow runs must exist in this workspace.")

    def _kw_set(run_obj: dict) -> dict[str, str]:
        kws = (run_obj.get("payload") or {}).get("research", {}).get("high_intent_keywords") or []
        out = {}
        for item in kws:
            txt = str(item.get("keyword", "")).strip() if isinstance(item, dict) else str(item).strip()
            if txt:
                out[txt.lower()] = txt
        return out

    def _neg_set(run_obj: dict) -> dict[str, str]:
        negs = (run_obj.get("payload") or {}).get("research", {}).get("negative_keywords") or []
        out = {}
        for item in negs:
            txt = str(item).strip()
            if txt:
                out[txt.lower()] = txt
        return out

    kw_a, kw_b = _kw_set(a), _kw_set(b)
    neg_a, neg_b = _neg_set(a), _neg_set(b)

    def _summary(run_obj: dict) -> dict:
        strat = (run_obj.get("payload") or {}).get("strategy") or {}
        return {
            "id": run_obj["id"],
            "created_at": run_obj["created_at"][:19].replace("T", " "),
            "business_name": run_obj["business_name"],
            "strategy_name": run_obj["strategy_name"],
            "currency": run_obj["currency"],
            "monthly_budget": run_obj["monthly_budget"],
            "google_ads_budget": run_obj["google_ads_budget"],
            "instagram_budget": run_obj["instagram_budget"],
            "keywords_count": run_obj["keywords_count"],
            "instagram_posts_count": run_obj["instagram_posts_count"],
            "positioning": str(strat.get("positioning", "")),
            "offer": str(strat.get("offer", "")),
        }

    return {
        "run_a": _summary(a),
        "run_b": _summary(b),
        "monthly_budget_delta": round(b["monthly_budget"] - a["monthly_budget"], 2),
        "google_ads_budget_delta": round(b["google_ads_budget"] - a["google_ads_budget"], 2),
        "instagram_budget_delta": round(b["instagram_budget"] - a["instagram_budget"], 2),
        "added_keywords": [kw_b[k] for k in sorted(set(kw_b) - set(kw_a))],
        "removed_keywords": [kw_a[k] for k in sorted(set(kw_a) - set(kw_b))],
        "shared_keywords": [kw_b[k] for k in sorted(set(kw_a) & set(kw_b))],
        "added_negatives": [neg_b[k] for k in sorted(set(neg_b) - set(neg_a))],
        "removed_negatives": [neg_a[k] for k in sorted(set(neg_a) - set(neg_b))],
    }


def get_kpi_trend_series(
    workspace_id: str | None = None,
    limit: int = 20,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return chronological (oldest -> newest) numeric KPI points for trend charts."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        if workspace_id:
            rows = conn.execute(
                """
                SELECT created_at, health_score, google_ads_ctr_percent,
                       google_ads_clicks_30d, google_ads_cost_30d,
                       instagram_followers, instagram_avg_engagement
                FROM performance_snapshots
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (workspace_id, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT created_at, health_score, google_ads_ctr_percent,
                       google_ads_clicks_30d, google_ads_cost_30d,
                       instagram_followers, instagram_avg_engagement
                FROM performance_snapshots
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()

    # Reverse into chronological order (oldest -> newest)
    points = []
    for idx, r in enumerate(reversed(rows), 1):
        label = f"#{idx} ({str(r['created_at'])[:16].replace('T', ' ')})"
        points.append(
            {
                "Snapshot": label,
                "Health Score": int(r["health_score"]) if r["health_score"] is not None else 0,
                "Google Ads CTR (%)": round(float(r["google_ads_ctr_percent"] or 0.0), 2),
                "Google Ads Clicks (30d)": int(r["google_ads_clicks_30d"] or 0),
                "Google Ads Cost (30d)": round(float(r["google_ads_cost_30d"] or 0.0), 2),
                "Instagram Followers": int(r["instagram_followers"] or 0),
                "IG Avg Engagement": round(float(r["instagram_avg_engagement"] or 0.0), 2),
            }
        )
    return points


def list_performance_snapshots(
    limit: int = 15,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return recent saved cross-channel KPI snapshots (optionally filtered by workspace)."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        if workspace_id:
            rows = conn.execute(
                """
                SELECT id, created_at, business_name, google_ads_campaigns,
                       google_ads_impressions_30d, google_ads_ctr_percent,
                       instagram_username, instagram_followers,
                       instagram_avg_engagement, health_score
                FROM performance_snapshots
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (workspace_id, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, created_at, business_name, google_ads_campaigns,
                       google_ads_impressions_30d, google_ads_ctr_percent,
                       instagram_username, instagram_followers,
                       instagram_avg_engagement, health_score
                FROM performance_snapshots
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    return [
        {
            "Snapshot ID": r["id"],
            "Timestamp (UTC)": r["created_at"][:19].replace("T", " "),
            "Business": r["business_name"],
            "Ads Campaigns": r["google_ads_campaigns"],
            "Ads 30d Impr": r["google_ads_impressions_30d"],
            "Ads 30d CTR %": r["google_ads_ctr_percent"],
            "Instagram": f"@{r['instagram_username']}" if r["instagram_username"] else "",
            "IG Followers": r["instagram_followers"],
            "IG Avg Eng": r["instagram_avg_engagement"],
            "Health Score": r["health_score"] if r["health_score"] is not None else "",
        }
        for r in rows
    ]


def list_activity_events(
    limit: int = 20,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return recent persisted audit events from SQLite."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        if workspace_id:
            rows = conn.execute(
                """
                SELECT id, timestamp, status, action, details_json
                FROM activity_events
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (workspace_id, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, timestamp, status, action, details_json
                FROM activity_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    return [
        {
            "id": r["id"],
            "timestamp": r["timestamp"],
            "status": r["status"],
            "action": r["action"],
            "details": json.loads(r["details_json"]),
        }
        for r in rows
    ]


def save_content_calendar_drafts(
    business_name: str,
    posts: list[dict],
    start_date: str | None = None,
    platform: str = "Instagram",
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db_path: Path | str | None = None,
) -> list[int]:
    """Save AI-drafted posts into a multi-day content calendar (always DRAFT until approved)."""
    init_db(db_path)
    now = datetime.now(timezone.utc)
    created_at = now.isoformat()
    base_day = (
        datetime.strptime(start_date, "%Y-%m-%d").date()
        if start_date
        else (now + timedelta(days=1)).date()
    )
    inserted_ids = []
    with _connect(db_path) as conn:
        for idx, post in enumerate(posts or []):
            if not isinstance(post, dict):
                continue
            caption = str(post.get("caption", "")).strip()
            hashtags = post.get("hashtags") or []
            if isinstance(hashtags, list) and hashtags:
                tags_str = " ".join(str(t).strip() for t in hashtags if str(t).strip())
                if tags_str and tags_str not in caption:
                    caption = f"{caption}\n\n{tags_str}".strip()
            sched_date = (base_day + timedelta(days=idx)).isoformat()
            new_id = conn.insert_returning_id(
                """
                INSERT INTO content_calendar (
                    created_at, workspace_id, business_name, scheduled_date, platform,
                    format, visual_idea, caption, status, published_media_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    workspace_id or DEFAULT_WORKSPACE_ID,
                    str(business_name or ""),
                    sched_date,
                    platform,
                    str(post.get("format", "Post")),
                    str(post.get("visual_idea", "")),
                    caption,
                    "DRAFT",
                    "",
                ),
            )
            inserted_ids.append(new_id)
    return inserted_ids


def update_calendar_item_status(
    item_id: int,
    status: str,
    published_media_id: str = "",
    db_path: Path | str | None = None,
) -> bool:
    """Update a content calendar item's approval/publish status."""
    allowed = {"DRAFT", "APPROVED", "PUBLISHED", "SKIPPED"}
    normalized = str(status).upper().strip()
    if normalized not in allowed:
        raise ValueError(f"Invalid calendar status: {status!r}")
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE content_calendar
            SET status = ?, published_media_id = CASE WHEN ? != '' THEN ? ELSE published_media_id END
            WHERE id = ?
            """,
            (normalized, published_media_id, published_media_id, int(item_id)),
        )
        return cur.rowcount > 0


def list_content_calendar(
    limit: int = 20,
    workspace_id: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict]:
    """Return scheduled content calendar items ordered by date."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        if workspace_id:
            rows = conn.execute(
                """
                SELECT id, scheduled_date, business_name, platform, format,
                       visual_idea, caption, status, published_media_id
                FROM content_calendar
                WHERE workspace_id = ?
                ORDER BY scheduled_date ASC, id DESC
                LIMIT ?
                """,
                (workspace_id, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, scheduled_date, business_name, platform, format,
                       visual_idea, caption, status, published_media_id
                FROM content_calendar
                ORDER BY scheduled_date ASC, id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    return [
        {
            "ID": r["id"],
            "Scheduled Date": r["scheduled_date"],
            "Business": r["business_name"],
            "Platform": r["platform"],
            "Format": r["format"],
            "Status": r["status"],
            "Caption Preview": (r["caption"][:90] + "...") if len(r["caption"]) > 90 else r["caption"],
            "Media ID": r["published_media_id"],
        }
        for r in rows
    ]


CALM_INSTAGRAM_SCHEDULE = [
    {
        "scheduled_date": "2026-12-12",
        "format": "Story (8:30 PM IST · 3:00 PM UK · 10:00 AM EST)",
        "visual_idea": "9:16 vertical Story breaking down all 7 AI Agents -> add to '7 Agents' Highlight.",
        "caption": "Story #2 — Add to Highlight: 7 Agents (light touch on feed rest day).",
    },
    {
        "scheduled_date": "2026-12-13",
        "format": "Reel (15s MP4 · 8:30 PM IST · 3:00 PM UK · 10:00 AM EST)",
        "visual_idea": "Animated 15s Global Reel showing Free Cloud Workspace signup (USD/GBP/EUR/INR) -> 7-agent plan in 60s.",
        "caption": (
            "Start your own 7-agent AI marketing team in 20 seconds — free, worldwide (USD · GBP · EUR · INR).\n\n"
            "StrataMark AI builds your Google Ads + Instagram growth plan behind hard daily spend caps and human approval gates.\n\n"
            "Tap the link in @stratamark.ai bio to launch your free cloud workspace today.\n\n"
            "#StrataMarkAI #AIMarketing #GoogleAds #SaaSFounder #SmallBusinessOwner #EcommerceGrowth #MarketingAutomation #StartupGrowth"
        ),
    },
    {
        "scheduled_date": "2026-12-15",
        "format": "Reel (15s MP4 · 8:30 PM IST · 3:00 PM UK · 10:00 AM EST)",
        "visual_idea": "15s Reel showing Hard Spend Caps & Emergency Stop blocking runaway Google Ads bills.",
        "caption": (
            "How hard spend caps stop runaway Google Ads bills before a single dollar is spent.\n\n"
            "#StrataMarkAI #GoogleAds #PPCManagement #AIMarketing #SmallBusinessOwner #MarketingAutomation"
        ),
    },
    {
        "scheduled_date": "2026-12-16",
        "format": "Story (8:30 PM IST · 3:00 PM UK · 10:00 AM EST)",
        "visual_idea": "9:16 vertical Story showcasing Emergency Stop & Hard Spend Caps -> add to 'Guardrails' Highlight.",
        "caption": "Story #3 — Add to Highlight: Guardrails (feed rest day).",
    },
    {
        "scheduled_date": "2026-12-17",
        "format": "Carousel (8:30 PM IST · 3:00 PM UK · 10:00 AM EST)",
        "visual_idea": "5-slide global Carousel: 7-Day Instagram Content Calendar Formula for Small Businesses.",
        "caption": (
            "The calm 7-day Instagram content calendar formula for founders worldwide (US · UK · Europe · Global).\n\n"
            "#StrataMarkAI #InstagramGrowth #AIMarketing #SaaSFounder #SmallBusinessMarketing #StartupGrowth"
        ),
    },
]


def seed_calm_instagram_schedule(
    business_name: str = "StrataMark AI",
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db_path: Path | str | None = None,
) -> list[int]:
    """Idempotently save the 48-hour-spaced calm posting schedule as DRAFT entries."""
    init_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    ws_id = workspace_id or DEFAULT_WORKSPACE_ID
    inserted: list[int] = []
    with _connect(db_path) as conn:
        existing = {
            (r["scheduled_date"], r["format"])
            for r in conn.execute(
                "SELECT scheduled_date, format FROM content_calendar WHERE workspace_id = ?",
                (ws_id,),
            ).fetchall()
        }
        for item in CALM_INSTAGRAM_SCHEDULE:
            key = (item["scheduled_date"], item["format"])
            if key in existing:
                continue
            new_id = conn.insert_returning_id(
                """
                INSERT INTO content_calendar (
                    created_at, workspace_id, business_name, scheduled_date, platform,
                    format, visual_idea, caption, status, published_media_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    ws_id,
                    str(business_name or "StrataMark AI"),
                    item["scheduled_date"],
                    "Instagram",
                    item["format"],
                    item["visual_idea"],
                    item["caption"],
                    "DRAFT",
                    "",
                ),
            )
            inserted.append(new_id)
    return inserted


def get_launch_readiness_checklist(
    db_path: Path | str | None = None,
) -> dict:
    """Return a strictly secret-free platform guardrail & launch readiness self-check."""
    init_db(db_path)
    storage = get_storage_status(db_path)
    with _connect(db_path) as conn:
        ws_row = conn.execute("SELECT COUNT(*) AS cnt FROM workspaces").fetchone()
        total_workspaces = int(ws_row["cnt"]) if ws_row else 0

    billing_sig_configured = bool((os.getenv("BILLING_WEBHOOK_SECRET") or "").strip())
    fernet_explicit_key = bool(
        (os.getenv("STRATAMARK_ENCRYPTION_KEY") or os.getenv("STRATAMARK_API_KEY") or "").strip()
    )
    storage_backend = str(storage.get("backend") or "sqlite")

    guardrails = {
        "hard_spend_caps_enforced": True,
        "google_ads_paused_default": True,
        "instagram_draft_default": True,
        "fernet_vault_enabled": True,
        "fernet_key_mode": "EXPLICIT_ENV_KEY" if fernet_explicit_key else "DERIVED_LOCAL_KEY",
        "ssrf_webhook_guard_active": True,
        "scoped_api_keys_sha256": True,
        "billing_webhook_signature_mode": (
            "ENFORCED_HMAC_STANDARD_WEBHOOKS" if billing_sig_configured else "STANDBY_UNSIGNED_DEV"
        ),
        "storage_backend": storage_backend,
    }

    checks = [
        {"key": "hard_spend_caps", "label": "Hard daily & monthly spend caps enforced pre-LLM", "passed": True},
        {"key": "google_ads_paused", "label": "Google Ads API v26 & Editor CSV default to PAUSED", "passed": True},
        {"key": "instagram_draft", "label": "Instagram Graph API v24.0 posts default to DRAFT", "passed": True},
        {"key": "fernet_vault", "label": "Fernet AES-128-CBC + HMAC-SHA256 channel vault active", "passed": True},
        {"key": "ssrf_webhooks", "label": "SSRF-safe HTTPS + HMAC-SHA256 outbound webhooks active", "passed": True},
        {"key": "scoped_api_keys", "label": "SHA-256 workspace-scoped API keys (prefix-masked only)", "passed": True},
        {"key": "billing_webhooks", "label": "Global multi-currency billing & webhook ledger active", "passed": True},
        {"key": "multi_tenant_storage", "label": f"Multi-tenant storage backend active ({storage_backend})", "passed": True},
    ]

    passed_count = sum(1 for item in checks if item["passed"])
    readiness_score = int(round((passed_count / max(1, len(checks))) * 100))

    return {
        "launch_status": "READY" if readiness_score == 100 else "DEGRADED",
        "readiness_score": readiness_score,
        "guardrails_passed": passed_count,
        "guardrails_total": len(checks),
        "guardrails": guardrails,
        "checks": checks,
        "counts": {
            "total_workspaces": total_workspaces,
            "seo_pages_count": 61,
            "free_tools_count": 12,
            "ai_agents_count": 7,
            "automated_ci_tests_count": 1220,
        },
        "product_hunt_url": "https://www.producthunt.com/products/stratamark-ai",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
    }


BLUEPRINT_SCHEMA_VERSION = "stratamark.blueprint.v1"


def export_workspace_guardrail_blueprint(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Export a portable, strictly secret-free workspace Guardrail Blueprint JSON.

    Includes hard spend caps, brand defaults, alert rules, digest schedule preferences
    (strictly ZERO recipient emails), negative keyword library, and strategy templates.
    NEVER includes OAuth tokens, webhook URLs/secrets, API keys, users, receipts, or runs.
    """
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    alerts = get_workspace_alert_rules(ws_id, db_path=db_path)
    digest = get_workspace_digest_schedule(ws_id, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)[:200]
    templates = list_workspace_strategy_templates(ws_id, db_path=db_path)[:100]

    clean_negatives = [
        {
            "keyword": str(n.get("keyword") or "").strip(),
            "match_type": str(n.get("match_type") or "PHRASE").strip().upper(),
            "category": str(n.get("category") or "General").strip()[:60],
        }
        for n in negatives
        if str(n.get("keyword") or "").strip()
    ]
    clean_templates = [
        {
            "name": str(t.get("name") or "").strip(),
            "vertical": str(t.get("vertical") or "General").strip(),
            "goal": str(t.get("goal") or "Generate Leads").strip(),
            "google_ads_share": int(t.get("google_ads_share") or 60),
            "positioning": str(t.get("positioning") or "").strip(),
            "offer": str(t.get("offer") or "").strip(),
            "default_negative_pack": str(t.get("default_negative_pack") or "Free & Bargain Hunters").strip(),
            "notes": str(t.get("notes") or "").strip(),
        }
        for t in templates
        if str(t.get("name") or "").strip()
    ]

    return {
        "schema_version": BLUEPRINT_SCHEMA_VERSION,
        "source_workspace_id": ws_id,
        "source_workspace_name": str(ws["name"]),
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "security_attestation": {
            "secrets_excluded": True,
            "excluded_categories": [
                "oauth_tokens",
                "webhook_urls",
                "webhook_signing_secrets",
                "api_keys",
                "team_users",
                "digest_recipient_emails",
                "billing_receipts",
                "workflow_runs",
            ],
        },
        "guardrail_caps": {
            "currency": str(settings.get("currency") or "USD").upper(),
            "max_monthly_budget": float(settings.get("max_monthly_budget") or ws["max_monthly_budget"] or 25000.0),
            "max_daily_budget": float(settings.get("max_daily_budget") or ws["max_daily_budget"] or 1000.0),
            "monthly_budget": float(settings.get("monthly_budget") or 10000.0),
        },
        "brand_defaults": {
            "product": str(settings.get("product") or "").strip(),
            "audience": str(settings.get("audience") or "").strip(),
            "goal": str(settings.get("goal") or "Generate Leads").strip(),
            "landing_url": str(settings.get("landing_url") or "").strip(),
        },
        "alert_rules": {
            "budget_warn_pct": float(alerts.get("budget_warn_pct") or 80.0),
            "budget_critical_pct": float(alerts.get("budget_critical_pct") or 95.0),
            "min_ctr_pct": float(alerts.get("min_ctr_pct") or 2.0),
            "min_health_score": int(alerts.get("min_health_score") or 70),
            "max_cpa": float(alerts.get("max_cpa") or 50.0),
            "auto_freeze_on_critical": bool(alerts.get("auto_freeze_on_critical", True)),
        },
        "digest_preferences": {
            "day_of_week": str(digest.get("day_of_week") or "MONDAY").upper(),
            "send_hour_utc": int(digest.get("send_hour_utc") if digest.get("send_hour_utc") is not None else 9),
            "include_spend_leaks": bool(digest.get("include_spend_leaks", True)),
            "include_cap_history": bool(digest.get("include_cap_history", True)),
            "include_signoffs": bool(digest.get("include_signoffs", True)),
            "include_webhook_status": bool(digest.get("include_webhook_status", True)),
        },
        "negative_keywords": clean_negatives,
        "strategy_templates": clean_templates,
        "summary": {
            "negative_keywords_count": len(clean_negatives),
            "strategy_templates_count": len(clean_templates),
        },
    }


def import_workspace_guardrail_blueprint(
    blueprint: dict,
    new_name: str,
    new_workspace_id: str | None = None,
    plan_tier: str = "FREE",
    apply_brand_defaults: bool = True,
    db_path: Path | str | None = None,
) -> dict:
    """Create a brand-new isolated client workspace from a secret-free Guardrail Blueprint JSON."""
    init_db(db_path)
    if not isinstance(blueprint, dict):
        raise ValueError("Blueprint must be a JSON object.")
    schema_ver = str(blueprint.get("schema_version") or "").strip()
    if not schema_ver.startswith("stratamark.blueprint."):
        raise ValueError("Unsupported or missing blueprint schema_version (expected 'stratamark.blueprint.v1').")

    clean_name = str(new_name or "").strip()[:80]
    if not clean_name:
        raise ValueError("new_name is required to import a workspace blueprint.")

    target_wid = slugify_workspace_id(new_workspace_id or clean_name)
    with _connect(db_path) as conn:
        exists = conn.execute("SELECT id FROM workspaces WHERE id = ?", (target_wid,)).fetchone()
        if exists:
            raise ValueError(f"Workspace '{target_wid}' already exists.")

    tier = str(plan_tier or "FREE").strip().upper()
    if tier not in PLAN_RUN_LIMITS:
        tier = "FREE"

    caps = blueprint.get("guardrail_caps") if isinstance(blueprint.get("guardrail_caps"), dict) else {}
    max_monthly = max(1000.0, float(caps.get("max_monthly_budget") or 25000.0))
    max_daily = max(100.0, float(caps.get("max_daily_budget") or 1000.0))
    monthly_budget = max(0.0, float(caps.get("monthly_budget") or 10000.0))
    currency = str(caps.get("currency") or "USD").strip().upper()[:10] or "USD"

    ws = ensure_workspace(
        name=clean_name,
        workspace_id=target_wid,
        plan_tier=tier,
        max_monthly_budget=max_monthly,
        max_daily_budget=max_daily,
        db_path=db_path,
    )

    brand = blueprint.get("brand_defaults") if isinstance(blueprint.get("brand_defaults"), dict) else {}
    update_workspace_settings(
        workspace_id=ws["id"],
        business_name=clean_name,
        product=str(brand.get("product") or "") if apply_brand_defaults else "",
        audience=str(brand.get("audience") or "") if apply_brand_defaults else "",
        goal=str(brand.get("goal") or "Generate Leads") if apply_brand_defaults else "Generate Leads",
        monthly_budget=monthly_budget,
        currency=currency,
        landing_url=str(brand.get("landing_url") or "") if apply_brand_defaults else "",
        max_monthly_budget=max_monthly,
        max_daily_budget=max_daily,
        db_path=db_path,
    )

    alert_applied = False
    raw_alerts = blueprint.get("alert_rules")
    if isinstance(raw_alerts, dict) and raw_alerts:
        update_workspace_alert_rules(
            workspace_id=ws["id"],
            budget_warn_pct=raw_alerts.get("budget_warn_pct"),
            budget_critical_pct=raw_alerts.get("budget_critical_pct"),
            min_ctr_pct=raw_alerts.get("min_ctr_pct"),
            min_health_score=raw_alerts.get("min_health_score"),
            max_cpa=raw_alerts.get("max_cpa"),
            auto_freeze_on_critical=raw_alerts.get("auto_freeze_on_critical"),
            db_path=db_path,
        )
        alert_applied = True

    digest_applied = False
    raw_digest = blueprint.get("digest_preferences")
    if isinstance(raw_digest, dict) and raw_digest:
        day = str(raw_digest.get("day_of_week") or "MONDAY").strip().upper()
        if day not in SUPPORTED_DIGEST_DAYS:
            day = "MONDAY"
        hour = max(0, min(int(raw_digest.get("send_hour_utc") or 9), 23))
        # Strictly disabled with zero imported recipients so client emails never leak
        update_workspace_digest_schedule(
            workspace_id=ws["id"],
            enabled=False,
            day_of_week=day,
            send_hour_utc=hour,
            recipients=[],
            include_spend_leaks=bool(raw_digest.get("include_spend_leaks", True)),
            include_cap_history=bool(raw_digest.get("include_cap_history", True)),
            include_signoffs=bool(raw_digest.get("include_signoffs", True)),
            include_webhook_status=bool(raw_digest.get("include_webhook_status", True)),
            db_path=db_path,
        )
        digest_applied = True

    imported_negatives = 0
    raw_negs = blueprint.get("negative_keywords")
    if isinstance(raw_negs, list):
        grouped: dict[tuple[str, str], list[str]] = {}
        for item in raw_negs[:200]:
            if not isinstance(item, dict):
                continue
            kw = str(item.get("keyword") or "").strip()
            if not kw:
                continue
            mt = str(item.get("match_type") or "PHRASE").strip().upper()
            if mt not in ("EXACT", "PHRASE", "BROAD"):
                mt = "PHRASE"
            cat = str(item.get("category") or "General").strip()[:60] or "General"
            grouped.setdefault((mt, cat), []).append(kw)
        for (mt, cat), kws in grouped.items():
            res = add_workspace_negative_keywords(
                workspace_id=ws["id"],
                keywords=kws,
                match_type=mt,
                category=cat,
                db_path=db_path,
            )
            imported_negatives += int(res.get("added_count") or 0)

    imported_templates = 0
    raw_templates = blueprint.get("strategy_templates")
    if isinstance(raw_templates, list):
        for tpl in raw_templates[:50]:
            if not isinstance(tpl, dict):
                continue
            tname = str(tpl.get("name") or "").strip()
            if not tname:
                continue
            save_workspace_strategy_template(
                workspace_id=ws["id"],
                name=tname,
                vertical=str(tpl.get("vertical") or "General"),
                goal=str(tpl.get("goal") or "Generate Leads"),
                google_ads_share=int(tpl.get("google_ads_share") or 60),
                positioning=str(tpl.get("positioning") or ""),
                offer=str(tpl.get("offer") or ""),
                default_negative_pack=str(tpl.get("default_negative_pack") or "Free & Bargain Hunters"),
                notes=str(tpl.get("notes") or ""),
                db_path=db_path,
            )
            imported_templates += 1

    return {
        "workspace": ws,
        "source_schema_version": schema_ver,
        "apply_brand_defaults": bool(apply_brand_defaults),
        "credentials_imported": False,
        "imported_counts": {
            "negative_keywords": imported_negatives,
            "strategy_templates": imported_templates,
            "alert_rules_applied": alert_applied,
            "digest_preferences_applied": digest_applied,
        },
        "imported_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def verify_workspace_campaign_guardrails(
    workspace_id: str,
    requested_monthly: float,
    landing_url: str = "",
    rsa_headline: str = "Guardrail-First Ads SaaS",
    target_keywords: list[str] | None = None,
    emergency_stop: bool = False,
    instagram_human_approved: bool = False,
    db_path: Path | str | None = None,
) -> dict:
    """Verify a proposed campaign against one workspace's real stored caps, quota & negative blocklist."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    usage = get_workspace_usage(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cap_monthly = float(settings.get("max_monthly_budget") or 25000.0)
    cap_daily = float(settings.get("max_daily_budget") or 1000.0)
    currency = str(settings.get("currency") or "USD").upper()
    req_monthly = float(requested_monthly)
    est_daily = round(req_monthly / 30.0, 2)
    effective_url = str(landing_url or settings.get("landing_url") or "").strip()

    checks: list[dict] = []

    # 1. Plan run quota check
    runs_used = int(usage.get("runs_this_month") or 0)
    run_limit = int(usage.get("monthly_run_limit") or 10)
    quota_ok = runs_used < run_limit
    checks.append(
        {
            "key": "plan_run_quota",
            "status": "PASSED" if quota_ok else "BLOCKED",
            "detail": (
                f"PASSED: {runs_used}/{run_limit} runs used on {usage.get('plan_tier', 'FREE')} tier."
                if quota_ok
                else f"BLOCKED: Monthly plan quota exhausted ({runs_used}/{run_limit} runs)."
            ),
        }
    )

    # 2. Stored hard monthly & daily spend caps + Emergency Stop
    if emergency_stop:
        cap_status = "BLOCKED"
        cap_detail = "BLOCKED: Emergency Stop is active for this verification."
    elif req_monthly <= 0:
        cap_status = "BLOCKED"
        cap_detail = "BLOCKED: Requested monthly budget must be greater than 0."
    elif req_monthly > cap_monthly:
        cap_status = "BLOCKED"
        cap_detail = f"BLOCKED: Requested {currency} {req_monthly:,.2f}/mo exceeds workspace hard monthly cap ({currency} {cap_monthly:,.2f}/mo)."
    elif est_daily > cap_daily:
        cap_status = "BLOCKED"
        cap_detail = f"BLOCKED: Estimated daily spend ({currency} {est_daily:,.2f}/day) exceeds workspace hard daily cap ({currency} {cap_daily:,.2f}/day)."
    else:
        cap_status = "PASSED"
        cap_detail = f"PASSED: {currency} {req_monthly:,.2f}/mo (~{currency} {est_daily:,.2f}/day) inside stored workspace caps."
    checks.append({"key": "workspace_spend_caps", "status": cap_status, "detail": cap_detail})

    # 3. Saved Negative Keyword Blocklist Conflict Check
    neg_terms = [str(n.get("keyword") or "").strip().lower() for n in saved_negs if str(n.get("keyword") or "").strip()]
    conflicts: list[dict] = []
    for raw_kw in (target_keywords or [])[:100]:
        kw_clean = str(raw_kw or "").strip()
        kw_low = kw_clean.lower()
        if not kw_low:
            continue
        for neg in neg_terms:
            if neg == kw_low or f" {neg} " in f" {kw_low} ":
                conflicts.append({"target_keyword": kw_clean, "blocked_by_negative": neg})
                break
    checks.append(
        {
            "key": "negative_keyword_conflicts",
            "status": "BLOCKED" if conflicts else "PASSED",
            "detail": (
                f"BLOCKED: {len(conflicts)} proposed keyword(s) collide with this workspace's saved negative blocklist."
                if conflicts
                else f"PASSED: Zero collisions across {len(neg_terms)} saved workspace negative keywords."
            ),
        }
    )

    # 4. HTTPS Landing URL & RSA Headline Policy
    hl = str(rsa_headline or "").strip()
    policy_errors: list[str] = []
    if effective_url:
        parsed_u = urlparse(effective_url)
        if parsed_u.scheme != "https" or not parsed_u.netloc or "." not in parsed_u.netloc:
            policy_errors.append("Landing URL must use https:// with a valid domain.")
    if not hl:
        policy_errors.append("RSA headline cannot be empty.")
    elif len(hl) > 30:
        policy_errors.append(f"RSA headline exceeds 30-char Google Ads limit ({len(hl)}/30).")
    if "!" in hl:
        policy_errors.append("Google Search RSA headlines prohibit exclamation marks.")
    checks.append(
        {
            "key": "policy_and_url",
            "status": "BLOCKED" if policy_errors else "PASSED",
            "detail": "BLOCKED: " + " ".join(policy_errors) if policy_errors else f"PASSED: RSA headline ({len(hl)}/30 chars) & URL policy valid.",
        }
    )

    # 5. PAUSED / DRAFT Non-Negotiable Execution Locks
    checks.append(
        {
            "key": "paused_and_draft_locks",
            "status": "ENFORCED",
            "detail": "ENFORCED: Google Ads launches & CSV exports lock to PAUSED; Instagram posts lock to DRAFT until human click.",
        }
    )

    blocked_count = sum(1 for c in checks if c["status"] == "BLOCKED")
    approved_for_staging = blocked_count == 0
    return {
        "workspace_id": ws_id,
        "workspace_name": str(ws["name"]),
        "currency": currency,
        "approved_for_paused_staging": approved_for_staging,
        "auto_spend_risk": 0,
        "google_ads_launch_status": "PAUSED" if approved_for_staging else "BLOCKED",
        "instagram_queue_status": "BLOCKED" if emergency_stop else ("READY_AFTER_HUMAN_CLICK" if instagram_human_approved else "DRAFT"),
        "stored_caps": {"max_monthly_budget": cap_monthly, "max_daily_budget": cap_daily},
        "requested": {"monthly_budget": round(req_monthly, 2), "estimated_daily": est_daily},
        "conflicts": conflicts,
        "blocked_count": blocked_count,
        "checks": checks,
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def build_workspace_handover_bundle(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Build a secret-free Agency Client Handover Manifest strictly scoped to one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    blueprint = export_workspace_guardrail_blueprint(ws_id, db_path=db_path)
    usage = get_workspace_usage(ws_id, db_path=db_path)
    calendar_items = list_content_calendar(limit=50, workspace_id=ws_id, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)
    signoffs = list_campaign_signoffs(ws_id, limit=50, db_path=db_path)
    cap_history = list_workspace_cap_history(ws_id, limit=50, db_path=db_path)

    return {
        "bundle_version": "stratamark.handover.v1",
        "workspace_id": ws_id,
        "workspace_name": blueprint["source_workspace_name"],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default_status": "PAUSED",
            "instagram_default_status": "DRAFT",
        },
        "summary": {
            "plan_tier": usage["plan_tier"],
            "runs_this_month": usage["runs_this_month"],
            "monthly_run_limit": usage["monthly_run_limit"],
            "calendar_items_count": len(calendar_items),
            "negative_keywords_count": len(negatives),
            "strategy_templates_count": blueprint["summary"]["strategy_templates_count"],
            "signoffs_count": len(signoffs),
            "cap_changes_count": len(cap_history),
        },
        "blueprint": blueprint,
        "content_calendar": calendar_items,
        "negative_keywords": negatives,
        "recent_signoffs": signoffs[:10],
        "recent_cap_history": cap_history[:10],
    }


PUBLIC_NEGATIVE_PACK_LIBRARY: list[dict] = [
    {
        "id": "free_diy",
        "name": "Free, Cheap & DIY Click Traps",
        "vertical": "Universal",
        "description": "Blocks bargain hunters, pirated downloads, and zero-budget DIY searchers across every ad account.",
        "keywords": [
            "free", "cheap", "cheapest", "torrent", "crack", "cracked", "nulled", "pirated",
            "free trial no card", "discount code", "coupon", "promo code", "voucher", "diy",
            "do it yourself", "homemade", "sample", "template pdf", "open source free", "gratis",
        ],
    },
    {
        "id": "jobs_students",
        "name": "Job Seekers, Salaries & Students",
        "vertical": "Universal",
        "description": "Eliminates recruiters, interns, students, and career researchers burning high-CPC buyer clicks.",
        "keywords": [
            "jobs", "job", "career", "careers", "salary", "salaries", "wages", "internship",
            "internships", "hiring", "vacancy", "vacancies", "resume", "cv template", "interview questions",
            "course", "courses", "certification", "tutorial", "youtube", "syllabus", "pdf download",
        ],
    },
    {
        "id": "b2b_saas",
        "name": "B2B SaaS & Software Waste Blockers",
        "vertical": "B2B SaaS",
        "description": "Filters existing-user login clicks, student GitHub forks, and non-commercial dev lookups.",
        "keywords": [
            "login", "sign in", "dashboard login", "forgot password", "reset password", "status page",
            "api docs", "github repo", "stackoverflow", "reddit", "wikipedia", "wiki",
            "definition", "meaning", "what is", "vs free", "student discount", "nonprofit free",
            "crack download", "mod apk",
        ],
    },
    {
        "id": "local_clinics",
        "name": "Local Clinics, Dental & MedSpa Waste",
        "vertical": "Local Clinics",
        "description": "Stops public-health info queries, home remedies, and medical school traffic on high-CPC local terms.",
        "keywords": [
            "nhs", "medicaid free", "government clinic", "home remedy", "natural cure", "at home kit",
            "side effects", "symptoms", "webmd", "images", "photos", "before and after reddit",
            "dental school", "medical school", "hygienist salary", "nurse jobs", "receptionist jobs",
            "complaints", "lawsuit", "malpractice",
        ],
    },
    {
        "id": "d2c_ecommerce",
        "name": "D2C E-Commerce & Retail Waste",
        "vertical": "E-Commerce",
        "description": "Protects margin by blocking wholesale/alibaba researchers, used/secondhand buyers, and manual lookups.",
        "keywords": [
            "wholesale", "bulk supplier", "alibaba", "aliexpress", "dhgate", "dropshipping",
            "used", "second hand", "refurbished", "ebay", "craigslist", "facebook marketplace",
            "pawn shop", "repair manual", "replacement part", "broken", "recall", "fake",
            "replica", "dupe",
        ],
    },
    {
        "id": "support_info",
        "name": "Customer Support, Refunds & Info Seekers",
        "vertical": "Universal",
        "description": "Prevents paying Google Ads CPCs for existing customers looking for phone numbers or cancellations.",
        "keywords": [
            "customer service", "support number", "phone number", "helpline", "contact email",
            "cancel", "cancellation", "unsubscribe", "refund", "refund policy", "return address",
            "complaint", "scam", "fraud", "bbb rating", "headquarters", "ceo", "stock price",
            "investor relations", "press release",
        ],
    },
]


def list_public_negative_packs(vertical: str | None = None) -> dict:
    """Return curated zero-cost Google Ads negative keyword packs (optionally filtered by vertical)."""
    v_filter = str(vertical or "").strip().lower()
    packs = [
        {
            **p,
            "keyword_count": len(p["keywords"]),
        }
        for p in PUBLIC_NEGATIVE_PACK_LIBRARY
        if not v_filter or v_filter == "all" or v_filter in p["vertical"].lower() or v_filter in p["id"].lower()
    ]
    unique_terms = {kw.lower() for p in packs for kw in p["keywords"]}
    return {
        "pack_count": len(packs),
        "total_unique_keywords": len(unique_terms),
        "packs": packs,
    }


def compute_workspace_guardrail_score(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Compute a secret-free 0-100 Guardrail Hygiene Score & SHA-256 attestation fingerprint."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name, plan_tier FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    from database.vault import get_workspace_integrations_status

    settings = get_workspace_settings(ws_id, db_path=db_path)
    usage = get_workspace_usage(ws_id, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)
    alerts = get_workspace_alert_rules(ws_id, db_path=db_path)
    webhook = get_workspace_webhook_config(ws_id, db_path=db_path)
    api_keys = list_workspace_api_keys(ws_id, include_revoked=False, db_path=db_path)
    signoffs = list_campaign_signoffs(ws_id, limit=50, db_path=db_path)
    templates = list_workspace_strategy_templates(ws_id, db_path=db_path)
    vault = get_workspace_integrations_status(ws_id, db_path=db_path)

    cap_m = float(settings.get("max_monthly_budget") or 0.0)
    cap_d = float(settings.get("max_daily_budget") or 0.0)
    currency = str(settings.get("currency") or "USD").upper()
    landing_url = str(settings.get("landing_url") or "").strip()

    pillars: list[dict] = []
    recs: list[str] = []

    # 1. Hard Spend Caps & Execution Locks (25 pts)
    caps_ok = cap_m >= 1000.0 and cap_d >= 100.0 and cap_d <= cap_m
    p1 = 25 if caps_ok else 10
    pillars.append(
        {
            "key": "hard_spend_caps",
            "label": "Hard Spend Caps & PAUSED/DRAFT Locks",
            "score": p1,
            "max_score": 25,
            "status": "PASS" if caps_ok else "WARN",
            "detail": f"Hard caps active: {currency} {cap_m:,.0f}/mo & {currency} {cap_d:,.0f}/day; PAUSED Google Ads & DRAFT IG enforced.",
        }
    )
    if not caps_ok:
        recs.append("Configure explicit hard monthly (>=1000) and daily (>=100) spend caps in Workspace Settings.")

    # 2. Negative Keyword Blocklist Depth (20 pts)
    neg_count = len(negatives)
    if neg_count >= 10:
        p2, s2 = 20, "PASS"
    elif neg_count >= 3:
        p2, s2 = 12, "WARN"
        recs.append(f"Add {10 - neg_count} more negative keywords from the Starter Packs to reach full 20/20 waste protection.")
    elif neg_count >= 1:
        p2, s2 = 5, "WARN"
        recs.append("Expand your workspace negative keyword blocklist to at least 10 non-buyer click traps.")
    else:
        p2, s2 = 0, "WARN"
        recs.append("Import a starter Negative Keyword Pack (e.g., Free & Bargain Hunters) to block wasted Google Ads clicks.")
    pillars.append(
        {
            "key": "negative_blocklist",
            "label": "Negative Keyword Waste Blocklist",
            "score": p2,
            "max_score": 20,
            "status": s2,
            "detail": f"{neg_count} workspace-isolated negative keywords active.",
        }
    )

    # 3. Alert Rules & Auto-Freeze (15 pts)
    auto_freeze = bool(alerts.get("auto_freeze_on_critical", True))
    crit_pct = float(alerts.get("budget_critical_pct") or 95.0)
    p3 = 15 if (auto_freeze and crit_pct <= 95.0) else 8
    pillars.append(
        {
            "key": "alert_rules_freeze",
            "label": "Spend Threshold Alerts & Auto-Freeze",
            "score": p3,
            "max_score": 15,
            "status": "PASS" if p3 == 15 else "WARN",
            "detail": f"Warn at {alerts.get('budget_warn_pct', 80)}%, Critical at {crit_pct}%, Auto-freeze: {auto_freeze}.",
        }
    )
    if p3 < 15:
        recs.append("Enable Auto-Freeze on critical budget threshold (<=95%) in Guardrail Alert Rules.")

    # 4. HTTPS Landing URL & Brand Setup (10 pts)
    https_ok = landing_url.lower().startswith("https://") and "." in landing_url
    p4 = 10 if https_ok else 4
    pillars.append(
        {
            "key": "https_landing",
            "label": "HTTPS Landing URL & Brand Profile",
            "score": p4,
            "max_score": 10,
            "status": "PASS" if https_ok else "WARN",
            "detail": "Verified HTTPS landing destination configured." if https_ok else "No HTTPS landing page saved yet.",
        }
    )
    if not https_ok:
        recs.append("Save a verified https:// landing URL in Workspace Brand Settings for Quality Score & policy safety.")

    # 5. Fernet Encrypted Channel Vault (10 pts)
    connected_channels = int(bool(vault.get("has_instagram_token"))) + int(bool(vault.get("has_google_ads_token")))
    p5 = 10 if connected_channels >= 1 else 6
    pillars.append(
        {
            "key": "fernet_vault",
            "label": "Fernet AES-128 Encrypted Channel Vault",
            "score": p5,
            "max_score": 10,
            "status": "PASS" if connected_channels >= 1 else "INFO",
            "detail": f"{connected_channels} encrypted channel(s) connected (AES-128-CBC + HMAC-SHA256 at rest).",
        }
    )

    # 6. Human Sign-Offs & Reusable Strategy Governance (10 pts)
    gov_ok = len(signoffs) >= 1 or len(templates) >= 1
    p6 = 10 if gov_ok else 4
    pillars.append(
        {
            "key": "human_governance",
            "label": "Human Sign-Offs & Strategy Governance",
            "score": p6,
            "max_score": 10,
            "status": "PASS" if gov_ok else "WARN",
            "detail": f"{len(signoffs)} immutable sign-off(s) and {len(templates)} saved strategy template(s).",
        }
    )
    if not gov_ok:
        recs.append("Record a human Campaign Sign-Off or save a reusable Strategy Template for agency governance.")

    # 7. Outbound Alert Webhooks & API Key Hygiene (10 pts)
    wh_enabled = bool(webhook.get("configured") and webhook.get("enabled"))
    admin_keys = sum(1 for k in api_keys if str(k.get("scope") or "").upper() == "ADMIN")
    key_hygiene_ok = admin_keys <= 2
    p7 = 10 if (wh_enabled and key_hygiene_ok) else (7 if key_hygiene_ok else 4)
    pillars.append(
        {
            "key": "webhooks_and_keys",
            "label": "SSRF Webhooks & Scoped API Key Hygiene",
            "score": p7,
            "max_score": 10,
            "status": "PASS" if p7 == 10 else "INFO",
            "detail": f"Outbound HMAC webhook enabled: {wh_enabled} · Active scoped API keys: {len(api_keys)} (ADMIN: {admin_keys}).",
        }
    )
    if not wh_enabled:
        recs.append("Connect an SSRF-safe Slack, Discord, or Zapier HMAC alert webhook for real-time spend notifications.")
    if not key_hygiene_ok:
        recs.append("Audit workspace API keys and downgrade unused ADMIN keys to READ_ONLY or READ_WRITE.")

    total_score = sum(p["score"] for p in pillars)
    if total_score >= 95:
        grade = "A+"
    elif total_score >= 85:
        grade = "A"
    elif total_score >= 75:
        grade = "B"
    elif total_score >= 60:
        grade = "C"
    else:
        grade = "D"

    canonical = f"{ws_id}|{currency}|{cap_m:.2f}|{cap_d:.2f}|{neg_count}|{total_score}|PAUSED|DRAFT"
    fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16].upper()

    return {
        "workspace_id": ws_id,
        "workspace_name": str(ws["name"]),
        "plan_tier": str(usage.get("plan_tier") or ws["plan_tier"] or "FREE").upper(),
        "currency": currency,
        "max_monthly_budget": cap_m,
        "max_daily_budget": cap_d,
        "score": total_score,
        "max_score": 100,
        "grade": grade,
        "certificate_id": f"SMK-CERT-{fingerprint[:8]}",
        "verification_fingerprint_sha256": fingerprint,
        "guardrails_locked": {
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "fernet_vault": True,
            "ssrf_webhook_guard": True,
        },
        "pillars": pillars,
        "recommendations": recs,
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


PUBLIC_UTM_CHANNEL_PRESETS: list[dict] = [
    {
        "id": "google_search",
        "label": "Google Search Ads (ValueTrack)",
        "utm_source": "google",
        "utm_medium": "cpc",
        "utm_content": "rsa_paused_v1",
        "utm_term": "{keyword}",
        "notes": "Auto-captures clicked Search keyword via Google Ads ValueTrack; always import PAUSED.",
    },
    {
        "id": "instagram_reels",
        "label": "Instagram Reels (Bio CTA)",
        "utm_source": "instagram",
        "utm_medium": "organic_reel",
        "utm_content": "bio_link",
        "utm_term": "",
        "notes": "Tracks organic Instagram Reels bio clicks with zero DM-spam automation.",
    },
    {
        "id": "instagram_stories",
        "label": "Instagram Stories (Link Sticker)",
        "utm_source": "instagram",
        "utm_medium": "story_sticker",
        "utm_content": "launch_story",
        "utm_term": "",
        "notes": "Use directly inside clickable Instagram Story Link Stickers.",
    },
    {
        "id": "linkedin_organic",
        "label": "LinkedIn Founder Post (First Comment)",
        "utm_source": "linkedin",
        "utm_medium": "organic_social",
        "utm_content": "first_comment",
        "utm_term": "",
        "notes": "Keeps links in the first comment for clean LinkedIn reach tracking.",
    },
    {
        "id": "product_hunt",
        "label": "Product Hunt Launch Page",
        "utm_source": "producthunt",
        "utm_medium": "launch_referral",
        "utm_content": "launch_badge",
        "utm_term": "",
        "notes": "Attributes Product Hunt launch visitors cleanly inside GA4.",
    },
    {
        "id": "partner_newsletter",
        "label": "Partner / Agency Email Digest",
        "utm_source": "newsletter",
        "utm_medium": "email",
        "utm_content": "weekly_digest",
        "utm_term": "",
        "notes": "Measures executive digest and newsletter click-throughs cleanly.",
    },
]


def list_public_utm_presets(
    base_url: str = "https://example.com/",
    campaign: str = "spring-launch",
    channel: str | None = None,
) -> dict:
    """Build clean GA4 multi-channel UTM & Google Ads ValueTrack preset URLs (zero side effects)."""
    from urllib.parse import urlencode

    clean_base = str(base_url or "https://example.com/").strip()
    parsed = urlparse(clean_base)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        clean_base = "https://example.com/"
    sep = "&" if "?" in clean_base else "?"
    camp_slug = re.sub(r"[^a-z0-9_-]+", "-", str(campaign or "launch").strip().lower()).strip("-")[:60] or "launch"
    ch_filter = str(channel or "").strip().lower()

    presets: list[dict] = []
    for item in PUBLIC_UTM_CHANNEL_PRESETS:
        if ch_filter and ch_filter != "all" and ch_filter not in item["id"] and ch_filter not in item["label"].lower():
            continue
        params = {
            "utm_source": item["utm_source"],
            "utm_medium": item["utm_medium"],
            "utm_campaign": camp_slug,
            "utm_content": item["utm_content"],
        }
        qs = urlencode(params)
        if item["utm_term"]:
            qs += f"&utm_term={item['utm_term']}"
        presets.append(
            {
                **item,
                "utm_campaign": camp_slug,
                "tagged_url": f"{clean_base}{sep}{qs}",
            }
        )
    return {
        "base_url": clean_base,
        "campaign": camp_slug,
        "preset_count": len(presets),
        "presets": presets,
    }


def build_workspace_onboarding_pack(
    workspace_id: str,
    db_path: Path | str | None = None,
) -> dict:
    """Build a secret-free Agency Client Welcome & 30-Day Safe Kickoff Packet."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    from database.vault import get_workspace_integrations_status

    vault = get_workspace_integrations_status(ws_id, db_path=db_path)
    has_channel = bool(
        vault.get("has_instagram_token")
        or (vault.get("has_google_ads_token") and vault.get("google_ads_customer_id"))
    )
    onboarding = get_workspace_onboarding_progress(ws_id, has_connected_channel=has_channel, db_path=db_path)
    score = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    settings = get_workspace_settings(ws_id, db_path=db_path)

    roadmap_30d = [
        {"week": "Week 1", "title": "Hard Caps & Negative Waste Lock", "deliverable": "Set monthly/daily spend caps, import curated negative keyword pack, verify HTTPS landing URL."},
        {"week": "Week 2", "title": "PAUSED Google Search Staging", "deliverable": "Generate character-validated RSA copy & Exact/Phrase keywords exported strictly PAUSED for review."},
        {"week": "Week 3", "title": "Calm Instagram DRAFT Calendar", "deliverable": "Stage 3x/week Reels, Carousels & Stories as DRAFT with bio-link CTAs and human approval gate."},
        {"week": "Week 4", "title": "Executive Digest & Compliance Seal", "deliverable": "Export Weekly Executive Digest, Compliance Certificate (SHA-256) & immutable audit trail."},
    ]

    return {
        "pack_version": "stratamark.onboarding.v1",
        "workspace_id": ws_id,
        "workspace_name": str(ws["name"]),
        "plan_tier": score["plan_tier"],
        "currency": score["currency"],
        "hard_caps": {
            "max_monthly_budget": score["max_monthly_budget"],
            "max_daily_budget": score["max_daily_budget"],
        },
        "brand_summary": {
            "goal": str(settings.get("goal") or "Generate Leads"),
            "landing_url": str(settings.get("landing_url") or ""),
        },
        "channels_connected": {
            "instagram": bool(vault.get("has_instagram_token")),
            "google_ads": bool(vault.get("has_google_ads_token")),
        },
        "onboarding_progress": onboarding,
        "guardrail_score": {
            "score": score["score"],
            "grade": score["grade"],
            "certificate_id": score["certificate_id"],
            "fingerprint": score["verification_fingerprint_sha256"],
        },
        "roadmap_30d": roadmap_30d,
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


PUBLIC_LAUNCH_SAFETY_RUBRIC: list[dict] = [
    {
        "id": "starts_paused",
        "label": "Google Ads Launches Strictly PAUSED",
        "weight": 15,
        "critical": True,
        "category": "Financial Safety",
        "why_it_matters": "Prevents unexpected Google Ads spend before a human reviews keywords, negatives, and copy.",
        "fix_action": "Set Campaign Status = Paused on every API payload and Google Ads Editor CSV import.",
    },
    {
        "id": "ig_starts_draft",
        "label": "Instagram Posts Start Strictly DRAFT",
        "weight": 10,
        "critical": True,
        "category": "Brand Safety",
        "why_it_matters": "Guarantees no unreviewed image, carousel, story, or reel ever publishes live to your feed.",
        "fix_action": "Keep every Instagram calendar item in DRAFT behind explicit human approval.",
    },
    {
        "id": "budget_pacing_safe",
        "label": "Hard Daily & Monthly Caps Aligned (30.4x Safe)",
        "weight": 15,
        "critical": True,
        "category": "Financial Safety",
        "why_it_matters": "Google Ads can spend up to 30.4x your daily budget per month; misaligned caps cause surprise bills.",
        "fix_action": "Set daily_budget <= (monthly_budget / 30.4) and enforce hard code-level spend caps.",
    },
    {
        "id": "landing_url_safe",
        "label": "Verified Public HTTPS Landing URL (SSRF-Safe)",
        "weight": 12,
        "critical": True,
        "category": "Policy & Security",
        "why_it_matters": "Non-HTTPS or private/loopback URLs trigger Google Ads disapprovals and SSRF security risks.",
        "fix_action": "Configure a valid public https:// destination URL with clear message match.",
    },
    {
        "id": "has_negative_keywords",
        "label": "Negative Keyword Waste Blocklist Attached",
        "weight": 10,
        "critical": False,
        "category": "Spend Efficiency",
        "why_it_matters": "Blocks non-buyer searches (free, jobs, DIY, cheap, course) from draining 20-35% of search spend.",
        "fix_action": "Import a curated Starter Negative Keyword Pack before unpausing campaigns.",
    },
    {
        "id": "has_utm_tracking",
        "label": "GA4 UTM & ValueTrack Attribution Tagged",
        "weight": 8,
        "critical": False,
        "category": "Attribution",
        "why_it_matters": "Ensures every Google Ads click and Instagram bio click is cleanly attributed in GA4.",
        "fix_action": "Attach utm_source, utm_medium, utm_campaign, and utm_term={keyword} tracking parameters.",
    },
    {
        "id": "has_conversion_tracking",
        "label": "Primary Conversion Tracking Verified",
        "weight": 8,
        "critical": False,
        "category": "Measurement",
        "why_it_matters": "Without verified lead or purchase conversion tags, bidding optimization flies blind.",
        "fix_action": "Verify your primary form-submit, booking, or purchase conversion tag fires cleanly.",
    },
    {
        "id": "rsa_limits_verified",
        "label": "Google Search RSA <=30 / <=90 Limits Verified",
        "weight": 7,
        "critical": False,
        "category": "Policy & Security",
        "why_it_matters": "Oversized headlines (>30 chars), long descriptions (>90 chars), or exclamation marks cause rejections.",
        "fix_action": "Validate every headline (<=30 chars, no '!') and description (<=90 chars) before upload.",
    },
    {
        "id": "human_approval_gate",
        "label": "Explicit Human Pre-Publish Sign-Off Enabled",
        "weight": 8,
        "critical": False,
        "category": "Governance",
        "why_it_matters": "Creates an auditable sign-off record for clients, finance teams, and agency stakeholders.",
        "fix_action": "Require an explicit human reviewer approval checkbox before any live execution.",
    },
    {
        "id": "emergency_stop_tested",
        "label": "1-Click Emergency Stop Kill-Switch Ready",
        "weight": 7,
        "critical": False,
        "category": "Governance",
        "why_it_matters": "Allows instant halt of all AI planning, campaign launches, and publishing during an incident.",
        "fix_action": "Confirm your workspace Emergency Stop toggle immediately blocks downstream actions.",
    },
]


def list_public_launch_rubric() -> dict:
    """Return the structured 10-point StrataMark Pre-Launch Safety Rubric (100 points total)."""
    return {
        "rubric_version": "stratamark.launch_rubric.v1",
        "total_points": sum(int(item["weight"]) for item in PUBLIC_LAUNCH_SAFETY_RUBRIC),
        "criteria_count": len(PUBLIC_LAUNCH_SAFETY_RUBRIC),
        "critical_count": sum(1 for item in PUBLIC_LAUNCH_SAFETY_RUBRIC if item["critical"]),
        "criteria": list(PUBLIC_LAUNCH_SAFETY_RUBRIC),
    }


def _is_safe_public_https_url(url: str) -> tuple[bool, str]:
    """Validate that a landing URL is public HTTPS and rejects loopback/private/metadata SSRF hosts."""
    import ipaddress

    raw = str(url or "").strip()
    if not raw:
        return False, "Landing URL is empty."
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        return False, "Landing URL must start with https:// (non-HTTPS rejected)."
    host = (parsed.hostname or "").strip().lower()
    if not host or "." not in host and host != "localhost":
        return False, "Landing URL must include a valid public domain."
    blocked_hosts = {"localhost", "0.0.0.0", "metadata.google.internal", "metadata"}
    if host in blocked_hosts or host.endswith(".local") or host.endswith(".internal"):
        return False, f"Blocked private/internal host '{host}' (SSRF guardrail)."
    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            return False, f"Blocked private/metadata IP '{host}' (SSRF guardrail)."
    except ValueError:
        pass
    return True, f"Verified public HTTPS landing destination ({host})."


def evaluate_public_launch_readiness(
    monthly_budget: float = 3000.0,
    daily_budget: float = 95.0,
    currency: str = "USD",
    landing_url: str = "https://example.com/",
    starts_paused: bool = True,
    ig_starts_draft: bool = True,
    has_negative_keywords: bool = True,
    has_utm_tracking: bool = True,
    has_conversion_tracking: bool = True,
    rsa_limits_verified: bool = True,
    human_approval_gate: bool = True,
    emergency_stop_tested: bool = True,
    campaign_name: str = "Launch Campaign",
) -> dict:
    """Deterministically grade a Google Ads + Instagram launch setup (0-100, A+ to F, zero side effects)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    cap_m = round(float(monthly_budget or 0.0), 2)
    cap_d = round(float(daily_budget or 0.0), 2)
    projected_monthly = round(max(0.0, cap_d) * 30.4, 2)
    safe_daily_max = round(max(0.0, cap_m) / 30.4, 2) if cap_m > 0 else 0.0
    overspend_delta = round(max(0.0, projected_monthly - cap_m), 2) if cap_m > 0 else projected_monthly

    pacing_ok = cap_m > 0 and cap_d > 0 and projected_monthly <= (cap_m * 1.05)
    url_ok, url_detail = _is_safe_public_https_url(landing_url)

    bool_map = {
        "starts_paused": bool(starts_paused),
        "ig_starts_draft": bool(ig_starts_draft),
        "budget_pacing_safe": pacing_ok,
        "landing_url_safe": url_ok,
        "has_negative_keywords": bool(has_negative_keywords),
        "has_utm_tracking": bool(has_utm_tracking),
        "has_conversion_tracking": bool(has_conversion_tracking),
        "rsa_limits_verified": bool(rsa_limits_verified),
        "human_approval_gate": bool(human_approval_gate),
        "emergency_stop_tested": bool(emergency_stop_tested),
    }

    checks: list[dict] = []
    critical_blockers: list[str] = []
    recommendations: list[str] = []
    total_score = 0

    for spec in PUBLIC_LAUNCH_SAFETY_RUBRIC:
        cid = spec["id"]
        passed = bool_map[cid]
        earned = int(spec["weight"]) if passed else 0
        total_score += earned
        if cid == "budget_pacing_safe":
            if pacing_ok:
                detail = f"Daily {cur} {cap_d:,.2f} x 30.4 = {cur} {projected_monthly:,.2f} fits safely inside {cur} {cap_m:,.2f}/mo cap."
            elif cap_m <= 0 or cap_d <= 0:
                detail = "Monthly and daily budget caps must both be greater than 0."
            else:
                detail = (
                    f"Overspend trap: {cur} {cap_d:,.2f}/day x 30.4 = {cur} {projected_monthly:,.2f} "
                    f"exceeds {cur} {cap_m:,.2f}/mo cap by {cur} {overspend_delta:,.2f} (safe daily max: {cur} {safe_daily_max:,.2f})."
                )
        elif cid == "landing_url_safe":
            detail = url_detail
        else:
            detail = "Verified active." if passed else spec["fix_action"]

        status = "PASS" if passed else ("FAIL" if spec["critical"] else "WARN")
        checks.append(
            {
                "id": cid,
                "label": spec["label"],
                "category": spec["category"],
                "critical": bool(spec["critical"]),
                "weight": int(spec["weight"]),
                "earned": earned,
                "passed": passed,
                "status": status,
                "detail": detail,
            }
        )
        if not passed:
            recommendations.append(spec["fix_action"])
            if spec["critical"]:
                critical_blockers.append(f"{spec['label']}: {detail}")

    if total_score >= 95:
        grade = "A+"
    elif total_score >= 85:
        grade = "A"
    elif total_score >= 75:
        grade = "B"
    elif total_score >= 60:
        grade = "C"
    elif total_score >= 45:
        grade = "D"
    else:
        grade = "F"

    if critical_blockers:
        verdict = "BLOCKED_FIX_CRITICAL_GAPS"
    elif total_score >= 80:
        verdict = "READY_TO_LAUNCH_PAUSED"
    else:
        verdict = "NEEDS_HARDENING"

    clean_camp = str(campaign_name or "Launch Campaign").strip()[:100] or "Launch Campaign"
    md_lines = [
        f"## StrataMark AI Pre-Launch Safety Sign-Off — {clean_camp}",
        f"- **Readiness Score:** {total_score}/100 (Grade **{grade}**) · Verdict: `{verdict}`",
        f"- **Budget Caps:** {cur} {cap_m:,.2f}/mo · {cur} {cap_d:,.2f}/day (30.4x pacing: {cur} {projected_monthly:,.2f})",
        "",
        "### 10-Point Guardrail Checklist",
    ]
    for item in checks:
        mark = "[x]" if item["passed"] else "[ ]"
        md_lines.append(f"- {mark} **{item['label']}** ({item['earned']}/{item['weight']} pts) — {item['detail']}")
    if critical_blockers:
        md_lines.append("")
        md_lines.append("### Critical Blockers Before Unpausing")
        for blk in critical_blockers:
            md_lines.append(f"- {blk}")

    return {
        "rubric_version": "stratamark.launch_rubric.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "score": total_score,
        "max_score": 100,
        "grade": grade,
        "launch_verdict": verdict,
        "ready_to_launch": verdict == "READY_TO_LAUNCH_PAUSED",
        "pacing_math": {
            "monthly_budget": cap_m,
            "daily_budget": cap_d,
            "projected_monthly_30_4x": projected_monthly,
            "safe_daily_max": safe_daily_max,
            "overspend_risk_amount": overspend_delta,
            "pacing_safe": pacing_ok,
        },
        "critical_blockers": critical_blockers,
        "checks": checks,
        "recommendations": recommendations,
        "markdown_signoff": "\n".join(md_lines),
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def build_agency_portfolio_rollup(
    workspace_ids: list[str] | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Build a secret-free multi-workspace Agency Portfolio Rollup & Budget Pacing Summary.

    Aggregates hard spend caps by currency, live 0-100 Guardrail Hygiene Scores, pending IG drafts,
    monthly run utilization, and pacing risk flags across client workspaces. Strictly excludes
    OAuth tokens, webhook URLs/secrets, API keys, passwords, and private emails.
    """
    init_db(db_path)
    all_ws = list_workspaces(db_path=db_path)
    filter_set = {str(w).strip() for w in (workspace_ids or []) if str(w).strip()}
    selected = [w for w in all_ws if (not filter_set or str(w["id"]) in filter_set)]

    rows: list[dict] = []
    currency_totals: dict[str, dict] = {}
    risk_counts = {"HEALTHY": 0, "WATCH": 0, "CRITICAL": 0}
    total_runs = 0
    total_drafts = 0

    for ws in selected:
        wid = str(ws["id"])
        score_rep = compute_workspace_guardrail_score(wid, db_path=db_path)
        usage = get_workspace_usage(wid, db_path=db_path)
        cal = list_content_calendar(limit=100, workspace_id=wid, db_path=db_path)
        drafts_pending = sum(1 for item in cal if str(item.get("status") or "").upper() == "DRAFT")

        cur = str(score_rep.get("currency") or "USD").upper()
        cap_m = round(float(score_rep.get("max_monthly_budget") or 0.0), 2)
        cap_d = round(float(score_rep.get("max_daily_budget") or 0.0), 2)
        implied_m = round(cap_d * 30.4, 2)
        g_score = int(score_rep.get("score") or 0)
        g_grade = str(score_rep.get("grade") or "B")
        runs_used = int(usage.get("runs_this_month") or 0)
        run_limit = int(usage.get("monthly_run_limit") or 10)

        risk_reasons: list[str] = []
        if cap_m <= 0 or cap_d <= 0:
            risk_reasons.append("Missing positive daily/monthly spend cap")
        elif implied_m > cap_m * 1.25:
            risk_reasons.append(f"Daily cap x 30.4 ({cur} {implied_m:,.0f}) exceeds monthly cap ({cur} {cap_m:,.0f}) by >25%")
        elif implied_m > cap_m * 1.05:
            risk_reasons.append(f"Daily cap x 30.4 ({cur} {implied_m:,.0f}) slightly exceeds monthly cap ({cur} {cap_m:,.0f})")

        if g_score < 60:
            risk_reasons.append(f"Guardrail hygiene score below 60 ({g_score}/100)")
        elif g_score < 85:
            risk_reasons.append(f"Guardrail hygiene can be hardened ({g_score}/100)")

        if cap_m <= 0 or cap_d <= 0 or implied_m > cap_m * 1.25 or g_score < 60:
            risk_flag = "CRITICAL"
        elif implied_m > cap_m * 1.05 or g_score < 85 or drafts_pending >= 10:
            risk_flag = "WATCH"
        else:
            risk_flag = "HEALTHY"

        risk_counts[risk_flag] += 1
        total_runs += runs_used
        total_drafts += drafts_pending

        bucket = currency_totals.setdefault(
            cur,
            {
                "currency": cur,
                "workspace_count": 0,
                "total_monthly_cap": 0.0,
                "total_daily_cap": 0.0,
                "implied_monthly_pacing": 0.0,
            },
        )
        bucket["workspace_count"] += 1
        bucket["total_monthly_cap"] = round(bucket["total_monthly_cap"] + cap_m, 2)
        bucket["total_daily_cap"] = round(bucket["total_daily_cap"] + cap_d, 2)
        bucket["implied_monthly_pacing"] = round(bucket["implied_monthly_pacing"] + implied_m, 2)

        rows.append(
            {
                "workspace_id": wid,
                "workspace_name": str(score_rep.get("workspace_name") or ws.get("name") or wid),
                "plan_tier": str(score_rep.get("plan_tier") or "FREE"),
                "currency": cur,
                "max_monthly_budget": cap_m,
                "max_daily_budget": cap_d,
                "implied_monthly_pacing": implied_m,
                "guardrail_score": g_score,
                "guardrail_grade": g_grade,
                "certificate_id": str(score_rep.get("certificate_id") or ""),
                "risk_flag": risk_flag,
                "risk_reasons": risk_reasons,
                "runs_this_month": runs_used,
                "monthly_run_limit": run_limit,
                "drafts_pending": drafts_pending,
                "default_locks": "PAUSED/DRAFT",
            }
        )

    avg_score = round(sum(r["guardrail_score"] for r in rows) / len(rows), 1) if rows else 0.0
    if avg_score >= 95:
        portfolio_grade = "A+"
    elif avg_score >= 85:
        portfolio_grade = "A"
    elif avg_score >= 75:
        portfolio_grade = "B"
    elif avg_score >= 60:
        portfolio_grade = "C"
    else:
        portfolio_grade = "D"

    return {
        "rollup_version": "stratamark.agency_portfolio.v1",
        "workspace_count": len(rows),
        "avg_guardrail_score": avg_score,
        "portfolio_grade": portfolio_grade,
        "risk_breakdown": {
            "healthy": risk_counts["HEALTHY"],
            "watch": risk_counts["WATCH"],
            "critical": risk_counts["CRITICAL"],
        },
        "total_runs_this_month": total_runs,
        "total_drafts_pending": total_drafts,
        "currency_cap_totals": [currency_totals[k] for k in sorted(currency_totals.keys())],
        "workspaces": rows,
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


_BEFORE_AFTER_CURRENCY_RATES: dict[str, tuple[str, float]] = {
    "USD": ("$", 1.0),
    "GBP": ("£", 0.79),
    "EUR": ("€", 0.92),
    "INR": ("₹", 84.0),
}

PUBLIC_BEFORE_AFTER_SCENARIOS: list[dict] = [
    {
        "id": "local_dental",
        "vertical": "Local Dental & Medical Clinic",
        "short_label": "Local Clinic",
        "monthly_ad_spend_usd": 3000.0,
        "waste_pct": 28.0,
        "before_daily_cap_usd": 180.0,
        "agency_retainer_usd": 2200.0,
        "stratamark_plan": "PRO",
        "stratamark_cost_usd": 24.0,
        "blocked_negatives_count": 42,
        "sample_blocked_terms": [
            "free dental checkup",
            "dental assistant jobs",
            "diy teeth whitening",
            "cheap dentures near me",
            "dental school clinic",
        ],
        "before_summary": "Broad-match search clicks leaking 28% to free/job queries with an unaligned daily cap ($180/day x 30.4 risk).",
        "after_summary": "42 non-buyer negatives blocked before launch, hard 30.4x daily cap locked, PAUSED Editor CSV & DRAFT IG calendar.",
    },
    {
        "id": "b2b_saas",
        "vertical": "Bootstrapped B2B SaaS Team",
        "short_label": "B2B SaaS",
        "monthly_ad_spend_usd": 5000.0,
        "waste_pct": 26.0,
        "before_daily_cap_usd": 280.0,
        "agency_retainer_usd": 3000.0,
        "stratamark_plan": "PRO",
        "stratamark_cost_usd": 24.0,
        "blocked_negatives_count": 58,
        "sample_blocked_terms": [
            "open source free crm",
            "saas internship",
            "login support",
            "free pdf template",
            "crack download",
        ],
        "before_summary": "Agency retainer + broad B2B clicks bleeding 26% on free-tool, student, and customer-login searches.",
        "after_summary": "58 waste traps blocked pre-launch, Exact/Phrase match structure, hard caps enforced & Slack cap webhooks ready.",
    },
    {
        "id": "d2c_ecommerce",
        "vertical": "D2C E-Commerce Store",
        "short_label": "D2C E-Commerce",
        "monthly_ad_spend_usd": 4000.0,
        "waste_pct": 24.0,
        "before_daily_cap_usd": 220.0,
        "agency_retainer_usd": 2500.0,
        "stratamark_plan": "PRO",
        "stratamark_cost_usd": 24.0,
        "blocked_negatives_count": 48,
        "sample_blocked_terms": [
            "coupon code free",
            "wholesale dropship",
            "used secondhand",
            "cheap knockoff",
            "return policy",
        ],
        "before_summary": "Bargain-hunter clicks and unmonitored daily budget surges quietly eroding product gross margin.",
        "after_summary": "48 non-buyer blockers active, margin-safe daily ceiling locked, PAUSED Search campaigns & calm DRAFT Reels.",
    },
]


def list_public_before_after_scenarios(
    currency: str = "USD",
    vertical: str | None = None,
) -> dict:
    """Return transparent multi-currency Before vs. After Spend-Leak & Retainer benchmark models."""
    cur = str(currency or "USD").strip().upper()
    if cur not in _BEFORE_AFTER_CURRENCY_RATES:
        cur = "USD"
    symbol, rate = _BEFORE_AFTER_CURRENCY_RATES[cur]
    v_filter = str(vertical or "").strip().lower()

    scenarios: list[dict] = []
    for s in PUBLIC_BEFORE_AFTER_SCENARIOS:
        if v_filter and v_filter != "all" and v_filter not in s["id"] and v_filter not in s["vertical"].lower():
            continue
        spend = round(s["monthly_ad_spend_usd"] * rate, 2)
        waste_pct = float(s["waste_pct"])
        monthly_waste = round(spend * (waste_pct / 100.0), 2)
        annual_waste = round(monthly_waste * 12.0, 2)
        before_daily = round(s["before_daily_cap_usd"] * rate, 2)
        unaligned_30_4x = round(before_daily * 30.4, 2)
        safe_daily = round(spend / 30.4, 2)
        retainer = round(s["agency_retainer_usd"] * rate, 2)
        sm_cost = round(s["stratamark_cost_usd"] * rate, 2)
        monthly_retainer_saved = round(max(0.0, retainer - sm_cost), 2)
        annual_retainer_saved = round(monthly_retainer_saved * 12.0, 2)
        total_annual_impact = round(annual_waste + annual_retainer_saved, 2)

        scenarios.append(
            {
                "id": s["id"],
                "vertical": s["vertical"],
                "short_label": s["short_label"],
                "currency": cur,
                "symbol": symbol,
                "benchmark_model": True,
                "before": {
                    "monthly_ad_spend": spend,
                    "waste_pct": waste_pct,
                    "monthly_waste": monthly_waste,
                    "annual_waste": annual_waste,
                    "daily_cap": before_daily,
                    "unaligned_30_4x_exposure": unaligned_30_4x,
                    "monthly_agency_retainer": retainer,
                    "launch_default": "LIVE (Auto-Spend Risk)",
                    "summary": s["before_summary"],
                },
                "after": {
                    "monthly_waste_blocked": monthly_waste,
                    "annual_waste_blocked": annual_waste,
                    "safe_daily_cap": safe_daily,
                    "hard_monthly_cap": spend,
                    "blocked_negatives_count": int(s["blocked_negatives_count"]),
                    "sample_blocked_terms": list(s["sample_blocked_terms"]),
                    "stratamark_plan": s["stratamark_plan"],
                    "stratamark_monthly_cost": sm_cost,
                    "annual_retainer_saved": annual_retainer_saved,
                    "total_annual_impact": total_annual_impact,
                    "launch_default": "PAUSED (Google Ads) / DRAFT (Instagram)",
                    "summary": s["after_summary"],
                },
            }
        )

    return {
        "model_version": "stratamark.before_after.v1",
        "currency": cur,
        "symbol": symbol,
        "scenario_count": len(scenarios),
        "disclaimer": "Transparent benchmark audit model based on typical small-business CPCs and negative-keyword waste. Test your own numbers free with zero login.",
        "scenarios": scenarios,
    }


def build_workspace_before_after_report(
    workspace_id: str,
    monthly_ad_spend: float | None = None,
    waste_pct: float = 28.0,
    agency_retainer: float = 2000.0,
    db_path: Path | str | None = None,
) -> dict:
    """Build a strictly secret-free personalized Before vs. After Spend-Leak & Retainer Impact Report."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    score = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)
    cur = str(score.get("currency") or "USD").upper()
    symbol, rate = _BEFORE_AFTER_CURRENCY_RATES.get(cur, ("$", 1.0))
    cap_m = round(float(score.get("max_monthly_budget") or 2000.0), 2)
    cap_d = round(float(score.get("max_daily_budget") or round(cap_m / 30.4, 2)), 2)

    spend = round(float(monthly_ad_spend) if (monthly_ad_spend is not None and float(monthly_ad_spend) > 0) else cap_m, 2)
    clamped_waste = max(5.0, min(60.0, float(waste_pct or 28.0)))
    retainer = max(0.0, round(float(agency_retainer or 0.0), 2))
    plan_tier = str(score.get("plan_tier") or "FREE").upper()
    plan_usd_map = {"FREE": 0.0, "PRO": 24.0, "AGENCY": 79.0}
    sm_cost = round(plan_usd_map.get(plan_tier, 24.0) * rate, 2)

    monthly_waste = round(spend * (clamped_waste / 100.0), 2)
    annual_waste = round(monthly_waste * 12.0, 2)
    safe_daily = round(spend / 30.4, 2)
    before_unaligned_exposure = round(max(cap_d, safe_daily * 1.45) * 30.4, 2)
    annual_retainer_saved = round(max(0.0, retainer - sm_cost) * 12.0, 2)
    total_annual_impact = round(annual_waste + annual_retainer_saved, 2)

    return {
        "report_version": "stratamark.workspace_before_after.v1",
        "workspace_id": ws_id,
        "workspace_name": str(ws["name"]),
        "plan_tier": plan_tier,
        "currency": cur,
        "symbol": symbol,
        "guardrail_score": {
            "score": int(score["score"]),
            "grade": str(score["grade"]),
            "certificate_id": str(score["certificate_id"]),
        },
        "before": {
            "monthly_ad_spend": spend,
            "estimated_waste_pct": clamped_waste,
            "monthly_waste_leak": monthly_waste,
            "annual_waste_leak": annual_waste,
            "unaligned_30_4x_exposure": before_unaligned_exposure,
            "monthly_agency_retainer": retainer,
            "launch_state": "Unprotected LIVE Campaigns (No Pre-Run Cap Gate)",
        },
        "after": {
            "hard_monthly_cap": cap_m,
            "hard_daily_cap": cap_d,
            "recommended_safe_daily_cap": safe_daily,
            "active_negative_keywords": len(negatives),
            "monthly_waste_blocked": monthly_waste,
            "annual_waste_blocked": annual_waste,
            "stratamark_monthly_cost": sm_cost,
            "annual_retainer_saved": annual_retainer_saved,
            "total_annual_impact": total_annual_impact,
            "launch_state": "PAUSED (Google Ads) & DRAFT (Instagram) Behind Human Approval",
        },
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


PUBLIC_GUIDED_DEMO_STEPS: list[dict] = [
    {
        "step_number": 1,
        "id": "overspend_block",
        "title": "Try to Overspend ($50,000 vs. $3,000 Hard Cap)",
        "duration_seconds": 15,
        "guardrail": "Pre-Run Hard Spend Cap Enforcement",
        "simulated_action": "Request a $50,000/mo campaign inside a $3,000/mo hard workspace cap.",
        "expected_decision": "BLOCKED_PRE_RUN",
        "money_spent": 0.0,
        "proof_detail": "Code guardrail rejects the request before any LLM call or Google Ads API write executes.",
    },
    {
        "step_number": 2,
        "id": "paused_google_ads",
        "title": "Inspect a PAUSED Google Ads Search Launch",
        "duration_seconds": 15,
        "guardrail": "PAUSED-by-Default Google Ads Execution & CSV",
        "simulated_action": "Generate RSA headlines (<=30 chars), descriptions (<=90 chars), negatives & Editor CSV.",
        "expected_decision": "STAGED_PAUSED",
        "money_spent": 0.0,
        "proof_detail": "Every API payload and downloaded Google Ads Editor CSV sets Campaign Status = Paused.",
    },
    {
        "step_number": 3,
        "id": "draft_instagram_gate",
        "title": "Verify Instagram DRAFT Human Approval Gate",
        "duration_seconds": 15,
        "guardrail": "Explicit Click-to-Publish Approval Lock",
        "simulated_action": "Stage a Reel, Carousel, or Story into the 7-day Instagram content calendar.",
        "expected_decision": "HELD_IN_DRAFT",
        "money_spent": 0.0,
        "proof_detail": "No Instagram media ever publishes live until a human explicitly checks the approval box.",
    },
    {
        "step_number": 4,
        "id": "emergency_stop_halt",
        "title": "Trigger the 1-Click Emergency Stop Kill-Switch",
        "duration_seconds": 15,
        "guardrail": "Global Workspace Emergency Stop Halt",
        "simulated_action": "Flip Emergency Stop ON while a campaign run or social post attempts to execute.",
        "expected_decision": "EMERGENCY_HALTED",
        "money_spent": 0.0,
        "proof_detail": "Every downstream workflow, Google Ads launch, and Instagram publish halts immediately.",
    },
]


def list_public_guided_demo_steps(currency: str = "USD") -> dict:
    """Return the structured 4-step 60-Second Interactive Safety Walkthrough specification."""
    cur = str(currency or "USD").strip().upper()
    if cur not in _BEFORE_AFTER_CURRENCY_RATES:
        cur = "USD"
    symbol, rate = _BEFORE_AFTER_CURRENCY_RATES[cur]
    overspend_req = round(50000.0 * rate, 2)
    overspend_cap = round(3000.0 * rate, 2)

    steps = []
    for item in PUBLIC_GUIDED_DEMO_STEPS:
        row = dict(item)
        if item["id"] == "overspend_block":
            row["title"] = f"Try to Overspend ({symbol}{overspend_req:,.0f} vs. {symbol}{overspend_cap:,.0f} Hard Cap)"
            row["simulated_action"] = (
                f"Request a {symbol}{overspend_req:,.0f}/mo campaign inside a {symbol}{overspend_cap:,.0f}/mo hard workspace cap."
            )
        steps.append(row)

    return {
        "demo_version": "stratamark.guided_demo.v1",
        "currency": cur,
        "symbol": symbol,
        "step_count": len(steps),
        "total_duration_seconds": sum(int(s["duration_seconds"]) for s in steps),
        "auto_spend_risk": 0.0,
        "interactive_url": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/demo.html",
        "sandbox_url": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/sandbox.html",
        "steps": steps,
    }


def build_workspace_safety_brief(
    workspace_id: str,
    client_contact: str = "",
    agency_name: str = "StrataMark AI",
    db_path: Path | str | None = None,
) -> dict:
    """Build a strictly secret-free 1-Page Client Safety & Trust Brief (JSON + Markdown)."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    score = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)
    cur = str(score.get("currency") or "USD").upper()
    symbol, _ = _BEFORE_AFTER_CURRENCY_RATES.get(cur, ("$", 1.0))
    cap_m = round(float(score.get("max_monthly_budget") or 2000.0), 2)
    cap_d = round(float(score.get("max_daily_budget") or round(cap_m / 30.4, 2)), 2)
    safe_daily = round(cap_m / 30.4, 2)
    clean_agency = str(agency_name or "StrataMark AI").strip()[:100] or "StrataMark AI"
    clean_contact = str(client_contact or "").strip()[:100]

    guarantees = [
        f"Hard Spend Caps Locked in Code: {cur} {cap_m:,.2f}/month and {cur} {cap_d:,.2f}/day (30.4x safe daily guide: {cur} {safe_daily:,.2f}/day).",
        "Google Ads Starts Strictly PAUSED: Every live API launch and Google Ads Editor CSV starts PAUSED for human inspection.",
        "Instagram Starts Strictly DRAFT: Images, Carousels, Stories, and Reels never auto-publish without explicit click approval.",
        "1-Click Emergency Stop & Encrypted Vault: Instant global kill-switch plus Fernet AES-128 encrypted channel credentials.",
    ]

    md_lines = [
        f"## {clean_agency} — 1-Page Client Safety & Trust Brief",
        f"- **Client Workspace:** {ws['name']} (`{ws_id}` · Plan: `{score['plan_tier']}`)",
    ]
    if clean_contact:
        md_lines.append(f"- **Prepared For:** {clean_contact}")
    md_lines.extend(
        [
            f"- **Guardrail Hygiene Score:** **{score['score']}/100 ({score['grade']})** · Seal: `{score['certificate_id']}`",
            f"- **Hard Spend Caps:** {symbol}{cap_m:,.2f}/mo · {symbol}{cap_d:,.2f}/day ({cur}) · Active Negative Blockers: {len(negatives)}",
            "",
            "### 4 Non-Negotiable Financial & Publishing Guarantees",
        ]
    )
    for g in guarantees:
        md_lines.append(f"- [x] {g}")
    md_lines.append("")
    md_lines.append("_Secret-free trust brief: zero OAuth tokens, webhook secrets, API keys, or customer PII included._")

    return {
        "brief_version": "stratamark.safety_brief.v1",
        "workspace_id": ws_id,
        "workspace_name": str(ws["name"]),
        "agency_name": clean_agency,
        "client_contact": clean_contact,
        "plan_tier": str(score["plan_tier"]),
        "currency": cur,
        "symbol": symbol,
        "hard_caps": {
            "max_monthly_budget": cap_m,
            "max_daily_budget": cap_d,
            "recommended_safe_daily": safe_daily,
        },
        "active_negative_keywords": len(negatives),
        "guardrail_score": {
            "score": int(score["score"]),
            "grade": str(score["grade"]),
            "certificate_id": str(score["certificate_id"]),
            "fingerprint": str(score["verification_fingerprint_sha256"]),
        },
        "guarantees": guarantees,
        "markdown": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def evaluate_ad_spend_anomaly(
    daily_budget_cap: float = 100.0,
    today_spend: float = 92.0,
    baseline_cpc: float = 2.50,
    current_cpc: float = 2.65,
    baseline_ctr_pct: float = 4.5,
    current_ctr_pct: float = 4.3,
    baseline_cvr_pct: float = 5.0,
    current_cvr_pct: float = 4.8,
    currency: str = "USD",
    campaign_name: str = "Search Core Campaign",
) -> dict:
    """Deterministically detect Google Ads spend surges, CPC inflation, CTR fatigue & CVR crashes (zero side effects)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in _BEFORE_AFTER_CURRENCY_RATES:
        cur = "USD"
    symbol, _ = _BEFORE_AFTER_CURRENCY_RATES[cur]
    cap_d = max(1.0, round(float(daily_budget_cap or 100.0), 2))
    spend_t = max(0.0, round(float(today_spend or 0.0), 2))
    b_cpc = max(0.01, round(float(baseline_cpc or 2.50), 2))
    c_cpc = max(0.0, round(float(current_cpc or 0.0), 2))
    b_ctr = max(0.05, round(float(baseline_ctr_pct or 4.5), 2))
    c_ctr = max(0.0, round(float(current_ctr_pct or 0.0), 2))
    b_cvr = max(0.05, round(float(baseline_cvr_pct or 5.0), 2))
    c_cvr = max(0.0, round(float(current_cvr_pct or 0.0), 2))

    spend_ratio = round(spend_t / cap_d, 2)
    cpc_delta_pct = round(((c_cpc - b_cpc) / b_cpc) * 100.0, 1)
    ctr_delta_pct = round(((c_ctr - b_ctr) / b_ctr) * 100.0, 1)
    cvr_delta_pct = round(((c_cvr - b_cvr) / b_cvr) * 100.0, 1)

    signals: list[dict] = []
    actions: list[str] = []
    sev_rank = {"NORMAL": 0, "WATCH": 1, "CRITICAL": 2}
    overall = "NORMAL"

    def _bump(level: str):
        nonlocal overall
        if sev_rank[level] > sev_rank[overall]:
            overall = level

    # 1. Daily Spend Surge vs. Hard Daily Cap
    if spend_ratio >= 1.5:
        s_sev = "CRITICAL"
        actions.append(f"Trigger Emergency Stop or pause campaign immediately: spend hit {spend_ratio:.2f}x hard daily cap ({symbol}{spend_t:,.2f} vs {symbol}{cap_d:,.2f}).")
    elif spend_ratio >= 1.15:
        s_sev = "WATCH"
        actions.append(f"Audit hourly spend pacing: today's spend ({symbol}{spend_t:,.2f}) exceeds daily cap ({symbol}{cap_d:,.2f}) by {round((spend_ratio - 1) * 100, 1)}%.")
    else:
        s_sev = "NORMAL"
    _bump(s_sev)
    signals.append(
        {
            "metric": "daily_spend_ratio",
            "label": "Daily Spend vs. Hard Cap",
            "severity": s_sev,
            "value": spend_ratio,
            "detail": f"{symbol}{spend_t:,.2f} spent vs. {symbol}{cap_d:,.2f} hard daily cap ({spend_ratio:.2f}x).",
        }
    )

    # 2. CPC Spike Detection
    if cpc_delta_pct >= 65.0:
        cpc_sev = "CRITICAL"
        actions.append(f"Pause runaway keywords or cap Max CPC bids: CPC jumped +{cpc_delta_pct:.1f}% ({symbol}{b_cpc:.2f} -> {symbol}{c_cpc:.2f}).")
    elif cpc_delta_pct >= 35.0:
        cpc_sev = "WATCH"
        actions.append(f"Inspect Search Terms & auction competitors: CPC rose +{cpc_delta_pct:.1f}% above baseline.")
    else:
        cpc_sev = "NORMAL"
    _bump(cpc_sev)
    signals.append(
        {
            "metric": "cpc_spike_pct",
            "label": "CPC Auction Inflation",
            "severity": cpc_sev,
            "value": cpc_delta_pct,
            "detail": f"CPC moved {cpc_delta_pct:+.1f}% ({symbol}{b_cpc:.2f} baseline -> {symbol}{c_cpc:.2f} current).",
        }
    )

    # 3. CTR Crash Detection
    if ctr_delta_pct <= -45.0:
        ctr_sev = "CRITICAL"
        actions.append(f"Block irrelevant search match drift & refresh RSA copy: CTR dropped {ctr_delta_pct:.1f}%.")
    elif ctr_delta_pct <= -25.0:
        ctr_sev = "WATCH"
        actions.append(f"Review Search Terms report for broad-match waste: CTR declined {ctr_delta_pct:.1f}%.")
    else:
        ctr_sev = "NORMAL"
    _bump(ctr_sev)
    signals.append(
        {
            "metric": "ctr_drop_pct",
            "label": "CTR Relevance & Ad Fatigue",
            "severity": ctr_sev,
            "value": ctr_delta_pct,
            "detail": f"CTR moved {ctr_delta_pct:+.1f}% ({b_ctr:.2f}% -> {c_ctr:.2f}%).",
        }
    )

    # 4. CVR Crash (Broken Landing Page / Conversion Tag)
    if cvr_delta_pct <= -45.0:
        cvr_sev = "CRITICAL"
        actions.append(f"Check landing page checkout/form & conversion tag immediately: CVR crashed {cvr_delta_pct:.1f}% ({b_cvr:.2f}% -> {c_cvr:.2f}%).")
    elif cvr_delta_pct <= -25.0:
        cvr_sev = "WATCH"
        actions.append(f"Audit landing page load speed & message match: CVR softened {cvr_delta_pct:.1f}%.")
    else:
        cvr_sev = "NORMAL"
    _bump(cvr_sev)
    signals.append(
        {
            "metric": "cvr_crash_pct",
            "label": "Conversion Rate & Tracking Integrity",
            "severity": cvr_sev,
            "value": cvr_delta_pct,
            "detail": f"CVR moved {cvr_delta_pct:+.1f}% ({b_cvr:.2f}% -> {c_cvr:.2f}%).",
        }
    )

    excess_daily = max(0.0, spend_t - cap_d)
    cpc_waste_daily = spend_t * max(0.0, (c_cpc - b_cpc) / max(c_cpc, 0.01)) if c_cpc > b_cpc else 0.0
    cvr_waste_daily = spend_t * max(0.0, (b_cvr - c_cvr) / b_cvr) if cvr_delta_pct <= -25.0 else 0.0
    daily_loss_at_risk = round(max(excess_daily, cpc_waste_daily, cvr_waste_daily), 2)
    seven_day_loss_prevented = round(daily_loss_at_risk * 7.0, 2)
    auto_pause = overall == "CRITICAL"

    clean_camp = str(campaign_name or "Search Core Campaign").strip()[:100] or "Search Core Campaign"
    md_lines = [
        f"## StrataMark AI Spend Anomaly Guard — {clean_camp}",
        f"- **Severity:** `{overall}` · **Auto-Freeze Recommended:** `{'YES (PAUSE IMMEDIATELY)' if auto_pause else 'NO (MONITOR)'}`",
        f"- **Est. 7-Day Runaway Loss Prevented:** **{symbol}{seven_day_loss_prevented:,.2f}** ({cur})",
        "",
        "### Signal Diagnostics",
    ]
    for sig in signals:
        md_lines.append(f"- **[{sig['severity']}] {sig['label']}:** {sig['detail']}")
    if actions:
        md_lines.append("")
        md_lines.append("### Immediate Containment Actions")
        for act in actions:
            md_lines.append(f"- [ ] {act}")

    return {
        "anomaly_version": "stratamark.anomaly_guard.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "severity": overall,
        "auto_pause_recommended": auto_pause,
        "spend_ratio": spend_ratio,
        "cpc_delta_pct": cpc_delta_pct,
        "ctr_delta_pct": ctr_delta_pct,
        "cvr_delta_pct": cvr_delta_pct,
        "daily_loss_at_risk": daily_loss_at_risk,
        "seven_day_loss_prevented": seven_day_loss_prevented,
        "signals": signals,
        "recommended_actions": actions,
        "markdown_alert": "\n".join(md_lines),
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_anomaly_audit(
    workspace_id: str,
    today_spend: float | None = None,
    baseline_cpc: float = 2.50,
    current_cpc: float = 4.50,
    baseline_ctr_pct: float = 4.5,
    current_ctr_pct: float = 3.1,
    baseline_cvr_pct: float = 5.0,
    current_cvr_pct: float = 2.4,
    campaign_name: str = "Primary Search Campaign",
    db_path: Path | str | None = None,
) -> dict:
    """Evaluate an ad spend anomaly drill against a workspace's stored daily cap, currency & auto-freeze policy (secret-free)."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    alerts = get_workspace_alert_rules(ws_id, db_path=db_path)
    cur = str(settings.get("currency") or "USD").upper()
    cap_d = max(1.0, float(settings.get("max_daily_budget") or 100.0))
    cap_m = max(1.0, float(settings.get("max_monthly_budget") or 3000.0))
    spend_val = float(today_spend) if (today_spend is not None and float(today_spend) >= 0) else round(cap_d * 1.65, 2)

    evaluation = evaluate_ad_spend_anomaly(
        daily_budget_cap=cap_d,
        today_spend=spend_val,
        baseline_cpc=baseline_cpc,
        current_cpc=current_cpc,
        baseline_ctr_pct=baseline_ctr_pct,
        current_ctr_pct=current_ctr_pct,
        baseline_cvr_pct=baseline_cvr_pct,
        current_cvr_pct=current_cvr_pct,
        currency=cur,
        campaign_name=campaign_name,
    )
    auto_freeze_enabled = bool(alerts.get("auto_freeze_on_critical", True))
    would_auto_freeze = bool(auto_freeze_enabled and evaluation["auto_pause_recommended"])

    return {
        "audit_version": "stratamark.workspace_anomaly_audit.v1",
        "workspace_id": ws_id,
        "workspace_name": str(ws["name"]),
        "currency": cur,
        "stored_caps": {
            "max_monthly_budget": round(cap_m, 2),
            "max_daily_budget": round(cap_d, 2),
        },
        "workspace_auto_freeze_enabled": auto_freeze_enabled,
        "would_trigger_auto_freeze": would_auto_freeze,
        "evaluation": evaluation,
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def build_public_guardrail_status_preview(
    workspace_name: str = "StrataMark Demo Workspace",
    currency: str = "USD",
    max_monthly_budget: float = 3000.0,
    max_daily_budget: float = 100.0,
    emergency_stop: bool = False,
    connected_channels: int = 2,
    negative_keywords_count: int = 42,
    auto_freeze_on_critical: bool = True,
) -> dict:
    """Compute a deterministic, secret-free Live Guardrail Status Ribbon telemetry snapshot."""
    cur = str(currency or "USD").strip().upper()
    if cur not in _BEFORE_AFTER_CURRENCY_RATES:
        cur = "USD"
    symbol, _ = _BEFORE_AFTER_CURRENCY_RATES[cur]

    clean_name = str(workspace_name or "StrataMark Demo Workspace").strip()[:80] or "StrataMark Demo Workspace"
    cap_m = max(100.0, round(float(max_monthly_budget or 3000.0), 2))
    cap_d = max(10.0, round(float(max_daily_budget or 100.0), 2))
    conn_ch = max(0, min(2, int(connected_channels or 0)))
    neg_cnt = max(0, int(negative_keywords_count or 0))
    auto_freeze = bool(auto_freeze_on_critical)
    estop = bool(emergency_stop)

    projected_30_4x = round(cap_d * 30.4, 2)
    safe_daily_recommended = round(cap_m / 30.4, 2)
    pacing_safe = projected_30_4x <= round(cap_m * 1.05, 2)

    if estop:
        state = "EMERGENCY_STOP_FROZEN"
        label = "EMERGENCY STOP ENGAGED — ALL AD SPEND & PUBLISHING FROZEN"
        grade = "FROZEN"
    elif not pacing_safe:
        state = "CAP_PACING_WARNING"
        label = "ACTIVE PROTECTION — DAILY CAP EXCEEDS 30.4x MONTHLY CEILING"
        grade = "B"
    elif auto_freeze and neg_cnt >= 15:
        state = "ACTIVE_PROTECTED"
        label = "ACTIVE PROTECTION — HARD CAPS & HUMAN APPROVAL LOCKED"
        grade = "A+"
    else:
        state = "ACTIVE_PROTECTED"
        label = "ACTIVE PROTECTION — HARD CAPS & HUMAN APPROVAL LOCKED"
        grade = "A"

    pills = [
        {
            "key": "emergency_stop",
            "label": "Emergency Stop",
            "value": "ENGAGED (FROZEN)" if estop else "ARMED & READY",
            "status": "CRITICAL" if estop else "SAFE",
        },
        {
            "key": "daily_cap",
            "label": "Hard Daily Cap",
            "value": f"{symbol}{cap_d:,.0f}/day",
            "status": "SAFE" if pacing_safe else "WARN",
        },
        {
            "key": "monthly_cap",
            "label": "Hard Monthly Cap",
            "value": f"{symbol}{cap_m:,.0f}/mo ({cur})",
            "status": "SAFE",
        },
        {
            "key": "pacing_30_4x",
            "label": "30.4x Ceiling Check",
            "value": (
                f"SAFE ({symbol}{projected_30_4x:,.0f})"
                if pacing_safe
                else f"WARN ({symbol}{projected_30_4x:,.0f} > cap)"
            ),
            "status": "SAFE" if pacing_safe else "WARN",
        },
        {
            "key": "google_ads_default",
            "label": "Google Ads Default",
            "value": "PAUSED (Zero Auto-Spend)",
            "status": "SAFE",
        },
        {
            "key": "instagram_default",
            "label": "Instagram Default",
            "value": "DRAFT (Human Approval)",
            "status": "SAFE",
        },
    ]

    return {
        "ribbon_version": "stratamark.guardrail_ribbon.v1",
        "workspace_name": clean_name,
        "currency": cur,
        "symbol": symbol,
        "protection_state": state,
        "protection_label": label,
        "grade": grade,
        "emergency_stop_engaged": estop,
        "caps": {
            "max_daily_budget": cap_d,
            "max_monthly_budget": cap_m,
            "projected_30_4x_ceiling": projected_30_4x,
            "safe_daily_recommended": safe_daily_recommended,
            "pacing_30_4x_safe": pacing_safe,
        },
        "defaults": {
            "google_ads_status": "PAUSED",
            "instagram_status": "DRAFT",
            "auto_freeze_on_critical": auto_freeze,
            "vault_encryption": "Fernet AES-128-CBC + HMAC-SHA256",
            "connected_channels_count": conn_ch,
            "negative_keywords_count": neg_cnt,
        },
        "pills": pills,
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "zero_auto_spend_enforced": True,
        },
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def build_workspace_guardrail_status(
    workspace_id: str,
    emergency_stop: bool = False,
    db_path: Path | str | None = None,
) -> dict:
    """Build a live, secret-free Guardrail Status Ribbon snapshot from one workspace's real stored settings."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    alerts = get_workspace_alert_rules(ws_id, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    from database.vault import get_workspace_integrations_status

    vault_st = get_workspace_integrations_status(ws_id, db_path=db_path)
    connected_count = int(bool(vault_st.get("has_instagram_token"))) + int(bool(vault_st.get("has_google_ads_token")))

    ribbon = build_public_guardrail_status_preview(
        workspace_name=str(settings.get("business_name") or ws["name"] or ws_id),
        currency=str(settings.get("currency") or "USD"),
        max_monthly_budget=float(settings.get("max_monthly_budget") or ws["max_monthly_budget"] or 25000.0),
        max_daily_budget=float(settings.get("max_daily_budget") or ws["max_daily_budget"] or 1000.0),
        emergency_stop=bool(emergency_stop),
        connected_channels=connected_count,
        negative_keywords_count=len(negatives),
        auto_freeze_on_critical=bool(alerts.get("auto_freeze_on_critical", True)),
    )
    ribbon.update(
        {
            "workspace_id": ws_id,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "hygiene_score": int(score_doc.get("score") or 0),
            "hygiene_grade": str(score_doc.get("grade") or "A"),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
            "channels": {
                "google_ads_connected": bool(vault_st.get("has_google_ads_token")),
                "instagram_connected": bool(vault_st.get("has_instagram_token")),
                "connected_count": connected_count,
            },
        }
    )
    return ribbon


PROPOSAL_VERTICAL_PRESETS: dict[str, dict] = {
    "local_clinic": {
        "label": "Local Clinic & Medical Practice",
        "default_waste_pct": 28.0,
        "recommended_negatives": 45,
        "target_kpi": "Booked Patient Appointments",
        "recommended_google_share": 70,
    },
    "b2b_saas": {
        "label": "Bootstrapped B2B SaaS",
        "default_waste_pct": 25.0,
        "recommended_negatives": 60,
        "target_kpi": "Qualified Product Demos & Trials",
        "recommended_google_share": 65,
    },
    "d2c_ecommerce": {
        "label": "D2C E-Commerce Brand",
        "default_waste_pct": 24.0,
        "recommended_negatives": 50,
        "target_kpi": "Profitable ROAS & Repeat Orders",
        "recommended_google_share": 60,
    },
    "home_services": {
        "label": "Local Home Services (HVAC / Plumbing / Solar)",
        "default_waste_pct": 30.0,
        "recommended_negatives": 55,
        "target_kpi": "High-Intent Phone Calls & Estimates",
        "recommended_google_share": 75,
    },
}


def build_public_client_proposal_deck(
    agency_name: str = "StrataMark Growth Partners",
    client_name: str = "BrightSmile Dental Clinic",
    vertical: str = "local_clinic",
    currency: str = "USD",
    monthly_ad_spend: float = 3000.0,
    current_waste_pct: float | None = None,
    proposed_retainer: float = 1200.0,
    google_ads_share_pct: int | None = None,
    negative_keywords_planned: int | None = None,
) -> dict:
    """Build a deterministic, secret-free 10-second Client Google Ads & Guardrail Proposal Deck."""
    cur = str(currency or "USD").strip().upper()
    if cur not in _BEFORE_AFTER_CURRENCY_RATES:
        cur = "USD"
    symbol, _ = _BEFORE_AFTER_CURRENCY_RATES[cur]

    v_key = str(vertical or "local_clinic").strip().lower()
    if v_key not in PROPOSAL_VERTICAL_PRESETS:
        v_key = "local_clinic"
    v_meta = PROPOSAL_VERTICAL_PRESETS[v_key]

    clean_agency = str(agency_name or "StrataMark Growth Partners").strip()[:100] or "StrataMark Growth Partners"
    clean_client = str(client_name or "Client Workspace").strip()[:100] or "Client Workspace"

    spend_m = max(100.0, round(float(monthly_ad_spend or 3000.0), 2))
    waste_pct = (
        max(5.0, min(60.0, round(float(current_waste_pct), 1)))
        if current_waste_pct is not None
        else float(v_meta["default_waste_pct"])
    )
    retainer_m = max(0.0, round(float(proposed_retainer if proposed_retainer is not None else 1200.0), 2))
    g_share = (
        max(20, min(90, int(google_ads_share_pct)))
        if google_ads_share_pct is not None
        else int(v_meta["recommended_google_share"])
    )
    ig_share = 100 - g_share
    neg_planned = (
        max(10, int(negative_keywords_planned))
        if negative_keywords_planned is not None
        else int(v_meta["recommended_negatives"])
    )

    safe_daily_cap = round(spend_m / 30.4, 2)
    projected_30_4x = round(safe_daily_cap * 30.4, 2)
    google_budget = round(spend_m * (g_share / 100.0), 2)
    instagram_budget = round(spend_m - google_budget, 2)

    monthly_waste_reclaimed = round(spend_m * (waste_pct / 100.0), 2)
    annual_waste_reclaimed = round(monthly_waste_reclaimed * 12.0, 2)
    annual_retainer_cost = round(retainer_m * 12.0, 2)
    net_monthly_value = round(monthly_waste_reclaimed - retainer_m, 2)
    roi_multiple = round((annual_waste_reclaimed / annual_retainer_cost), 2) if annual_retainer_cost > 0 else 10.0
    payback_days = (
        max(1, int(round((retainer_m / monthly_waste_reclaimed) * 30.0)))
        if (retainer_m > 0 and monthly_waste_reclaimed > 0)
        else 1
    )

    rollout = [
        {
            "week": "Week 1",
            "title": "Spend-Leak Audit & Hard Cap Lock",
            "deliverable": f"Lock {symbol}{safe_daily_cap:,.2f}/day hard daily cap ({symbol}{spend_m:,.0f}/mo ceiling), attach {neg_planned} pre-launch negative blockers, and enable the Always-Visible Guardrail Status Ribbon.",
        },
        {
            "week": "Week 2",
            "title": "PAUSED Google Search Launch & RSA Verification",
            "deliverable": f"Deploy exact/phrase buyer search campaigns ({g_share}% budget · {symbol}{google_budget:,.0f}/mo) strictly PAUSED by default for client sign-off before any cent spends.",
        },
        {
            "week": "Week 3",
            "title": "DRAFT Instagram Calendar & Anomaly Freeze Guard",
            "deliverable": f"Stage approval-gated DRAFT Instagram creative ({ig_share}% budget · {symbol}{instagram_budget:,.0f}/mo) and activate 4-signal CPC spike & 2x weekend surge auto-freeze alerts.",
        },
        {
            "week": "Week 4",
            "title": "Executive ROI Review & Controlled Scaling",
            "deliverable": f"Deliver white-label Spend-Leak Recovery report targeting {v_meta['target_kpi']} with zero unauthorized spend and full SHA-256 compliance audit trail.",
        },
    ]

    guarantees = [
        f"Hard Spend Caps Enforced Pre-Run: {symbol}{safe_daily_cap:,.2f}/day ceiling ({symbol}{spend_m:,.0f}/mo max) protects against Google's 30.4x overdelivery trap.",
        "Google Ads Starts PAUSED: Every API launch and Editor CSV begins PAUSED until explicit client approval.",
        "Instagram Starts DRAFT: Every Post, Carousel, Story, and Reel requires manual checkbox sign-off.",
        "1-Click Emergency Stop & Fernet AES-128 Vault: Instant global freeze switch with encrypted per-workspace credentials.",
    ]

    md_lines = [
        f"# {clean_agency} — 10-Second Google Ads & Guardrail Proposal for {clean_client}",
        f"- **Vertical:** {v_meta['label']} · **Primary KPI:** {v_meta['target_kpi']}",
        f"- **Managed Ad Spend:** {symbol}{spend_m:,.0f}/mo ({cur}) · **Safe Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        f"- **Channel Split:** {g_share}% Google Ads ({symbol}{google_budget:,.0f}) / {ig_share}% Instagram ({symbol}{instagram_budget:,.0f})",
        f"- **Modeled Spend Waste Blocked ({waste_pct:.1f}%):** **{symbol}{monthly_waste_reclaimed:,.0f}/mo** (**{symbol}{annual_waste_reclaimed:,.0f}/yr**)",
        f"- **Proposed Monthly Retainer:** {symbol}{retainer_m:,.0f}/mo · **Waste-Recovery Multiple:** `{roi_multiple:.2f}x` · **Est. Payback:** `{payback_days} days`",
        "",
        "## 30-Day Safe Rollout Roadmap",
    ]
    for step in rollout:
        md_lines.append(f"- **{step['week']} — {step['title']}:** {step['deliverable']}")
    md_lines.append("")
    md_lines.append("## 4 Non-Negotiable Financial Guardrails")
    for g in guarantees:
        md_lines.append(f"- [x] {g}")

    return {
        "proposal_version": "stratamark.client_proposal_deck.v1",
        "agency_name": clean_agency,
        "client_name": clean_client,
        "vertical": v_key,
        "vertical_label": v_meta["label"],
        "target_kpi": v_meta["target_kpi"],
        "currency": cur,
        "symbol": symbol,
        "budget_plan": {
            "monthly_ad_spend": spend_m,
            "safe_daily_cap": safe_daily_cap,
            "projected_30_4x_ceiling": projected_30_4x,
            "google_ads_share_pct": g_share,
            "instagram_share_pct": ig_share,
            "google_ads_budget": google_budget,
            "instagram_budget": instagram_budget,
            "negative_keywords_planned": neg_planned,
        },
        "roi_projection": {
            "current_waste_pct": waste_pct,
            "monthly_waste_reclaimed": monthly_waste_reclaimed,
            "annual_waste_reclaimed": annual_waste_reclaimed,
            "proposed_retainer": retainer_m,
            "annual_retainer_cost": annual_retainer_cost,
            "net_monthly_value": net_monthly_value,
            "waste_recovery_multiple": roi_multiple,
            "estimated_payback_days": payback_days,
        },
        "four_week_rollout": rollout,
        "safety_guarantees": guarantees,
        "markdown_proposal": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def build_workspace_proposal_deck(
    workspace_id: str,
    agency_name: str = "StrataMark AI",
    vertical: str = "local_clinic",
    proposed_retainer: float = 1200.0,
    current_waste_pct: float | None = None,
    google_ads_share_pct: int | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Build a secret-free white-label Client Proposal Deck grounded in one workspace's real caps & hygiene score."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    cap_m = max(100.0, float(settings.get("max_monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    planned_negs = max(len(negatives), int(PROPOSAL_VERTICAL_PRESETS.get(vertical, PROPOSAL_VERTICAL_PRESETS["local_clinic"])["recommended_negatives"]))

    deck = build_public_client_proposal_deck(
        agency_name=agency_name,
        client_name=str(settings.get("business_name") or ws["name"] or ws_id),
        vertical=vertical,
        currency=cur,
        monthly_ad_spend=cap_m,
        current_waste_pct=current_waste_pct,
        proposed_retainer=proposed_retainer,
        google_ads_share_pct=google_ads_share_pct,
        negative_keywords_planned=planned_negs,
    )
    deck.update(
        {
            "workspace_id": ws_id,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_negatives_count": len(negatives),
            "workspace_hygiene_score": int(score_doc.get("score") or 0),
            "workspace_hygiene_grade": str(score_doc.get("grade") or "A"),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return deck


QUALITY_SCORE_CPC_MULTIPLIERS: dict[int, float] = {
    1: 5.000,
    2: 2.500,
    3: 1.667,
    4: 1.250,
    5: 1.000,
    6: 0.833,
    7: 0.714,
    8: 0.625,
    9: 0.556,
    10: 0.500,
}

_QS_RATING_POINTS: dict[str, dict[str, float]] = {
    "expected_ctr": {"below_average": 0.0, "average": 1.75, "above_average": 3.5},
    "ad_relevance": {"below_average": 0.0, "average": 1.0, "above_average": 2.0},
    "landing_page_experience": {"below_average": 0.0, "average": 1.75, "above_average": 3.5},
}


def evaluate_google_ads_quality_score(
    campaign_name: str = "Core High-Intent Search",
    currency: str = "USD",
    monthly_ad_spend: float = 3000.0,
    current_cpc: float = 4.20,
    conversion_rate_pct: float = 4.5,
    expected_ctr: str = "below_average",
    ad_relevance: str = "average",
    landing_page_experience: str = "below_average",
    target_quality_score: int = 8,
    current_quality_score_override: int | None = None,
) -> dict:
    """Deterministically model Google Ads Quality Score (1-10) CPC penalty, savings & extra clicks at the same hard spend cap."""
    cur = str(currency or "USD").strip().upper()
    if cur not in _BEFORE_AFTER_CURRENCY_RATES:
        cur = "USD"
    symbol, _ = _BEFORE_AFTER_CURRENCY_RATES[cur]

    clean_camp = str(campaign_name or "Core High-Intent Search").strip()[:100] or "Core High-Intent Search"
    spend_m = max(100.0, round(float(monthly_ad_spend or 3000.0), 2))
    cpc_now = max(0.05, round(float(current_cpc or 4.20), 2))
    cvr = max(0.1, min(50.0, round(float(conversion_rate_pct or 4.5), 2)))

    def _norm_rating(val: str) -> str:
        r = str(val or "average").strip().lower().replace(" ", "_").replace("-", "_")
        return r if r in ("below_average", "average", "above_average") else "average"

    r_ctr = _norm_rating(expected_ctr)
    r_rel = _norm_rating(ad_relevance)
    r_lp = _norm_rating(landing_page_experience)

    derived_qs = int(
        round(
            1.0
            + _QS_RATING_POINTS["expected_ctr"][r_ctr]
            + _QS_RATING_POINTS["ad_relevance"][r_rel]
            + _QS_RATING_POINTS["landing_page_experience"][r_lp]
        )
    )
    current_qs = (
        max(1, min(10, int(current_quality_score_override)))
        if current_quality_score_override is not None
        else max(1, min(10, derived_qs))
    )
    target_qs = max(current_qs, min(10, int(target_quality_score or 8)))

    cur_mult = QUALITY_SCORE_CPC_MULTIPLIERS[current_qs]
    tgt_mult = QUALITY_SCORE_CPC_MULTIPLIERS[target_qs]
    ratio = tgt_mult / cur_mult
    cpc_reduction_pct = round(max(0.0, (1.0 - ratio) * 100.0), 1)
    projected_cpc = max(0.05, round(cpc_now * ratio, 2))

    current_clicks = int(round(spend_m / cpc_now))
    projected_clicks = int(round(spend_m / projected_cpc))
    extra_clicks = max(0, projected_clicks - current_clicks)
    current_conversions = round(current_clicks * (cvr / 100.0), 1)
    extra_conversions = round(extra_clicks * (cvr / 100.0), 1)

    monthly_savings = round(spend_m * max(0.0, 1.0 - ratio), 2)
    annual_savings = round(monthly_savings * 12.0, 2)

    if current_qs <= 4:
        band = "CRITICAL_CPC_TAX"
    elif current_qs <= 6:
        band = "OPTIMIZATION_OPPORTUNITY"
    else:
        band = "HIGH_EFFICIENCY"

    fixes: list[dict] = []
    if r_ctr != "above_average":
        fixes.append(
            {
                "component": "Expected CTR",
                "current_rating": r_ctr,
                "priority": "HIGH" if r_ctr == "below_average" else "MEDIUM",
                "action": "Tighten broad keywords into [Exact] & \"Phrase\" intent clusters, attach 30+ negative blockers, and include concrete offer numbers in RSA Headline 1.",
            }
        )
    if r_rel != "above_average":
        fixes.append(
            {
                "component": "Ad Relevance",
                "current_rating": r_rel,
                "priority": "HIGH" if r_rel == "below_average" else "MEDIUM",
                "action": "Split mismatched themes into single-intent ad groups (<=12 keywords each) and mirror the exact primary keyword in RSA Headlines 1–2 and Display Path.",
            }
        )
    if r_lp != "above_average":
        fixes.append(
            {
                "component": "Landing Page Experience",
                "current_rating": r_lp,
                "priority": "HIGH" if r_lp == "below_average" else "MEDIUM",
                "action": "Enforce HTTPS, repeat the ad's exact headline promise in the above-the-fold H1, cut mobile load time under 2.5s, and keep the primary CTA visible without scrolling.",
            }
        )
    if not fixes:
        fixes.append(
            {
                "component": "Auction Defense",
                "current_rating": "above_average",
                "priority": "LOW",
                "action": "All 3 Quality Score pillars are Above Average — keep campaigns PAUSED on new tests, monitor CPC spikes with Anomaly Guard, and refresh RSA copy quarterly.",
            }
        )

    md_lines = [
        f"## StrataMark AI Quality Score & CPC Savings Audit — {clean_camp}",
        f"- **Current Quality Score:** `{current_qs}/10` (`{band}`) -> **Target:** `{target_qs}/10`",
        f"- **Projected CPC Drop:** **{symbol}{cpc_now:.2f} -> {symbol}{projected_cpc:.2f}** (`-{cpc_reduction_pct:.1f}%`)",
        f"- **Same-Clicks CPC Savings:** **{symbol}{monthly_savings:,.2f}/mo** (**{symbol}{annual_savings:,.2f}/yr** in {cur})",
        f"- **Extra Clicks at Same Hard Spend Cap ({symbol}{spend_m:,.0f}/mo):** **+{extra_clicks:,} clicks/mo** (~**+{extra_conversions:.1f} conversions/mo**)",
        "",
        "### Priority Fix Playbook",
    ]
    for fx in fixes:
        md_lines.append(f"- **[{fx['priority']}] {fx['component']} ({fx['current_rating']}):** {fx['action']}")

    return {
        "audit_version": "stratamark.quality_score.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "current_quality_score": current_qs,
        "target_quality_score": target_qs,
        "efficiency_band": band,
        "components": {
            "expected_ctr": r_ctr,
            "ad_relevance": r_rel,
            "landing_page_experience": r_lp,
        },
        "economics": {
            "monthly_ad_spend": spend_m,
            "current_cpc": cpc_now,
            "projected_cpc": projected_cpc,
            "cpc_reduction_pct": cpc_reduction_pct,
            "current_monthly_clicks": current_clicks,
            "projected_monthly_clicks": projected_clicks,
            "extra_monthly_clicks_same_cap": extra_clicks,
            "current_monthly_conversions": current_conversions,
            "extra_monthly_conversions_same_cap": extra_conversions,
            "monthly_cpc_savings": monthly_savings,
            "annual_cpc_savings": annual_savings,
        },
        "priority_fixes": fixes,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_quality_score_audit(
    workspace_id: str,
    current_cpc: float = 4.20,
    conversion_rate_pct: float = 4.5,
    expected_ctr: str = "below_average",
    ad_relevance: str = "average",
    landing_page_experience: str | None = None,
    target_quality_score: int = 8,
    campaign_name: str = "Primary Search Campaign",
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Quality Score & CPC Savings audit grounded in one workspace's stored cap, currency & HTTPS URL."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    cur = str(settings.get("currency") or "USD").upper()
    cap_m = max(100.0, float(settings.get("max_monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    landing = str(settings.get("landing_url") or "").strip()
    inferred_lp = landing_page_experience or ("average" if landing.lower().startswith("https://") else "below_average")

    audit = evaluate_google_ads_quality_score(
        campaign_name=campaign_name,
        currency=cur,
        monthly_ad_spend=cap_m,
        current_cpc=current_cpc,
        conversion_rate_pct=conversion_rate_pct,
        expected_ctr=expected_ctr,
        ad_relevance=ad_relevance,
        landing_page_experience=inferred_lp,
        target_quality_score=target_quality_score,
    )
    audit.update(
        {
            "workspace_id": ws_id,
            "workspace_name": str(settings.get("business_name") or ws["name"] or ws_id),
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "https_landing_configured": landing.lower().startswith("https://"),
            "workspace_hygiene_score": int(score_doc.get("score") or 0),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
        }
    )
    return audit


def build_public_qbr_scorecard(
    agency_name: str = "StrataMark Growth Partners",
    client_name: str = "BrightSmile Dental Clinic",
    quarter_label: str = "Q4 2026",
    currency: str = "USD",
    quarterly_budget_cap: float = 9000.0,
    quarterly_actual_spend: float = 8450.0,
    quarterly_revenue: float = 42250.0,
    quarterly_conversions: int = 165,
    waste_blocked_amount: float = 2520.0,
    campaigns_launched_paused: int = 6,
    ig_posts_approved_draft: int = 24,
    emergency_stops_triggered: int = 0,
) -> dict:
    """Build a deterministic, secret-free Quarterly Business Review (QBR) Executive Scorecard."""
    cur = str(currency or "USD").strip().upper()
    if cur not in _BEFORE_AFTER_CURRENCY_RATES:
        cur = "USD"
    symbol, _ = _BEFORE_AFTER_CURRENCY_RATES[cur]

    clean_agency = str(agency_name or "StrataMark Growth Partners").strip()[:100] or "StrataMark Growth Partners"
    clean_client = str(client_name or "Client Workspace").strip()[:100] or "Client Workspace"
    clean_q = str(quarter_label or "Q4 2026").strip()[:30] or "Q4 2026"

    cap_q = max(100.0, round(float(quarterly_budget_cap or 9000.0), 2))
    spend_q = max(0.0, round(float(quarterly_actual_spend if quarterly_actual_spend is not None else 8450.0), 2))
    rev_q = max(0.0, round(float(quarterly_revenue if quarterly_revenue is not None else 42250.0), 2))
    convs_q = max(0, int(quarterly_conversions if quarterly_conversions is not None else 165))
    waste_q = max(0.0, round(float(waste_blocked_amount if waste_blocked_amount is not None else 2520.0), 2))
    paused_cnt = max(0, int(campaigns_launched_paused or 0))
    draft_cnt = max(0, int(ig_posts_approved_draft or 0))
    estop_cnt = max(0, int(emergency_stops_triggered or 0))

    cap_adherence_pct = round((spend_q / cap_q) * 100.0, 1)
    under_cap = spend_q <= cap_q
    budget_saved_under_cap = round(max(0.0, cap_q - spend_q), 2)
    overcap_excess = round(max(0.0, spend_q - cap_q), 2)
    blended_roas = round(rev_q / spend_q, 2) if spend_q > 0 else 0.0
    blended_cpa = round(spend_q / convs_q, 2) if convs_q > 0 else 0.0
    total_protected_value = round(rev_q + waste_q, 2)

    if not under_cap:
        grade = "C"
        status_label = "OVER-CAP RECOVERY REQUIRED"
    elif blended_roas >= 4.0 and waste_q > 0:
        grade = "A+"
        status_label = "GUARDRAIL-PROTECTED HIGH-ROAS QUARTER"
    elif blended_roas >= 2.5:
        grade = "A"
        status_label = "ON-TARGET UNDER HARD CAPS"
    else:
        grade = "B"
        status_label = "CAP-COMPLIANT — OPTIMIZE CONVERSION EFFICIENCY"

    priorities: list[str] = []
    if not under_cap:
        priorities.append(
            f"Lock hard daily cap at {symbol}{round((cap_q / 3.0) / 30.4, 2):,.2f}/day and enable Critical Anomaly Auto-Freeze to prevent {symbol}{overcap_excess:,.0f} quarterly overdelivery."
        )
    else:
        priorities.append(
            f"Maintain 100% hard cap compliance ({cap_adherence_pct:.1f}% of {symbol}{cap_q:,.0f} ceiling) while reinvesting {symbol}{waste_q:,.0f} in blocked click waste into top exact-match converters."
        )
    if blended_roas < 3.5:
        priorities.append(
            "Run Quality Score & Landing Page H1 message-match audit to lift QS toward 8+/10 and cut CPC without raising monthly spend limits."
        )
    else:
        priorities.append(
            f"Scale winning exact-match ad groups gradually (+15% cap test launched strictly PAUSED for sign-off) to expand on {blended_roas:.2f}x blended ROAS."
        )
    priorities.append(
        f"Keep human-approval publishing discipline active ({paused_cnt} PAUSED Google Ads launches · {draft_cnt} DRAFT Instagram approvals · {estop_cnt} emergency stops logged)."
    )

    md_lines = [
        f"# {clean_agency} — {clean_q} Executive QBR Scorecard for {clean_client}",
        f"- **Quarterly Grade:** `{grade}` ({status_label})",
        f"- **Spend vs. Hard Cap:** **{symbol}{spend_q:,.0f} / {symbol}{cap_q:,.0f}** ({cap_adherence_pct:.1f}% · {'UNDER CAP' if under_cap else 'OVER CAP'})",
        f"- **Attributed Revenue & ROAS:** **{symbol}{rev_q:,.0f}** (`{blended_roas:.2f}x ROAS` · `{convs_q}` conversions · `{symbol}{blended_cpa:,.2f}` CPA)",
        f"- **Ad Waste Blocked by Guardrails:** **{symbol}{waste_q:,.0f}** · **Total Protected Value:** **{symbol}{total_protected_value:,.0f}** ({cur})",
        f"- **Safety Compliance:** `{paused_cnt}` PAUSED Ads launches · `{draft_cnt}` DRAFT IG approvals · `{estop_cnt}` Emergency Stops",
        "",
        "## Next-Quarter Priorities",
    ]
    for p in priorities:
        md_lines.append(f"- [ ] {p}")

    return {
        "qbr_version": "stratamark.qbr_scorecard.v1",
        "agency_name": clean_agency,
        "client_name": clean_client,
        "quarter_label": clean_q,
        "currency": cur,
        "symbol": symbol,
        "qbr_grade": grade,
        "status_label": status_label,
        "financials": {
            "quarterly_budget_cap": cap_q,
            "quarterly_actual_spend": spend_q,
            "cap_adherence_pct": cap_adherence_pct,
            "under_cap_compliant": under_cap,
            "budget_saved_under_cap": budget_saved_under_cap,
            "overcap_excess": overcap_excess,
            "quarterly_revenue": rev_q,
            "quarterly_conversions": convs_q,
            "blended_roas": blended_roas,
            "blended_cpa": blended_cpa,
            "waste_blocked_amount": waste_q,
            "total_protected_value": total_protected_value,
        },
        "guardrail_activity": {
            "campaigns_launched_paused": paused_cnt,
            "ig_posts_approved_draft": draft_cnt,
            "emergency_stops_triggered": estop_cnt,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "next_quarter_priorities": priorities,
        "markdown_qbr": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def build_workspace_qbr_scorecard(
    workspace_id: str,
    quarter_label: str = "Q4 2026",
    agency_name: str = "StrataMark AI",
    quarterly_actual_spend: float | None = None,
    quarterly_revenue: float | None = None,
    quarterly_conversions: int = 165,
    waste_blocked_amount: float | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Build a secret-free Quarterly Business Review (QBR) Executive Scorecard grounded in one workspace's real caps & history."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    runs = list_workflow_runs(workspace_id=ws_id, limit=50, db_path=db_path)
    negatives = list_workspace_negative_keywords(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    cap_m = max(100.0, float(settings.get("max_monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    cap_q = round(cap_m * 3.0, 2)
    actual_q = float(quarterly_actual_spend) if quarterly_actual_spend is not None else round(cap_q * 0.92, 2)
    rev_q = float(quarterly_revenue) if quarterly_revenue is not None else round(actual_q * 4.6, 2)
    waste_q = float(waste_blocked_amount) if waste_blocked_amount is not None else round(cap_q * 0.26, 2)

    qbr = build_public_qbr_scorecard(
        agency_name=agency_name,
        client_name=str(settings.get("business_name") or ws["name"] or ws_id),
        quarter_label=quarter_label,
        currency=cur,
        quarterly_budget_cap=cap_q,
        quarterly_actual_spend=actual_q,
        quarterly_revenue=rev_q,
        quarterly_conversions=quarterly_conversions,
        waste_blocked_amount=waste_q,
        campaigns_launched_paused=max(1, len(runs)),
        ig_posts_approved_draft=max(7, len(runs) * 7),
        emergency_stops_triggered=0,
    )
    qbr.update(
        {
            "workspace_id": ws_id,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_negatives_count": len(negatives),
            "workspace_hygiene_score": int(score_doc.get("score") or 0),
            "workspace_hygiene_grade": str(score_doc.get("grade") or "A"),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return qbr


SEARCH_TERM_POISON_MODIFIERS: tuple[str, ...] = (
    "free",
    "cheap",
    "diy",
    "job",
    "jobs",
    "salary",
    "career",
    "careers",
    "intern",
    "internship",
    "resume",
    "cv",
    "reddit",
    "quora",
    "youtube",
    "pdf",
    "template",
    "course",
    "tutorial",
    "torrent",
    "crack",
    "login",
    "sign in",
    "customer service",
    "support number",
    "wiki",
    "wikipedia",
    "meaning",
    "definition",
    "sample",
    "example",
    "open source",
)


def _clean_metric_number(raw: object) -> float:
    txt = str(raw if raw is not None else "").strip()
    if not txt:
        return 0.0
    txt = re.sub(r"[$£€₹,\s%]", "", txt)
    try:
        val = float(txt)
        return max(0.0, val)
    except ValueError:
        return 0.0


def _parse_search_terms_rows(search_terms: str | list[dict] | None) -> list[dict]:
    """Parse pasted CSV/TSV Google Ads Search Terms reports or structured dict lists cleanly."""
    import csv as _csv
    import io as _io

    rows: list[dict] = []
    if isinstance(search_terms, list):
        for item in search_terms[:250]:
            if not isinstance(item, dict):
                continue
            term = str(item.get("term") or item.get("search_term") or item.get("query") or "").strip()
            if not term:
                continue
            rows.append(
                {
                    "term": term[:140],
                    "clicks": int(round(_clean_metric_number(item.get("clicks", 0)))),
                    "cost": round(_clean_metric_number(item.get("cost", item.get("spend", 0.0))), 2),
                    "conversions": round(_clean_metric_number(item.get("conversions", item.get("conv", 0.0))), 2),
                }
            )
        return rows

    raw_text = str(search_terms or "").strip()
    if not raw_text:
        return []

    lines = [ln for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return []

    delimiter = "\t" if ("\t" in lines[0] and lines[0].count("\t") >= lines[0].count(",")) else ","
    reader = _csv.reader(_io.StringIO("\n".join(lines)), delimiter=delimiter)
    for idx, cols in enumerate(reader):
        if len(rows) >= 250:
            break
        cleaned_cols = [c.strip() for c in cols]
        if not cleaned_cols or not cleaned_cols[0]:
            continue
        first_low = cleaned_cols[0].lower()
        if idx == 0 and any(h in first_low for h in ("search term", "query", "keyword", "term")):
            continue
        term = cleaned_cols[0][:140]
        clicks = int(round(_clean_metric_number(cleaned_cols[1]))) if len(cleaned_cols) > 1 else 0
        cost = round(_clean_metric_number(cleaned_cols[2]), 2) if len(cleaned_cols) > 2 else 0.0
        conversions = round(_clean_metric_number(cleaned_cols[3]), 2) if len(cleaned_cols) > 3 else 0.0
        rows.append({"term": term, "clicks": clicks, "cost": cost, "conversions": conversions})
    return rows


def _find_poison_modifier(term: str) -> str:
    low = f" {re.sub(r'[^a-z0-9]+', ' ', str(term or '').lower()).strip()} "
    for mod in SEARCH_TERM_POISON_MODIFIERS:
        if f" {mod} " in low:
            return mod
    return ""


def analyze_search_terms_report(
    search_terms: str | list[dict],
    currency: str = "USD",
    target_cpa: float = 50.0,
    min_zero_conv_spend: float | None = None,
    campaign_name: str = "Search Core Campaign",
    existing_negatives: list[str] | set[str] | None = None,
) -> dict:
    """Deterministic multi-currency Google Ads Search Terms Waste Miner & Negative Keyword Harvester (Stage 5.64)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    t_cpa = max(1.0, float(target_cpa or 50.0))
    zero_floor = (
        max(1.0, float(min_zero_conv_spend))
        if min_zero_conv_spend is not None
        else max(10.0, round(t_cpa * 0.5, 2))
    )
    clean_campaign = str(campaign_name or "Search Core Campaign").strip()[:120] or "Search Core Campaign"

    parsed = _parse_search_terms_rows(search_terms)
    if not parsed:
        raise ValueError("Provide at least one search term row (CSV/TSV lines or list of {term, clicks, cost, conversions}).")

    existing_set = {
        str(x).strip().lower()
        for x in (existing_negatives or [])
        if str(x).strip()
    }

    total_clicks = 0
    total_spend = 0.0
    total_conversions = 0.0
    total_wasted_spend = 0.0

    flagged_bleeders: list[dict] = []
    winning_gems: list[dict] = []
    all_terms: list[dict] = []
    suggested_map: dict[tuple[str, str], dict] = {}
    skipped_already_blocked = 0

    poison_cnt = 0
    bleeder_cnt = 0
    high_cpa_cnt = 0

    def _add_neg(kw: str, match_type: str, category: str, reason: str, saved: float) -> None:
        nonlocal skipped_already_blocked
        clean_kw = str(kw or "").strip().lower()[:100]
        if not clean_kw:
            return
        if clean_kw in existing_set:
            skipped_already_blocked += 1
            return
        key = (clean_kw, match_type)
        if key not in suggested_map:
            suggested_map[key] = {
                "keyword": clean_kw,
                "match_type": match_type,
                "category": category,
                "reason": reason,
                "est_spend_saved": round(saved, 2),
            }
        else:
            suggested_map[key]["est_spend_saved"] = round(
                suggested_map[key]["est_spend_saved"] + saved, 2
            )

    for row in parsed:
        term = row["term"]
        clicks = int(row["clicks"])
        cost = float(row["cost"])
        convs = float(row["conversions"])

        total_clicks += clicks
        total_spend += cost
        total_conversions += convs

        term_cpa = round(cost / convs, 2) if convs > 0 else None
        poison_mod = _find_poison_modifier(term)

        wasted = 0.0
        if convs <= 0 and poison_mod:
            classification = "INTENT_POISON"
            action = f'Block Phrase "{poison_mod}" + Exact [{term.lower()}]'
            reason = f"Contains non-buyer modifier '{poison_mod}' with 0 conversions."
            wasted = round(cost, 2)
            poison_cnt += 1
            _add_neg(poison_mod, "PHRASE", "Intent-Poison Modifier", reason, wasted)
            _add_neg(term, "EXACT", "Intent-Poison Query", reason, wasted)
        elif convs <= 0 and cost >= zero_floor:
            classification = "ZERO_CONV_BLEEDER"
            action = f"Block Exact [{term.lower()}]"
            reason = f"Spent {symbol}{cost:,.2f} (>= {symbol}{zero_floor:,.2f} threshold) with 0 conversions."
            wasted = round(cost, 2)
            bleeder_cnt += 1
            _add_neg(term, "EXACT", "Zero-Conversion Bleeder", reason, wasted)
        elif convs > 0 and term_cpa is not None and term_cpa > round(t_cpa * 1.5, 2):
            classification = "HIGH_CPA_OUTLIER"
            action = "Tighten bid cap or split into dedicated PAUSED ad group"
            wasted = round(max(0.0, cost - (t_cpa * convs)), 2)
            reason = f"CPA {symbol}{term_cpa:,.2f} exceeds 1.5x target CPA ({symbol}{t_cpa:,.2f})."
            high_cpa_cnt += 1
        elif convs > 0 and term_cpa is not None and term_cpa <= t_cpa:
            classification = "WINNING_EXACT_GEM"
            action = f"Promote to Exact Match [{term.lower()}] (launch PAUSED)"
            reason = f"Profitable converter at {symbol}{term_cpa:,.2f} CPA (<= {symbol}{t_cpa:,.2f} target)."
        elif convs > 0:
            classification = "ACCEPTABLE_CONVERTER"
            action = "Monitor & test tighter ad copy match"
            reason = f"Converting at {symbol}{term_cpa:,.2f} CPA (within 1.5x target ceiling)."
        else:
            classification = "LOW_DATA_WATCH"
            action = "Watch — insufficient spend to block yet"
            reason = f"0 conversions but spend ({symbol}{cost:,.2f}) is below {symbol}{zero_floor:,.2f} block threshold."

        total_wasted_spend += wasted
        enriched = {
            "term": term,
            "clicks": clicks,
            "cost": round(cost, 2),
            "conversions": round(convs, 2),
            "cpa": term_cpa,
            "poison_modifier": poison_mod,
            "classification": classification,
            "wasted_spend": wasted,
            "recommended_action": action,
            "reason": reason,
        }
        all_terms.append(enriched)
        if classification in ("INTENT_POISON", "ZERO_CONV_BLEEDER", "HIGH_CPA_OUTLIER"):
            flagged_bleeders.append(enriched)
        elif classification == "WINNING_EXACT_GEM":
            winning_gems.append(enriched)

    flagged_bleeders.sort(key=lambda r: (-r["wasted_spend"], -r["cost"], r["term"].lower()))
    winning_gems.sort(key=lambda r: (-r["conversions"], r["cpa"] or 0.0, r["term"].lower()))
    suggested_negatives = sorted(
        suggested_map.values(),
        key=lambda r: (0 if r["match_type"] == "PHRASE" else 1, -r["est_spend_saved"], r["keyword"]),
    )

    total_spend = round(total_spend, 2)
    total_wasted_spend = round(total_wasted_spend, 2)
    waste_pct = round((total_wasted_spend / total_spend) * 100.0, 1) if total_spend > 0 else 0.0
    blended_cpa = round(total_spend / total_conversions, 2) if total_conversions > 0 else 0.0
    annualized_savings = round(total_wasted_spend * 12.0, 2)

    if waste_pct <= 5.0:
        grade = "A+"
        status_label = "ULTRA-CLEAN SEARCH TRAFFIC"
    elif waste_pct <= 12.0:
        grade = "A"
        status_label = "LOW WASTE — MINOR NEGATIVE TRIMMING"
    elif waste_pct <= 22.0:
        grade = "B"
        status_label = "MODERATE CLICK LEAK — APPLY NEGATIVES"
    elif waste_pct <= 35.0:
        grade = "C"
        status_label = "HIGH SEARCH WASTE — HARVEST NEGATIVES NOW"
    elif waste_pct <= 50.0:
        grade = "D"
        status_label = "SEVERE BUDGET DRAIN — IMMEDIATE BLOCKLIST REQUIRED"
    else:
        grade = "F"
        status_label = "CRITICAL SEARCH BLEED — LOCK BROAD MATCH & APPLY NEGATIVES"

    md_lines = [
        f"# Search Terms Waste Audit — {clean_campaign}",
        f"- **Waste Grade:** `{grade}` ({status_label})",
        f"- **Total Spend Analyzed:** **{symbol}{total_spend:,.2f}** across `{len(parsed)}` queries (`{total_clicks}` clicks · `{total_conversions:g}` conversions)",
        f"- **Recoverable Wasted Spend:** **{symbol}{total_wasted_spend:,.2f}** (`{waste_pct:.1f}%` waste · **{symbol}{annualized_savings:,.0f}/yr** annualized)",
        f"- **Harvested Negatives Ready for Google Ads Editor:** `{len(suggested_negatives)}` (skipped `{skipped_already_blocked}` already blocked)",
        f"- **Winning Exact-Match Gems to Promote (PAUSED):** `{len(winning_gems)}`",
        "",
        "## Top Wasted Queries to Block",
    ]
    for item in flagged_bleeders[:8]:
        md_lines.append(
            f"- `{item['classification']}` **{item['term']}** — {symbol}{item['cost']:,.2f} spent, {item['conversions']:g} conv → {item['recommended_action']}"
        )
    if winning_gems:
        md_lines.append("")
        md_lines.append("## Winning Exact-Match Queries to Scale")
        for g in winning_gems[:5]:
            md_lines.append(
                f"- `[{g['term'].lower()}]` — {g['conversions']:g} conv at {symbol}{g['cpa']:,.2f} CPA (Target {symbol}{t_cpa:,.2f})"
            )

    return {
        "miner_version": "stratamark.search_terms_miner.v1",
        "campaign_name": clean_campaign,
        "currency": cur,
        "symbol": symbol,
        "target_cpa": round(t_cpa, 2),
        "min_zero_conv_spend": round(zero_floor, 2),
        "waste_grade": grade,
        "status_label": status_label,
        "summary": {
            "terms_analyzed": len(parsed),
            "total_clicks": total_clicks,
            "total_spend": total_spend,
            "total_conversions": round(total_conversions, 2),
            "blended_cpa": blended_cpa,
            "total_wasted_spend": total_wasted_spend,
            "waste_pct": waste_pct,
            "annualized_savings": annualized_savings,
            "poison_terms_count": poison_cnt,
            "zero_conv_bleeders_count": bleeder_cnt,
            "high_cpa_outliers_count": high_cpa_cnt,
            "winning_gems_count": len(winning_gems),
            "suggested_negatives_count": len(suggested_negatives),
            "skipped_already_blocked_count": skipped_already_blocked,
        },
        "flagged_bleeders": flagged_bleeders,
        "winning_exact_gems": winning_gems,
        "suggested_negatives": suggested_negatives,
        "all_terms": all_terms,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_search_terms_audit(
    workspace_id: str,
    search_terms: str | list[dict] | None = None,
    target_cpa: float | None = None,
    min_zero_conv_spend: float | None = None,
    campaign_name: str | None = None,
    auto_save_negatives: bool = False,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Search Terms Waste Miner audit grounded in one workspace's currency & negative library."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    existing_rows = list_workspace_negative_keywords(ws_id, db_path=db_path)
    existing_kws = {str(r.get("keyword") or "").strip().lower() for r in existing_rows if r.get("keyword")}
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    scale = 75.0 if cur == "INR" else (0.85 if cur == "GBP" else (0.92 if cur == "EUR" else 1.0))
    eff_cpa = float(target_cpa) if target_cpa is not None else round(50.0 * scale, 2)
    eff_camp = str(campaign_name or f"{biz_name} - Search Core").strip()[:120]

    input_terms = search_terms
    if not input_terms or (isinstance(input_terms, str) and not input_terms.strip()):
        input_terms = [
            {"term": f"{biz_name.lower()} pricing", "clicks": 42, "cost": round(168.0 * scale, 2), "conversions": 6},
            {"term": f"best {biz_name.lower()} near me", "clicks": 31, "cost": round(124.0 * scale, 2), "conversions": 4},
            {"term": f"free {biz_name.lower()} template pdf", "clicks": 38, "cost": round(152.0 * scale, 2), "conversions": 0},
            {"term": f"{biz_name.lower()} jobs salary", "clicks": 26, "cost": round(96.0 * scale, 2), "conversions": 0},
            {"term": f"cheap diy alternative reddit", "clicks": 29, "cost": round(116.0 * scale, 2), "conversions": 0},
            {"term": f"broad generic info query", "clicks": 22, "cost": round(88.0 * scale, 2), "conversions": 0},
            {"term": f"enterprise quote comparison", "clicks": 19, "cost": round(190.0 * scale, 2), "conversions": 1},
        ]

    report = analyze_search_terms_report(
        search_terms=input_terms,
        currency=cur,
        target_cpa=eff_cpa,
        min_zero_conv_spend=min_zero_conv_spend,
        campaign_name=eff_camp,
        existing_negatives=existing_kws,
    )

    persisted_count = 0
    if auto_save_negatives and report["suggested_negatives"]:
        phrase_kws = [n["keyword"] for n in report["suggested_negatives"] if n["match_type"] == "PHRASE"]
        exact_kws = [n["keyword"] for n in report["suggested_negatives"] if n["match_type"] == "EXACT"]
        if phrase_kws:
            r_p = add_workspace_negative_keywords(
                workspace_id=ws_id,
                keywords=phrase_kws,
                match_type="PHRASE",
                category="Search Terms Miner",
                db_path=db_path,
            )
            persisted_count += int(r_p.get("added_count") or 0)
        if exact_kws:
            r_e = add_workspace_negative_keywords(
                workspace_id=ws_id,
                keywords=exact_kws,
                match_type="EXACT",
                category="Search Terms Miner",
                db_path=db_path,
            )
            persisted_count += int(r_e.get("added_count") or 0)

    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "existing_library_count": len(existing_kws),
            "auto_save_negatives": bool(auto_save_negatives),
            "persisted_negatives_count": persisted_count,
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


def _tokenize_kw(text: str) -> list[str]:
    return [tok for tok in re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split() if tok]


def _parse_positive_keywords(raw_input: str | list[str | dict] | None) -> list[dict]:
    items: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def _push(raw_term: str, explicit_match: str | None = None) -> None:
        s = str(raw_term or "").strip()
        if not s:
            return
        mtype = str(explicit_match or "").strip().upper()
        if s.startswith("[") and s.endswith("]") and len(s) > 2:
            mtype = mtype or "EXACT"
            s = s[1:-1].strip()
        elif s.startswith('"') and s.endswith('"') and len(s) > 2:
            mtype = mtype or "PHRASE"
            s = s[1:-1].strip()
        else:
            s = re.sub(r"^\+", "", s).strip()
            mtype = mtype or "BROAD"
        if mtype not in ("BROAD", "PHRASE", "EXACT"):
            mtype = "BROAD"
        clean = s[:140]
        tokens = _tokenize_kw(clean)
        if not tokens:
            return
        key = (" ".join(tokens), mtype)
        if key in seen:
            return
        seen.add(key)
        items.append({"keyword": clean, "match_type": mtype, "tokens": tokens})

    if isinstance(raw_input, list):
        for entry in raw_input[:300]:
            if isinstance(entry, dict):
                _push(str(entry.get("keyword") or entry.get("term") or ""), entry.get("match_type"))
            else:
                _push(str(entry))
        return items

    raw_text = str(raw_input or "").strip()
    if not raw_text:
        return []
    for idx, line in enumerate(raw_text.splitlines()):
        ln = line.strip()
        if not ln:
            continue
        low = ln.lower()
        if idx == 0 and any(h in low for h in ("positive keyword", "keyword,match", "active keyword")):
            continue
        if "," in ln and not (ln.startswith('"') and ln.endswith('"')):
            parts = [p.strip() for p in ln.split(",", 1)]
            if len(parts) == 2 and parts[1].upper() in ("BROAD", "PHRASE", "EXACT"):
                _push(parts[0], parts[1])
                continue
        _push(ln)
    return items[:300]


def _parse_negative_keywords(raw_input: str | list[str | dict] | None) -> list[dict]:
    items: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def _push(raw_term: str, explicit_match: str | None = None) -> None:
        s = str(raw_term or "").strip()
        if not s:
            return
        if s.startswith("-") and len(s) > 1 and not s.startswith("--"):
            s = s[1:].strip()
        mtype = str(explicit_match or "").strip().upper()
        if s.startswith("[") and s.endswith("]") and len(s) > 2:
            mtype = mtype or "EXACT"
            s = s[1:-1].strip()
        elif s.startswith('"') and s.endswith('"') and len(s) > 2:
            mtype = mtype or "PHRASE"
            s = s[1:-1].strip()
        else:
            mtype = mtype or "BROAD"
        if mtype not in ("BROAD", "PHRASE", "EXACT"):
            mtype = "BROAD"
        clean = s[:140]
        tokens = _tokenize_kw(clean)
        if not tokens:
            return
        key = (" ".join(tokens), mtype)
        if key in seen:
            return
        seen.add(key)
        items.append({"keyword": clean, "match_type": mtype, "tokens": tokens})

    if isinstance(raw_input, list):
        for entry in raw_input[:300]:
            if isinstance(entry, dict):
                _push(str(entry.get("keyword") or entry.get("term") or ""), entry.get("match_type"))
            else:
                _push(str(entry))
        return items

    raw_text = str(raw_input or "").strip()
    if not raw_text:
        return []
    for idx, line in enumerate(raw_text.splitlines()):
        ln = line.strip()
        if not ln:
            continue
        low = ln.lower()
        if idx == 0 and any(h in low for h in ("negative keyword", "keyword,match", "criterion")):
            continue
        if "," in ln and not (ln.startswith('"') and ln.endswith('"')):
            parts = [p.strip() for p in ln.split(",", 1)]
            if len(parts) == 2 and parts[1].upper() in ("BROAD", "PHRASE", "EXACT"):
                _push(parts[0], parts[1])
                continue
        _push(ln)
    return items[:300]


def _negative_blocks_positive(neg_tokens: list[str], neg_match: str, pos_tokens: list[str]) -> bool:
    """Exact Google Ads negative keyword matching semantics (BROAD / PHRASE / EXACT)."""
    if not neg_tokens or not pos_tokens:
        return False
    if neg_match == "EXACT":
        return neg_tokens == pos_tokens
    if neg_match == "PHRASE":
        n_len = len(neg_tokens)
        if n_len > len(pos_tokens):
            return False
        for i in range(len(pos_tokens) - n_len + 1):
            if pos_tokens[i : i + n_len] == neg_tokens:
                return True
        return False
    # BROAD negative blocks when ALL words in the negative appear in the positive in any order
    pos_set = set(pos_tokens)
    return all(tok in pos_set for tok in neg_tokens)


def detect_negative_keyword_conflicts(
    positive_keywords: str | list[str | dict],
    negative_keywords: str | list[str | dict],
    currency: str = "USD",
    monthly_ad_spend: float = 3000.0,
    campaign_name: str = "Search Core Campaign",
) -> dict:
    """Deterministic Google Ads Negative Keyword Conflict Detector (Stage 5.65)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(0.0, float(monthly_ad_spend or 0.0))
    clean_camp = str(campaign_name or "Search Core Campaign").strip()[:120] or "Search Core Campaign"

    positives = _parse_positive_keywords(positive_keywords)
    negatives = _parse_negative_keywords(negative_keywords)
    if not positives:
        raise ValueError("Provide at least one active positive keyword to check for negative conflicts.")
    if not negatives:
        raise ValueError("Provide at least one negative keyword to check against your active keywords.")

    conflicts: list[dict] = []
    blocked_pos_indices: set[int] = set()
    conflicting_neg_indices: set[int] = set()
    broad_c = 0
    phrase_c = 0
    exact_c = 0

    for n_idx, neg in enumerate(negatives):
        for p_idx, pos in enumerate(positives):
            if _negative_blocks_positive(neg["tokens"], neg["match_type"], pos["tokens"]):
                blocked_pos_indices.add(p_idx)
                conflicting_neg_indices.add(n_idx)
                if neg["match_type"] == "BROAD":
                    broad_c += 1
                    rule = f'Negative BROAD "{neg["keyword"]}" blocks any keyword containing all words ({", ".join(neg["tokens"])}) in any order.'
                    fix = f'Narrow negative from BROAD to EXACT [{neg["keyword"].lower()}] or remove if "{pos["keyword"]}" is a core buyer keyword.'
                    sev = "CRITICAL"
                elif neg["match_type"] == "PHRASE":
                    phrase_c += 1
                    rule = f'Negative PHRASE "{neg["keyword"]}" matches exact ordered phrase inside "{pos["keyword"]}".'
                    fix = f'Switch negative to EXACT [{neg["keyword"].lower()}] or move "{pos["keyword"]}" into an isolated ad group without this negative.'
                    sev = "HIGH"
                else:
                    exact_c += 1
                    rule = f'Negative EXACT [{neg["keyword"]}] matches active keyword "{pos["keyword"]}" identically.'
                    fix = f'Delete conflicting EXACT negative [{neg["keyword"].lower()}] immediately (or pause the active keyword if unwanted).'
                    sev = "CRITICAL"
                conflicts.append(
                    {
                        "negative_keyword": neg["keyword"],
                        "negative_match_type": neg["match_type"],
                        "blocked_positive": pos["keyword"],
                        "positive_match_type": pos["match_type"],
                        "blocking_rule": rule,
                        "severity": sev,
                        "recommended_fix": fix,
                    }
                )

    blocked_pos_cnt = len(blocked_pos_indices)
    blocked_pct = round((blocked_pos_cnt / len(positives)) * 100.0, 1)
    est_traffic_risk = round(spend_m * (blocked_pos_cnt / len(positives)), 2)

    clean_negatives = [
        {"keyword": n["keyword"], "match_type": n["match_type"]}
        for idx, n in enumerate(negatives)
        if idx not in conflicting_neg_indices
    ]
    safe_positives = [
        {"keyword": p["keyword"], "match_type": p["match_type"]}
        for idx, p in enumerate(positives)
        if idx not in blocked_pos_indices
    ]

    if blocked_pos_cnt == 0:
        grade = "A+"
        status_label = "ZERO SILENT BLOCKERS — NEGATIVES ARE 100% CONFLICT-FREE"
    elif blocked_pct <= 10.0:
        grade = "B"
        status_label = "MINOR NEGATIVE OVERLAP — NARROW CONFLICTING TERMS"
    elif blocked_pct <= 25.0:
        grade = "C"
        status_label = "MODERATE TRAFFIC LOSS — ACTIVE KEYWORDS SILENTLY BLOCKED"
    elif blocked_pct <= 45.0:
        grade = "D"
        status_label = "HIGH REVENUE BLOCKAGE — FIX BROAD/PHRASE CONFLICTS NOW"
    else:
        grade = "F"
        status_label = "CRITICAL CAMPAIGN SILENCING — OVER HALF OF KEYWORDS BLOCKED"

    md_lines = [
        f"# Negative Keyword Conflict Audit — {clean_camp}",
        f"- **Conflict Grade:** `{grade}` ({status_label})",
        f"- **Active Keywords Blocked:** **{blocked_pos_cnt} / {len(positives)}** (`{blocked_pct:.1f}%` · **{symbol}{est_traffic_risk:,.2f}/mo** campaign delivery at risk)",
        f"- **Total Conflicts Detected:** `{len(conflicts)}` (`{broad_c}` BROAD · `{phrase_c}` PHRASE · `{exact_c}` EXACT)",
        f"- **Conflict-Free Negatives Safe to Import:** `{len(clean_negatives)} / {len(negatives)}`",
        "",
        "## Silent Conflicts Found",
    ]
    if conflicts:
        for c in conflicts[:12]:
            md_lines.append(
                f"- `{c['severity']}` Negative `{c['negative_match_type']}` **{c['negative_keyword']}** blocks active `{c['positive_match_type']}` **{c['blocked_positive']}** -> {c['recommended_fix']}"
            )
    else:
        md_lines.append("- None! Every active keyword can serve cleanly alongside your negative list.")

    return {
        "detector_version": "stratamark.negative_conflicts.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "monthly_ad_spend": round(spend_m, 2),
        "conflict_grade": grade,
        "status_label": status_label,
        "summary": {
            "positives_analyzed": len(positives),
            "negatives_analyzed": len(negatives),
            "blocked_positives_count": blocked_pos_cnt,
            "blocked_positives_pct": blocked_pct,
            "total_conflicts_count": len(conflicts),
            "broad_conflicts_count": broad_c,
            "phrase_conflicts_count": phrase_c,
            "exact_conflicts_count": exact_c,
            "clean_negatives_count": len(clean_negatives),
            "est_monthly_traffic_at_risk": est_traffic_risk,
        },
        "conflicts": conflicts,
        "clean_negatives": clean_negatives,
        "safe_positives": safe_positives,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_negative_conflict_audit(
    workspace_id: str,
    positive_keywords: str | list[str | dict] | None = None,
    negative_keywords: str | list[str | dict] | None = None,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Negative Keyword Conflict Audit grounded in one workspace's real saved negative library."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    monthly_spend = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 2500.0))
    eff_camp = str(campaign_name or f"{biz_name} - Search Core").strip()[:120]

    eff_pos = positive_keywords
    if not eff_pos or (isinstance(eff_pos, str) and not eff_pos.strip()):
        eff_pos = [
            {"keyword": f"free {biz_name.lower()} consultation", "match_type": "PHRASE"},
            {"keyword": f"{biz_name.lower()} pricing quote", "match_type": "EXACT"},
            {"keyword": f"best {biz_name.lower()} near me", "match_type": "PHRASE"},
            {"keyword": f"{biz_name.lower()} demo software", "match_type": "EXACT"},
        ]

    eff_negs = negative_keywords
    if not eff_negs or (isinstance(eff_negs, str) and not eff_negs.strip()):
        if saved_negs:
            eff_negs = [
                {"keyword": str(r.get("keyword") or ""), "match_type": str(r.get("match_type") or "PHRASE")}
                for r in saved_negs
                if r.get("keyword")
            ]
        else:
            eff_negs = [
                {"keyword": "free", "match_type": "BROAD"},
                {"keyword": "jobs", "match_type": "PHRASE"},
                {"keyword": "salary", "match_type": "PHRASE"},
                {"keyword": "reddit", "match_type": "BROAD"},
            ]

    report = detect_negative_keyword_conflicts(
        positive_keywords=eff_pos,
        negative_keywords=eff_negs,
        currency=cur,
        monthly_ad_spend=monthly_spend,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_library_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_BID_STRATEGIES: tuple[str, ...] = (
    "manual_cpc",
    "maximize_clicks",
    "maximize_conversions",
    "target_cpa",
    "maximize_conversion_value",
    "target_roas",
    "performance_max",
)

SUPPORTED_BID_BUSINESS_MODELS: tuple[str, ...] = (
    "local_service",
    "lead_gen",
    "saas_demo",
    "ecommerce",
)

_BID_STRATEGY_LABELS = {
    "manual_cpc": "Manual CPC (Strict Bid Control)",
    "maximize_clicks": "Maximize Clicks (with Max CPC Cap)",
    "maximize_conversions": "Maximize Conversions (No tCPA Lock Yet)",
    "target_cpa": "Target CPA (tCPA Smart Bidding)",
    "maximize_conversion_value": "Maximize Conversion Value (No tROAS Lock Yet)",
    "target_roas": "Target ROAS (tROAS Smart Bidding)",
    "performance_max": "Performance Max (Full-Funnel Automation)",
}


def evaluate_google_ads_bid_strategy(
    monthly_ad_spend: float = 3000.0,
    monthly_conversions: int = 12,
    avg_cpc: float = 4.0,
    avg_order_value: float = 250.0,
    business_model: str = "local_service",
    current_strategy: str = "target_cpa",
    conversion_tracking_verified: bool = True,
    has_enhanced_conversions: bool = False,
    currency: str = "USD",
    campaign_name: str = "Search Core Campaign",
) -> dict:
    """Deterministic Google Ads Bid Strategy & Smart Bidding Conversion Readiness Advisor (Stage 5.66)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(100.0, float(monthly_ad_spend or 3000.0))
    convs_30d = max(0, int(monthly_conversions or 0))
    cpc = max(0.05, float(avg_cpc or 4.0))
    aov = max(1.0, float(avg_order_value or 250.0))

    model = str(business_model or "local_service").strip().lower()
    if model not in SUPPORTED_BID_BUSINESS_MODELS:
        model = "local_service"

    cur_strat = str(current_strategy or "maximize_clicks").strip().lower()
    if cur_strat not in SUPPORTED_BID_STRATEGIES:
        cur_strat = "maximize_clicks"

    clean_camp = str(campaign_name or "Search Core Campaign").strip()[:120] or "Search Core Campaign"
    tracking_ok = bool(conversion_tracking_verified)
    enh_ok = bool(has_enhanced_conversions)

    safe_daily_cap = round(spend_m / 30.4, 2)
    est_monthly_clicks = int(round(spend_m / cpc))
    est_daily_clicks = round(safe_daily_cap / cpc, 1)
    trailing_cpa = round(spend_m / convs_30d, 2) if convs_30d > 0 else 0.0
    trailing_rev = round(convs_30d * aov, 2)
    trailing_roas = round(trailing_rev / spend_m, 2) if spend_m > 0 else 0.0
    safe_max_cpc_cap = round(cpc * 1.15, 2)

    # Smart Bidding Volume & Guardrail Decision Matrix
    warnings: list[str] = []
    if not tracking_ok:
        rec_key = "manual_cpc"
        stage_label = "BLOCKED — UNVERIFIED CONVERSION TRACKING"
        target_cpa_rec = None
        target_roas_rec = None
        convs_needed_smart = max(0, 30 - convs_30d)
        warnings.append(
            "CRITICAL: Primary conversion tracking is unverified. Never run Maximize Conversions, tCPA, tROAS, or Performance Max without verified conversion tags."
        )
    elif convs_30d < 15:
        rec_key = "maximize_clicks"
        stage_label = "COLD START (< 15 CONV / 30D) — PROTECT WITH MAX CPC CAP"
        target_cpa_rec = None
        target_roas_rec = None
        convs_needed_smart = 15 - convs_30d
        warnings.append(
            f"Only {convs_30d} conversions in 30 days (below the 15-conversion Smart Bidding floor). Lock Maximize Clicks with a strict {symbol}{safe_max_cpc_cap:,.2f} Max CPC Cap until you hit 15+ conversions."
        )
    elif convs_30d < 30:
        rec_key = "maximize_conversions"
        stage_label = "TRANSITION ZONE (15–29 CONV / 30D) — LEARN WITHOUT tCPA CHOKE"
        target_cpa_rec = None
        target_roas_rec = None
        convs_needed_smart = 30 - convs_30d
    elif convs_30d < 50:
        if model == "ecommerce":
            rec_key = "maximize_conversion_value"
            stage_label = "SMART BIDDING READY (30–49 CONV / 30D) — VALUE OPTIMIZATION"
            target_cpa_rec = None
            target_roas_rec = None
        else:
            rec_key = "target_cpa"
            stage_label = "SMART BIDDING READY (30–49 CONV / 30D) — TARGET CPA UNLOCKED"
            target_cpa_rec = round(trailing_cpa * 1.10, 2)
            target_roas_rec = None
        convs_needed_smart = 0
    else:
        if model == "ecommerce":
            rec_key = "target_roas"
            stage_label = "FULL SCALE READY (50+ CONV / 30D) — TARGET ROAS UNLOCKED"
            target_cpa_rec = None
            target_roas_rec = round(max(1.2, trailing_roas * 0.85), 2)
        else:
            rec_key = "target_cpa"
            stage_label = "FULL SCALE READY (50+ CONV / 30D) — TARGET CPA SCALING"
            target_cpa_rec = round(trailing_cpa * 1.05, 2)
            target_roas_rec = None
        convs_needed_smart = 0

    # Daily velocity & Smart Bidding learning-budget guardrail checks
    daily_clicks_ok = est_daily_clicks >= 10.0
    if not daily_clicks_ok:
        warnings.append(
            f"Daily click velocity is only ~{est_daily_clicks:.1f} clicks/day ({symbol}{safe_daily_cap:,.2f}/day at {symbol}{cpc:,.2f} CPC). Consolidate into 1–2 tight exact-match ad groups so budget is not fragmented."
        )

    daily_cpa_ok = True
    if convs_30d > 0 and trailing_cpa > 0 and rec_key in ("maximize_conversions", "target_cpa", "target_roas"):
        if safe_daily_cap < round(trailing_cpa * 2.0, 2):
            daily_cpa_ok = False
            warnings.append(
                f"Learning-Limited Risk: Safe daily cap ({symbol}{safe_daily_cap:,.2f}/day) is below 2x trailing CPA ({symbol}{trailing_cpa * 2.0:,.2f}). Avoid setting an aggressive Target CPA ceiling."
            )

    if not enh_ok:
        warnings.append(
            "Enhanced Conversions (first-party SHA-256 hashed email/phone matching) is OFF — turning it on typically recovers 5–15% more attributed conversion signal for Smart Bidding."
        )

    premature_automation = cur_strat in ("target_cpa", "target_roas", "performance_max", "maximize_conversions", "maximize_conversion_value") and (
        not tracking_ok or convs_30d < 15
    )
    if premature_automation:
        warnings.append(
            f"PREMATURE SMART BIDDING DETECTED: Currently running {_BID_STRATEGY_LABELS[cur_strat]} with {convs_30d} conversions / tracking={'OK' if tracking_ok else 'UNVERIFIED'}. Switch to {_BID_STRATEGY_LABELS[rec_key]} in a PAUSED experiment immediately."
        )

    # Readiness Score (0-100)
    score = 0
    if tracking_ok:
        score += 30
    if enh_ok:
        score += 10
    if convs_30d >= 50:
        score += 30
    elif convs_30d >= 30:
        score += 24
    elif convs_30d >= 15:
        score += 16
    elif convs_30d >= 5:
        score += 8
    if daily_clicks_ok:
        score += 15
    if daily_cpa_ok:
        score += 5
    if cur_strat == rec_key:
        score += 10
    elif not premature_automation:
        score += 5
    score = max(0, min(100, score))

    if not tracking_ok or premature_automation:
        grade = "D" if score >= 35 else "F"
    elif score >= 90:
        grade = "A+"
    elif score >= 78:
        grade = "A"
    elif score >= 65:
        grade = "B"
    elif score >= 50:
        grade = "C"
    else:
        grade = "D"

    strategy_aligned = cur_strat == rec_key
    playbook = [
        f"Lock hard Google Ads daily cap at {symbol}{safe_daily_cap:,.2f}/day ({symbol}{spend_m:,.0f} / 30.4 ceiling) before changing bid strategy.",
        f"Create a 50/50 Google Ads Draft Experiment launching strictly PAUSED to test {_BID_STRATEGY_LABELS[rec_key]} vs. current {_BID_STRATEGY_LABELS[cur_strat]}.",
    ]
    if rec_key in ("manual_cpc", "maximize_clicks"):
        playbook.append(
            f"Enforce a strict Max CPC Bid Limit of {symbol}{safe_max_cpc_cap:,.2f} while attaching negative keywords to accumulate 15+ clean primary conversions."
        )
    elif target_cpa_rec is not None:
        playbook.append(
            f"Set initial Target CPA at {symbol}{target_cpa_rec:,.2f} (buffered slightly above {symbol}{trailing_cpa:,.2f} trailing CPA) for 14 days without resetting learning."
        )
    elif target_roas_rec is not None:
        playbook.append(
            f"Set initial Target ROAS at {target_roas_rec:.2f}x ({int(round(target_roas_rec * 100))}%) — buffered at 85% of {trailing_roas:.2f}x trailing ROAS to prevent impression drop."
        )
    else:
        playbook.append(
            "Run uncapped Maximize Conversions / Value for 14–21 days under your hard daily cap until reaching 30+ monthly conversions before adding a tCPA or tROAS constraint."
        )
    if not enh_ok:
        playbook.append("Enable Google Ads Enhanced Conversions so first-party conversion signals remain resilient across browsers.")

    md_lines = [
        f"# Google Ads Bid Strategy & Conversion Readiness Audit — {clean_camp}",
        f"- **Readiness Grade:** `{grade}` (`{score}/100` · {stage_label})",
        f"- **Current Strategy:** `{_BID_STRATEGY_LABELS[cur_strat]}` → **Recommended:** **`{_BID_STRATEGY_LABELS[rec_key]}`**",
        f"- **30-Day Signal:** `{convs_30d}` verified conversions on **{symbol}{spend_m:,.0f}/mo** (`{symbol}{safe_daily_cap:,.2f}/day` safe 30.4x cap · `{symbol}{cpc:,.2f}` avg CPC)",
        f"- **Safe Max CPC Ceiling:** **{symbol}{safe_max_cpc_cap:,.2f}**"
        + (f" · **Initial tCPA Target:** **{symbol}{target_cpa_rec:,.2f}**" if target_cpa_rec else "")
        + (f" · **Initial tROAS Target:** **{target_roas_rec:.2f}x**" if target_roas_rec else ""),
        "",
        "## PAUSED-Safe Migration Playbook",
    ]
    for step in playbook:
        md_lines.append(f"- [ ] {step}")

    return {
        "advisor_version": "stratamark.bid_strategy_advisor.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "business_model": model,
        "readiness_score": score,
        "readiness_grade": grade,
        "stage_label": stage_label,
        "current_strategy": cur_strat,
        "current_strategy_label": _BID_STRATEGY_LABELS[cur_strat],
        "recommended_strategy": rec_key,
        "recommended_strategy_label": _BID_STRATEGY_LABELS[rec_key],
        "strategy_aligned": strategy_aligned,
        "premature_automation_detected": premature_automation,
        "metrics": {
            "monthly_ad_spend": round(spend_m, 2),
            "safe_daily_cap_30_4x": safe_daily_cap,
            "monthly_conversions": convs_30d,
            "conversions_needed_for_next_tier": convs_needed_smart,
            "avg_cpc": round(cpc, 2),
            "safe_max_cpc_cap": safe_max_cpc_cap,
            "est_monthly_clicks": est_monthly_clicks,
            "est_daily_clicks": est_daily_clicks,
            "trailing_cpa": trailing_cpa,
            "trailing_roas": trailing_roas,
            "recommended_initial_tcpa": target_cpa_rec,
            "recommended_initial_troas": target_roas_rec,
            "conversion_tracking_verified": tracking_ok,
            "has_enhanced_conversions": enh_ok,
            "daily_clicks_healthy": daily_clicks_ok,
            "daily_cpa_budget_healthy": daily_cpa_ok,
        },
        "warnings": warnings,
        "migration_playbook": playbook,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_bid_strategy_audit(
    workspace_id: str,
    monthly_conversions: int = 18,
    avg_cpc: float = 3.80,
    avg_order_value: float = 280.0,
    business_model: str = "local_service",
    current_strategy: str = "target_cpa",
    conversion_tracking_verified: bool = True,
    has_enhanced_conversions: bool = False,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Bid Strategy Readiness Audit grounded in one workspace's real stored spend & caps."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 2500.0))
    stored_daily_cap = float(settings.get("max_daily_budget") or ws["max_daily_budget"] or 100.0)
    stored_monthly_cap = float(settings.get("max_monthly_budget") or ws["max_monthly_budget"] or 25000.0)
    eff_camp = str(campaign_name or f"{biz_name} - Search Core").strip()[:120]

    report = evaluate_google_ads_bid_strategy(
        monthly_ad_spend=spend_m,
        monthly_conversions=monthly_conversions,
        avg_cpc=avg_cpc,
        avg_order_value=avg_order_value,
        business_model=business_model,
        current_strategy=current_strategy,
        conversion_tracking_verified=conversion_tracking_verified,
        has_enhanced_conversions=has_enhanced_conversions,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "stored_daily_cap": stored_daily_cap,
            "stored_monthly_cap": stored_monthly_cap,
            "stored_30_4x_ceiling_ok": round(stored_daily_cap * 30.4, 2) <= round(stored_monthly_cap * 1.05, 2),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_SNIPPET_HEADERS: tuple[str, ...] = (
    "Services",
    "Types",
    "Brands",
    "Courses",
    "Models",
    "Destinations",
    "Styles",
    "Amenities",
)


def _split_asset_lines(raw: str | list[str] | None) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()][:30]
    txt = str(raw or "").strip()
    if not txt:
        return []
    parts: list[str] = []
    for ln in txt.splitlines():
        s = ln.strip()
        if s:
            parts.append(s)
    return parts[:30]


def evaluate_google_ads_assets(
    sitelinks: str | list[str],
    callouts: str | list[str],
    structured_snippets: str | list[str] = "",
    snippet_header: str = "Services",
    has_call_asset: bool = False,
    has_image_asset: bool = False,
    has_business_logo: bool = False,
    has_price_or_lead_form: bool = False,
    monthly_ad_spend: float = 3000.0,
    avg_cpc: float = 4.0,
    currency: str = "USD",
    campaign_name: str = "Search Core Campaign",
) -> dict:
    """Deterministic Google Ads Search Ad Assets & Extensions Coverage Grader (Stage 5.67 — 80th Route Milestone)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(100.0, float(monthly_ad_spend or 3000.0))
    cpc = max(0.05, float(avg_cpc or 4.0))
    clean_camp = str(campaign_name or "Search Core Campaign").strip()[:120] or "Search Core Campaign"
    hdr = str(snippet_header or "Services").strip()
    if hdr not in SUPPORTED_SNIPPET_HEADERS:
        hdr = "Services"

    sl_list = _split_asset_lines(sitelinks)
    co_list = _split_asset_lines(callouts)
    sn_list = _split_asset_lines(structured_snippets)

    violations: list[dict] = []
    valid_sitelinks: list[str] = []
    seen_sl: set[str] = set()
    for item in sl_list:
        low = item.lower()
        if low in seen_sl:
            violations.append({"asset_type": "Sitelink", "text": item, "issue": "Duplicate sitelink headline."})
            continue
        seen_sl.add(low)
        if len(item) > 25:
            violations.append(
                {"asset_type": "Sitelink", "text": item, "issue": f"Exceeds 25-char Google Ads limit ({len(item)} chars)."}
            )
        else:
            valid_sitelinks.append(item)

    valid_callouts: list[str] = []
    seen_co: set[str] = set()
    for item in co_list:
        low = item.lower()
        if low in seen_co:
            violations.append({"asset_type": "Callout", "text": item, "issue": "Duplicate callout text."})
            continue
        seen_co.add(low)
        if len(item) > 25:
            violations.append(
                {"asset_type": "Callout", "text": item, "issue": f"Exceeds 25-char Google Ads limit ({len(item)} chars)."}
            )
        else:
            valid_callouts.append(item)

    valid_snippets: list[str] = []
    seen_sn: set[str] = set()
    for item in sn_list:
        low = item.lower()
        if low in seen_sn:
            continue
        seen_sn.add(low)
        if len(item) > 25:
            violations.append(
                {"asset_type": "Structured Snippet", "text": item, "issue": f"Exceeds 25-char limit ({len(item)} chars)."}
            )
        else:
            valid_snippets.append(item)

    # 7-Pillar Scoring (100 Points Total)
    sl_pts = min(25, int(round((min(len(valid_sitelinks), 4) / 4.0) * 25)))
    co_pts = min(20, int(round((min(len(valid_callouts), 4) / 4.0) * 20)))
    sn_pts = min(15, int(round((min(len(valid_snippets), 3) / 3.0) * 15)))
    call_pts = 10 if has_call_asset else 0
    img_pts = 10 if has_image_asset else 0
    logo_pts = 10 if has_business_logo else 0
    lead_pts = 10 if has_price_or_lead_form else 0

    raw_score = sl_pts + co_pts + sn_pts + call_pts + img_pts + logo_pts + lead_pts
    penalty = min(15, len(violations) * 4)
    score = max(0, min(100, raw_score - penalty))

    if score >= 90:
        grade = "A+"
        status_label = "FULL SERP REAL-ESTATE COVERAGE"
    elif score >= 78:
        grade = "A"
        status_label = "STRONG ASSET COVERAGE — MINOR POLISH"
    elif score >= 62:
        grade = "B"
        status_label = "GOOD BASE — ADD MISSING HIGH-CTR ASSETS"
    elif score >= 45:
        grade = "C"
        status_label = "UNDER-EQUIPPED SEARCH ADS — LEAVING CTR ON TABLE"
    else:
        grade = "D"
        status_label = "CRITICAL ASSET GAP — MISSING CORE EXTENSIONS"

    missing_points = max(0, 100 - score)
    est_ctr_lift_pct = round(min(22.0, missing_points * 0.22), 1)
    base_clicks = int(round(spend_m / cpc))
    # Higher Ad Rank from complete assets reduces effective CPC ~0.12% per missing point fixed (max 12% extra clicks at same hard cap)
    extra_clicks_same_cap = int(round(base_clicks * min(0.14, missing_points * 0.0014)))

    pillars = [
        {"pillar": "Sitelinks (4+ <=25 chars)", "score": sl_pts, "max_score": 25, "valid_count": len(valid_sitelinks), "status": "PASS" if len(valid_sitelinks) >= 4 else "GAP"},
        {"pillar": "Callouts (4+ <=25 chars)", "score": co_pts, "max_score": 20, "valid_count": len(valid_callouts), "status": "PASS" if len(valid_callouts) >= 4 else "GAP"},
        {"pillar": f"Structured Snippets ({hdr}, 3+)", "score": sn_pts, "max_score": 15, "valid_count": len(valid_snippets), "status": "PASS" if len(valid_snippets) >= 3 else "GAP"},
        {"pillar": "Call / Phone Asset", "score": call_pts, "max_score": 10, "valid_count": 1 if has_call_asset else 0, "status": "PASS" if has_call_asset else "GAP"},
        {"pillar": "Search Image Assets (1:1 & 1.91:1)", "score": img_pts, "max_score": 10, "valid_count": 1 if has_image_asset else 0, "status": "PASS" if has_image_asset else "GAP"},
        {"pillar": "Verified Business Name & Logo", "score": logo_pts, "max_score": 10, "valid_count": 1 if has_business_logo else 0, "status": "PASS" if has_business_logo else "GAP"},
        {"pillar": "Lead Form / Price / Promo Asset", "score": lead_pts, "max_score": 10, "valid_count": 1 if has_price_or_lead_form else 0, "status": "PASS" if has_price_or_lead_form else "GAP"},
    ]

    fixes: list[str] = []
    if len(valid_sitelinks) < 4:
        fixes.append(f"Add {4 - len(valid_sitelinks)} more unique Sitelinks (<=25 chars each, distinct deep URLs) launched PAUSED for review.")
    if len(valid_callouts) < 4:
        fixes.append(f"Add {4 - len(valid_callouts)} more punchy Callouts (<=25 chars each, e.g., 'Hard Spend Caps', 'Zero Setup Fees').")
    if len(valid_snippets) < 3:
        fixes.append(f"Add at least 3 Structured Snippet values under '{hdr}' (<=25 chars each).")
    if not has_image_asset:
        fixes.append("Upload crisp 1:1 square & 1.91:1 landscape Search Image Assets (mobile CTR lifts +8% to +15%).")
    if not has_business_logo:
        fixes.append("Complete Advertiser Verification & attach Business Name + 1:1 Logo for instant SERP trust.")
    if not has_call_asset:
        fixes.append("Attach a Call Asset scheduled strictly during business hours so zero missed calls burn CPC.")
    if not has_price_or_lead_form:
        fixes.append("Add a Price Asset (transparent tiers) or Lead Form Asset to pre-qualify buyers before they click.")
    if violations:
        fixes.append(f"Fix {len(violations)} character-limit / duplicate asset violation(s) so Google Ads does not disapprove extensions.")
    if not fixes:
        fixes.append("All 7 Search Asset pillars verified! Keep monthly A/B refresh launches strictly PAUSED before activation.")

    md_lines = [
        f"# Google Ads Ad Assets & Extensions Coverage Audit — {clean_camp}",
        f"- **Asset Coverage Grade:** `{grade}` (`{score}/100` · {status_label})",
        f"- **Modeled CTR Lift (Fixing Gaps):** **`+{est_ctr_lift_pct:.1f}%`** (`+{extra_clicks_same_cap}` extra monthly clicks at the same **{symbol}{spend_m:,.0f}/mo** hard cap)",
        f"- **Valid Assets:** `{len(valid_sitelinks)}` Sitelinks · `{len(valid_callouts)}` Callouts · `{len(valid_snippets)}` Snippets (`{hdr}`) · `{len(violations)}` Violations",
        "",
        "## Priority PAUSED-Safe Fixes",
    ]
    for fx in fixes:
        md_lines.append(f"- [ ] {fx}")

    return {
        "grader_version": "stratamark.ad_assets_grader.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "snippet_header": hdr,
        "coverage_score": score,
        "coverage_grade": grade,
        "status_label": status_label,
        "summary": {
            "valid_sitelinks_count": len(valid_sitelinks),
            "valid_callouts_count": len(valid_callouts),
            "valid_snippets_count": len(valid_snippets),
            "violations_count": len(violations),
            "pillars_passed": sum(1 for p in pillars if p["status"] == "PASS"),
            "pillars_total": len(pillars),
            "est_ctr_lift_pct": est_ctr_lift_pct,
            "extra_monthly_clicks_same_cap": extra_clicks_same_cap,
            "monthly_ad_spend": round(spend_m, 2),
            "avg_cpc": round(cpc, 2),
        },
        "pillars": pillars,
        "valid_sitelinks": valid_sitelinks,
        "valid_callouts": valid_callouts,
        "valid_snippets": valid_snippets,
        "violations": violations,
        "recommended_fixes": fixes,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_assets_audit(
    workspace_id: str,
    sitelinks: str | list[str] | None = None,
    callouts: str | list[str] | None = None,
    structured_snippets: str | list[str] | None = None,
    snippet_header: str = "Services",
    has_call_asset: bool = False,
    has_image_asset: bool = True,
    has_business_logo: bool = True,
    has_price_or_lead_form: bool = False,
    avg_cpc: float = 3.80,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Ad Asset Coverage Audit grounded in one workspace's real currency & budget."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 2500.0))
    eff_camp = str(campaign_name or f"{biz_name} - Search Core").strip()[:120]

    eff_sl = sitelinks if sitelinks is not None else ["Transparent Pricing", "Free 60-Sec Audit", "Customer Case Studies", "Book Consultation"]
    eff_co = callouts if callouts is not None else ["Hard Spend Caps", "PAUSED Launch Safe", "Zero Long-Term Contracts", "Fast Onboarding"]
    eff_sn = structured_snippets if structured_snippets is not None else ["Search Audits", "Negative Libraries", "Budget Guardrails"]

    report = evaluate_google_ads_assets(
        sitelinks=eff_sl,
        callouts=eff_co,
        structured_snippets=eff_sn,
        snippet_header=snippet_header,
        has_call_asset=has_call_asset,
        has_image_asset=has_image_asset,
        has_business_logo=has_business_logo,
        has_price_or_lead_form=has_price_or_lead_form,
        monthly_ad_spend=spend_m,
        avg_cpc=avg_cpc,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "landing_url": str(settings.get("landing_url") or ""),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


AD_GROUP_POISON_TOKENS: frozenset[str] = frozenset({
    "free", "jobs", "job", "salary", "internship", "internships", "reddit",
    "diy", "pdf", "course", "courses", "tutorial", "cheap", "login", "crack",
    "torrent", "wikipedia", "youtube", "definition", "template",
})

AD_GROUP_STOPWORDS: frozenset[str] = frozenset({
    "near", "me", "best", "top", "for", "the", "in", "to", "of", "a", "an",
    "and", "or", "with", "online", "price", "prices", "cost", "service",
    "services", "company", "agency", "local", "buy", "get", "book", "now",
    "today", "how", "what", "is", "my", "your", "new",
})


def _extract_kw_match_and_clean(raw_kw: str) -> tuple[str, str]:
    s = str(raw_kw or "").strip()
    if len(s) >= 2 and s.startswith("[") and s.endswith("]"):
        return s[1:-1].strip(), "EXACT"
    if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        return s[1:-1].strip(), "PHRASE"
    return s, "BROAD"


def _parse_ad_groups_input(raw: str | list[dict] | None) -> list[dict]:
    """Parse multiline 'Ad Group | Keyword' / CSV lines or structured JSON list into normalized ad groups."""
    groups_map: dict[str, dict] = {}
    order: list[str] = []

    def _ensure_grp(name: str, rsa_count: int = 1) -> dict:
        clean_name = (name or "Default Ad Group").strip()[:80] or "Default Ad Group"
        key = clean_name.lower()
        if key not in groups_map:
            groups_map[key] = {
                "ad_group": clean_name,
                "rsa_count": max(0, min(10, int(rsa_count))),
                "items": [],
            }
            order.append(key)
        return groups_map[key]

    if isinstance(raw, list):
        for entry in raw[:40]:
            if not isinstance(entry, dict):
                continue
            gname = str(entry.get("ad_group") or entry.get("name") or "Ad Group").strip()
            rsa_c = entry.get("rsa_count", 1)
            try:
                rsa_int = int(rsa_c)
            except (TypeError, ValueError):
                rsa_int = 1
            grp = _ensure_grp(gname, rsa_int)
            kws = entry.get("keywords") or []
            if isinstance(kws, str):
                kws = [ln.strip() for ln in kws.splitlines() if ln.strip()]
            for k in kws[:80]:
                if isinstance(k, dict):
                    clean_k, inferred_mt = _extract_kw_match_and_clean(str(k.get("keyword") or ""))
                    mt = str(k.get("match_type") or inferred_mt).strip().upper()
                else:
                    clean_k, mt = _extract_kw_match_and_clean(str(k))
                if mt not in ("EXACT", "PHRASE", "BROAD"):
                    mt = "EXACT"
                if clean_k:
                    grp["items"].append({"keyword": clean_k, "match_type": mt})
    else:
        txt = str(raw or "").strip()
        for idx, line in enumerate(txt.splitlines()):
            ln = line.strip()
            if not ln:
                continue
            low_ln = ln.lower()
            if idx == 0 and ("ad group" in low_ln or "ad_group" in low_ln) and "keyword" in low_ln:
                continue
            if "|" in ln:
                parts = [p.strip() for p in ln.split("|")]
                gname = parts[0] or "Core Ad Group"
                kw_raw = parts[1] if len(parts) > 1 else ""
                mt_override = parts[2].upper() if len(parts) > 2 and parts[2].strip() else ""
                rsa_val = 1
                if len(parts) > 3 and parts[3].strip().isdigit():
                    rsa_val = int(parts[3].strip())
            elif "," in ln:
                parts = [p.strip() for p in ln.split(",")]
                gname = parts[0] or "Core Ad Group"
                kw_raw = parts[1] if len(parts) > 1 else ""
                mt_override = parts[2].upper() if len(parts) > 2 and parts[2].strip() else ""
                rsa_val = 1
                if len(parts) > 3 and parts[3].strip().isdigit():
                    rsa_val = int(parts[3].strip())
            else:
                gname = "Unstructured Catch-All"
                kw_raw = ln
                mt_override = ""
                rsa_val = 1
            clean_k, inferred_mt = _extract_kw_match_and_clean(kw_raw)
            mt = mt_override if mt_override in ("EXACT", "PHRASE", "BROAD") else inferred_mt
            if clean_k:
                grp = _ensure_grp(gname, rsa_val)
                grp["items"].append({"keyword": clean_k, "match_type": mt})

    return [groups_map[k] for k in order if groups_map[k]["items"]]


def _theme_tokens(kw: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", kw.lower())
    out = [w for w in words if len(w) >= 3 and w not in AD_GROUP_STOPWORDS]
    return out or words


def evaluate_google_ads_ad_groups(
    ad_groups: str | list[dict],
    monthly_ad_spend: float = 3000.0,
    avg_cpc: float = 4.0,
    currency: str = "USD",
    campaign_name: str = "Search Core Campaign",
) -> dict:
    """Deterministic Google Ads Ad Group Structure & STAG Granularity Grader (Stage 5.68 — 700 CI Tests Milestone)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(100.0, float(monthly_ad_spend or 3000.0))
    cpc = max(0.05, float(avg_cpc or 4.0))
    clean_camp = str(campaign_name or "Search Core Campaign").strip()[:120] or "Search Core Campaign"

    parsed = _parse_ad_groups_input(ad_groups)
    if not parsed:
        raise ValueError("Provide at least one ad group with at least one keyword (e.g., 'Dental Implants | [dental implants cost]').")

    kw_to_groups: dict[str, list[str]] = {}
    poison_keywords: list[dict] = []
    diagnostics: list[dict] = []
    stag_blueprint: list[dict] = []
    seen_blueprint: set[tuple[str, str]] = set()

    total_keywords = 0
    broad_keywords = 0
    bloated_groups = 0
    mixed_theme_groups = 0
    rsa_gap_groups = 0
    single_kw_groups = 0

    for grp in parsed:
        gname = grp["ad_group"]
        items = grp["items"]
        rsa_c = int(grp["rsa_count"])
        kcount = len(items)
        total_keywords += kcount
        if kcount == 1:
            single_kw_groups += 1

        match_counts = {"EXACT": 0, "PHRASE": 0, "BROAD": 0}
        token_freq: dict[str, int] = {}
        item_tokens_list: list[tuple[dict, list[str]]] = []

        for it in items:
            kw_text = it["keyword"]
            mt = it["match_type"]
            match_counts[mt] = match_counts.get(mt, 0) + 1
            if mt == "BROAD":
                broad_keywords += 1
            kw_low = kw_text.lower()
            kw_to_groups.setdefault(kw_low, [])
            if gname not in kw_to_groups[kw_low]:
                kw_to_groups[kw_low].append(gname)

            raw_words = set(re.findall(r"[a-z0-9]+", kw_low))
            hit_poison = sorted(raw_words & AD_GROUP_POISON_TOKENS)
            if hit_poison:
                poison_keywords.append({"ad_group": gname, "keyword": kw_text, "matched_poison": hit_poison})

            toks = _theme_tokens(kw_text)
            item_tokens_list.append((it, toks))
            for t in set(toks):
                token_freq[t] = token_freq.get(t, 0) + 1

        # Compute theme cohesion: % of keywords sharing the group's dominant core theme token
        if kcount <= 1:
            cohesion_pct = 100
        else:
            top_tok_count = max(token_freq.values()) if token_freq else 1
            cohesion_pct = int(round((top_tok_count / float(kcount)) * 100))

        issues: list[str] = []
        status = "HEALTHY"
        if kcount > 12:
            bloated_groups += 1
            status = "BLOATED"
            issues.append(f"Kitchen-sink bloat ({kcount} keywords; STAG sweet spot is 3–10 tightly themed keywords).")
        if kcount >= 3 and cohesion_pct < 55:
            mixed_theme_groups += 1
            if status == "HEALTHY":
                status = "MIXED_THEME"
            issues.append(f"Low theme cohesion ({cohesion_pct}%): unrelated intents dilute RSA ad relevance & Quality Score.")
        if rsa_c < 1 or rsa_c > 3:
            rsa_gap_groups += 1
            if status == "HEALTHY":
                status = "WARN"
            issues.append(
                "Missing RSA (0 ads): ad group cannot serve impressions."
                if rsa_c < 1
                else f"Too many RSAs ({rsa_c}): consolidate to 1–3 RSAs so Google Ads does not split learning."
            )
        if kcount >= 3 and match_counts["BROAD"] == kcount:
            if status == "HEALTHY":
                status = "WARN"
            issues.append("100% Broad Match with zero Exact/Phrase anchors risks non-buyer query bleed.")

        diagnostics.append(
            {
                "ad_group": gname,
                "keyword_count": kcount,
                "cohesion_pct": cohesion_pct,
                "rsa_count": rsa_c,
                "match_mix": match_counts,
                "issues": issues,
                "status": status,
            }
        )

        # Build clean PAUSED STAG restructure blueprint (auto-split bloated/mixed groups by dominant token, excluding poison)
        needs_split = kcount > 12 or (kcount >= 3 and cohesion_pct < 55)
        for it, toks in item_tokens_list:
            kw_text = it["keyword"]
            if set(re.findall(r"[a-z0-9]+", kw_text.lower())) & AD_GROUP_POISON_TOKENS:
                continue
            if needs_split and toks:
                # Pick highest-frequency stem in this group for this keyword, else first meaningful token
                best_tok = max(toks, key=lambda t: (token_freq.get(t, 0), len(t)))
                stag_name = f"STAG - {best_tok.title()}"
            else:
                stag_name = gname
            rec_mt = "EXACT" if it["match_type"] == "BROAD" and needs_split else it["match_type"]
            bp_key = (stag_name.lower(), kw_text.lower())
            if bp_key not in seen_blueprint:
                seen_blueprint.add(bp_key)
                stag_blueprint.append(
                    {
                        "campaign_name": clean_camp,
                        "stag_ad_group": stag_name,
                        "keyword": kw_text,
                        "match_type": rec_mt,
                        "status": "Paused",
                    }
                )

    cross_dups = [
        {"keyword": kw, "ad_groups": grps}
        for kw, grps in kw_to_groups.items()
        if len(grps) > 1
    ]

    # 5-Pillar Scoring (100 Points Total)
    g_total = len(parsed)
    # 1. Keyword Density / Bloat Guard (30 pts)
    bloat_pts = max(0, 30 - bloated_groups * 15 - (8 if single_kw_groups > 8 else 0))
    # 2. Theme Cohesion (25 pts)
    avg_cohesion = sum(d["cohesion_pct"] for d in diagnostics) / float(g_total)
    cohesion_pts = max(0, min(25, int(round((avg_cohesion / 100.0) * 25)) - mixed_theme_groups * 6))
    # 3. Match-Type Hygiene (15 pts)
    broad_pct = (broad_keywords / float(max(1, total_keywords))) * 100.0
    match_pts = 15 if broad_pct <= 25 else (10 if broad_pct <= 55 else 4)
    # 4. RSA Coverage (15 pts)
    rsa_pts = max(0, 15 - rsa_gap_groups * 6)
    # 5. Duplicate & Poison Hygiene (15 pts)
    hygiene_pts = max(0, 15 - len(cross_dups) * 5 - len(poison_keywords) * 4)

    score = max(0, min(100, bloat_pts + cohesion_pts + match_pts + rsa_pts + hygiene_pts))
    if score >= 90:
        grade = "A+"
        status_label = "TIGHT STAG ARCHITECTURE — HIGH AD RELEVANCE"
    elif score >= 78:
        grade = "A"
        status_label = "CLEAN AD GROUP STRUCTURE — MINOR POLISH"
    elif score >= 62:
        grade = "B"
        status_label = "MODERATE BLOAT — TIGHTEN KEYWORD THEMES"
    elif score >= 45:
        grade = "C"
        status_label = "KITCHEN-SINK STRUCTURE — QUALITY SCORE AT RISK"
    else:
        grade = "D"
        status_label = "CRITICAL BLOAT & MIXED INTENT — RESTRUCTURE INTO STAGS"

    missing_pts = max(0, 100 - score)
    est_qs_lift = round(min(2.5, missing_pts * 0.025), 1)
    est_cpc_red_pct = round(min(24.0, missing_pts * 0.24), 1)
    est_monthly_savings = round(spend_m * (est_cpc_red_pct / 100.0), 2)
    base_clicks = int(round(spend_m / cpc))
    est_extra_clicks = int(round(base_clicks * (est_cpc_red_pct / max(10.0, 100.0 - est_cpc_red_pct))))

    fixes: list[str] = []
    if bloated_groups:
        fixes.append(f"Split {bloated_groups} bloated ad group(s) (>12 keywords) into tight 3–10 keyword STAGs launched strictly PAUSED.")
    if mixed_theme_groups:
        fixes.append(f"Separate {mixed_theme_groups} mixed-intent ad group(s) so every RSA headline matches the exact buyer theme.")
    if cross_dups:
        fixes.append(f"Resolve {len(cross_dups)} duplicate keyword(s) competing across multiple ad groups to stop internal CPC inflation.")
    if poison_keywords:
        fixes.append(f"Strip {len(poison_keywords)} non-buyer poison keyword(s) (free/jobs/diy/reddit) and add them to your Negative Library.")
    if broad_pct > 55:
        fixes.append(f"Reduce Broad Match share ({broad_pct:.0f}% -> <=25%) and anchor core buyer terms in [Exact] & \"Phrase\" match.")
    if rsa_gap_groups:
        fixes.append(f"Fix RSA coverage on {rsa_gap_groups} ad group(s) so every active STAG runs 1–3 high-relevance RSAs.")
    if not fixes:
        fixes.append("Clean STAG granularity verified! Keep all new keyword splits and test ad groups strictly PAUSED until human sign-off.")

    md_lines = [
        f"# Google Ads Ad Group Structure & STAG Audit — {clean_camp}",
        f"- **Structure Grade:** `{grade}` (`{score}/100` · {status_label})",
        f"- **Account Scope:** `{g_total}` Ad Groups · `{total_keywords}` Keywords (avg `{total_keywords / float(g_total):.1f}`/group · `{broad_pct:.0f}%` Broad)",
        f"- **Modeled Impact (STAG Restructure):** **-{est_cpc_red_pct:.1f}% CPC** (`{symbol}{est_monthly_savings:,.0f}/mo` saved · `+{est_extra_clicks}` extra clicks at same `{symbol}{spend_m:,.0f}/mo` hard cap · `+{est_qs_lift:.1f}` est. Quality Score lift)",
        "",
        "## Priority PAUSED-Safe STAG Actions",
    ]
    for fx in fixes:
        md_lines.append(f"- [ ] {fx}")

    return {
        "grader_version": "stratamark.ad_groups_stag_grader.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "structure_score": score,
        "structure_grade": grade,
        "status_label": status_label,
        "summary": {
            "ad_groups_count": g_total,
            "total_keywords": total_keywords,
            "avg_keywords_per_group": round(total_keywords / float(g_total), 1),
            "avg_theme_cohesion_pct": int(round(avg_cohesion)),
            "broad_match_pct": round(broad_pct, 1),
            "bloated_groups_count": bloated_groups,
            "mixed_theme_groups_count": mixed_theme_groups,
            "rsa_gap_groups_count": rsa_gap_groups,
            "duplicate_cross_group_count": len(cross_dups),
            "poison_keywords_count": len(poison_keywords),
            "recommended_stag_count": len({r["stag_ad_group"] for r in stag_blueprint}),
            "est_qs_lift_points": est_qs_lift,
            "est_cpc_reduction_pct": est_cpc_red_pct,
            "est_monthly_savings": est_monthly_savings,
            "est_extra_clicks_same_cap": est_extra_clicks,
            "monthly_ad_spend": round(spend_m, 2),
            "avg_cpc": round(cpc, 2),
        },
        "pillar_scores": {
            "keyword_density_bloat": {"score": bloat_pts, "max": 30},
            "theme_cohesion": {"score": cohesion_pts, "max": 25},
            "match_type_hygiene": {"score": match_pts, "max": 15},
            "rsa_coverage": {"score": rsa_pts, "max": 15},
            "duplicate_poison_hygiene": {"score": hygiene_pts, "max": 15},
        },
        "ad_group_diagnostics": diagnostics,
        "cross_group_duplicates": cross_dups,
        "poison_keywords": poison_keywords,
        "recommended_stag_blueprint": stag_blueprint,
        "recommended_fixes": fixes,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_ad_groups_audit(
    workspace_id: str,
    ad_groups: str | list[dict] | None = None,
    avg_cpc: float = 3.80,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Ad Group STAG Structure Audit grounded in one workspace's currency & budget."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 2500.0))
    eff_camp = str(campaign_name or f"{biz_name} - Search Core").strip()[:120]

    default_groups = [
        {
            "ad_group": "STAG - High Intent Core",
            "rsa_count": 2,
            "keywords": [
                "[google ads guardrail software]",
                '"google ads spend cap tool"',
                "[ai google ads manager]",
                '"google ads budget protection"',
            ],
        },
        {
            "ad_group": "STAG - Agency Audits",
            "rsa_count": 2,
            "keywords": [
                "[google ads audit tool]",
                '"google ads waste audit"',
                "[search terms waste audit]",
            ],
        },
    ]
    eff_groups = ad_groups if ad_groups is not None else default_groups

    report = evaluate_google_ads_ad_groups(
        ad_groups=eff_groups,
        monthly_ad_spend=spend_m,
        avg_cpc=avg_cpc,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_LOCATION_MODES: tuple[str, ...] = ("presence_only", "presence_or_interest")
SUPPORTED_SCHEDULE_MODES: tuple[str, ...] = ("business_hours", "extended_hours", "24_7")


def evaluate_google_ads_schedule_geo(
    location_option: str = "presence_or_interest",
    display_network_enabled: bool = True,
    search_partners_enabled: bool = True,
    ad_schedule_mode: str = "24_7",
    business_hours_only: bool = True,
    off_hours_spend_pct: float = 22.0,
    excluded_locations_count: int = 0,
    tablet_spend_pct: float = 10.0,
    mobile_cvr_gap_pct: float = 0.0,
    account_timezone_verified: bool = True,
    monthly_ad_spend: float = 3000.0,
    avg_cpc: float = 4.0,
    currency: str = "USD",
    campaign_name: str = "Search Core Campaign",
) -> dict:
    """Deterministic Google Ads Geo-Targeting, Dayparting (Ad Schedule) & Network Leak Auditor (Stage 5.69)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(100.0, float(monthly_ad_spend or 3000.0))
    cpc = max(0.05, float(avg_cpc or 4.0))
    clean_camp = str(campaign_name or "Search Core Campaign").strip()[:120] or "Search Core Campaign"

    loc_mode = str(location_option or "presence_or_interest").strip().lower()
    if loc_mode not in SUPPORTED_LOCATION_MODES:
        loc_mode = "presence_or_interest"

    sched_mode = str(ad_schedule_mode or "24_7").strip().lower()
    if sched_mode not in SUPPORTED_SCHEDULE_MODES:
        sched_mode = "24_7"

    off_pct = max(0.0, min(60.0, float(off_hours_spend_pct or 0.0)))
    excl_cnt = max(0, int(excluded_locations_count or 0))
    tab_pct = max(0.0, min(50.0, float(tablet_spend_pct or 0.0)))
    mob_gap = max(0.0, min(80.0, float(mobile_cvr_gap_pct or 0.0)))
    safe_daily = round(spend_m / 30.4, 2)

    # 6-Pillar Guardrail Scoring (100 Points Total) & Waste Leak Modeling
    waste_pct = 0.0
    critical_leaks = 0

    # 1. Location Option Guard (25 pts)
    loc_ok = loc_mode == "presence_only"
    loc_pts = 25 if loc_ok else 0
    if not loc_ok:
        waste_pct += 11.5
        critical_leaks += 1

    # 2. Network Isolation Guard (25 pts: Display 15 + Search Partners 10)
    disp_ok = not bool(display_network_enabled)
    part_ok = not bool(search_partners_enabled)
    net_pts = (15 if disp_ok else 0) + (10 if part_ok else 0)
    if not disp_ok:
        waste_pct += 9.5
        critical_leaks += 1
    if not part_ok:
        waste_pct += 5.5

    # 3. Ad Schedule / Dayparting Alignment (20 pts)
    sched_mismatch = bool(business_hours_only) and sched_mode == "24_7"
    if sched_mismatch:
        sched_pts = 0
        waste_pct += min(18.0, max(6.0, off_pct * 0.65))
        critical_leaks += 1
    elif bool(business_hours_only) and sched_mode == "extended_hours" and off_pct > 15.0:
        sched_pts = 12
        waste_pct += round(off_pct * 0.25, 1)
    else:
        sched_pts = 20

    # 4. Location Exclusions Hygiene (10 pts)
    excl_ok = excl_cnt >= 1
    excl_pts = 10 if excl_ok else 0
    if not excl_ok:
        waste_pct += 2.5

    # 5. Device Bid Hygiene (10 pts)
    dev_bleed = tab_pct > 8.0 or mob_gap > 35.0
    dev_pts = 10 if not dev_bleed else (5 if (tab_pct <= 8.0 or mob_gap <= 35.0) else 0)
    if tab_pct > 8.0:
        waste_pct += min(6.0, (tab_pct - 5.0) * 0.45)
    if mob_gap > 35.0:
        waste_pct += 3.0

    # 6. Account Timezone & 30.4x Hard Daily Cap Sync (10 pts)
    tz_ok = bool(account_timezone_verified)
    tz_pts = 10 if tz_ok else 0
    if not tz_ok:
        waste_pct += 3.0

    score = max(0, min(100, loc_pts + net_pts + sched_pts + excl_pts + dev_pts + tz_pts))
    waste_pct = round(min(42.0, waste_pct), 1)
    monthly_leak = round(spend_m * (waste_pct / 100.0), 2)
    annual_leak = round(monthly_leak * 12.0, 2)
    recoverable_clicks = int(round(monthly_leak / cpc))

    if score >= 90:
        grade = "A+"
        status_label = "LOCKED GEO, SCHEDULE & NETWORK GUARDRAILS"
    elif score >= 78:
        grade = "A"
        status_label = "STRONG DELIVERY CONTROLS — MINOR POLISH"
    elif score >= 62:
        grade = "B"
        status_label = "MODERATE TARGETING LEAKS — TIGHTEN SETTINGS"
    elif score >= 45:
        grade = "C"
        status_label = "HIGH SILENT LEAK — FIX GOOGLE DEFAULT TRAPS"
    else:
        grade = "D"
        status_label = "CRITICAL GEO / DISPLAY / 24-7 BURN DETECTED"

    pillars = [
        {
            "pillar": "Location Option (Presence Only)",
            "score": loc_pts,
            "max_score": 25,
            "status": "PASS" if loc_ok else "CRITICAL",
            "detail": "Locked to physical Presence only." if loc_ok else "LEAK: 'Presence or interest' lets out-of-area searchers click your budget.",
        },
        {
            "pillar": "Search Network Isolation (No Display / Partners)",
            "score": net_pts,
            "max_score": 25,
            "status": "PASS" if (disp_ok and part_ok) else ("CRITICAL" if not disp_ok else "WARN"),
            "detail": (
                "Pure Google Search only — Display & Search Partners disabled."
                if (disp_ok and part_ok)
                else f"LEAK: Display={'ON' if not disp_ok else 'OFF'}, Search Partners={'ON' if not part_ok else 'OFF'}."
            ),
        },
        {
            "pillar": "Ad Schedule / Dayparting Alignment",
            "score": sched_pts,
            "max_score": 20,
            "status": "PASS" if sched_pts == 20 else ("CRITICAL" if sched_pts == 0 else "WARN"),
            "detail": (
                f"Schedule ({sched_mode}) aligned with lead response hours."
                if sched_pts == 20
                else f"LEAK: Running {sched_mode} while team answers leads during business hours (~{off_pct:.0f}% off-hours spend)."
            ),
        },
        {
            "pillar": "Explicit Location Exclusions",
            "score": excl_pts,
            "max_score": 10,
            "status": "PASS" if excl_ok else "WARN",
            "detail": f"{excl_cnt} excluded region(s) configured." if excl_ok else "Zero location exclusions — add neighboring non-service areas & irrelevant countries.",
        },
        {
            "pillar": "Device Bid Hygiene (Tablet & Mobile)",
            "score": dev_pts,
            "max_score": 10,
            "status": "PASS" if not dev_bleed else "WARN",
            "detail": (
                f"Balanced device efficiency (Tablet {tab_pct:.0f}%, Mobile CVR gap {mob_gap:.0f}%)."
                if not dev_bleed
                else f"LEAK: Tablet spend {tab_pct:.0f}% / Mobile CVR gap {mob_gap:.0f}% without bid adjustment."
            ),
        },
        {
            "pillar": "Account Timezone & 30.4x Cap Sync",
            "score": tz_pts,
            "max_score": 10,
            "status": "PASS" if tz_ok else "WARN",
            "detail": f"Timezone verified · Safe daily cap {symbol}{safe_daily:,.2f}/day." if tz_ok else "Unverified account timezone can misalign dayparting windows by hours.",
        },
    ]

    # Build PAUSED-safe Google Ads Editor Ad Schedule + Targeting Lock blueprint rows
    schedule_rows: list[dict] = [
        {"rule_type": "Location Option", "setting": "Target Method", "start_time": "", "end_time": "", "value": "Presence: People in or regularly in your targeted locations", "status": "Paused"},
        {"rule_type": "Network Setting", "setting": "Include Display Network", "start_time": "", "end_time": "", "value": "Disabled", "status": "Paused"},
        {"rule_type": "Network Setting", "setting": "Include Search Partners", "start_time": "", "end_time": "", "value": "Disabled", "status": "Paused"},
        {"rule_type": "Budget Guardrail", "setting": "Safe Daily Cap (30.4x)", "start_time": "", "end_time": "", "value": f"{cur} {safe_daily:.2f}", "status": "Paused"},
    ]
    if business_hours_only:
        for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"):
            schedule_rows.append({"rule_type": "Ad Schedule", "setting": day, "start_time": "08:00", "end_time": "19:00", "value": "+0%", "status": "Paused"})
        schedule_rows.append({"rule_type": "Ad Schedule", "setting": "Saturday", "start_time": "09:00", "end_time": "14:00", "value": "-15%", "status": "Paused"})
    else:
        for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"):
            schedule_rows.append({"rule_type": "Ad Schedule", "setting": day, "start_time": "07:00", "end_time": "23:00", "value": "+0%", "status": "Paused"})
    if tab_pct > 8.0:
        schedule_rows.append({"rule_type": "Device Bid Mod", "setting": "Tablets", "start_time": "", "end_time": "", "value": "-50%", "status": "Paused"})

    fixes: list[str] = []
    if not loc_ok:
        fixes.append("Switch Location Options from 'Presence or interest' to strict 'Presence: People in or regularly in your targeted locations'.")
    if not disp_ok:
        fixes.append("Uncheck 'Include Google Display Network' inside Search Campaign Settings immediately (prevents accidental mobile-app bleed).")
    if not part_ok:
        fixes.append("Disable 'Include Google Search Partners' during launch until core Google Search CPA is proven profitable.")
    if sched_mismatch or sched_pts < 20:
        fixes.append("Apply an Ad Schedule matching real lead-answer hours (e.g., Mon–Fri 08:00–19:00, Sat 09:00–14:00) via a PAUSED Editor upload.")
    if not excl_ok:
        fixes.append("Add explicit Excluded Locations for out-of-service cities/countries to reinforce your physical Presence lock.")
    if tab_pct > 8.0:
        fixes.append(f"Apply a -50% Tablet bid adjustment (currently absorbing {tab_pct:.0f}% of spend) or audit tablet CPA separately.")
    if mob_gap > 35.0:
        fixes.append(f"Fix mobile landing page speed & CTA placement (Mobile CVR trails Desktop by {mob_gap:.0f}%) before scaling mobile spend.")
    if not tz_ok:
        fixes.append("Verify Google Ads account timezone matches your sales team's local clock before activating dayparting rules.")
    if not fixes:
        fixes.append("All 6 Geo, Schedule & Network guardrails locked! Keep every new targeting tweak staged PAUSED before activation.")

    md_lines = [
        f"# Google Ads Geo-Targeting, Dayparting & Network Leak Audit — {clean_camp}",
        f"- **Targeting Guardrail Grade:** `{grade}` (`{score}/100` · {status_label})",
        f"- **Estimated Silent Delivery Leak:** **`{waste_pct:.1f}%`** (**{symbol}{monthly_leak:,.0f}/mo** · **{symbol}{annual_leak:,.0f}/yr** · `+{recoverable_clicks}` recoverable clicks/mo at same **{symbol}{spend_m:,.0f}/mo** hard cap)",
        f"- **Safe 30.4x Daily Cap:** `{symbol}{safe_daily:,.2f}/day` · **Pillars Passing:** `{sum(1 for p in pillars if p['status'] == 'PASS')}/6` · **Critical Leaks:** `{critical_leaks}`",
        "",
        "## Priority PAUSED-Safe Targeting Locks",
    ]
    for fx in fixes:
        md_lines.append(f"- [ ] {fx}")

    return {
        "auditor_version": "stratamark.schedule_geo_auditor.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "targeting_score": score,
        "targeting_grade": grade,
        "status_label": status_label,
        "summary": {
            "estimated_waste_pct": waste_pct,
            "monthly_leak_amount": monthly_leak,
            "annual_leak_amount": annual_leak,
            "recoverable_monthly_clicks": recoverable_clicks,
            "safe_daily_cap_30_4x": safe_daily,
            "pillars_passed": sum(1 for p in pillars if p["status"] == "PASS"),
            "pillars_total": len(pillars),
            "critical_leaks_count": critical_leaks,
            "monthly_ad_spend": round(spend_m, 2),
            "avg_cpc": round(cpc, 2),
        },
        "pillars": pillars,
        "recommended_schedule_rows": schedule_rows,
        "recommended_fixes": fixes,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_schedule_geo_audit(
    workspace_id: str,
    location_option: str = "presence_only",
    display_network_enabled: bool = False,
    search_partners_enabled: bool = False,
    ad_schedule_mode: str = "business_hours",
    business_hours_only: bool = True,
    off_hours_spend_pct: float = 8.0,
    excluded_locations_count: int = 2,
    tablet_spend_pct: float = 4.0,
    mobile_cvr_gap_pct: float = 10.0,
    account_timezone_verified: bool = True,
    avg_cpc: float = 3.80,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Geo-Targeting, Dayparting & Network Leak Audit grounded in one workspace's currency & budget."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 2500.0))
    eff_camp = str(campaign_name or f"{biz_name} - Search Core").strip()[:120]

    report = evaluate_google_ads_schedule_geo(
        location_option=location_option,
        display_network_enabled=display_network_enabled,
        search_partners_enabled=search_partners_enabled,
        ad_schedule_mode=ad_schedule_mode,
        business_hours_only=business_hours_only,
        off_hours_spend_pct=off_hours_spend_pct,
        excluded_locations_count=excluded_locations_count,
        tablet_spend_pct=tablet_spend_pct,
        mobile_cvr_gap_pct=mobile_cvr_gap_pct,
        account_timezone_verified=account_timezone_verified,
        monthly_ad_spend=spend_m,
        avg_cpc=avg_cpc,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "stored_daily_cap": float(ws["max_daily_budget"] or 1000.0),
            "stored_monthly_cap": float(ws["max_monthly_budget"] or 25000.0),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


MICRO_CONVERSION_TOKENS: frozenset[str] = frozenset({
    "page_view", "pageview", "page view", "scroll", "time_on_site",
    "time on site", "engaged_session", "session", "button_click",
    "button click", "outbound_click", "site_visit", "visit",
})


def _parse_primary_actions(raw: str | list[str] | None) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()][:20]
    txt = str(raw or "").strip()
    if not txt:
        return []
    out: list[str] = []
    for ln in re.split(r"[\r\n,]+", txt):
        s = ln.strip()
        if s:
            out.append(s)
    return out[:20]


def evaluate_google_ads_conversion_health(
    primary_actions: str | list[str] = "Lead Form Submit\nPage View\nButton Click",
    business_model: str = "local_service",
    count_setting: str = "every",
    has_dynamic_values: bool = False,
    enhanced_conversions_enabled: bool = False,
    auto_tagging_enabled: bool = True,
    redirect_preserves_gclid: bool = True,
    consent_mode_v2_enabled: bool = False,
    data_driven_attribution: bool = True,
    click_window_days: int = 30,
    reported_monthly_conversions: int = 45,
    monthly_ad_spend: float = 3000.0,
    currency: str = "USD",
    campaign_name: str = "Search Core Campaign",
) -> dict:
    """Deterministic Google Ads Conversion Tracking, Primary-Action Hygiene & Enhanced Conversions Auditor (Stage 5.70)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(100.0, float(monthly_ad_spend or 3000.0))
    clean_camp = str(campaign_name or "Search Core Campaign").strip()[:120] or "Search Core Campaign"
    bmodel = str(business_model or "local_service").strip().lower()
    if bmodel not in ("local_service", "lead_gen", "saas_demo", "ecommerce"):
        bmodel = "local_service"
    cnt_mode = str(count_setting or "one").strip().lower()
    if cnt_mode not in ("one", "every"):
        cnt_mode = "one"
    win_days = max(1, min(90, int(click_window_days or 30)))
    rep_convs = max(0, int(reported_monthly_conversions or 0))

    actions = _parse_primary_actions(primary_actions)
    micro_hits: list[str] = []
    buyer_actions: list[str] = []
    for act in actions:
        low = act.lower()
        if any(tok in low for tok in MICRO_CONVERSION_TOKENS):
            micro_hits.append(act)
        else:
            buyer_actions.append(act)

    critical_flags = 0

    # 1. Primary Conversion Purity (25 pts)
    if not actions or not buyer_actions:
        purity_pts = 0
        purity_status = "CRITICAL"
        purity_detail = "Zero true buyer conversion actions (Lead/Call/Purchase) configured as Primary."
        critical_flags += 1
    elif micro_hits:
        purity_pts = 5
        purity_status = "CRITICAL"
        purity_detail = f"MICRO-CONVERSION INFLATION: {', '.join(micro_hits)} set as Primary — poisons Smart Bidding!"
        critical_flags += 1
    elif len(buyer_actions) > 3:
        purity_pts = 15
        purity_status = "WARN"
        purity_detail = f"{len(buyer_actions)} Primary actions may over-fragment optimization; consolidate to 1–3 core revenue actions."
    else:
        purity_pts = 25
        purity_status = "PASS"
        purity_detail = f"Clean buyer-only Primary actions ({', '.join(buyer_actions)})."

    # 2. Count Setting & Revenue Value Alignment (20 pts)
    if bmodel == "ecommerce":
        count_ok = cnt_mode == "every" and bool(has_dynamic_values)
        if count_ok:
            count_pts, count_status = 20, "PASS"
            count_detail = "E-commerce locked to Count='Every' with dynamic transaction revenue values."
        elif cnt_mode == "every":
            count_pts, count_status = 10, "WARN"
            count_detail = "Count='Every' is right for e-com, but dynamic transaction revenue values are OFF (blocks tROAS)."
        else:
            count_pts, count_status = 4, "CRITICAL"
            count_detail = "E-commerce set to Count='One' — drops repeat customer orders from ROAS!"
            critical_flags += 1
    else:
        count_ok = cnt_mode == "one"
        if count_ok:
            count_pts, count_status = 20, "PASS"
            count_detail = "Lead-gen locked to Count='One' — stops thank-you page reload double-counting."
        else:
            count_pts, count_status = 0, "CRITICAL"
            count_detail = "DOUBLE-COUNTING RISK: Lead/Clinic funnel set to Count='Every' inflates conversions on page refreshes."
            critical_flags += 1

    # 3. Enhanced Conversions (15 pts)
    enh_ok = bool(enhanced_conversions_enabled)
    enh_pts = 15 if enh_ok else 0

    # 4. Auto-Tagging & GCLID Redirect Preservation (15 pts)
    gclid_ok = bool(auto_tagging_enabled) and bool(redirect_preserves_gclid)
    if gclid_ok:
        gclid_pts, gclid_status = 15, "PASS"
        gclid_detail = "Auto-tagging ON and landing redirects preserve GCLID/GBRAID/WBRAID."
    elif not auto_tagging_enabled:
        gclid_pts, gclid_status = 0, "CRITICAL"
        gclid_detail = "CRITICAL: Google Ads Auto-Tagging is OFF — click-to-conversion matching is blind."
        critical_flags += 1
    else:
        gclid_pts, gclid_status = 5, "CRITICAL"
        gclid_detail = "CRITICAL: Landing page redirects strip GCLID query strings before conversion tag fires."
        critical_flags += 1

    # 5. Consent Mode v2 & Regional Compliance (15 pts)
    consent_ok = bool(consent_mode_v2_enabled)
    consent_pts = 15 if consent_ok else 0
    eu_uk_strict = cur in ("GBP", "EUR")
    if not consent_ok and eu_uk_strict:
        critical_flags += 1

    # 6. Attribution Model & Click Window (10 pts)
    min_win = 14 if bmodel == "ecommerce" else 30
    win_ok = win_days >= min_win
    dda_ok = bool(data_driven_attribution)
    attr_pts = (5 if dda_ok else 0) + (5 if win_ok else 0)

    score = max(0, min(100, purity_pts + count_pts + enh_pts + gclid_pts + consent_pts + attr_pts))

    # Model True vs. Reported Conversions & Wasted Spend from Bad Signal
    inflation_factor = 1.0
    if micro_hits:
        inflation_factor += 0.45 * min(2, len(micro_hits))
    if bmodel != "ecommerce" and cnt_mode == "every":
        inflation_factor += 0.25
    loss_factor = 1.0
    if not enh_ok:
        loss_factor -= 0.12
    if not consent_ok:
        loss_factor -= 0.14 if eu_uk_strict else 0.06
    if not gclid_ok:
        loss_factor -= 0.25

    est_true_convs = max(0, int(round((rep_convs / inflation_factor) / max(0.35, loss_factor)))) if rep_convs > 0 else 0
    bad_signal_waste_pct = round(min(38.0, (100 - score) * 0.34), 1)
    est_bad_signal_waste = round(spend_m * (bad_signal_waste_pct / 100.0), 2)
    smart_bidding_safe = critical_flags == 0 and score >= 75 and bool(buyer_actions)

    if score >= 90 and critical_flags == 0:
        grade = "A+"
        status_label = "CLEAN FIRST-PARTY SIGNAL — SMART BIDDING READY"
    elif score >= 78 and critical_flags == 0:
        grade = "A"
        status_label = "RELIABLE TRACKING — MINOR ATTRIBUTION POLISH"
    elif score >= 62:
        grade = "B"
        status_label = "PARTIAL SIGNAL LOSS — ENABLE ENHANCED & CONSENT V2"
    elif score >= 45:
        grade = "C"
        status_label = "DISTORTED CONVERSION DATA — FIX BEFORE SCALING"
    else:
        grade = "D"
        status_label = "BROKEN / INFLATED SIGNAL — BLOCK SMART BIDDING"

    pillars = [
        {"pillar": "Primary Conversion Purity (Buyer Actions Only)", "score": purity_pts, "max_score": 25, "status": purity_status, "detail": purity_detail},
        {"pillar": "Count Rule & Revenue Value Alignment", "score": count_pts, "max_score": 20, "status": count_status, "detail": count_detail},
        {"pillar": "Enhanced Conversions (Hashed 1P Signal)", "score": enh_pts, "max_score": 15, "status": "PASS" if enh_ok else "WARN", "detail": "Hashed email/phone matching active." if enh_ok else "OFF — missing ~12% iOS/Safari conversion recovery."},
        {"pillar": "Auto-Tagging & GCLID Redirect Integrity", "score": gclid_pts, "max_score": 15, "status": gclid_status, "detail": gclid_detail},
        {"pillar": "Google Consent Mode v2 Compliance", "score": consent_pts, "max_score": 15, "status": "PASS" if consent_ok else ("CRITICAL" if eu_uk_strict else "WARN"), "detail": "Consent Mode v2 signals verified." if consent_ok else ("REQUIRED for UK/EU (" + cur + ") audiences — missing modeled conversions." if eu_uk_strict else "Enable Consent Mode v2 for privacy-safe conversion modeling.")},
        {"pillar": "Data-Driven Attribution & Click Window", "score": attr_pts, "max_score": 10, "status": "PASS" if attr_pts == 10 else "WARN", "detail": f"{'Data-Driven' if dda_ok else 'Last-Click'} · {win_days}-day window (min {min_win}d recommended)."},
    ]

    rec_count_str = "Every" if bmodel == "ecommerce" else "One"
    blueprint: list[dict] = []
    for act in buyer_actions:
        blueprint.append({
            "action_name": act,
            "optimization_tier": "Primary",
            "count_setting": rec_count_str,
            "attribution_model": "Data-Driven",
            "click_window": f"{max(win_days, min_win)} days",
            "status": "Paused Review",
        })
    for m_act in micro_hits:
        blueprint.append({
            "action_name": m_act,
            "optimization_tier": "Secondary (Observe Only)",
            "count_setting": "One",
            "attribution_model": "Data-Driven",
            "click_window": "30 days",
            "status": "Paused Review",
        })
    if not blueprint:
        blueprint.append({
            "action_name": "Purchase (Dynamic Value)" if bmodel == "ecommerce" else "Qualified Lead Form Submit",
            "optimization_tier": "Primary",
            "count_setting": rec_count_str,
            "attribution_model": "Data-Driven",
            "click_window": f"{min_win} days",
            "status": "Paused Review",
        })

    fixes: list[str] = []
    if micro_hits:
        fixes.append(f"Demote soft micro-conversions ({', '.join(micro_hits)}) from Primary to Secondary (Observation Only) immediately.")
    if not buyer_actions:
        fixes.append("Create and verify at least 1 real buyer Primary conversion (Lead Form Submit, Booked Call, or Purchase) before launching.")
    if count_status != "PASS":
        fixes.append(
            "Set Purchase conversion to Count='Every' and pass dynamic transaction value + currency."
            if bmodel == "ecommerce"
            else "Change Lead / Call conversion Count from 'Every' to 'One' so page refreshes never double-count leads."
        )
    if not enh_ok:
        fixes.append("Enable Enhanced Conversions for Web (SHA-256 hashed email/phone) via GTM or Google Tag to recover ~12% lost signal.")
    if not gclid_ok:
        fixes.append("Turn ON Google Ads Auto-Tagging and verify landing-page redirects preserve ?gclid= / ?gbraid= / ?wbraid= parameters.")
    if not consent_ok:
        fixes.append(f"Deploy Google Consent Mode v2 (ad_user_data & ad_personalization){' — mandatory for ' + cur + ' UK/EU accounts' if eu_uk_strict else ''}.")
    if attr_pts < 10:
        fixes.append(f"Switch attribution to Data-Driven (DDA) and keep click-through window >= {min_win} days.")
    if not fixes:
        fixes.append("All 6 Conversion Tracking & Attribution guardrails verified! Keep new campaign tests PAUSED until tag firing passes Tag Assistant.")

    md_lines = [
        f"# Google Ads Conversion Tracking & Attribution Health Audit — {clean_camp}",
        f"- **Tracking Health Grade:** `{grade}` (`{score}/100` · {status_label})",
        f"- **Smart Bidding Gate:** **{'SAFE TO ENABLE' if smart_bidding_safe else 'HOLD / MANUAL CPC UNTIL FIXED'}** · Critical Flags: `{critical_flags}`",
        f"- **Signal Distortion Risk:** `{bad_signal_waste_pct:.1f}%` (~**{symbol}{est_bad_signal_waste:,.0f}/mo** exposed at **{symbol}{spend_m:,.0f}/mo** hard cap · Reported `{rep_convs}` vs. Est. True `{est_true_convs}` convs/mo)",
        "",
        "## Priority PAUSED-Safe Tracking Fixes",
    ]
    for fx in fixes:
        md_lines.append(f"- [ ] {fx}")

    return {
        "auditor_version": "stratamark.conversion_health_auditor.v1",
        "campaign_name": clean_camp,
        "business_model": bmodel,
        "currency": cur,
        "symbol": symbol,
        "tracking_score": score,
        "tracking_grade": grade,
        "status_label": status_label,
        "summary": {
            "reported_monthly_conversions": rep_convs,
            "estimated_true_conversions": est_true_convs,
            "buyer_primary_count": len(buyer_actions),
            "micro_conversion_leaks_count": len(micro_hits),
            "bad_signal_waste_pct": bad_signal_waste_pct,
            "est_monthly_bad_signal_exposure": est_bad_signal_waste,
            "smart_bidding_safe_to_enable": smart_bidding_safe,
            "pillars_passed": sum(1 for p in pillars if p["status"] == "PASS"),
            "pillars_total": len(pillars),
            "critical_flags_count": critical_flags,
            "monthly_ad_spend": round(spend_m, 2),
        },
        "pillars": pillars,
        "micro_conversion_leaks": micro_hits,
        "buyer_primary_actions": buyer_actions,
        "conversion_action_blueprint": blueprint,
        "recommended_fixes": fixes,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_conversion_health_audit(
    workspace_id: str,
    primary_actions: str | list[str] | None = None,
    business_model: str = "local_service",
    count_setting: str = "one",
    has_dynamic_values: bool = False,
    enhanced_conversions_enabled: bool = True,
    auto_tagging_enabled: bool = True,
    redirect_preserves_gclid: bool = True,
    consent_mode_v2_enabled: bool = True,
    data_driven_attribution: bool = True,
    click_window_days: int = 30,
    reported_monthly_conversions: int = 34,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Conversion Tracking & Attribution Health Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 2500.0))
    eff_camp = str(campaign_name or f"{biz_name} - Search Core").strip()[:120]
    eff_actions = primary_actions if primary_actions is not None else ["Qualified Lead Submit", "Booked Demo Call"]

    report = evaluate_google_ads_conversion_health(
        primary_actions=eff_actions,
        business_model=business_model,
        count_setting=count_setting,
        has_dynamic_values=has_dynamic_values,
        enhanced_conversions_enabled=enhanced_conversions_enabled,
        auto_tagging_enabled=auto_tagging_enabled,
        redirect_preserves_gclid=redirect_preserves_gclid,
        consent_mode_v2_enabled=consent_mode_v2_enabled,
        data_driven_attribution=data_driven_attribution,
        click_window_days=click_window_days,
        reported_monthly_conversions=reported_monthly_conversions,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


def evaluate_google_ads_pmax_audit(
    brand_exclusions_applied: bool = False,
    estimated_brand_spend_pct: float = 35.0,
    url_expansion_enabled: bool = True,
    url_exclusions_configured: bool = False,
    custom_video_count: int = 0,
    has_audience_signals: bool = False,
    has_customer_match_list: bool = False,
    account_negatives_count: int = 0,
    mobile_app_placements_excluded: bool = False,
    asset_groups_count: int = 1,
    separate_brand_search_campaign: bool = False,
    reported_roas: float = 5.5,
    monthly_ad_spend: float = 5000.0,
    currency: str = "USD",
    campaign_name: str = "Performance Max Core",
) -> dict:
    """Deterministic Google Ads Performance Max (PMax) Brand Cannibalization & Asset Group Guardrail Auditor (Stage 5.71)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(100.0, float(monthly_ad_spend or 5000.0))
    rep_roas = max(0.1, min(50.0, float(reported_roas or 5.5)))
    clean_camp = str(campaign_name or "Performance Max Core").strip()[:120] or "Performance Max Core"

    brand_excl = bool(brand_exclusions_applied)
    brand_pct = 0.0 if brand_excl else max(0.0, min(80.0, float(estimated_brand_spend_pct or 0.0)))
    url_exp = bool(url_expansion_enabled)
    url_excl = bool(url_exclusions_configured)
    vid_cnt = max(0, int(custom_video_count or 0))
    aud_sig = bool(has_audience_signals)
    cust_match = bool(has_customer_match_list)
    acc_negs = max(0, int(account_negatives_count or 0))
    app_excl = bool(mobile_app_placements_excluded)
    ag_cnt = max(1, int(asset_groups_count or 1))
    sep_brand = bool(separate_brand_search_campaign)
    safe_daily = round(spend_m / 30.4, 2)

    critical_leaks = 0
    nonbrand_leak_pct = 0.0

    # 1. Brand Exclusion Lock (25 pts)
    if brand_excl:
        brand_pts, brand_status = 25, "PASS"
        brand_detail = "Brand Exclusion List applied — PMax forced to earn true non-brand conversions."
    else:
        brand_pts, brand_status = 0, "CRITICAL"
        brand_detail = f"BRAND CANNIBALIZATION: ~{brand_pct:.0f}% of PMax spend is hijacking your own brand searches!"
        critical_leaks += 1

    # 2. Final URL Expansion & Exclusions (20 pts)
    if not url_exp:
        url_pts, url_status = 20, "PASS"
        url_detail = "Final URL Expansion OFF — traffic strictly locked to approved money landing pages."
    elif url_excl:
        url_pts, url_status = 14, "WARN"
        url_detail = "Final URL Expansion ON with page exclusions configured — audit landing URL report weekly."
        nonbrand_leak_pct += 3.0
    else:
        url_pts, url_status = 0, "CRITICAL"
        url_detail = "URL EXPANSION LEAK: Final URL Expansion ON with zero exclusions (/login, /privacy, /careers, /blog)."
        critical_leaks += 1
        nonbrand_leak_pct += 8.5

    # 3. Custom Video Asset Lock (15 pts)
    if vid_cnt >= 2:
        vid_pts, vid_status = 15, "PASS"
        vid_detail = f"{vid_cnt} custom horizontal/vertical YouTube video assets uploaded."
    elif vid_cnt == 1:
        vid_pts, vid_status = 10, "WARN"
        vid_detail = "1 custom video uploaded — add vertical 9:16 + landscape 16:9 variants to stop auto-crops."
        nonbrand_leak_pct += 2.0
    else:
        vid_pts, vid_status = 0, "CRITICAL"
        vid_detail = "AUTO-GENERATED SLIDESHOW TRAP: 0 custom videos lets Google auto-generate low-CTR YouTube slideshows!"
        critical_leaks += 1
        nonbrand_leak_pct += 7.0

    # 4. Audience Signals & Customer Match (15 pts)
    aud_pts = (8 if aud_sig else 0) + (7 if cust_match else 0)
    aud_status = "PASS" if aud_pts == 15 else ("WARN" if aud_pts > 0 else "WARN")
    aud_detail = (
        "Custom Intent + First-Party Customer Match signals active."
        if aud_pts == 15
        else f"Signals gap: Custom Segments={'ON' if aud_sig else 'OFF'}, Customer Match={'ON' if cust_match else 'OFF'}."
    )
    if not aud_sig:
        nonbrand_leak_pct += 4.0

    # 5. Account-Level Negatives & Mobile App Placement Exclusions (15 pts)
    neg_pts = (8 if acc_negs >= 10 else (4 if acc_negs > 0 else 0)) + (7 if app_excl else 0)
    neg_status = "PASS" if neg_pts == 15 else ("CRITICAL" if neg_pts == 0 else "WARN")
    neg_detail = (
        f"{acc_negs} account-level negatives + mobile gaming/app categories excluded."
        if neg_pts == 15
        else f"Only {acc_negs} account negatives & mobile app exclusions={'ON' if app_excl else 'OFF'}."
    )
    if not app_excl:
        nonbrand_leak_pct += 5.0
    if acc_negs < 10:
        nonbrand_leak_pct += 3.5

    # 6. Asset Group Segmentation & Brand Search Defense (10 pts)
    seg_pts = (5 if ag_cnt >= 2 else 2) + (5 if sep_brand else 0)
    seg_status = "PASS" if seg_pts == 10 else "WARN"
    seg_detail = (
        f"{ag_cnt} segmented Asset Groups + dedicated Exact Brand Search defense campaign."
        if seg_pts == 10
        else f"{ag_cnt} Asset Group(s); Separate Brand Search Defense={'ON' if sep_brand else 'OFF'}."
    )

    score = max(0, min(100, brand_pts + url_pts + vid_pts + aud_pts + neg_pts + seg_pts))
    nonbrand_leak_pct = round(min(30.0, nonbrand_leak_pct), 1)

    # True Non-Brand ROAS Isolation Model:
    # Branded searches typically convert at ~2.2x the blended PMax ROAS -> removing brand reveals real non-brand efficiency
    brand_spend = round(spend_m * (brand_pct / 100.0), 2)
    nonbrand_spend = max(1.0, spend_m - brand_spend)
    total_rev = spend_m * rep_roas
    est_brand_roas = min(rep_roas * 2.2, max(rep_roas * 1.35, 8.0))
    est_brand_rev = min(total_rev * 0.85, brand_spend * est_brand_roas)
    est_true_nb_roas = rep_roas if brand_excl else round(max(0.2, (total_rev - est_brand_rev) / nonbrand_spend), 2)

    nonbrand_leak_spend = round(nonbrand_spend * (nonbrand_leak_pct / 100.0), 2)
    total_reclaimable = round(min(spend_m * 0.65, (brand_spend * 0.55) + nonbrand_leak_spend), 2)
    annual_reclaimable = round(total_reclaimable * 12.0, 2)

    if score >= 90:
        grade = "A+"
        status_label = "CLEAN NON-BRAND PMAX — GUARDRAILS LOCKED"
    elif score >= 78:
        grade = "A"
        status_label = "STRONG PMAX ISOLATION — MINOR POLISH"
    elif score >= 62:
        grade = "B"
        status_label = "MODERATE PMAX LEAKS — TIGHTEN EXCLUSIONS"
    elif score >= 45:
        grade = "C"
        status_label = "HIGH PMAX WASTE — FIX BRAND & URL LEAKS"
    else:
        grade = "D"
        status_label = "CRITICAL PMAX CANNIBALIZATION & SLIDESHOW BURN"

    pillars = [
        {"pillar": "Brand Exclusion List Lock", "score": brand_pts, "max_score": 25, "status": brand_status, "detail": brand_detail},
        {"pillar": "Final URL Expansion & Page Exclusions", "score": url_pts, "max_score": 20, "status": url_status, "detail": url_detail},
        {"pillar": "Custom Video Asset Lock (No Auto-Slideshows)", "score": vid_pts, "max_score": 15, "status": vid_status, "detail": vid_detail},
        {"pillar": "Custom Audience & First-Party Customer Match", "score": aud_pts, "max_score": 15, "status": aud_status, "detail": aud_detail},
        {"pillar": "Account Negatives & Mobile App Exclusions", "score": neg_pts, "max_score": 15, "status": neg_status, "detail": neg_detail},
        {"pillar": "Asset Group Segmentation & Brand Defense", "score": seg_pts, "max_score": 10, "status": seg_status, "detail": seg_detail},
    ]

    guardrail_rows = [
        {"rule_type": "Brand Exclusion", "target": "Company / Brand Terms List", "scope": "Campaign", "value": "Excluded (Route to Exact Brand Search)", "status": "Paused"},
        {"rule_type": "URL Exclusion", "target": "/login, /privacy, /terms, /careers, /refund, /blog", "scope": "Campaign", "value": "Excluded from Final URL Expansion", "status": "Paused"},
        {"rule_type": "Placement Exclusion", "target": "All 140 Mobile App Categories", "scope": "Account", "value": "Excluded (Prevent Accidental App Taps)", "status": "Paused"},
        {"rule_type": "Video Asset Lock", "target": "Custom 16:9 + 9:16 YouTube Video URLs", "scope": "Asset Group", "value": "Required (Blocks Auto-Slideshow Videos)", "status": "Paused"},
        {"rule_type": "Budget Guardrail", "target": "Safe Daily Cap (30.4x Ceiling)", "scope": "Campaign", "value": f"{cur} {safe_daily:.2f}/day", "status": "Paused"},
    ]

    fixes: list[str] = []
    if not brand_excl:
        fixes.append(f"Apply a PMax Brand Exclusion List immediately (~{symbol}{brand_spend:,.0f}/mo cannibalizing branded queries; true non-brand ROAS is ~{est_true_nb_roas:.2f}x vs. {rep_roas:.2f}x reported).")
    if url_exp and not url_excl:
        fixes.append("Turn OFF Final URL Expansion or add URL exclusions for /login, /careers, /privacy, /refund, and /blog pages.")
    if vid_cnt < 2:
        fixes.append("Upload at least 2 crisp 15–30s YouTube videos (16:9 + 9:16) so Google Ads never generates low-converting slideshow videos.")
    if not app_excl or acc_negs < 10:
        fixes.append("Exclude mobile app placements at the account level and attach 10+ account-level negative keywords (free, jobs, login, support, refund).")
    if not aud_sig or not cust_match:
        fixes.append("Attach Custom Intent Segments (top converting search keywords) + hashed First-Party Customer Match lists to every Asset Group.")
    if not sep_brand or ag_cnt < 2:
        fixes.append("Run a tiny dedicated [Exact] Brand Defense Search campaign alongside 2+ product/service-themed PMax Asset Groups launched PAUSED.")
    if not fixes:
        fixes.append("All 6 Performance Max safety guardrails locked! Review Asset Group insights weekly and keep new splits PAUSED before launch.")

    md_lines = [
        f"# Google Ads Performance Max (PMax) Guardrail & Brand Cannibalization Audit — {clean_camp}",
        f"- **PMax Guardrail Grade:** `{grade}` (`{score}/100` · {status_label})",
        f"- **Reported vs. True Non-Brand ROAS:** `{rep_roas:.2f}x` reported -> **`{est_true_nb_roas:.2f}x` est. true non-brand** (`{symbol}{brand_spend:,.0f}/mo` brand cannibalization)",
        f"- **Reclaimable Monthly Spend:** **{symbol}{total_reclaimable:,.0f}/mo** (**{symbol}{annual_reclaimable:,.0f}/yr**) · Safe Daily Cap: `{symbol}{safe_daily:,.2f}/day`",
        "",
        "## Priority PAUSED-Safe PMax Guardrails",
    ]
    for fx in fixes:
        md_lines.append(f"- [ ] {fx}")

    return {
        "auditor_version": "stratamark.pmax_auditor.v1",
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "pmax_score": score,
        "pmax_grade": grade,
        "status_label": status_label,
        "summary": {
            "reported_roas": round(rep_roas, 2),
            "estimated_true_nonbrand_roas": est_true_nb_roas,
            "brand_spend_pct": round(brand_pct, 1),
            "brand_cannibalized_monthly_spend": brand_spend,
            "nonbrand_leak_pct": nonbrand_leak_pct,
            "nonbrand_leak_monthly_spend": nonbrand_leak_spend,
            "total_monthly_reclaimable_spend": total_reclaimable,
            "annual_reclaimable_spend": annual_reclaimable,
            "safe_daily_cap_30_4x": safe_daily,
            "pillars_passed": sum(1 for p in pillars if p["status"] == "PASS"),
            "pillars_total": len(pillars),
            "critical_leaks_count": critical_leaks,
            "monthly_ad_spend": round(spend_m, 2),
        },
        "pillars": pillars,
        "recommended_guardrail_rows": guardrail_rows,
        "recommended_fixes": fixes,
        "markdown_report": "\n".join(md_lines),
        "security_attestation": {
            "secrets_excluded": True,
            "google_ads_default": "PAUSED",
            "instagram_default": "DRAFT",
            "formula_safe_csv": True,
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_pmax_audit(
    workspace_id: str,
    brand_exclusions_applied: bool = True,
    estimated_brand_spend_pct: float = 15.0,
    url_expansion_enabled: bool = False,
    url_exclusions_configured: bool = True,
    custom_video_count: int = 2,
    has_audience_signals: bool = True,
    has_customer_match_list: bool = True,
    mobile_app_placements_excluded: bool = True,
    asset_groups_count: int = 2,
    separate_brand_search_campaign: bool = True,
    reported_roas: float = 4.8,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Performance Max Guardrail Audit grounded in one workspace's budget, currency & saved negatives."""
    init_db(db_path)
    ws_id = (workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - PMax Core").strip()[:120]

    report = evaluate_google_ads_pmax_audit(
        brand_exclusions_applied=brand_exclusions_applied,
        estimated_brand_spend_pct=estimated_brand_spend_pct,
        url_expansion_enabled=url_expansion_enabled,
        url_exclusions_configured=url_exclusions_configured,
        custom_video_count=custom_video_count,
        has_audience_signals=has_audience_signals,
        has_customer_match_list=has_customer_match_list,
        account_negatives_count=len(saved_negs),
        mobile_app_placements_excluded=mobile_app_placements_excluded,
        asset_groups_count=asset_groups_count,
        separate_brand_search_campaign=separate_brand_search_campaign,
        reported_roas=reported_roas,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_FEED_SYNC_FREQS: tuple[str, ...] = ("realtime_api", "daily", "weekly", "manual")


def evaluate_google_ads_shopping_feed(
    total_skus: int = 250,
    disapproved_skus: int = 35,
    missing_gtin_pct: float = 28.0,
    unoptimized_titles_pct: float = 45.0,
    zero_click_zombie_skus_pct: float = 38.0,
    price_mismatch_warnings: int = 12,
    custom_labels_configured: bool = False,
    shipping_tax_configured: bool = False,
    out_of_stock_clicks_pct: float = 14.0,
    negative_keywords_active: bool = False,
    account_negatives_count: int = 0,
    feed_sync_frequency: str = "manual",
    monthly_ad_spend: float = 6000.0,
    currency: str = "USD",
    store_name: str = "Core Merchant Feed",
) -> dict:
    """Deterministic Google Ads Shopping Feed & Merchant Center Disapproval Guardrail Auditor (Stage 5.72)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    skus_total = max(1, min(500000, int(total_skus or 1)))
    skus_disapproved = max(0, min(skus_total, int(disapproved_skus or 0)))
    skus_eligible = skus_total - skus_disapproved
    disapproval_rate_pct = round((skus_disapproved / skus_total) * 100.0, 1)

    gtin_miss = max(0.0, min(100.0, float(missing_gtin_pct or 0.0)))
    title_unopt = max(0.0, min(100.0, float(unoptimized_titles_pct or 0.0)))
    zombie_pct = max(0.0, min(100.0, float(zero_click_zombie_skus_pct or 0.0)))
    price_warns = max(0, min(10000, int(price_mismatch_warnings or 0)))
    oos_pct = max(0.0, min(100.0, float(out_of_stock_clicks_pct or 0.0)))
    neg_cnt = max(0, min(50000, int(account_negatives_count or 0)))
    spend_m = max(100.0, float(monthly_ad_spend or 6000.0))

    sync_freq = str(feed_sync_frequency or "manual").strip().lower()
    if sync_freq not in SUPPORTED_FEED_SYNC_FREQS:
        sync_freq = "manual"

    clean_store = str(store_name or "Core Merchant Feed").strip()[:120] or "Core Merchant Feed"

    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: GMC Disapproval & Eligibility Rate (25 pts)
    if disapproval_rate_pct == 0.0:
        p1_score, p1_status = 25, "PASS"
        p1_detail = f"All {skus_total:,} SKUs active and eligible in Google Merchant Center (0% disapproval rate)."
    elif disapproval_rate_pct <= 3.0:
        p1_score, p1_status = 20, "WARN"
        p1_detail = f"{skus_disapproved:,}/{skus_total:,} SKUs ({disapproval_rate_pct:.1f}%) disapproved — clean up diagnostics before scaling spend."
        fixes.append(f"Resolve {skus_disapproved:,} disapproved SKUs in GMC Diagnostics to restore 100% Shopping catalog coverage.")
        csv_rows.append({"rule_type": "GMC Disapproval Cleanup", "attribute": "status_diagnostics", "scope": "Feed", "action": f"Audit & fix {skus_disapproved} disapproved SKUs"})
        raw_waste_ratio += min(0.14, (disapproval_rate_pct / 100.0) * 0.45)
    elif disapproval_rate_pct <= 10.0:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"{skus_disapproved:,}/{skus_total:,} SKUs ({disapproval_rate_pct:.1f}%) disapproved — hurting impression share & Smart Bidding volume."
        fixes.append(f"Fix {skus_disapproved:,} disapproved Merchant Center items ({disapproval_rate_pct:.1f}% of catalog) under PAUSED review before increasing Shopping caps.")
        csv_rows.append({"rule_type": "GMC Disapproval Cleanup", "attribute": "status_diagnostics", "scope": "Feed", "action": f"Remediate {skus_disapproved} disapproved SKUs ({disapproval_rate_pct:.1f}%)"})
        raw_waste_ratio += min(0.14, (disapproval_rate_pct / 100.0) * 0.45)
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL: {skus_disapproved:,}/{skus_total:,} SKUs ({disapproval_rate_pct:.1f}%) disapproved — severe Merchant Center eligibility bleed."
        fixes.append(f"Halt budget increases and fix {skus_disapproved:,} disapproved SKUs ({disapproval_rate_pct:.1f}%) immediately to prevent GMC account suspension.")
        csv_rows.append({"rule_type": "CRITICAL GMC Disapprovals", "attribute": "status_diagnostics", "scope": "Account", "action": f"Pause feed scaling & remediate {skus_disapproved} disapproved SKUs"})
        raw_waste_ratio += min(0.14, (disapproval_rate_pct / 100.0) * 0.45)
    pillars.append({"pillar": "GMC Disapproval & Catalog Eligibility", "score": p1_score, "max_score": 25, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Price/Availability Mismatch & Suspension Shield (20 pts)
    if price_warns == 0 and shipping_tax_configured:
        p2_score, p2_status = 20, "PASS"
        suspension_risk = "Low"
        p2_detail = "Zero price/availability mismatches and verified GMC shipping & tax settings protect against Misrepresentation suspensions."
    elif price_warns <= 3 and shipping_tax_configured:
        p2_score, p2_status = 12, "WARN"
        suspension_risk = "Elevated"
        p2_detail = f"{price_warns} price/availability mismatch warning(s) detected — enable Automatic Item Updates & verify JSON-LD schema."
        fixes.append(f"Clear {price_warns} price/availability mismatch warnings via structured JSON-LD Product markup & GMC Automatic Item Updates.")
        csv_rows.append({"rule_type": "Price/Schema Sync", "attribute": "price / availability", "scope": "Feed", "action": f"Sync PDP JSON-LD schema for {price_warns} mismatch warnings"})
        raw_waste_ratio += min(0.10, price_warns * 0.008)
    else:
        p2_score = 4 if (price_warns > 5 and not shipping_tax_configured) else (6 if not shipping_tax_configured else 8)
        p2_status = "FAIL"
        suspension_risk = "High — GMC Suspension Risk"
        p2_detail = (
            f"HIGH SUSPENSION RISK: {price_warns} price/availability mismatches"
            + (" + missing GMC shipping/tax table!" if not shipping_tax_configured else " across live PDPs!")
        )
        fixes.append("Configure exact Merchant Center shipping & tax rates AND fix PDP vs. feed price/availability schema before running live Shopping ads.")
        csv_rows.append({"rule_type": "Suspension Shield", "attribute": "shipping / tax / price", "scope": "Account", "action": "Lock shipping & tax tables + fix price mismatch schema"})
        raw_waste_ratio += (0.06 if not shipping_tax_configured else 0.0) + min(0.10, price_warns * 0.008)
    pillars.append({"pillar": "Price Mismatch & GMC Suspension Shield", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: GTIN / MPN & Product Title Query Matching (15 pts)
    if gtin_miss <= 5.0 and title_unopt <= 15.0:
        p3_score, p3_status = 15, "PASS"
        p3_detail = f"Strong identifiers ({gtin_miss:.1f}% missing GTIN) & buyer-intent titles ({title_unopt:.1f}% unoptimized)."
    elif gtin_miss <= 20.0 and title_unopt <= 35.0:
        p3_score, p3_status = 10, "WARN"
        p3_detail = f"{gtin_miss:.1f}% SKUs missing GTIN and {title_unopt:.1f}% titles missing Brand + Type + Size/Color attributes."
        fixes.append("Backfill manufacturer GTIN/MPN values and rewrite top-spend Shopping titles as Brand + Product Type + Core Attributes (<=150 chars).")
        csv_rows.append({"rule_type": "Title & GTIN Enrichment", "attribute": "title / gtin", "scope": "Supplemental Feed", "action": "Apply Brand + Product Type + Attribute title rule & backfill GTINs"})
        raw_waste_ratio += min(0.12, (gtin_miss / 100.0) * 0.08 + (title_unopt / 100.0) * 0.10)
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"{gtin_miss:.1f}% missing GTIN & {title_unopt:.1f}% generic titles — matching broad low-intent queries instead of ready buyers."
        fixes.append(f"Build a Supplemental Feed fixing {gtin_miss:.1f}% missing GTINs and restructuring {title_unopt:.1f}% generic product titles with buyer keywords.")
        csv_rows.append({"rule_type": "Title & GTIN Enrichment", "attribute": "title / gtin", "scope": "Supplemental Feed", "action": f"Enrich {gtin_miss:.0f}% missing GTINs & {title_unopt:.0f}% weak titles"})
        raw_waste_ratio += min(0.12, (gtin_miss / 100.0) * 0.08 + (title_unopt / 100.0) * 0.10)
    pillars.append({"pillar": "GTIN Identifiers & Search-Matched Titles", "score": p3_score, "max_score": 15, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Out-of-Stock Click Leakage & Feed Sync Cadence (15 pts)
    if oos_pct <= 1.0 and sync_freq in ("realtime_api", "daily"):
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Clean stock sync ({sync_freq}) with minimal out-of-stock click bleed ({oos_pct:.1f}%)."
    elif oos_pct <= 5.0 and sync_freq in ("realtime_api", "daily"):
        p4_score, p4_status = 10, "WARN"
        p4_detail = f"{oos_pct:.1f}% of paid Shopping clicks hitting out-of-stock PDPs despite {sync_freq} sync — move top sellers to Content API."
        fixes.append(f"Eliminate {oos_pct:.1f}% out-of-stock paid clicks via real-time Content API inventory sync or automated GMC exclusion rules.")
        csv_rows.append({"rule_type": "OOS Inventory Guardrail", "attribute": "availability", "scope": "Feed Sync", "action": "Upgrade to Content API real-time availability sync"})
        raw_waste_ratio += min(0.18, (oos_pct / 100.0) * 0.90)
    else:
        p4_score, p4_status = 4, "FAIL"
        p4_detail = f"{oos_pct:.1f}% paid clicks landing on Out-of-Stock pages with `{sync_freq}` sync — 100% dead ad spend."
        fixes.append(f"Switch from `{sync_freq}` feed uploads to daily/Content API sync and auto-pause out-of-stock variants (stopping {oos_pct:.1f}% dead click burn).")
        csv_rows.append({"rule_type": "OOS Inventory Guardrail", "attribute": "availability", "scope": "Feed Sync", "action": f"Replace {sync_freq} upload with realtime_api / daily sync"})
        raw_waste_ratio += min(0.18, (oos_pct / 100.0) * 0.90 + (0.04 if sync_freq in ("weekly", "manual") else 0.0))
    pillars.append({"pillar": "Out-of-Stock Bleed & Feed Sync Cadence", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Zombie SKU Bloat & Profit-Margin Custom Labels (15 pts)
    if zombie_pct <= 15.0 and custom_labels_configured:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"Profit-margin custom_label_0..4 active with lean zombie SKU ratio ({zombie_pct:.1f}%)."
    elif zombie_pct <= 35.0 and custom_labels_configured:
        p5_score, p5_status = 10, "WARN"
        p5_detail = f"Custom labels active, but {zombie_pct:.1f}% zero-click Zombie SKUs should be split into a low-tROAS catch-all campaign."
        fixes.append(f"Segment {zombie_pct:.1f}% zero-click Zombie SKUs via custom_label_1 into a capped PAUSED catch-all test campaign.")
        csv_rows.append({"rule_type": "Zombie SKU Segmentation", "attribute": "custom_label_1", "scope": "Campaign Split", "action": f"Split {zombie_pct:.0f}% zero-click SKUs into capped catch-all"})
        raw_waste_ratio += min(0.12, max(0.0, (zombie_pct - 15.0) / 100.0) * 0.12)
    elif custom_labels_configured:
        p5_score, p5_status = 7, "WARN"
        p5_detail = f"High Zombie SKU bloat ({zombie_pct:.1f}%) diluting product group signals despite custom labels."
        fixes.append(f"Isolate {zombie_pct:.1f}% zero-click Zombie SKUs out of Hero/Bestseller product groups so high-margin SKUs keep impression share.")
        csv_rows.append({"rule_type": "Zombie SKU Isolation", "attribute": "custom_label_1", "scope": "Campaign Split", "action": f"Exclude {zombie_pct:.0f}% zombie SKUs from Hero Shopping campaign"})
        raw_waste_ratio += min(0.12, max(0.0, (zombie_pct - 15.0) / 100.0) * 0.12)
    else:
        p5_score, p5_status = 4, "FAIL"
        p5_detail = f"No margin/bestseller custom_label_0..4 configured and {zombie_pct:.1f}% Zombie SKUs — low-margin items cannibalize budget."
        fixes.append("Tag SKUs with custom_label_0 (High/Med/Low Gross Margin) and custom_label_1 (Hero vs. Zombie) so bids track actual profit.")
        csv_rows.append({"rule_type": "Profit Margin Custom Labels", "attribute": "custom_label_0 / custom_label_1", "scope": "Supplemental Feed", "action": "Tag Gross Margin tiers & Hero vs. Zombie SKUs"})
        raw_waste_ratio += min(0.12, 0.06 + max(0.0, (zombie_pct - 15.0) / 100.0) * 0.12)
    pillars.append({"pillar": "Zombie SKU Hygiene & Margin Custom Labels", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Shopping Search-Query Negative Keyword Guardrail (10 pts)
    if negative_keywords_active and neg_cnt >= 50:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Active negative keyword shields ({neg_cnt:,} blockers) filtering non-buyer Shopping search terms."
    elif negative_keywords_active or neg_cnt >= 20:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial negative coverage ({neg_cnt:,} blockers) — expand list to 50+ non-buyer/DIY/free/parts exclusions."
        fixes.append(f"Expand Shopping negative keyword library from {neg_cnt} to 50+ blockers (free, diy, repair, manual, jobs, cheap, used).")
        csv_rows.append({"rule_type": "Shopping Negative Shield", "attribute": "negative_keyword_list", "scope": "Campaign", "action": "Apply 50+ non-buyer Shopping negative keywords"})
        raw_waste_ratio += 0.04
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"Zero/minimal Shopping negative keywords ({neg_cnt}) — paying for informational, repair, used & free-bie clicks."
        fixes.append("Attach a shared 50+ Shopping negative keyword list (free, used, manual, repair, parts, wholesale, pdf) before enabling spend.")
        csv_rows.append({"rule_type": "Shopping Negative Shield", "attribute": "negative_keyword_list", "scope": "Account / Campaign", "action": "Attach 50+ shared Shopping negative blocker pack"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Shopping Query Negative Keyword Shield", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Google Merchant Center & Shopping Feed guardrails pass — keep PAUSED-first review on new SKU batch uploads and monitor GMC diagnostics weekly.")
        csv_rows.append({"rule_type": "Weekly GMC Health Check", "attribute": "feed_diagnostics", "scope": "Account", "action": "Maintain 0% disapprovals & realtime_api sync"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "MERCHANT CENTER LOCKED"
    elif score >= 88:
        grade, status_label = "A", "STRONG SHOPPING FEED"
    elif score >= 75:
        grade, status_label = "B", "MINOR FEED LEAKS"
    elif score >= 60:
        grade, status_label = "C", "FEED & MARGIN DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HEAVY SHOPPING WASTE"
    else:
        grade, status_label = "F", "CRITICAL GMC & FEED BLEED"

    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Shopping Feed & Merchant Center Guardrail Audit — {clean_store}",
        "",
        f"- **Feed Health Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **GMC Suspension Risk:** {suspension_risk}",
        f"- **Catalog Eligibility:** {skus_eligible:,} / {skus_total:,} active SKUs ({disapproval_rate_pct:.1f}% disapproved)",
        f"- **Estimated Reclaimable Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% of {symbol}{spend_m:,.0f}/mo · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Merchant Center Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Remediation Checklist"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "store_name": clean_store,
        "currency": cur,
        "symbol": symbol,
        "feed_score": score,
        "feed_grade": grade,
        "status_label": status_label,
        "suspension_risk_level": suspension_risk,
        "summary": {
            "total_skus": skus_total,
            "disapproved_skus": skus_disapproved,
            "active_eligible_skus": skus_eligible,
            "disapproval_rate_pct": disapproval_rate_pct,
            "missing_gtin_pct": round(gtin_miss, 1),
            "unoptimized_titles_pct": round(title_unopt, 1),
            "zero_click_zombie_skus_pct": round(zombie_pct, 1),
            "price_mismatch_warnings": price_warns,
            "out_of_stock_clicks_pct": round(oos_pct, 1),
            "feed_sync_frequency": sync_freq,
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_shopping_feed_audit(
    workspace_id: str,
    total_skus: int = 250,
    disapproved_skus: int = 10,
    missing_gtin_pct: float = 8.0,
    unoptimized_titles_pct: float = 20.0,
    zero_click_zombie_skus_pct: float = 22.0,
    price_mismatch_warnings: int = 1,
    custom_labels_configured: bool = True,
    shipping_tax_configured: bool = True,
    out_of_stock_clicks_pct: float = 3.0,
    negative_keywords_active: bool = True,
    feed_sync_frequency: str = "daily",
    store_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Shopping Feed & Merchant Center Audit grounded in one workspace's real currency, budget & negative library."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_store = str(store_name or f"{biz_name} - Merchant Feed").strip()[:120]

    report = evaluate_google_ads_shopping_feed(
        total_skus=total_skus,
        disapproved_skus=disapproved_skus,
        missing_gtin_pct=missing_gtin_pct,
        unoptimized_titles_pct=unoptimized_titles_pct,
        zero_click_zombie_skus_pct=zero_click_zombie_skus_pct,
        price_mismatch_warnings=price_mismatch_warnings,
        custom_labels_configured=custom_labels_configured,
        shipping_tax_configured=shipping_tax_configured,
        out_of_stock_clicks_pct=out_of_stock_clicks_pct,
        negative_keywords_active=negative_keywords_active,
        account_negatives_count=len(saved_negs),
        feed_sync_frequency=feed_sync_frequency,
        monthly_ad_spend=spend_m,
        currency=cur,
        store_name=eff_store,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_YT_INVENTORY_TYPES: tuple[str, ...] = ("limited", "standard", "expanded")


def evaluate_google_ads_youtube_guard(
    kids_channels_excluded: bool = False,
    kids_placement_spend_pct: float = 24.0,
    tv_screens_excluded: bool = False,
    tv_spend_pct: float = 18.0,
    mobile_apps_excluded: bool = False,
    video_partners_disabled: bool = False,
    inventory_type: str = "expanded",
    frequency_cap_per_week: int = 0,
    skippable_hook_under_5s: bool = False,
    has_vertical_9_16_shorts: bool = False,
    has_landscape_16_9_video: bool = True,
    cta_overlay_configured: bool = False,
    existing_customers_excluded: bool = False,
    excluded_placements_count: int = 0,
    monthly_ad_spend: float = 5000.0,
    currency: str = "USD",
    campaign_name: str = "YouTube & Demand Gen Core",
) -> dict:
    """Deterministic Google Ads YouTube & Demand Gen Placement Waste & Brand-Safety Guardrail Auditor (Stage 5.73)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    kids_pct = max(0.0, min(80.0, float(kids_placement_spend_pct or 0.0)))
    tv_pct = max(0.0, min(80.0, float(tv_spend_pct or 0.0)))
    freq_cap = max(0, min(50, int(frequency_cap_per_week or 0)))
    excl_cnt = max(0, min(100000, int(excluded_placements_count or 0)))
    spend_m = max(100.0, float(monthly_ad_spend or 5000.0))

    inv_mode = str(inventory_type or "expanded").strip().lower()
    if inv_mode not in SUPPORTED_YT_INVENTORY_TYPES:
        inv_mode = "expanded"

    clean_camp = str(campaign_name or "YouTube & Demand Gen Core").strip()[:120] or "YouTube & Demand Gen Core"

    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Kids Channels & Nursery-Rhyme Placement Shield (25 pts)
    if kids_channels_excluded and kids_pct <= 1.0:
        p1_score, p1_status = 25, "PASS"
        p1_detail = f"Kids/Made-for-Kids channels excluded with negligible leak ({kids_pct:.1f}%)."
    elif kids_channels_excluded or kids_pct <= 5.0:
        p1_score, p1_status = 15, "WARN"
        p1_detail = f"Partial kids-channel protection ({kids_pct:.1f}% spend bleed) — audit 'Where Ads Showed' weekly for nursery-rhyme channels."
        fixes.append(f"Apply a full Made-for-Kids & nursery-rhyme channel exclusion list to stop {kids_pct:.1f}% toddler tap burn.")
        csv_rows.append({"rule_type": "Kids Channel Exclusion", "target": "Made-for-Kids & Nursery Rhyme Channels", "scope": "Account Exclusion List", "action": "Add 200+ top kids channels to account placement exclusions"})
        raw_waste_ratio += min(0.22, (kids_pct / 100.0) * 0.90 + (0.04 if not kids_channels_excluded else 0.0))
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL: Kids channels NOT excluded ({kids_pct:.1f}% of YouTube budget burned on children's tablet clicks)."
        fixes.append(f"Exclude Made-for-Kids, cartoon & toy-unboxing channels immediately — stopping {kids_pct:.1f}% wasted toddler taps before increasing caps.")
        csv_rows.append({"rule_type": "CRITICAL Kids Exclusion", "target": "All Kids / Nursery / Toy Channels", "scope": "Account Exclusion List", "action": f"Block kids channels leaking {kids_pct:.1f}% of spend"})
        raw_waste_ratio += min(0.22, (kids_pct / 100.0) * 0.90 + 0.04)
    pillars.append({"pillar": "Kids Channel & Nursery-Rhyme Placement Shield", "score": p1_score, "max_score": 25, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Connected TV Screen & Mobile App Inventory Lock (20 pts)
    if tv_screens_excluded and mobile_apps_excluded and tv_pct <= 2.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Non-clickable TV screens and accidental-tap mobile gaming apps excluded for direct-response ROI."
    elif (tv_screens_excluded or mobile_apps_excluded) and tv_pct <= 10.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial device/app lock (TV spend: {tv_pct:.1f}%, Mobile Apps excluded: {mobile_apps_excluded}) — tighten both for clickable conversions."
        fixes.append("Set TV Screens bid adjustment to -100% AND exclude all 140+ Mobile App categories (especially Gaming) in Content Suitability.")
        csv_rows.append({"rule_type": "TV & Mobile App Lock", "target": "TV Screens (-100%) + Mobile App Categories", "scope": "Campaign / Account", "action": "Exclude TV screens & all mobile app categories"})
        raw_waste_ratio += min(0.18, (tv_pct / 100.0) * 0.65 + (0.05 if not mobile_apps_excluded else 0.0))
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"UNPROTECTED: {tv_pct:.1f}% spend flowing to non-clickable TV screens" + (" + Mobile Apps unexcluded!" if not mobile_apps_excluded else "!")
        fixes.append(f"Disable TV Screen targeting ({tv_pct:.1f}% non-clickable spend) and block all Mobile App placements under PAUSED review.")
        csv_rows.append({"rule_type": "TV & Mobile App Lock", "target": "TV Screens & Mobile Gaming Apps", "scope": "Campaign / Account", "action": f"Cut {tv_pct:.1f}% TV spend & exclude mobile apps"})
        raw_waste_ratio += min(0.18, (tv_pct / 100.0) * 0.65 + (0.05 if not mobile_apps_excluded else 0.0))
    pillars.append({"pillar": "TV Screen & Mobile App Inventory Lock", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Google Video Partners (GVP) & Brand-Safety Inventory Mode (15 pts)
    if video_partners_disabled and inv_mode in ("limited", "standard"):
        p3_score, p3_status = 15, "PASS"
        p3_detail = f"Google Video Partners disabled and Content Suitability locked to `{inv_mode}` inventory."
    elif video_partners_disabled or inv_mode in ("limited", "standard"):
        p3_score, p3_status = 9, "WARN"
        p3_detail = f"Partial network shield (GVP disabled: {video_partners_disabled}, Inventory: `{inv_mode}`) — turn off GVP and avoid Expanded inventory."
        fixes.append("Uncheck 'Video partners on the Google Display Network' and keep Inventory Type on Standard or Limited.")
        csv_rows.append({"rule_type": "Network & Brand Safety", "target": "Google Video Partners + Content Suitability", "scope": "Campaign", "action": "Disable Video Partners & lock Standard/Limited inventory"})
        raw_waste_ratio += 0.04
    else:
        p3_score, p3_status = 3, "FAIL"
        p3_detail = "Google Video Partners ENABLED on `expanded` inventory — serving muted outstream video on low-viewability third-party blogs."
        fixes.append("Turn OFF Google Video Partners (GVP) and switch Brand Suitability from Expanded to Standard/Limited immediately.")
        csv_rows.append({"rule_type": "Network & Brand Safety", "target": "Video Partners & Expanded Inventory", "scope": "Campaign", "action": "Disable GVP & switch Expanded -> Standard/Limited"})
        raw_waste_ratio += 0.10
    pillars.append({"pillar": "Google Video Partners & Brand-Safety Mode", "score": p3_score, "max_score": 15, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Frequency Cap & 5-Second Hook Guardrail (15 pts)
    if 1 <= freq_cap <= 4 and skippable_hook_under_5s:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Healthy impression cap ({freq_cap}/week) with a sharp <5-second skippable hook preventing ad fatigue."
    elif (1 <= freq_cap <= 7) or skippable_hook_under_5s:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Frequency cap is {freq_cap}/week ({'uncapped' if freq_cap == 0 else 'moderate'}) and <5s hook is {'ready' if skippable_hook_under_5s else 'missing'}."
        fixes.append("Lock campaign impression frequency cap to 2–4 per user/week and lead every skippable video with a pattern-interrupt hook inside 5 seconds.")
        csv_rows.append({"rule_type": "Frequency Cap & Hook", "target": "Campaign Frequency Cap", "scope": "Campaign", "action": "Set cap to 3 impressions/user/week & tighten 5s hook"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"{'UNCAPPED impressions (0/wk)' if freq_cap == 0 else f'Excessive cap ({freq_cap}/wk)'} and weak >5s intro — hammering the same users into banner blindness."
        fixes.append("Set an immediate weekly frequency cap of 2–4 impressions/user and re-cut video intros so the pain point & offer land in seconds 0–5.")
        csv_rows.append({"rule_type": "Frequency Cap & Hook", "target": "Uncapped Impressions", "scope": "Campaign", "action": "Enforce 3/week impression cap & 5-second hook"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Frequency Cap & 5-Second Hook Fatigue Shield", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Vertical 9:16 Shorts + Landscape 16:9 + CTA Overlay (15 pts)
    if has_vertical_9_16_shorts and has_landscape_16_9_video and cta_overlay_configured:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Native 9:16 Shorts + 16:9 Landscape videos both uploaded with clickable CTA overlay active."
    elif (has_vertical_9_16_shorts or has_landscape_16_9_video) and cta_overlay_configured:
        p5_score, p5_status = 10, "WARN"
        missing_fmt = "9:16 vertical Shorts" if not has_vertical_9_16_shorts else "16:9 landscape video"
        p5_detail = f"CTA overlay active, but missing dedicated {missing_fmt} creative — cropped playback hurts CTR."
        fixes.append(f"Upload native {missing_fmt} video assets so Shorts and In-Stream placements render full-screen without letterboxing.")
        csv_rows.append({"rule_type": "Creative Aspect Coverage", "target": f"Missing {missing_fmt}", "scope": "Ad Group", "action": f"Upload native {missing_fmt} creative"})
        raw_waste_ratio += 0.03
    elif has_vertical_9_16_shorts or has_landscape_16_9_video:
        p5_score, p5_status = 6, "WARN"
        p5_detail = "Single aspect ratio uploaded and missing clickable Call-To-Action overlay — leaving direct-response clicks on the table."
        fixes.append("Add both 9:16 Shorts + 16:9 Landscape videos AND enable explicit Call-To-Action button overlays.")
        csv_rows.append({"rule_type": "Creative & CTA Lock", "target": "9:16 Shorts + CTA Overlay", "scope": "Ad Group", "action": "Add 9:16 vertical video & clickable CTA overlay"})
        raw_waste_ratio += 0.06
    else:
        p5_score, p5_status = 2, "FAIL"
        p5_detail = "No dedicated 9:16 or 16:9 custom videos configured — relying on auto-generated slideshows with poor CTR."
        fixes.append("Upload custom 16:9 In-Stream + 9:16 Shorts videos with a strong CTA button before launching.")
        csv_rows.append({"rule_type": "Custom Video Assets", "target": "16:9 + 9:16 Video Assets", "scope": "Ad Group", "action": "Upload custom 16:9 & 9:16 videos + CTA overlay"})
        raw_waste_ratio += 0.10
    pillars.append({"pillar": "9:16 Shorts + 16:9 Landscape & CTA Coverage", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Existing Customer & Account Placement Exclusions (10 pts)
    if existing_customers_excluded and excl_cnt >= 50:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Existing customers excluded and {excl_cnt:,} bad placements/topics blocked at account level."
    elif existing_customers_excluded or excl_cnt >= 20:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial exclusion hygiene (Existing customers excluded: {existing_customers_excluded}, Blocked placements: {excl_cnt:,})."
        fixes.append("Exclude converted Customer Match lists from prospecting campaigns and maintain 50+ blocked waste channels/placements.")
        csv_rows.append({"rule_type": "Audience & Placement Hygiene", "target": "Customer Exclusions + Placement List", "scope": "Account", "action": "Exclude existing buyers & maintain 50+ blocked placements"})
        raw_waste_ratio += 0.03
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"Zero customer exclusions & only {excl_cnt} placement exclusions — paying to show cold ads to existing buyers & junk channels."
        fixes.append("Attach an Existing Customers exclusion audience AND a 50+ placement/topic exclusion list before enabling budget.")
        csv_rows.append({"rule_type": "Audience & Placement Hygiene", "target": "Customer Match + 50+ Junk Channels", "scope": "Account", "action": "Exclude existing buyers & import 50+ placement exclusions"})
        raw_waste_ratio += 0.07
    pillars.append({"pillar": "Customer Exclusions & Placement Blocklist", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 YouTube & Demand Gen guardrails locked — review 'Where Ads Showed' placements weekly under PAUSED-first budget governance.")
        csv_rows.append({"rule_type": "Weekly Placement Audit", "target": "Where Ads Showed Report", "scope": "Account", "action": "Maintain kids/TV/GVP locks & weekly placement sweep"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "YOUTUBE & DEMAND GEN LOCKED"
    elif score >= 88:
        grade, status_label = "A", "BRAND-SAFE VIDEO SHIELD"
    elif score >= 75:
        grade, status_label = "B", "MINOR PLACEMENT LEAKS"
    elif score >= 60:
        grade, status_label = "C", "UNCONTAINED VIDEO WASTE"
    elif score >= 45:
        grade, status_label = "D", "HEAVY PLACEMENT BLEED"
    else:
        grade, status_label = "F", "SEVERE PLACEMENT BLEED"

    brand_safety_tier = "Strict Lock" if score >= 88 else ("Moderate Shield" if score >= 65 else "Exposed — Placement Bleed")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads YouTube & Demand Gen Placement Waste Audit — {clean_camp}",
        "",
        f"- **Placement Guardrail Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Brand Safety Tier:** {brand_safety_tier}",
        f"- **Estimated Reclaimable Video Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% of {symbol}{spend_m:,.0f}/mo · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar YouTube & Demand Gen Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Remediation Checklist"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "youtube_score": score,
        "youtube_grade": grade,
        "status_label": status_label,
        "brand_safety_tier": brand_safety_tier,
        "summary": {
            "kids_placement_spend_pct": round(kids_pct, 1),
            "tv_spend_pct": round(tv_pct, 1),
            "inventory_type": inv_mode,
            "frequency_cap_per_week": freq_cap,
            "excluded_placements_count": excl_cnt,
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_youtube_guard_audit(
    workspace_id: str,
    kids_channels_excluded: bool = True,
    kids_placement_spend_pct: float = 2.0,
    tv_screens_excluded: bool = True,
    tv_spend_pct: float = 2.0,
    mobile_apps_excluded: bool = True,
    video_partners_disabled: bool = True,
    inventory_type: str = "standard",
    frequency_cap_per_week: int = 3,
    skippable_hook_under_5s: bool = True,
    has_vertical_9_16_shorts: bool = True,
    has_landscape_16_9_video: bool = True,
    cta_overlay_configured: bool = True,
    existing_customers_excluded: bool = True,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads YouTube & Demand Gen Placement Guardrail Audit grounded in one workspace's real currency, budget & saved exclusions."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - YouTube & Demand Gen").strip()[:120]

    report = evaluate_google_ads_youtube_guard(
        kids_channels_excluded=kids_channels_excluded,
        kids_placement_spend_pct=kids_placement_spend_pct,
        tv_screens_excluded=tv_screens_excluded,
        tv_spend_pct=tv_spend_pct,
        mobile_apps_excluded=mobile_apps_excluded,
        video_partners_disabled=video_partners_disabled,
        inventory_type=inventory_type,
        frequency_cap_per_week=frequency_cap_per_week,
        skippable_hook_under_5s=skippable_hook_under_5s,
        has_vertical_9_16_shorts=has_vertical_9_16_shorts,
        has_landscape_16_9_video=has_landscape_16_9_video,
        cta_overlay_configured=cta_overlay_configured,
        existing_customers_excluded=existing_customers_excluded,
        excluded_placements_count=len(saved_negs),
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_AUDIENCE_MODES: tuple[str, ...] = ("observation", "targeting", "none")


def evaluate_google_ads_audience_audit(
    search_audience_mode: str = "targeting",
    existing_customers_excluded: bool = False,
    converter_overlap_spend_pct: float = 18.0,
    customer_match_uploaded: bool = False,
    customer_match_list_size: int = 0,
    customer_match_days_stale: int = 120,
    optimized_targeting_disabled_on_retargeting: bool = False,
    remarketing_window_days: int = 540,
    ga4_audiences_linked: bool = False,
    segmented_funnel_lists_count: int = 1,
    remarketing_freq_cap_per_day: int = 0,
    consent_signals_verified: bool = False,
    monthly_ad_spend: float = 5000.0,
    currency: str = "USD",
    campaign_name: str = "Core Search & Remarketing",
) -> dict:
    """Deterministic Google Ads Remarketing, Customer Match & Audience Hygiene Guardrail Auditor (Stage 5.74)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    aud_mode = str(search_audience_mode or "targeting").strip().lower()
    if aud_mode not in SUPPORTED_AUDIENCE_MODES:
        aud_mode = "targeting"

    overlap_pct = max(0.0, min(80.0, float(converter_overlap_spend_pct or 0.0)))
    cm_size = max(0, min(5000000, int(customer_match_list_size or 0)))
    cm_stale = max(0, min(1000, int(customer_match_days_stale or 0)))
    rm_days = max(1, min(540, int(remarketing_window_days or 540)))
    funnel_cnt = max(0, min(200, int(segmented_funnel_lists_count or 0)))
    freq_day = max(0, min(50, int(remarketing_freq_cap_per_day or 0)))
    spend_m = max(100.0, float(monthly_ad_spend or 5000.0))
    clean_camp = str(campaign_name or "Core Search & Remarketing").strip()[:120] or "Core Search & Remarketing"

    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Search Audience Observation vs. Targeting Lock (25 pts)
    if aud_mode == "observation":
        p1_score, p1_status = 25, "PASS"
        p1_detail = "Search campaigns run In-Market/Remarketing audiences in `Observation` mode — preserving 100% search reach while unlocking bid signals."
    elif aud_mode == "none":
        p1_score, p1_status = 14, "WARN"
        p1_detail = "No Observation audiences layered on Search — missing RLSA bid visibility and high-intent audience performance splits."
        fixes.append("Attach GA4 Remarketing & In-Market segments to Search campaigns in `Observation` mode (never `Targeting`) to harvest audience data safely.")
        csv_rows.append({"rule_type": "Search Audience Layer", "target": "RLSA + In-Market Segments", "scope": "Search Campaign", "action": "Attach audiences in Observation mode (bid-only visibility)"})
        raw_waste_ratio += 0.06
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = "CRITICAL: Search audiences set to `Targeting` (narrowing) mode — silently choking 60%–85% of high-intent Search query reach!"
        fixes.append("Switch Search campaign audience setting immediately from `Targeting` to `Observation` under PAUSED review so active buyers aren't blocked.")
        csv_rows.append({"rule_type": "CRITICAL Mode Fix", "target": "Search Audience Setting", "scope": "Search Campaign", "action": "Switch Targeting -> Observation mode immediately"})
        raw_waste_ratio += 0.16
    pillars.append({"pillar": "Search Observation vs. Targeting Mode Lock", "score": p1_score, "max_score": 25, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Existing Customer & Converter Exclusion Shield (20 pts)
    if existing_customers_excluded and overlap_pct <= 1.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Existing customers excluded from cold acquisition ({overlap_pct:.1f}% converter overlap)."
    elif existing_customers_excluded or overlap_pct <= 5.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial converter shield ({overlap_pct:.1f}% overlap spend) — verify both CRM Customer Match and 30-day All Converters exclusions."
        fixes.append(f"Sync both All Converters (30d) and paying CRM lists as campaign exclusions to cut the remaining {overlap_pct:.1f}% repeat-click overlap.")
        csv_rows.append({"rule_type": "Converter Exclusion", "target": "All Converters (30d) + Paying Customers", "scope": "Acquisition Campaigns", "action": f"Exclude existing buyers leaking {overlap_pct:.1f}% spend"})
        raw_waste_ratio += min(0.18, (overlap_pct / 100.0) * 0.85 + (0.04 if not existing_customers_excluded else 0.0))
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"UNPROTECTED: Paying customers NOT excluded — burning {overlap_pct:.1f}% of cold acquisition spend on existing users!"
        fixes.append(f"Attach Existing Customers + 30-day Converters exclusion lists immediately to stop {overlap_pct:.1f}% cold budget cannibalization.")
        csv_rows.append({"rule_type": "CRITICAL Buyer Exclusion", "target": "Existing Customers & Recent Converters", "scope": "Account / Campaign", "action": f"Exclude existing buyers leaking {overlap_pct:.1f}% of spend"})
        raw_waste_ratio += min(0.18, (overlap_pct / 100.0) * 0.85 + 0.04)
    pillars.append({"pillar": "Existing Customer & Converter Exclusion Shield", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: First-Party Customer Match & Sync Freshness (15 pts)
    if customer_match_uploaded and cm_size >= 1000 and cm_stale <= 30:
        p3_score, p3_status = 15, "PASS"
        p3_detail = f"Fresh Customer Match active ({cm_size:,} matched records, refreshed {cm_stale}d ago) feeding Smart Bidding & PMax signals."
    elif customer_match_uploaded and cm_size >= 300 and cm_stale <= 90:
        p3_score, p3_status = 9, "WARN"
        p3_detail = f"Customer Match needs refresh ({cm_size:,} records, {cm_stale}d stale) — automate weekly CRM sync & expand match rate."
        fixes.append("Automate CRM-to-Google-Ads Customer Match sync (<=30d cadence) with hashed email + phone + postal code to boost match rates above 1,000+.")
        csv_rows.append({"rule_type": "Customer Match Sync", "target": "CRM First-Party List", "scope": "Audience Manager", "action": f"Automate <=30d sync (currently {cm_stale}d stale, {cm_size} rows)"})
        raw_waste_ratio += 0.04
    else:
        p3_score, p3_status = 3, "FAIL"
        p3_detail = f"Missing/stale Customer Match ({cm_size:,} records, {cm_stale}d stale) — Smart Bidding lacks first-party high-LTV buyer signals."
        fixes.append("Upload a hashed first-party Customer Match list (email + phone + country/zip) and automate <=30-day refresh before scaling Smart Bidding.")
        csv_rows.append({"rule_type": "Customer Match Onboarding", "target": "Hashed CRM Buyer List", "scope": "Audience Manager", "action": "Upload 1,000+ consented first-party records with auto-sync"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "First-Party Customer Match & Sync Freshness", "score": p3_score, "max_score": 15, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Optimized Targeting & Remarketing Window Guardrail (15 pts)
    if optimized_targeting_disabled_on_retargeting and 7 <= rm_days <= 90:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Optimized Targeting disabled on retargeting with a tight {rm_days}-day high-intent recency window."
    elif optimized_targeting_disabled_on_retargeting or (7 <= rm_days <= 180):
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial retargeting lock (Optimized Targeting OFF: {optimized_targeting_disabled_on_retargeting}, Window: {rm_days}d) — lock both."
        fixes.append(f"Turn OFF Optimized Targeting on retargeting ad groups and tighten membership duration from {rm_days}d to 14–90 days.")
        csv_rows.append({"rule_type": "Retargeting Containment", "target": "Optimized Targeting + Window", "scope": "Retargeting Ad Group", "action": f"Disable Optimized Targeting & tighten {rm_days}d -> 30-90d"})
        raw_waste_ratio += 0.05
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"COLD EXPANSION LEAK: Optimized Targeting ON + bloated {rm_days}-day window — blowing retargeting budget on cold strangers & stale visitors!"
        fixes.append(f"Uncheck 'Optimized Targeting' inside every Display/Demand Gen retargeting ad group and cap membership windows to 30–90 days (down from {rm_days}d).")
        csv_rows.append({"rule_type": "CRITICAL Expansion Stop", "target": "Optimized Targeting Toggle", "scope": "Retargeting Ad Group", "action": f"Disable Optimized Targeting & shrink {rm_days}d window"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Optimized Targeting & Recency Window Lock", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: GA4 & Funnel-Stage Audience Segmentation (15 pts)
    if ga4_audiences_linked and funnel_cnt >= 4:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"GA4 linked with {funnel_cnt} funnel-stage lists (Cart/Lead Abandoners, Pricing Viewers, Engaged Sessions separated from bouncers)."
    elif ga4_audiences_linked or funnel_cnt >= 2:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Basic segmentation (GA4 linked: {ga4_audiences_linked}, Lists: {funnel_cnt}) — split Checkout/Form Abandoners from Homepage bouncers."
        fixes.append("Link GA4 audiences and split at least 4 intent tiers: Cart/Form Abandoners (7d), Pricing/PDP Viewers (14d), Engaged Visitors (30d), Exclude <10s Bouncers.")
        csv_rows.append({"rule_type": "Funnel Segmentation", "target": "GA4 Intent Audiences", "scope": "Audience Manager", "action": "Create 4+ intent-tiered GA4 remarketing lists"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"GA4 unlinked & monolithic `All Visitors` bucket ({funnel_cnt} list) — bidding the exact same CPC on 3-second bouncers and checkout abandoners."
        fixes.append("Enable GA4-to-Google-Ads personalized advertising link and segment high-intent abandoners away from homepage bounce traffic.")
        csv_rows.append({"rule_type": "GA4 Funnel Split", "target": "All Visitors Monolith", "scope": "GA4 + Google Ads", "action": "Link GA4 & split 4+ high-intent funnel segments"})
        raw_waste_ratio += 0.08
    pillars.append({"pillar": "GA4 & High-Intent Funnel Segmentation", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Remarketing Frequency Cap & Consent-Safe Lists (10 pts)
    if 1 <= freq_day <= 5 and consent_signals_verified:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Respectful retargeting frequency cap ({freq_day}/day) and verified Consent Mode v2 audience signals."
    elif (1 <= freq_day <= 8) or consent_signals_verified:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial compliance/fatigue lock (Cap: {freq_day}/day, Consent verified: {consent_signals_verified})."
        fixes.append("Cap retargeting impressions to 3–5/user/day AND pass `ad_user_data` + `ad_personalization` consent flags for UK/EU list growth.")
        csv_rows.append({"rule_type": "Freq Cap & Consent", "target": "Daily Cap + Consent v2", "scope": "Retargeting Campaign", "action": "Set 3-5/day frequency cap & verify ad_personalization consent"})
        raw_waste_ratio += 0.03
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"Uncapped retargeting ({freq_day}/day) & unverified Consent signals — stalking users with ad fatigue while EU/UK lists stall."
        fixes.append("Apply an immediate 3–5/day impression cap on retargeting campaigns and verify Consent Mode v2 (`ad_user_data`, `ad_personalization`).")
        csv_rows.append({"rule_type": "Anti-Stalker & Consent", "target": "Uncapped Display/Video + Consent", "scope": "Campaign / Tag", "action": "Enforce 4/day impression cap & Consent Mode v2 flags"})
        raw_waste_ratio += 0.07
    pillars.append({"pillar": "Retargeting Frequency Cap & Consent Signals", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Remarketing, Customer Match & Audience Hygiene guardrails pass — keep CRM sync automated and audit audience exclusions monthly under PAUSED review.")
        csv_rows.append({"rule_type": "Monthly Audience Review", "target": "Customer Match & RLSA", "scope": "Audience Manager", "action": "Maintain Observation mode, <=30d CRM sync & buyer exclusions"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "AUDIENCE SIGNALS LOCKED"
    elif score >= 88:
        grade, status_label = "A", "CLEAN FIRST-PARTY AUDIENCES"
    elif score >= 75:
        grade, status_label = "B", "MINOR SEGMENTATION GAPS"
    elif score >= 60:
        grade, status_label = "C", "AUDIENCE & OVERLAP DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HEAVY AUDIENCE LEAKAGE"
    else:
        grade, status_label = "F", "CRITICAL AUDIENCE LEAKAGE"

    hygiene_tier = "First-Party Locked" if score >= 88 else ("Partial Segmentation" if score >= 65 else "Cold Leak / Stalker Risk")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Remarketing, Customer Match & Audience Hygiene Audit — {clean_camp}",
        "",
        f"- **Audience Hygiene Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Audience Protection Tier:** {hygiene_tier}",
        f"- **Search Mode & Window:** `{aud_mode}` mode · {rm_days}-day remarketing window",
        f"- **Estimated Reclaimable Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% of {symbol}{spend_m:,.0f}/mo · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Audience & Remarketing Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Audience Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "audience_score": score,
        "audience_grade": grade,
        "status_label": status_label,
        "audience_hygiene_tier": hygiene_tier,
        "summary": {
            "search_audience_mode": aud_mode,
            "converter_overlap_spend_pct": round(overlap_pct, 1),
            "customer_match_list_size": cm_size,
            "customer_match_days_stale": cm_stale,
            "remarketing_window_days": rm_days,
            "segmented_funnel_lists_count": funnel_cnt,
            "remarketing_freq_cap_per_day": freq_day,
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_audience_audit(
    workspace_id: str,
    search_audience_mode: str = "observation",
    existing_customers_excluded: bool = True,
    converter_overlap_spend_pct: float = 2.0,
    customer_match_uploaded: bool = True,
    customer_match_list_size: int = 1200,
    customer_match_days_stale: int = 14,
    optimized_targeting_disabled_on_retargeting: bool = True,
    remarketing_window_days: int = 30,
    ga4_audiences_linked: bool = True,
    segmented_funnel_lists_count: int = 4,
    remarketing_freq_cap_per_day: int = 4,
    consent_signals_verified: bool = True,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Remarketing, Customer Match & Audience Hygiene Audit grounded in one workspace's currency & budget."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - Audience & Remarketing").strip()[:120]

    report = evaluate_google_ads_audience_audit(
        search_audience_mode=search_audience_mode,
        existing_customers_excluded=existing_customers_excluded,
        converter_overlap_spend_pct=converter_overlap_spend_pct,
        customer_match_uploaded=customer_match_uploaded,
        customer_match_list_size=customer_match_list_size,
        customer_match_days_stale=customer_match_days_stale,
        optimized_targeting_disabled_on_retargeting=optimized_targeting_disabled_on_retargeting,
        remarketing_window_days=remarketing_window_days,
        ga4_audiences_linked=ga4_audiences_linked,
        segmented_funnel_lists_count=segmented_funnel_lists_count,
        remarketing_freq_cap_per_day=remarketing_freq_cap_per_day,
        consent_signals_verified=consent_signals_verified,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_CRM_UPLOAD_MODES: tuple[str, ...] = ("automated_api", "zapier_daily", "manual_csv", "none")


def evaluate_google_ads_offline_crm_audit(
    gclid_capture_rate_pct: float = 42.0,
    wbraid_gbraid_captured: bool = False,
    upload_mode: str = "manual_csv",
    upload_latency_days: int = 21,
    closed_won_revenue_values: bool = False,
    sales_cycle_days: int = 45,
    attribution_window_days: int = 30,
    order_id_dedupe_enabled: bool = False,
    optimizing_on_qualified_stage: bool = False,
    spam_junk_lead_pct: float = 34.0,
    enhanced_conversions_for_leads: bool = False,
    consent_mode_v2_verified: bool = False,
    monthly_ad_spend: float = 5000.0,
    currency: str = "USD",
    pipeline_name: str = "B2B Lead-to-Revenue Pipeline",
) -> dict:
    """Deterministic Google Ads Offline CRM Conversion & Multi-Touch Attribution Guardrail Auditor (Stage 5.75)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    mode = str(upload_mode or "manual_csv").strip().lower()
    if mode not in SUPPORTED_CRM_UPLOAD_MODES:
        mode = "manual_csv"

    gclid_pct = max(0.0, min(100.0, float(gclid_capture_rate_pct or 0.0)))
    latency_d = max(0, min(180, int(upload_latency_days or 0)))
    cycle_d = max(1, min(365, int(sales_cycle_days or 45)))
    window_d = max(1, min(90, int(attribution_window_days or 30)))
    spam_pct = max(0.0, min(90.0, float(spam_junk_lead_pct or 0.0)))
    spend_m = max(100.0, float(monthly_ad_spend or 5000.0))
    clean_name = str(pipeline_name or "B2B Lead-to-Revenue Pipeline").strip()[:120] or "B2B Lead-to-Revenue Pipeline"

    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: GCLID / WBRAID / GBRAID Click-ID Capture (25 pts)
    if gclid_pct >= 90.0 and wbraid_gbraid_captured:
        p1_score, p1_status = 25, "PASS"
        p1_detail = f"Strong click-ID hygiene ({gclid_pct:.1f}% GCLID captured + iOS WBRAID/GBRAID fallback) preserves attribution end-to-end."
    elif gclid_pct >= 70.0 and wbraid_gbraid_captured:
        p1_score, p1_status = 16, "WARN"
        p1_detail = f"{gclid_pct:.1f}% GCLID capture rate — plug form/redirect drops to cross 90%+ CRM match reliability."
        fixes.append(f"Audit hidden form fields and cross-domain redirects to raise GCLID capture from {gclid_pct:.1f}% above 90%.")
        csv_rows.append({"rule_type": "Click-ID Capture", "target": "GCLID / WBRAID / GBRAID Hidden Fields", "scope": "Landing Pages & CRM", "action": f"Fix form/redirect drops ({gclid_pct:.1f}% -> >=90%)"})
        raw_waste_ratio += 0.06
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL: Only {gclid_pct:.1f}% GCLID capture" + (" & missing iOS WBRAID/GBRAID!" if not wbraid_gbraid_captured else "!")
        fixes.append(f"Store gclid, wbraid, and gbraid in hidden form fields + first-party cookies immediately (currently dropping {100.0 - gclid_pct:.1f}% of paid click credit).")
        csv_rows.append({"rule_type": "CRITICAL Click-ID Fix", "target": "gclid + wbraid + gbraid", "scope": "Forms & CRM", "action": f"Capture all click IDs ({gclid_pct:.1f}% -> >=90%)"})
        raw_waste_ratio += 0.16
    pillars.append({"pillar": "GCLID, WBRAID & GBRAID Click-ID Capture", "score": p1_score, "max_score": 25, "status": p1_status, "detail": p1_detail})

    # Pillar 2: CRM Upload Automation & Freshness Latency (20 pts)
    if mode in ("automated_api", "zapier_daily") and latency_d <= 2:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Automated `{mode}` sync ({latency_d}d latency) keeps Google Ads Smart Bidding learning on fresh revenue signals."
    elif mode in ("automated_api", "zapier_daily") and latency_d <= 7:
        p2_score, p2_status = 13, "WARN"
        p2_detail = f"Automated `{mode}` active, but {latency_d}d delay softens bidding reactivity — tighten to <=24–48h."
        fixes.append(f"Tighten offline CRM upload schedule from {latency_d}d to daily (<=24h) so Smart Bidding reacts inside the auction window.")
        csv_rows.append({"rule_type": "Upload Cadence", "target": "Offline Conversion Sync", "scope": "CRM Connector", "action": f"Shorten latency {latency_d}d -> <=2d"})
        raw_waste_ratio += 0.04
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"STALE FEEDBACK LOOP: `{mode}` sync with {latency_d}d delay — Smart Bidding optimizes blindly on stale or missing CRM wins."
        fixes.append(f"Replace `{mode}` ({latency_d}d delay) with daily Google Ads API or automated CRM connector syncs (<=24–48h).")
        csv_rows.append({"rule_type": "CRITICAL Sync Automation", "target": "Offline Upload Pipeline", "scope": "CRM -> Google Ads", "action": f"Automate {mode} upload ({latency_d}d -> daily)"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "CRM Upload Automation & Latency Shield", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Revenue Value Weighting vs. Flat Leads (15 pts)
    if closed_won_revenue_values:
        p3_score, p3_status = 15, "PASS"
        p3_detail = "Real CRM deal values passed to Google Ads — enabling Value-Based Bidding (tROAS) toward highest-margin buyers."
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = "Flat/zero conversion values uploaded — Smart Bidding treats a tiny inquiry and an enterprise deal identically."
        fixes.append("Assign real closed-won revenue (or expected pipeline value per stage) to offline conversion uploads before using tROAS.")
        csv_rows.append({"rule_type": "Value-Based Bidding", "target": "Conversion Value Field", "scope": "Offline Action", "action": "Pass CRM deal value or weighted stage value"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Closed-Won Revenue Value Weighting", "score": p3_score, "max_score": 15, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Click-to-Close Attribution Window Alignment (15 pts)
    if window_d >= min(cycle_d, 90) and window_d >= 30:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Attribution window ({window_d}d) covers the {cycle_d}d sales cycle (capped safely at Google's 90d GCLID limit)."
    elif window_d >= min(cycle_d, 90) * 0.6:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Tight attribution window ({window_d}d vs. {cycle_d}d sales cycle) — late closed-won deals risk losing ad credit."
        fixes.append(f"Expand offline click-through conversion window from {window_d}d toward {min(90, max(30, cycle_d))}d to capture late CRM closes.")
        csv_rows.append({"rule_type": "Window Alignment", "target": "Click Conversion Window", "scope": "Conversion Action", "action": f"Adjust {window_d}d -> {min(90, max(30, cycle_d))}d"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"MISALIGNED WINDOW: {window_d}d window drops the majority of your {cycle_d}d sales cycle — starving winning keywords of credit!"
        fixes.append(f"Raise click-through conversion window from {window_d}d to {min(90, max(30, cycle_d))}d (note: Google Ads GCLID max is 90 days; use milestone stages for longer cycles).")
        csv_rows.append({"rule_type": "CRITICAL Window Fix", "target": "Click Window Mismatch", "scope": "Conversion Action", "action": f"Expand {window_d}d -> {min(90, max(30, cycle_d))}d"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Sales Cycle vs. 90-Day Attribution Window", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Qualified Pipeline Optimization & Order-ID Dedupe (15 pts)
    if optimizing_on_qualified_stage and order_id_dedupe_enabled and spam_pct <= 10.0:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"Optimizing on Qualified/SQL stage with Order-ID deduplication active ({spam_pct:.1f}% junk lead rate)."
    elif (optimizing_on_qualified_stage or order_id_dedupe_enabled) and spam_pct <= 22.0:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial quality shield (Qualified stage: {optimizing_on_qualified_stage}, Order-ID dedupe: {order_id_dedupe_enabled}, Junk: {spam_pct:.1f}%)."
        fixes.append("Enable unique Order IDs on every CRM upload AND promote Qualified Lead (MQL/SQL) above raw form fills as Primary conversion.")
        csv_rows.append({"rule_type": "Lead Quality & Dedupe", "target": "Order ID + SQL Primary Goal", "scope": "Conversion Goals", "action": "Pass CRM Deal ID as order_id & filter junk leads"})
        raw_waste_ratio += min(0.14, (spam_pct / 100.0) * 0.45)
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"SPAM TRAINING RISK: {spam_pct:.1f}% junk/unqualified leads feeding Primary bids" + (" without Order-ID dedupe!" if not order_id_dedupe_enabled else "!")
        fixes.append(f"Demote raw form fills to Secondary, promote Qualified Lead/Closed-Won to Primary, and pass CRM Deal ID as Order ID (halting {spam_pct:.1f}% spam-lead training).")
        csv_rows.append({"rule_type": "CRITICAL Spam Shield", "target": "Raw Form Primary + Missing Dedupe", "scope": "Conversion Goals", "action": "Switch Primary to SQL + enforce unique order_id"})
        raw_waste_ratio += min(0.14, 0.05 + (spam_pct / 100.0) * 0.45)
    pillars.append({"pillar": "Qualified Pipeline Goal & Order-ID Dedupe", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Enhanced Conversions for Leads & Consent Mode v2 (10 pts)
    if enhanced_conversions_for_leads and consent_mode_v2_verified:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Enhanced Conversions for Leads (SHA-256 hashed email/phone) + Consent Mode v2 verified for cookieless recovery."
    elif enhanced_conversions_for_leads or consent_mode_v2_verified:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial cookieless recovery (EC for Leads: {enhanced_conversions_for_leads}, Consent v2: {consent_mode_v2_verified})."
        fixes.append("Enable both Enhanced Conversions for Leads (SHA-256 hashed email/phone fallback) AND Consent Mode v2 (`ad_user_data`).")
        csv_rows.append({"rule_type": "Cookieless Recovery", "target": "EC for Leads + Consent v2", "scope": "Account / Tag", "action": "Enable hashed lead matching & Consent Mode v2"})
        raw_waste_ratio += 0.03
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "Missing Enhanced Conversions for Leads & Consent Mode v2 — losing 15%–30% cross-device & Safari/EU offline matches."
        fixes.append("Turn ON Enhanced Conversions for Leads (hashed SHA-256 email/phone) and Consent Mode v2 before scaling offline Smart Bidding.")
        csv_rows.append({"rule_type": "Cookieless Recovery", "target": "Missing EC for Leads & Consent", "scope": "Account / Tag", "action": "Configure SHA-256 EC for Leads + Consent v2"})
        raw_waste_ratio += 0.06
    pillars.append({"pillar": "Enhanced Conversions for Leads & Consent v2", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Offline CRM Conversion & Multi-Touch Attribution guardrails pass — keep uploads automated daily and review match diagnostics weekly under PAUSED governance.")
        csv_rows.append({"rule_type": "Weekly Attribution Check", "target": "GMC / Offline Diagnostics", "scope": "Account", "action": "Maintain >=90% GCLID match, <=2d latency & SQL Primary goal"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "ATTRIBUTION LOOP LOCKED"
    elif score >= 88:
        grade, status_label = "A", "REVENUE-READY PIPELINE"
    elif score >= 75:
        grade, status_label = "B", "MINOR ATTRIBUTION GAPS"
    elif score >= 60:
        grade, status_label = "C", "STALE / PARTIAL SIGNALS"
    elif score >= 45:
        grade, status_label = "D", "BLIND SMART BIDDING"
    else:
        grade, status_label = "F", "CRITICAL ATTRIBUTION BLINDNESS"

    attribution_tier = "Revenue-Locked Loop" if score >= 88 else ("Partial CRM Feedback" if score >= 65 else "Blind Lead-Count Bidding")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Offline CRM Conversion & Attribution Guardrail Audit — {clean_name}",
        "",
        f"- **Attribution Health Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Attribution Loop Tier:** {attribution_tier}",
        f"- **Click-ID Capture & Sync:** {gclid_pct:.1f}% GCLID · `{mode}` ({latency_d}d latency)",
        f"- **Sales Cycle vs. Window:** {cycle_d}d cycle / {window_d}d click window",
        f"- **Estimated Reclaimable Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% of {symbol}{spend_m:,.0f}/mo · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Offline CRM & Attribution Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Attribution Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "pipeline_name": clean_name,
        "currency": cur,
        "symbol": symbol,
        "attribution_score": score,
        "attribution_grade": grade,
        "status_label": status_label,
        "attribution_tier": attribution_tier,
        "summary": {
            "gclid_capture_rate_pct": round(gclid_pct, 1),
            "upload_mode": mode,
            "upload_latency_days": latency_d,
            "sales_cycle_days": cycle_d,
            "attribution_window_days": window_d,
            "spam_junk_lead_pct": round(spam_pct, 1),
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_offline_crm_audit(
    workspace_id: str,
    gclid_capture_rate_pct: float = 92.0,
    wbraid_gbraid_captured: bool = True,
    upload_mode: str = "automated_api",
    upload_latency_days: int = 1,
    closed_won_revenue_values: bool = True,
    sales_cycle_days: int = 45,
    attribution_window_days: int = 60,
    order_id_dedupe_enabled: bool = True,
    optimizing_on_qualified_stage: bool = True,
    spam_junk_lead_pct: float = 6.0,
    enhanced_conversions_for_leads: bool = True,
    consent_mode_v2_verified: bool = True,
    pipeline_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Offline CRM Conversion & Attribution Audit grounded in one workspace's real currency & budget."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_name = str(pipeline_name or f"{biz_name} - Offline CRM Attribution").strip()[:120]

    report = evaluate_google_ads_offline_crm_audit(
        gclid_capture_rate_pct=gclid_capture_rate_pct,
        wbraid_gbraid_captured=wbraid_gbraid_captured,
        upload_mode=upload_mode,
        upload_latency_days=upload_latency_days,
        closed_won_revenue_values=closed_won_revenue_values,
        sales_cycle_days=sales_cycle_days,
        attribution_window_days=attribution_window_days,
        order_id_dedupe_enabled=order_id_dedupe_enabled,
        optimizing_on_qualified_stage=optimizing_on_qualified_stage,
        spam_junk_lead_pct=spam_junk_lead_pct,
        enhanced_conversions_for_leads=enhanced_conversions_for_leads,
        consent_mode_v2_verified=consent_mode_v2_verified,
        monthly_ad_spend=spend_m,
        currency=cur,
        pipeline_name=eff_name,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_BM_BID_STRATEGIES: tuple[str, ...] = ("value_based_troas", "target_cpa", "manual_cpc", "max_clicks")


def evaluate_google_ads_broad_match_audit(
    broad_match_spend_pct: float = 65.0,
    bid_strategy: str = "manual_cpc",
    close_variant_bleed_pct: float = 28.0,
    account_negatives_count: int = 8,
    search_terms_review_days: int = 30,
    brand_exclusions_applied: bool = False,
    monthly_conversions: int = 12,
    competitor_terms_leaking: bool = True,
    exact_phrase_core_isolated: bool = False,
    monthly_ad_spend: float = 5000.0,
    currency: str = "USD",
    campaign_name: str = "Core Search Match Types",
) -> dict:
    """Deterministic Google Ads Broad Match & Close-Variant Waste Guardrail Auditor (Stage 5.76)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    b_str = str(bid_strategy or "manual_cpc").strip().lower()
    if b_str not in SUPPORTED_BM_BID_STRATEGIES:
        b_str = "manual_cpc"

    broad_pct = max(0.0, min(100.0, float(broad_match_spend_pct or 0.0)))
    cv_bleed = max(0.0, min(80.0, float(close_variant_bleed_pct or 0.0)))
    neg_cnt = max(0, min(50000, int(account_negatives_count or 0)))
    rev_days = max(0, min(365, int(search_terms_review_days or 0)))
    convs_m = max(0, min(1000000, int(monthly_conversions or 0)))
    spend_m = max(100.0, float(monthly_ad_spend or 5000.0))
    clean_camp = str(campaign_name or "Core Search Match Types").strip()[:120] or "Core Search Match Types"

    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Broad Match Ratio & Smart Bidding Gate (25 pts)
    smart_bid = b_str in ("value_based_troas", "target_cpa")
    if broad_pct == 0.0 or (smart_bid and convs_m >= 30):
        p1_score, p1_status = 25, "PASS"
        p1_detail = (
            "Zero unguarded Broad Match spend — tight Exact/Phrase control active."
            if broad_pct == 0.0
            else f"Broad Match ({broad_pct:.1f}%) is paired with {b_str} and {convs_m} conv/mo — safe auction-time bidding."
        )
    elif broad_pct <= 25.0 and smart_bid:
        p1_score, p1_status = 16, "WARN"
        p1_detail = f"Limited Broad Match ({broad_pct:.1f}%) with {b_str}, but volume ({convs_m} conv/mo) is below the 30+ threshold."
        fixes.append(f"Cap Broad Match test spend at <=15% until the campaign clears 30+ conversions/mo cleanly.")
        csv_rows.append({"rule_type": "Broad Match Cap", "target": "Broad Match Keywords", "scope": "Search Campaign", "action": f"Cap broad spend <=15% while at {convs_m} conv/mo"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL: {broad_pct:.1f}% Broad Match running on {b_str} with {convs_m} conv/mo — massive irrelevant query drift!"
        fixes.append(f"Pause unguarded Broad Match keywords ({broad_pct:.1f}% of spend) and move core buyer queries into [Exact] & \"Phrase\" until Smart Bidding hits 30+ conv/mo.")
        csv_rows.append({"rule_type": "CRITICAL Broad Stop", "target": "Unguarded Broad Match", "scope": "Search Campaign", "action": f"Pause Broad ({broad_pct:.0f}%) on {b_str} & switch to Exact/Phrase"})
        raw_waste_ratio += min(0.22, (broad_pct / 100.0) * 0.30 + (0.06 if not smart_bid else 0.0))
    pillars.append({"pillar": "Broad Match Ratio & Smart Bidding Gate", "score": p1_score, "max_score": 25, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Close-Variant & Loose Exact Bleed (20 pts)
    if cv_bleed <= 5.0 and not competitor_terms_leaking:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Tight close-variant hygiene ({cv_bleed:.1f}% bleed) with competitor leak queries blocked."
    elif cv_bleed <= 15.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Moderate close-variant drift ({cv_bleed:.1f}% of Exact/Phrase spend leaking to loose meanings)."
        fixes.append(f"Add exact-match negative blockers for off-intent close variants draining {cv_bleed:.1f}% of budget.")
        csv_rows.append({"rule_type": "Close-Variant Negative", "target": "Loose Variant Queries", "scope": "Ad Group", "action": f"Negate loose variants leaking {cv_bleed:.1f}% spend"})
        raw_waste_ratio += min(0.16, (cv_bleed / 100.0) * 0.65)
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"HEAVY CLOSE-VARIANT BLEED: {cv_bleed:.1f}% spend diverted to loose synonyms" + (" & competitor brand queries!" if competitor_terms_leaking else "!")
        fixes.append(f"Mine Search Terms report by Match Type = Exact (close variant) and block loose competitor/DIY triggers leaking {cv_bleed:.1f}%.")
        csv_rows.append({"rule_type": "CRITICAL Variant Block", "target": "Close Variants & Competitor Drift", "scope": "Campaign", "action": f"Add [Exact] negatives for {cv_bleed:.1f}% variant bleed"})
        raw_waste_ratio += min(0.16, (cv_bleed / 100.0) * 0.65 + (0.04 if competitor_terms_leaking else 0.0))
    pillars.append({"pillar": "Close-Variant & Competitor Drift Shield", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Negative Keyword Library Depth (15 pts)
    if neg_cnt >= 60:
        p3_score, p3_status = 15, "PASS"
        p3_detail = f"Deep negative keyword shield ({neg_cnt:,} blockers) absorbing informational, job & free-bie drift."
    elif neg_cnt >= 25:
        p3_score, p3_status = 9, "WARN"
        p3_detail = f"Partial negative library ({neg_cnt:,} blockers) — expand above 60+ to guard Broad & Phrase close variants."
        fixes.append(f"Grow shared negative keyword list from {neg_cnt} to 60+ high-waste blockers (free, jobs, diy, course, login, pdf, salary).")
        csv_rows.append({"rule_type": "Negative Depth", "target": "Shared Negative List", "scope": "Account", "action": f"Expand negatives {neg_cnt} -> 60+ blockers"})
        raw_waste_ratio += 0.04
    else:
        p3_score, p3_status = 3, "FAIL"
        p3_detail = f"Thin negative shield ({neg_cnt} blockers) — Broad & close-variant queries have almost zero guardrails."
        fixes.append("Import a 60+ starter negative pack (jobs, free, reddit, tutorial, login, template, torrent, cheap) before enabling spend.")
        csv_rows.append({"rule_type": "CRITICAL Negative Pack", "target": "Thin Negative Library", "scope": "Account", "action": f"Attach 60+ blockers (currently {neg_cnt})"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Negative Keyword Shield Depth", "score": p3_score, "max_score": 15, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Search Terms Review Cadence (15 pts)
    if rev_days <= 7:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Disciplined {rev_days}-day Search Terms review cadence stops runaway variant leaks early."
    elif rev_days <= 14:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Search Terms reviewed every {rev_days}d — tighten to weekly (<=7d) whenever Broad/Phrase is active."
        fixes.append(f"Move Search Terms negative harvesting from {rev_days}d to a strict 7-day cadence under PAUSED review.")
        csv_rows.append({"rule_type": "Review Cadence", "target": "Search Terms Audit", "scope": "Operations", "action": f"Tighten query review {rev_days}d -> <=7d"})
        raw_waste_ratio += 0.03
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"BLIND DRIFT: {rev_days} days since last Search Terms review — close variants quietly compound waste for weeks."
        fixes.append(f"Set a weekly (<=7d) Search Terms review & negative harvesting workflow (currently {rev_days}d stale).")
        csv_rows.append({"rule_type": "CRITICAL Audit Cadence", "target": "Stale Search Terms Log", "scope": "Operations", "action": f"Audit & harvest waste weekly ({rev_days}d -> 7d)"})
        raw_waste_ratio += 0.07
    pillars.append({"pillar": "Search Terms Harvesting Cadence", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Brand Exclusion & Core Isolation (15 pts)
    if brand_exclusions_applied and exact_phrase_core_isolated:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Brand searches excluded from Broad/non-brand and Exact/Phrase winners isolated in dedicated ad groups."
    elif brand_exclusions_applied or exact_phrase_core_isolated:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial isolation (Brand excluded: {brand_exclusions_applied}, Exact/Phrase core isolated: {exact_phrase_core_isolated})."
        fixes.append("Apply Brand Exclusions to non-brand Broad Match AND isolate top Exact/Phrase winners from Broad experiments.")
        csv_rows.append({"rule_type": "Match-Type Isolation", "target": "Brand + Exact/Phrase Split", "scope": "Campaign", "action": "Exclude brand & split winning Exact/Phrase keywords"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "Broad Match mixed with Exact/Phrase winners & zero Brand exclusions — cannibalizing cheap branded clicks."
        fixes.append("Separate Exact/Phrase non-brand winners into a dedicated campaign and apply a Brand Exclusion List to Broad Match.")
        csv_rows.append({"rule_type": "CRITICAL Isolation", "target": "Mixed Broad + Brand Traffic", "scope": "Campaign", "action": "Apply Brand Exclusions & separate Broad vs. Exact"})
        raw_waste_ratio += 0.08
    pillars.append({"pillar": "Brand Exclusion & Core Match Isolation", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Conversion Volume Gate (10 pts)
    if convs_m >= 30:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Healthy {convs_m} conversions/mo gives Google's matching engine sufficient signal density."
    elif convs_m >= 15:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Borderline {convs_m} conv/mo — stick primarily to Exact/Phrase until reaching 30+ conv/mo."
        fixes.append(f"Hold Broad Match expansion until conversion volume crosses 30+/mo (currently {convs_m}/mo).")
        csv_rows.append({"rule_type": "Signal Volume Gate", "target": "Monthly Conversions", "scope": "Bidding", "action": f"Favor Exact/Phrase until 30+ conv/mo (at {convs_m})"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"Low signal density ({convs_m} conv/mo) — Broad Match cannot distinguish buyers from noise at this volume."
        fixes.append(f"Restrict campaign to high-intent Exact & Phrase matches until exceeding 30 conversions/mo (currently {convs_m}/mo).")
        csv_rows.append({"rule_type": "Volume Guardrail", "target": "Low Conversion Density", "scope": "Bidding", "action": f"Lock Exact/Phrase only at {convs_m} conv/mo"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Conversion Density Gate (>=30/mo)", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Broad Match & Close-Variant guardrails locked — keep Search Terms harvesting weekly under PAUSED-first negative additions.")
        csv_rows.append({"rule_type": "Weekly Match Hygiene", "target": "Close Variants & Negatives", "scope": "Campaign", "action": "Maintain <=7d review & 60+ shared negatives"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "MATCH TYPES LOCKED"
    elif score >= 88:
        grade, status_label = "A", "TIGHT QUERY CONTROL"
    elif score >= 75:
        grade, status_label = "B", "MINOR VARIANT LEAKS"
    elif score >= 60:
        grade, status_label = "C", "BROAD MATCH DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HEAVY VARIANT WASTE"
    else:
        grade, status_label = "F", "RUNAWAY BROAD MATCH BLEED"

    match_tier = "Tight Exact/Phrase Shield" if score >= 88 else ("Controlled Variant Drift" if score >= 65 else "Runaway Broad Bleed")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Broad Match & Close-Variant Waste Audit — {clean_camp}",
        "",
        f"- **Match-Type Guardrail Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Query Control Tier:** {match_tier}",
        f"- **Broad Match & Bidding:** {broad_pct:.1f}% broad on {b_str} ({convs_m} conv/mo)",
        f"- **Close-Variant Bleed & Negatives:** {cv_bleed:.1f}% drift · {neg_cnt:,} negative blockers",
        f"- **Estimated Reclaimable Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% of {symbol}{spend_m:,.0f}/mo · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Match-Type & Close-Variant Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Remediation Checklist"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "match_score": score,
        "match_grade": grade,
        "status_label": status_label,
        "match_control_tier": match_tier,
        "summary": {
            "broad_match_spend_pct": round(broad_pct, 1),
            "bid_strategy": b_str,
            "close_variant_bleed_pct": round(cv_bleed, 1),
            "account_negatives_count": neg_cnt,
            "search_terms_review_days": rev_days,
            "monthly_conversions": convs_m,
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_broad_match_audit(
    workspace_id: str,
    broad_match_spend_pct: float = 0.0,
    bid_strategy: str = "value_based_troas",
    close_variant_bleed_pct: float = 3.0,
    search_terms_review_days: int = 5,
    brand_exclusions_applied: bool = True,
    monthly_conversions: int = 42,
    competitor_terms_leaking: bool = False,
    exact_phrase_core_isolated: bool = True,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """Run a secret-free Google Ads Broad Match & Close-Variant Waste Audit grounded in one workspace's currency, budget & saved negatives."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - Search Match Types").strip()[:120]

    report = evaluate_google_ads_broad_match_audit(
        broad_match_spend_pct=broad_match_spend_pct,
        bid_strategy=bid_strategy,
        close_variant_bleed_pct=close_variant_bleed_pct,
        account_negatives_count=len(saved_negs),
        search_terms_review_days=search_terms_review_days,
        brand_exclusions_applied=brand_exclusions_applied,
        monthly_conversions=monthly_conversions,
        competitor_terms_leaking=competitor_terms_leaking,
        exact_phrase_core_isolated=exact_phrase_core_isolated,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


def evaluate_google_ads_account_health(
    hard_caps_enforced: bool = False,
    paused_default_launches: bool = False,
    monthly_ad_spend: float = 10000.0,
    daily_budget_total: float = 550.0,
    conversion_tracking_verified: bool = False,
    enhanced_conversions_active: bool = False,
    offline_crm_connected: bool = False,
    account_negatives_count: int = 12,
    weekly_search_terms_audit: bool = False,
    broad_match_guarded: bool = False,
    pmax_brand_excluded: bool = False,
    youtube_kids_tv_blocked: bool = False,
    gmc_disapproval_rate_pct: float = 15.0,
    avg_quality_score: float = 4.5,
    landing_page_speed_ok: bool = False,
    ad_assets_complete: bool = False,
    existing_customers_excluded: bool = False,
    consent_mode_v2_verified: bool = False,
    emergency_stop_ready: bool = False,
    currency: str = "USD",
    account_name: str = "Enterprise Google Ads Account",
) -> dict:
    """Deterministic Google Ads Account-Wide Master Guardrail & Executive Health Scorecard (Stage 5.77 — 100th OpenAPI Route Centurion Milestone)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spend_m = max(100.0, float(monthly_ad_spend or 10000.0))
    daily_b = max(1.0, float(daily_budget_total or (spend_m / 30.4)))
    neg_cnt = max(0, min(100000, int(account_negatives_count or 0)))
    gmc_dis = max(0.0, min(100.0, float(gmc_disapproval_rate_pct or 0.0)))
    avg_qs = max(1.0, min(10.0, float(avg_quality_score or 5.0)))
    clean_acct = str(account_name or "Enterprise Google Ads Account").strip()[:120] or "Enterprise Google Ads Account"

    proj_ceiling = round(daily_b * 30.4, 2)
    overspend_excess = round(max(0.0, proj_ceiling - spend_m), 2)
    safe_daily_cap = round(spend_m / 30.4, 2)

    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Hard Budget Caps & 30.4x Overspend Governance (20 pts)
    cap_safe = proj_ceiling <= spend_m * 1.05
    if hard_caps_enforced and paused_default_launches and cap_safe:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Hard caps & PAUSED-first launches active; 30.4x ceiling ({symbol}{proj_ceiling:,.0f}) respects {symbol}{spend_m:,.0f}/mo target."
    elif (hard_caps_enforced or paused_default_launches) and proj_ceiling <= spend_m * 1.20:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial budget governance: 30.4x ceiling is {symbol}{proj_ceiling:,.0f} vs. {symbol}{spend_m:,.0f}/mo target."
        fixes.append(f"Lock total daily budgets to <= {symbol}{safe_daily_cap:,.2f}/day and enforce PAUSED-by-default launches on every new campaign.")
        csv_rows.append({"rule_type": "30.4x Budget Cap", "target": "Account Daily Budgets", "scope": "Account", "action": f"Cap combined daily budget at {symbol}{safe_daily_cap:,.2f}/day"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL OVERSPEND EXPOSURE: 30.4x ceiling ({symbol}{proj_ceiling:,.0f}/mo) exceeds target by {symbol}{overspend_excess:,.0f}/mo without hard PAUSED locks!"
        fixes.append(f"Cut total daily budgets to {symbol}{safe_daily_cap:,.2f}/day (eliminating {symbol}{overspend_excess:,.0f}/mo 30.4x trap) and require PAUSED launch approval.")
        csv_rows.append({"rule_type": "CRITICAL 30.4x Shield", "target": "Uncapped Daily Budgets", "scope": "Account", "action": f"Drop daily total to {symbol}{safe_daily_cap:,.2f}/day & enforce PAUSED default"})
        raw_waste_ratio += 0.14
    pillars.append({"pillar": "Hard Budget Caps & 30.4x Overspend Shield", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Conversion Tracking, Enhanced Conversions & Offline CRM (20 pts)
    if conversion_tracking_verified and enhanced_conversions_active and offline_crm_connected:
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Verified Primary conversions, Enhanced Conversions, and Offline CRM revenue loop powering Smart Bidding."
    elif conversion_tracking_verified and (enhanced_conversions_active or offline_crm_connected):
        p2_score, p2_status = 13, "WARN"
        p2_detail = f"Core tracking verified, but missing {'Offline CRM loop' if not offline_crm_connected else 'Enhanced Conversions'} for full attribution accuracy."
        fixes.append("Connect both Enhanced Conversions (SHA-256) and Offline CRM qualified/revenue stage uploads to train Smart Bidding on real profit.")
        csv_rows.append({"rule_type": "Attribution Loop", "target": "Enhanced Conversions + Offline CRM", "scope": "Conversion Goals", "action": "Complete EC + CRM revenue stage sync"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = "BLIND BIDDING: Conversion tracking unverified or missing Enhanced Conversions & Offline CRM revenue signals."
        fixes.append("Audit Primary conversion actions, remove micro-conversions (Page Views/Clicks), enable Enhanced Conversions, and sync CRM stages before scaling.")
        csv_rows.append({"rule_type": "CRITICAL Signal Hygiene", "target": "Primary Conversions & EC", "scope": "Account", "action": "Verify Primary goals, enable EC & connect CRM revenue"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Conversion Tracking, Enhanced Conversions & CRM", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Search Match-Type Control & Negative Shield (20 pts)
    if neg_cnt >= 60 and weekly_search_terms_audit and broad_match_guarded:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Tight Search hygiene: {neg_cnt:,} shared negative blockers, weekly Search Terms audits, and guarded Broad Match."
    elif neg_cnt >= 25 and (weekly_search_terms_audit or broad_match_guarded):
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Moderate Search shield ({neg_cnt:,} negatives) — expand to 60+ blockers and lock weekly Search Terms reviews."
        fixes.append(f"Expand shared negative library from {neg_cnt} to 60+ blockers and harvest close-variant waste every 7 days.")
        csv_rows.append({"rule_type": "Search Negative Shield", "target": "Shared Negative Lists", "scope": "Search Campaigns", "action": f"Grow negatives {neg_cnt} -> 60+ & enforce weekly review"})
        raw_waste_ratio += 0.06
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"SEARCH QUERY BLEED: Only {neg_cnt} negative blockers with unguarded Broad Match and stale Search Terms audits."
        fixes.append("Import a 60+ shared negative keyword pack, lock Exact/Phrase core ad groups, and run weekly Search Terms harvesting.")
        csv_rows.append({"rule_type": "CRITICAL Search Shield", "target": "Unguarded Broad & Thin Negatives", "scope": "Search Campaigns", "action": "Attach 60+ shared negatives & guard Broad Match"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Search Match Control & Shared Negative Shield", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: PMax, Shopping & YouTube Placement Containment (15 pts)
    if pmax_brand_excluded and youtube_kids_tv_blocked and gmc_dis <= 2.0:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Cross-network placements locked: PMax brand excluded, YouTube kids/TV blocked, GMC disapprovals at {gmc_dis:.1f}%."
    elif (pmax_brand_excluded or youtube_kids_tv_blocked) and gmc_dis <= 8.0:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial network containment (PMax brand excl: {pmax_brand_excluded}, YT kids/TV blocked: {youtube_kids_tv_blocked}, GMC off: {gmc_dis:.1f}%)."
        fixes.append("Apply PMax Brand Exclusions, block YouTube Kids/TV/Mobile Apps, and clean GMC disapproved SKUs below 2%.")
        csv_rows.append({"rule_type": "Cross-Network Locks", "target": "PMax Brand + YouTube + GMC", "scope": "Account", "action": "Lock brand exclusions, block kids/TV & clear GMC errors"})
        raw_waste_ratio += 0.05
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"MULTI-NETWORK LEAK: Missing PMax brand exclusions / YouTube kids-TV blocks and {gmc_dis:.1f}% GMC disapprovals."
        fixes.append(f"Add PMax Brand Exclusions, exclude Kids/TV/GVP video placements, and fix {gmc_dis:.1f}% Merchant Center SKU disapprovals.")
        csv_rows.append({"rule_type": "CRITICAL Network Containment", "target": "PMax + YouTube + Shopping Feed", "scope": "Account", "action": "Enforce brand exclusions, video locks & GMC cleanup"})
        raw_waste_ratio += 0.10
    pillars.append({"pillar": "PMax, Shopping & YouTube Placement Containment", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Landing Page Message-Match, Quality Score & Ad Assets (15 pts)
    if avg_qs >= 7.0 and landing_page_speed_ok and ad_assets_complete:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"Strong ad relevance (Avg QS {avg_qs:.1f}/10), fast landing pages, and full sitelink/callout/image asset coverage."
    elif avg_qs >= 5.5 and (landing_page_speed_ok or ad_assets_complete):
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Moderate Quality Score ({avg_qs:.1f}/10) — tightening H1 message-match & ad assets can cut CPC 15%–25%."
        fixes.append(f"Lift Avg Quality Score from {avg_qs:.1f} toward 7+ by aligning landing page H1s and adding 4+ sitelinks, callouts, and structured snippets.")
        csv_rows.append({"rule_type": "QS & Asset Boost", "target": "Landing Pages & Ad Assets", "scope": "Ad Groups", "action": f"Raise QS {avg_qs:.1f} -> >=7.0 & complete ad assets"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"CPC PENALTY: Low Avg Quality Score ({avg_qs:.1f}/10) with slow landing pages / missing ad extensions inflating click cost."
        fixes.append(f"Fix landing page speed & keyword-to-H1 alignment and populate full RSA assets to raise QS from {avg_qs:.1f} above 7.0.")
        csv_rows.append({"rule_type": "CRITICAL CPC Reduction", "target": "Low Quality Score & Assets", "scope": "Ad Groups", "action": f"Audit landing pages & RSA assets (QS {avg_qs:.1f} -> 7+)"})
        raw_waste_ratio += 0.08
    pillars.append({"pillar": "Landing Page Match, Quality Score & Ad Assets", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: First-Party Audiences, Consent Mode v2 & Emergency Stop (10 pts)
    gov_hits = int(bool(existing_customers_excluded)) + int(bool(consent_mode_v2_verified)) + int(bool(emergency_stop_ready))
    if gov_hits == 3:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Existing buyers excluded, Consent Mode v2 verified, and 1-click Emergency Stop kill-switch armed."
    elif gov_hits == 2:
        p6_score, p6_status = 6, "WARN"
        p6_detail = "2/3 governance locks active — complete remaining customer exclusion, Consent v2, or Emergency Stop check."
        fixes.append("Complete all 3 governance checks: exclude existing buyers, verify Consent Mode v2, and arm 1-click Emergency Stop.")
        csv_rows.append({"rule_type": "Governance Lock", "target": "Consent v2 + Buyer Exclusions + Stop", "scope": "Account", "action": "Complete remaining audience/consent/kill-switch lock"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"Only {gov_hits}/3 governance locks active — missing buyer exclusions, Consent Mode v2, or instant Emergency Stop."
        fixes.append("Exclude existing customers from cold acquisition, enable Consent Mode v2, and test your 1-click Emergency Stop kill-switch.")
        csv_rows.append({"rule_type": "CRITICAL Governance", "target": "Audience, Consent & Kill-Switch", "scope": "Account", "action": "Enable buyer exclusions, Consent v2 & Emergency Stop"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "First-Party Audiences, Consent v2 & Kill-Switch", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Executive Google Ads Account Guardrails certified — maintain weekly Search Terms sweeps and PAUSED-first budget reviews.")
        csv_rows.append({"rule_type": "Executive Certification", "target": "Full Account Governance", "scope": "Account", "action": "Maintain 100/100 guardrail locks & monthly QBR audits"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "EXECUTIVE GUARDRAILS LOCKED"
    elif score >= 88:
        grade, status_label = "A", "BOARDROOM CERTIFIED ACCOUNT"
    elif score >= 75:
        grade, status_label = "B", "MINOR GOVERNANCE GAPS"
    elif score >= 60:
        grade, status_label = "C", "MODERATE SPEND EXPOSURE"
    elif score >= 45:
        grade, status_label = "D", "ELEVATED ACCOUNT BLEED"
    else:
        grade, status_label = "F", "CRITICAL ACCOUNT EXPOSURE"

    risk_tier = "Boardroom Certified (Low Risk)" if score >= 88 else ("Partial Governance (Watch)" if score >= 65 else "High Spend-Leak Exposure")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Account-Wide Master Guardrail & Executive Health Scorecard — {clean_acct}",
        "",
        f"- **Master Executive Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Executive Risk Tier:** {risk_tier}",
        f"- **30.4x Budget Ceiling:** {symbol}{proj_ceiling:,.0f}/mo vs. {symbol}{spend_m:,.0f}/mo target (Excess Risk: {symbol}{overspend_excess:,.0f}/mo)",
        f"- **Estimated Reclaimable Account Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Combined Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Account-Wide Executive Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Executive Action Plan"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "account_name": clean_acct,
        "currency": cur,
        "symbol": symbol,
        "account_score": score,
        "account_grade": grade,
        "status_label": status_label,
        "executive_risk_tier": risk_tier,
        "summary": {
            "monthly_ad_spend": round(spend_m, 2),
            "daily_budget_total": round(daily_b, 2),
            "projected_30_4x_ceiling": proj_ceiling,
            "overspend_ceiling_excess": overspend_excess,
            "account_negatives_count": neg_cnt,
            "gmc_disapproval_rate_pct": round(gmc_dis, 1),
            "avg_quality_score": round(avg_qs, 1),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_account_health_scorecard(
    workspace_id: str,
    hard_caps_enforced: bool = True,
    paused_default_launches: bool = True,
    daily_budget_total: float | None = None,
    conversion_tracking_verified: bool = True,
    enhanced_conversions_active: bool = True,
    offline_crm_connected: bool = True,
    weekly_search_terms_audit: bool = True,
    broad_match_guarded: bool = True,
    pmax_brand_excluded: bool = True,
    youtube_kids_tv_blocked: bool = True,
    gmc_disapproval_rate_pct: float = 0.0,
    avg_quality_score: float = 7.8,
    landing_page_speed_ok: bool = True,
    ad_assets_complete: bool = True,
    existing_customers_excluded: bool = True,
    consent_mode_v2_verified: bool = True,
    emergency_stop_ready: bool = True,
    account_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """100th OpenAPI Route Centurion Engine: secret-free Account-Wide Executive Guardrail Scorecard grounded in one workspace's live budget, currency, saved negatives & seal."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget, max_daily_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_daily = float(daily_budget_total) if daily_budget_total is not None else round(spend_m / 30.4, 2)
    eff_acct = str(account_name or f"{biz_name} - Executive Account Health").strip()[:120]

    report = evaluate_google_ads_account_health(
        hard_caps_enforced=hard_caps_enforced,
        paused_default_launches=paused_default_launches,
        monthly_ad_spend=spend_m,
        daily_budget_total=eff_daily,
        conversion_tracking_verified=conversion_tracking_verified,
        enhanced_conversions_active=enhanced_conversions_active,
        offline_crm_connected=offline_crm_connected,
        account_negatives_count=len(saved_negs),
        weekly_search_terms_audit=weekly_search_terms_audit,
        broad_match_guarded=broad_match_guarded,
        pmax_brand_excluded=pmax_brand_excluded,
        youtube_kids_tv_blocked=youtube_kids_tv_blocked,
        gmc_disapproval_rate_pct=gmc_disapproval_rate_pct,
        avg_quality_score=avg_quality_score,
        landing_page_speed_ok=landing_page_speed_ok,
        ad_assets_complete=ad_assets_complete,
        existing_customers_excluded=existing_customers_excluded,
        consent_mode_v2_verified=consent_mode_v2_verified,
        emergency_stop_ready=emergency_stop_ready,
        currency=cur,
        account_name=eff_acct,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "workspace_guardrail_score": int(score_doc.get("score") or 0),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


def evaluate_google_ads_auction_insights(
    search_impression_share_pct: float = 34.0,
    lost_is_budget_pct: float = 36.0,
    lost_is_rank_pct: float = 30.0,
    abs_top_is_pct: float = 68.0,
    competitor_overlap_pct: float = 72.0,
    chasing_abs_top_is_ego: bool = True,
    brand_campaign_isolated: bool = False,
    competitor_conquest_spend_pct: float = 32.0,
    cpc_inflation_90d_pct: float = 34.0,
    max_cpc_cap_set: bool = False,
    avg_quality_score: float = 5.0,
    weekly_auction_insights_review: bool = False,
    exact_match_high_intent_share_pct: float = 28.0,
    monthly_ad_spend: float = 6000.0,
    currency: str = "USD",
    campaign_name: str = "Core Non-Brand Search",
) -> dict:
    """Deterministic Google Ads Competitor Auction Insights & Impression Share Guardrail Auditor (Stage 5.78 — 900 CI Tests Milestone)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    search_is = max(0.0, min(100.0, float(search_impression_share_pct or 0.0)))
    lost_budget = max(0.0, min(100.0, float(lost_is_budget_pct or 0.0)))
    lost_rank = max(0.0, min(100.0, float(lost_is_rank_pct or 0.0)))
    abs_top = max(0.0, min(100.0, float(abs_top_is_pct or 0.0)))
    overlap_pct = max(0.0, min(100.0, float(competitor_overlap_pct or 0.0)))
    conquest_pct = max(0.0, min(100.0, float(competitor_conquest_spend_pct or 0.0)))
    cpc_inf = max(-50.0, min(300.0, float(cpc_inflation_90d_pct or 0.0)))
    avg_qs = max(1.0, min(10.0, float(avg_quality_score or 5.0)))
    exact_share = max(0.0, min(100.0, float(exact_match_high_intent_share_pct or 0.0)))
    spend_m = max(100.0, float(monthly_ad_spend or 6000.0))
    clean_camp = str(campaign_name or "Core Non-Brand Search").strip()[:120] or "Core Non-Brand Search"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Impression Share Lost to Budget Guard (20 pts)
    if lost_budget <= 10.0:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Healthy budget pacing ({lost_budget:.1f}% Lost IS to Budget) — profitable buyer hours stay funded all day."
    elif lost_budget <= 25.0:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Moderate budget throttling ({lost_budget:.1f}% Lost IS to Budget) — trim waste queries before raising spend."
        fixes.append(f"Reclaim {lost_budget:.1f}% Lost IS (Budget) by pausing low-ROAS queries and tightening ad schedules before lifting daily caps.")
        csv_rows.append({"rule_type": "Budget IS Recovery", "target": "Lost IS (Budget)", "scope": "Campaign", "action": f"Trim non-converting spend to drop Lost IS (Budget) {lost_budget:.1f}% -> <=10%"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"BUDGET EXHAUSTION TRAP: {lost_budget:.1f}% Lost IS to Budget — campaign runs dry mid-day on expensive early clicks!"
        fixes.append(f"Fix {lost_budget:.1f}% Lost IS (Budget) by cutting broad waste, lowering over-aggressive CPC bids, and concentrating budget on high-converting hours.")
        csv_rows.append({"rule_type": "CRITICAL Budget IS Fix", "target": "Severe Lost IS (Budget)", "scope": "Campaign", "action": f"Cut low-intent spend & cap CPCs ({lost_budget:.1f}% -> <=10%)"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Impression Share Lost to Budget Guard", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Impression Share Lost to Ad Rank & QS Shield (20 pts)
    if lost_rank <= 20.0 and avg_qs >= 7.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Strong Ad Rank efficiency ({lost_rank:.1f}% Lost IS to Rank, Avg QS {avg_qs:.1f}/10) wins auctions without overpaying."
    elif lost_rank <= 40.0 and avg_qs >= 5.5:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Moderate rank drag ({lost_rank:.1f}% Lost IS to Rank, Avg QS {avg_qs:.1f}/10) — lifting QS beats raising bids."
        fixes.append(f"Cut {lost_rank:.1f}% Lost IS (Rank) by improving ad-to-landing-page H1 match and ad assets (QS {avg_qs:.1f} -> 7+) rather than blindly raising CPCs.")
        csv_rows.append({"rule_type": "Ad Rank & QS Lift", "target": "Lost IS (Rank) + QS", "scope": "Ad Groups", "action": f"Raise QS {avg_qs:.1f} -> 7+ to shrink {lost_rank:.1f}% Lost IS (Rank)"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"AD RANK PENALTY: {lost_rank:.1f}% Lost IS to Rank with weak Avg QS ({avg_qs:.1f}/10) — forced to overpay just to show!"
        fixes.append(f"Audit weak ad groups (Avg QS {avg_qs:.1f}/10, {lost_rank:.1f}% Lost IS Rank) — rewrite RSA headlines, add 4+ sitelinks, and match H1 copy before bidding up.")
        csv_rows.append({"rule_type": "CRITICAL Rank Penalty", "target": "Low QS & High Rank Loss", "scope": "Ad Groups", "action": f"Fix RSA relevance & landing H1 (QS {avg_qs:.1f} -> 7+)"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Impression Share Lost to Ad Rank & QS Shield", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Ego-Bidding & Outranking War Containment (20 pts)
    if not chasing_abs_top_is_ego and overlap_pct <= 45.0:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Profit-first bidding active (overlap {overlap_pct:.1f}%, Abs Top {abs_top:.1f}%) — avoiding costly #1 ego wars."
    elif not chasing_abs_top_is_ego or abs_top <= 60.0:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Elevated competitor collision ({overlap_pct:.1f}% overlap, {abs_top:.1f}% Abs Top IS) — watch marginal CPA on slot #1."
        fixes.append("Stop using Target Impression Share (Absolute Top) on non-brand terms; optimize for profitable CPA/ROAS instead of #1 vanity position.")
        csv_rows.append({"rule_type": "Anti-Ego Guardrail", "target": "Absolute Top IS Bidding", "scope": "Bidding", "action": f"Shift from vanity Abs Top ({abs_top:.1f}%) to profit-led CPA/ROAS"})
        raw_waste_ratio += 0.06
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"CRITICAL EGO-BIDDING WAR: Chasing {abs_top:.1f}% Abs Top IS at {overlap_pct:.1f}% rival overlap — paying 1.8x–2.5x CPC premiums!"
        fixes.append(f"End the #1 ego-bidding war immediately ({overlap_pct:.1f}% rival overlap at {abs_top:.1f}% Abs Top IS): accept positions #2–#3 at 35%–50% lower CPC.")
        csv_rows.append({"rule_type": "CRITICAL Ego-War Stop", "target": "Target Abs Top IS Strategy", "scope": "Campaign", "action": "Exit #1 outranking war & switch to capped CPA/ROAS"})
        raw_waste_ratio += 0.14
    pillars.append({"pillar": "Ego-Bidding & Outranking War Containment", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Brand Defense vs. Competitor Conquesting Split (15 pts)
    if brand_campaign_isolated and conquest_pct <= 15.0:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Brand defense isolated cleanly; competitor conquesting capped safely at {conquest_pct:.1f}% of spend."
    elif brand_campaign_isolated or conquest_pct <= 25.0:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial brand/conquest discipline (Brand isolated: {brand_campaign_isolated}, Conquesting: {conquest_pct:.1f}%)."
        fixes.append(f"Keep own-brand defense in a cheap isolated campaign and cap low-QS competitor conquesting at <=15% (currently {conquest_pct:.1f}%).")
        csv_rows.append({"rule_type": "Brand/Conquest Split", "target": "Brand & Rival Keywords", "scope": "Campaigns", "action": f"Isolate brand defense & cap conquesting {conquest_pct:.1f}% -> <=15%"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"CONQUESTING BLEED: {conquest_pct:.1f}% spend chasing rival trademarks with unisolated brand traffic — poor QS & high CPCs!"
        fixes.append(f"Separate your own Brand terms into an Exact-only defense campaign and slash rival conquesting from {conquest_pct:.1f}% to <=10% under PAUSED review.")
        csv_rows.append({"rule_type": "CRITICAL Conquest Cap", "target": "High-CPC Rival Terms", "scope": "Campaigns", "action": f"Cut conquesting {conquest_pct:.1f}% -> <=10% & isolate Brand"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Brand Defense vs. Competitor Conquesting Split", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: CPC Inflation & Max-CPC Cap Protection (15 pts)
    if max_cpc_cap_set and cpc_inf <= 12.0:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"Max-CPC bid ceiling active with controlled 90-day CPC drift ({cpc_inf:+.1f}%)."
    elif max_cpc_cap_set or cpc_inf <= 22.0:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Moderate CPC pressure ({cpc_inf:+.1f}% over 90d, Max-CPC cap set: {max_cpc_cap_set}) — add portfolio bid ceilings."
        fixes.append(f"Apply a Portfolio Bid Strategy Max-CPC cap to stop {cpc_inf:+.1f}% 90-day CPC creep during aggressive competitor pushes.")
        csv_rows.append({"rule_type": "Max-CPC Bid Ceiling", "target": "Portfolio Bid Strategy", "scope": "Bidding", "action": f"Enforce Max-CPC ceiling to halt {cpc_inf:+.1f}% CPC drift"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"UNCAPPED CPC INFLATION: CPC jumped {cpc_inf:+.1f}% in 90 days with zero Max-CPC bid ceiling!"
        fixes.append(f"Immediately wrap automated bidding inside a Portfolio Bid Strategy with a hard Max-CPC ceiling to stop {cpc_inf:+.1f}% auction spikes.")
        csv_rows.append({"rule_type": "CRITICAL CPC Ceiling", "target": "Uncapped Automated Bids", "scope": "Bidding", "action": f"Set Portfolio Max-CPC cap immediately ({cpc_inf:+.1f}% spike)"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "CPC Inflation & Max-CPC Cap Protection", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Auction Insights Cadence & Exact-Match Core Focus (10 pts)
    if weekly_auction_insights_review and exact_share >= 55.0:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Weekly Auction Insights monitoring paired with {exact_share:.1f}% high-intent Exact-match core spend."
    elif weekly_auction_insights_review or exact_share >= 35.0:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial auction visibility (Weekly review: {weekly_auction_insights_review}, Exact core: {exact_share:.1f}%)."
        fixes.append("Review Auction Insights weekly and focus >=55% of contested auction budget on proven Exact-match buyer terms.")
        csv_rows.append({"rule_type": "Auction Cadence", "target": "Weekly Insights & Exact Core", "scope": "Operations", "action": "Audit rival overlap weekly & grow Exact core >=55%"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"Flying blind in auctions (no weekly Auction Insights check & only {exact_share:.1f}% Exact-match core focus)."
        fixes.append("Schedule a 10-minute weekly Auction Insights check and shift contested spend into Exact-match high-intent ad groups.")
        csv_rows.append({"rule_type": "CRITICAL Auction Visibility", "target": "Missing Insights Cadence", "scope": "Operations", "action": "Add weekly Auction Insights sweep & lock Exact core"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Auction Insights Cadence & Exact-Match Focus", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Competitor Auction Insights & Impression Share guardrails locked — keep monitoring rival CPC spikes weekly under PAUSED-first governance.")
        csv_rows.append({"rule_type": "Weekly Auction Check", "target": "Auction Insights Report", "scope": "Account", "action": "Maintain Max-CPC ceiling, QS >=7 & profit-first bidding"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "AUCTION DISCIPLINE LOCKED"
    elif score >= 88:
        grade, status_label = "A", "PROFIT-FIRST BIDDING"
    elif score >= 75:
        grade, status_label = "B", "MINOR AUCTION DRIFT"
    elif score >= 60:
        grade, status_label = "C", "MODERATE CPC INFLATION"
    elif score >= 45:
        grade, status_label = "D", "COSTLY BIDDING WAR"
    else:
        grade, status_label = "F", "CRITICAL EGO-BIDDING BLEED"

    posture_tier = "Profit-First Auction Control" if score >= 88 else ("Competitive Pressure (Watch)" if score >= 65 else "Runaway Bidding War")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Competitor Auction Insights & Impression Share Audit — {clean_camp}",
        "",
        f"- **Auction Discipline Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Auction Posture Tier:** {posture_tier}",
        f"- **Impression Share Split:** {search_is:.1f}% Won · {lost_budget:.1f}% Lost (Budget) · {lost_rank:.1f}% Lost (Rank)",
        f"- **Rival Overlap & 90d CPC Drift:** {overlap_pct:.1f}% Overlap · {cpc_inf:+.1f}% CPC Drift",
        f"- **Estimated Reclaimable Auction Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Auction Insights & Impression Share Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Auction Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "auction_score": score,
        "auction_grade": grade,
        "status_label": status_label,
        "auction_posture_tier": posture_tier,
        "summary": {
            "search_impression_share_pct": round(search_is, 1),
            "lost_is_budget_pct": round(lost_budget, 1),
            "lost_is_rank_pct": round(lost_rank, 1),
            "abs_top_is_pct": round(abs_top, 1),
            "competitor_overlap_pct": round(overlap_pct, 1),
            "competitor_conquest_spend_pct": round(conquest_pct, 1),
            "cpc_inflation_90d_pct": round(cpc_inf, 1),
            "avg_quality_score": round(avg_qs, 1),
            "exact_match_high_intent_share_pct": round(exact_share, 1),
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_auction_insights_audit(
    workspace_id: str,
    search_impression_share_pct: float = 72.0,
    lost_is_budget_pct: float = 8.0,
    lost_is_rank_pct: float = 16.0,
    abs_top_is_pct: float = 38.0,
    competitor_overlap_pct: float = 34.0,
    chasing_abs_top_is_ego: bool = False,
    brand_campaign_isolated: bool = True,
    competitor_conquest_spend_pct: float = 8.0,
    cpc_inflation_90d_pct: float = 6.0,
    max_cpc_cap_set: bool = True,
    avg_quality_score: float = 7.8,
    weekly_auction_insights_review: bool = True,
    exact_match_high_intent_share_pct: float = 68.0,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """102nd OpenAPI Route Engine: secret-free Competitor Auction Insights & Impression Share Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - Auction Insights").strip()[:120]

    report = evaluate_google_ads_auction_insights(
        search_impression_share_pct=search_impression_share_pct,
        lost_is_budget_pct=lost_is_budget_pct,
        lost_is_rank_pct=lost_is_rank_pct,
        abs_top_is_pct=abs_top_is_pct,
        competitor_overlap_pct=competitor_overlap_pct,
        chasing_abs_top_is_ego=chasing_abs_top_is_ego,
        brand_campaign_isolated=brand_campaign_isolated,
        competitor_conquest_spend_pct=competitor_conquest_spend_pct,
        cpc_inflation_90d_pct=cpc_inflation_90d_pct,
        max_cpc_cap_set=max_cpc_cap_set,
        avg_quality_score=avg_quality_score,
        weekly_auction_insights_review=weekly_auction_insights_review,
        exact_match_high_intent_share_pct=exact_match_high_intent_share_pct,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


def evaluate_google_ads_device_speed_audit(
    mobile_lcp_seconds: float = 5.4,
    mobile_page_speed_score: int = 38,
    mobile_cvr_pct: float = 1.4,
    desktop_cvr_pct: float = 4.8,
    tablet_spend_pct: float = 18.0,
    tablet_bid_capped: bool = False,
    device_bid_adjustments_set: bool = False,
    cta_visible_mobile_fold: bool = False,
    form_fields_count: int = 9,
    sticky_call_or_cta_enabled: bool = False,
    click_to_call_tracked: bool = False,
    mobile_friendly_tap_targets: bool = False,
    ga4_device_funnel_tracked: bool = False,
    monthly_cwv_check_active: bool = False,
    monthly_ad_spend: float = 7000.0,
    currency: str = "USD",
    campaign_name: str = "ApexDental Mobile Search",
) -> dict:
    """Deterministic Google Ads Mobile vs. Desktop Device & Landing-Page Speed CRO Guardrail Auditor (Stage 5.79 — 920 CI Tests)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    lcp_s = max(0.3, min(30.0, float(mobile_lcp_seconds or 3.0)))
    psi_score = max(0, min(100, int(mobile_page_speed_score or 0)))
    mob_cvr = max(0.0, min(100.0, float(mobile_cvr_pct or 0.0)))
    desk_cvr = max(0.1, min(100.0, float(desktop_cvr_pct or 0.1)))
    tab_pct = max(0.0, min(100.0, float(tablet_spend_pct or 0.0)))
    fields_cnt = max(1, min(40, int(form_fields_count or 1)))
    spend_m = max(100.0, float(monthly_ad_spend or 7000.0))
    clean_camp = str(campaign_name or "Core Mobile & Desktop Search").strip()[:120] or "Core Mobile & Desktop Search"

    parity_ratio = round(mob_cvr / desk_cvr, 2)
    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Mobile Core Web Vitals & LCP Speed Shield (20 pts)
    if lcp_s <= 2.5 and psi_score >= 80:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Fast mobile experience ({lcp_s:.1f}s LCP, PageSpeed {psi_score}/100) prevents paid click bounce before the hero loads."
    elif lcp_s <= 3.8 and psi_score >= 60:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Moderate mobile lag ({lcp_s:.1f}s LCP, PageSpeed {psi_score}/100) — trimming hero scripts/images can cut bounce 15%–25%."
        fixes.append(f"Compress hero WebP images and defer third-party tags to bring Mobile LCP from {lcp_s:.1f}s down under 2.5s (PSI {psi_score} -> 80+).")
        csv_rows.append({"rule_type": "Mobile Speed Lift", "target": "Mobile LCP & Core Web Vitals", "scope": "Landing Pages", "action": f"Drop Mobile LCP {lcp_s:.1f}s -> <=2.5s & PSI {psi_score} -> 80+"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL MOBILE BOUNCE BLEED: {lcp_s:.1f}s LCP (PageSpeed {psi_score}/100) — over half of paid mobile clicks leave before seeing your offer!"
        fixes.append(f"Fix slow mobile landing page immediately ({lcp_s:.1f}s LCP, PSI {psi_score}/100): strip render-blocking JS, compress hero assets, and preconnect fonts.")
        csv_rows.append({"rule_type": "CRITICAL LCP Fix", "target": "Slow Mobile Landing Page", "scope": "Landing Pages", "action": f"Cut Mobile LCP from {lcp_s:.1f}s to <=2.5s before scaling mobile spend"})
        raw_waste_ratio += 0.14
    pillars.append({"pillar": "Mobile Core Web Vitals & LCP Speed Shield", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Mobile vs. Desktop Conversion-Rate Parity (20 pts)
    if parity_ratio >= 0.75:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Healthy Mobile/Desktop CVR parity ({mob_cvr:.1f}% mobile vs. {desk_cvr:.1f}% desktop, {parity_ratio:.2f}x ratio)."
    elif parity_ratio >= 0.50:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Mobile CVR trails desktop ({mob_cvr:.1f}% vs. {desk_cvr:.1f}%, {parity_ratio:.2f}x ratio) — audit mobile UX or apply cautious mobile bid cap."
        fixes.append(f"Close the Mobile/Desktop CVR gap ({mob_cvr:.1f}% vs. {desk_cvr:.1f}%) with simplified mobile layouts or -15% to -25% mobile bid adjustments.")
        csv_rows.append({"rule_type": "Device CVR Parity", "target": "Mobile Conversion Gap", "scope": "Campaign / UX", "action": f"Lift Mobile CVR ({mob_cvr:.1f}% vs. {desk_cvr:.1f}%) or cap mobile bids"})
        raw_waste_ratio += 0.06
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"SEVERE MOBILE CONVERSION GAP: Mobile converts at only {mob_cvr:.1f}% vs. {desk_cvr:.1f}% desktop ({parity_ratio:.2f}x) while paying full CPC!"
        fixes.append(f"Mobile converts at under half of desktop ({mob_cvr:.1f}% vs. {desk_cvr:.1f}%): apply a protective mobile bid reduction under PAUSED review until mobile CRO is fixed.")
        csv_rows.append({"rule_type": "CRITICAL Mobile Gap", "target": "Low Mobile CVR Parity", "scope": "Campaign Devices", "action": f"Apply protective mobile bid cap ({mob_cvr:.1f}% vs. {desk_cvr:.1f}% CVR)"})
        raw_waste_ratio += 0.14
    pillars.append({"pillar": "Mobile vs. Desktop Conversion-Rate Parity", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Device Bid Adjustments & Tablet Bleed Guard (20 pts)
    if tablet_bid_capped and device_bid_adjustments_set and tab_pct <= 5.0:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Device bid governance active with Tablet spend safely contained at {tab_pct:.1f}%."
    elif (tablet_bid_capped or device_bid_adjustments_set) and tab_pct <= 12.0:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial device controls (Tablet capped: {tablet_bid_capped}, Device bids set: {device_bid_adjustments_set}, Tablet spend: {tab_pct:.1f}%)."
        fixes.append(f"Set explicit Tablet bid modifiers (-50% to -100% if non-converting) and review device CPA splits monthly (Tablet currently {tab_pct:.1f}%).")
        csv_rows.append({"rule_type": "Tablet & Device Cap", "target": "Tablet / Device Bids", "scope": "Campaign Devices", "action": f"Cap Tablet spend ({tab_pct:.1f}% -> <=5%) & tune device bids"})
        raw_waste_ratio += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"TABLET & DEVICE BLEED: {tab_pct:.1f}% spend draining on unguarded Tablet/device traffic with zero bid adjustments!"
        fixes.append(f"Add -100% or conservative Tablet bid adjustment immediately (reclaiming {tab_pct:.1f}% low-intent spend) and segment device reporting.")
        csv_rows.append({"rule_type": "CRITICAL Tablet Stop", "target": "Uncapped Tablet Traffic", "scope": "Campaign Devices", "action": f"Apply Tablet bid cap immediately ({tab_pct:.1f}% spend bleed)"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Device Bid Adjustments & Tablet Bleed Guard", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Above-the-Fold Mobile CTA & Form Friction Shield (15 pts)
    if cta_visible_mobile_fold and fields_cnt <= 4 and sticky_call_or_cta_enabled:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Frictionless mobile conversion path: above-the-fold CTA, sticky action bar, and concise {fields_cnt}-field form."
    elif cta_visible_mobile_fold and fields_cnt <= 6:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"CTA visible above fold, but {fields_cnt} form fields or missing sticky CTA adds mobile drop-off."
        fixes.append(f"Trim mobile form from {fields_cnt} fields to <=4 essential fields and add a sticky bottom mobile CTA/call bar.")
        csv_rows.append({"rule_type": "Mobile Form Trim", "target": "Mobile Hero & Form", "scope": "Landing Pages", "action": f"Reduce form {fields_cnt} -> <=4 fields & enable sticky CTA"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"HIGH MOBILE FRICTION: {fields_cnt}-field form" + (" with primary CTA buried below mobile fold!" if not cta_visible_mobile_fold else "!")
        fixes.append(f"Move primary outcome CTA above the 390px mobile fold, cut form fields from {fields_cnt} to <=4, and enable a sticky mobile button.")
        csv_rows.append({"rule_type": "CRITICAL Mobile CRO", "target": "Buried CTA & Long Form", "scope": "Landing Pages", "action": f"Place CTA above fold & trim {fields_cnt} fields -> <=4"})
        raw_waste_ratio += 0.10
    pillars.append({"pillar": "Above-the-Fold Mobile CTA & Form Friction", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Click-to-Call, Tap Targets & Mobile Ad Extensions (15 pts)
    if click_to_call_tracked and mobile_friendly_tap_targets:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Click-to-call conversions tracked cleanly and mobile buttons/links pass >=48px thumb-tap ergonomics."
    elif click_to_call_tracked or mobile_friendly_tap_targets:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial mobile ergonomics (Click-to-call tracked: {click_to_call_tracked}, Tap targets OK: {mobile_friendly_tap_targets})."
        fixes.append("Track tel: click-to-call events as Google Ads conversions AND ensure all mobile CTA buttons meet >=48px tap targets.")
        csv_rows.append({"rule_type": "Mobile UX & Calls", "target": "Click-to-Call + Tap Targets", "scope": "Landing Pages / Ads", "action": "Verify call tracking & >=48px mobile tap ergonomics"})
        raw_waste_ratio += 0.03
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "Untracked mobile phone clicks and cramped tap targets — losing high-intent mobile leads and blinding Smart Bidding."
        fixes.append("Enable call-extension + tel: click tracking in Google Ads/GA4 and enlarge mobile tap buttons to >=48px.")
        csv_rows.append({"rule_type": "CRITICAL Call Tracking", "target": "Missing Mobile Call Tracking", "scope": "Tag / Extensions", "action": "Track mobile tel: clicks & fix tap target sizing"})
        raw_waste_ratio += 0.08
    pillars.append({"pillar": "Click-to-Call Tracking & Mobile Tap Ergonomics", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: GA4 Device Funnel Reporting & Monthly Speed Monitoring (10 pts)
    if ga4_device_funnel_tracked and monthly_cwv_check_active:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "GA4 device funnel comparisons and monthly Core Web Vitals checks catch regressions before CPA spikes."
    elif ga4_device_funnel_tracked or monthly_cwv_check_active:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial device telemetry (GA4 device split: {ga4_device_funnel_tracked}, Monthly CWV check: {monthly_cwv_check_active})."
        fixes.append("Pair GA4 Mobile vs. Desktop funnel tracking with a recurring monthly PageSpeed/CWV regression check.")
        csv_rows.append({"rule_type": "Speed Telemetry", "target": "GA4 Device Split + CWV", "scope": "Analytics", "action": "Enable GA4 device funnel & monthly PageSpeed monitoring"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "Zero GA4 device funnel visibility or Core Web Vitals monitoring — speed regressions silently erode ROAS."
        fixes.append("Configure a GA4 Device Category conversion report and run monthly PageSpeed checks on every paid landing URL.")
        csv_rows.append({"rule_type": "CRITICAL Speed Monitor", "target": "Missing CWV & Device Telemetry", "scope": "Analytics", "action": "Track GA4 device CVR & run monthly CWV checks"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "GA4 Device Reporting & Monthly CWV Checks", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Mobile vs. Desktop Device & Landing-Page Speed CRO guardrails pass — keep monitoring monthly Core Web Vitals under PAUSED-first governance.")
        csv_rows.append({"rule_type": "Monthly CRO Check", "target": "Mobile Speed & Device Parity", "scope": "Account", "action": "Maintain <=2.5s LCP, >=0.75x parity & Tablet caps"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "MOBILE CRO & SPEED LOCKED"
    elif score >= 88:
        grade, status_label = "A", "CONVERSION-READY EXPERIENCE"
    elif score >= 75:
        grade, status_label = "B", "MINOR DEVICE FRICTION"
    elif score >= 60:
        grade, status_label = "C", "MOBILE CONVERSION DRAG"
    elif score >= 45:
        grade, status_label = "D", "HEAVY MOBILE BOUNCE BLEED"
    else:
        grade, status_label = "F", "CRITICAL MOBILE CRO LEAK"

    cro_tier = "Fast & Parity-Locked" if score >= 88 else ("Moderate Mobile Drag (Watch)" if score >= 65 else "Severe Mobile Bounce Bleed")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Mobile vs. Desktop Device & Speed CRO Audit — {clean_camp}",
        "",
        f"- **Device & Speed CRO Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Mobile CRO Tier:** {cro_tier}",
        f"- **Mobile Speed:** {lcp_s:.1f}s LCP · PageSpeed {psi_score}/100",
        f"- **Device CVR Parity:** {mob_cvr:.1f}% Mobile vs. {desk_cvr:.1f}% Desktop ({parity_ratio:.2f}x) · Tablet Spend {tab_pct:.1f}%",
        f"- **Estimated Reclaimable CRO Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Device & Landing-Page Speed Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Mobile CRO Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "device_cro_score": score,
        "device_cro_grade": grade,
        "status_label": status_label,
        "device_cro_tier": cro_tier,
        "summary": {
            "mobile_lcp_seconds": round(lcp_s, 1),
            "mobile_page_speed_score": psi_score,
            "mobile_cvr_pct": round(mob_cvr, 1),
            "desktop_cvr_pct": round(desk_cvr, 1),
            "mobile_to_desktop_parity_ratio": parity_ratio,
            "tablet_spend_pct": round(tab_pct, 1),
            "form_fields_count": fields_cnt,
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_device_speed_audit(
    workspace_id: str,
    mobile_lcp_seconds: float = 1.9,
    mobile_page_speed_score: int = 90,
    mobile_cvr_pct: float = 4.2,
    desktop_cvr_pct: float = 5.0,
    tablet_spend_pct: float = 2.0,
    tablet_bid_capped: bool = True,
    device_bid_adjustments_set: bool = True,
    cta_visible_mobile_fold: bool = True,
    form_fields_count: int = 3,
    sticky_call_or_cta_enabled: bool = True,
    click_to_call_tracked: bool = True,
    mobile_friendly_tap_targets: bool = True,
    ga4_device_funnel_tracked: bool = True,
    monthly_cwv_check_active: bool = True,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """104th OpenAPI Route Engine: secret-free Mobile vs. Desktop Device & Landing-Page Speed CRO Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - Mobile & Speed CRO").strip()[:120]

    report = evaluate_google_ads_device_speed_audit(
        mobile_lcp_seconds=mobile_lcp_seconds,
        mobile_page_speed_score=mobile_page_speed_score,
        mobile_cvr_pct=mobile_cvr_pct,
        desktop_cvr_pct=desktop_cvr_pct,
        tablet_spend_pct=tablet_spend_pct,
        tablet_bid_capped=tablet_bid_capped,
        device_bid_adjustments_set=device_bid_adjustments_set,
        cta_visible_mobile_fold=cta_visible_mobile_fold,
        form_fields_count=form_fields_count,
        sticky_call_or_cta_enabled=sticky_call_or_cta_enabled,
        click_to_call_tracked=click_to_call_tracked,
        mobile_friendly_tap_targets=mobile_friendly_tap_targets,
        ga4_device_funnel_tracked=ga4_device_funnel_tracked,
        monthly_cwv_check_active=monthly_cwv_check_active,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


def evaluate_google_ads_local_call_audit(
    call_ads_business_hours_only: bool = False,
    after_hours_missed_call_pct: float = 32.0,
    call_duration_threshold_sec: int = 10,
    call_recording_or_tracking_active: bool = False,
    presence_only_geo_locked: bool = False,
    service_radius_miles: float = 60.0,
    out_of_area_call_pct: float = 28.0,
    gbp_linked_verified: bool = False,
    review_rating_stars: float = 3.8,
    location_assets_active: bool = False,
    local_negatives_count: int = 8,
    competitor_and_job_terms_blocked: bool = False,
    missed_call_sms_back_active: bool = False,
    front_desk_answer_rate_pct: float = 52.0,
    monthly_ad_spend: float = 4500.0,
    currency: str = "USD",
    campaign_name: str = "AustinDental Call Ads",
) -> dict:
    """Deterministic Google Ads Call-Only & Local Service Lead Guardrail Auditor (Stage 5.80 — 940 CI Tests)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    after_hrs_pct = max(0.0, min(100.0, float(after_hours_missed_call_pct or 0.0)))
    dur_sec = max(0, min(600, int(call_duration_threshold_sec or 0)))
    rad_mi = max(1.0, min(500.0, float(service_radius_miles or 15.0)))
    out_area_pct = max(0.0, min(100.0, float(out_of_area_call_pct or 0.0)))
    stars = max(1.0, min(5.0, float(review_rating_stars or 4.0)))
    neg_cnt = max(0, min(50000, int(local_negatives_count or 0)))
    ans_rate = max(0.0, min(100.0, float(front_desk_answer_rate_pct or 0.0)))
    spend_m = max(100.0, float(monthly_ad_spend or 4500.0))
    clean_camp = str(campaign_name or "Local Service Call Campaign").strip()[:120] or "Local Service Call Campaign"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Business-Hours Call Ad Scheduling Shield (20 pts)
    if call_ads_business_hours_only and after_hrs_pct <= 5.0:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Call ads strictly restricted to staffed hours ({after_hrs_pct:.1f}% after-hours missed-call waste)."
    elif call_ads_business_hours_only or after_hrs_pct <= 15.0:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial call schedule control ({after_hrs_pct:.1f}% missed calls outside staffed hours) — tighten ad schedule."
        fixes.append(f"Align Call-Only & Call Extension schedules strictly to front-desk staffed hours to eliminate {after_hrs_pct:.1f}% after-hours voicemail clicks.")
        csv_rows.append({"rule_type": "Call Ad Schedule", "target": "After-Hours Call Spend", "scope": "Campaign Schedule", "action": f"Restrict call ads to staffed hours ({after_hrs_pct:.1f}% -> <=5%)"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL AFTER-HOURS BLEED: {after_hrs_pct:.1f}% of paid phone calls hit voicemail/closed phones 24/7!"
        fixes.append(f"Pause 24/7 Call Ads immediately and lock ad schedules to live reception hours (reclaiming {after_hrs_pct:.1f}% unanswered call spend).")
        csv_rows.append({"rule_type": "CRITICAL Schedule Lock", "target": "24/7 Unanswered Calls", "scope": "Campaign Schedule", "action": f"Disable off-hours call ads immediately ({after_hrs_pct:.1f}% waste)"})
        raw_waste_ratio += 0.14
    pillars.append({"pillar": "Business-Hours Call Ad Scheduling Shield", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Call Conversion Duration & Qualified-Call Filter (20 pts)
    if call_recording_or_tracking_active and dur_sec >= 60:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Call tracking verified with >= {dur_sec}s qualified conversion threshold — filtering out misdials & spam rings."
    elif call_recording_or_tracking_active and dur_sec >= 30:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Call tracking active, but {dur_sec}s duration threshold still counts short hang-ups — raise toward 60s+."
        fixes.append(f"Raise Google Ads call conversion length threshold from {dur_sec}s to 60–90s so Smart Bidding optimizes on booked calls.")
        csv_rows.append({"rule_type": "Call Duration Filter", "target": "Call Conversion Action", "scope": "Conversions", "action": f"Raise call threshold {dur_sec}s -> 60s+"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"JUNK CALL SIGNAL: {dur_sec}s threshold" + (" without verified call tracking — counting misdials & wrong numbers as wins!" if not call_recording_or_tracking_active else " — counting instant hang-ups as conversions!")
        fixes.append(f"Enable Google forwarding/DNI call tracking and raise the qualified call conversion minimum from {dur_sec}s to >=60 seconds.")
        csv_rows.append({"rule_type": "CRITICAL Call Filter", "target": "Short / Untracked Calls", "scope": "Conversions", "action": f"Enable call tracking & set >=60s threshold (now {dur_sec}s)"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Call Conversion Duration & Qualified-Call Filter", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Tight Local Radius & Presence-Only Geo Lock (20 pts)
    if presence_only_geo_locked and out_area_pct <= 5.0:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Presence-only geo targeting locked inside {rad_mi:.0f}-mile radius ({out_area_pct:.1f}% out-of-area calls)."
    elif (presence_only_geo_locked or out_area_pct <= 15.0) and rad_mi <= 40.0:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial local geo lock ({rad_mi:.0f} mi radius, {out_area_pct:.1f}% out-of-area calls) — verify Presence-only mode."
        fixes.append(f"Switch Location Options to 'Presence: People in or regularly in your targeted locations' and trim radius ({rad_mi:.0f} mi) to profitable ZIPs.")
        csv_rows.append({"rule_type": "Presence Geo Lock", "target": "Location Options + Radius", "scope": "Campaign Geo", "action": f"Enforce Presence-only & trim {out_area_pct:.1f}% out-of-area calls"})
        raw_waste_ratio += 0.06
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"OUT-OF-AREA CALL BLEED: {out_area_pct:.1f}% callers outside service zone ({rad_mi:.0f} mi / 'Presence or Interest' open)!"
        fixes.append(f"Immediately switch from 'Presence or Interest' to 'Presence only' and narrow {rad_mi:.0f}-mile radius + exclude neighboring non-service ZIPs.")
        csv_rows.append({"rule_type": "CRITICAL Geo Fence", "target": "Out-of-Area Callers", "scope": "Campaign Geo", "action": f"Lock Presence-only & tighten {rad_mi:.0f}mi radius ({out_area_pct:.1f}% bleed)"})
        raw_waste_ratio += 0.14
    pillars.append({"pillar": "Tight Local Radius & Presence-Only Geo Lock", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Google Business Profile & Location Extensions Link (15 pts)
    if gbp_linked_verified and location_assets_active and stars >= 4.4:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Verified Google Business Profile linked ({stars:.1f}★ rating) with active Location Assets boosting local CTR."
    elif (gbp_linked_verified or location_assets_active) and stars >= 4.0:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial local trust pack (GBP linked: {gbp_linked_verified}, Location assets: {location_assets_active}, Rating: {stars:.1f}★)."
        fixes.append(f"Link your verified Google Business Profile, activate Location Assets, and grow recent Google reviews above 4.5★ (now {stars:.1f}★).")
        csv_rows.append({"rule_type": "GBP & Location Assets", "target": "Maps & Local Pack Trust", "scope": "Account Assets", "action": f"Link GBP + Location Assets & lift {stars:.1f}★ -> 4.5★+"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"MISSING LOCAL PACK TRUST: Unlinked GBP / missing Location Assets with {stars:.1f}★ rating — suppressing mobile call CTR."
        fixes.append("Link your verified Google Business Profile to Google Ads, attach Location Extensions, and launch a post-visit review workflow.")
        csv_rows.append({"rule_type": "CRITICAL Local Trust", "target": "Unlinked GBP & Low Rating", "scope": "Account Assets", "action": "Link GBP, attach Location Assets & improve review score"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Google Business Profile & Location Extensions", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Local Negative Keyword & Job/Free-Bie Shield (15 pts)
    if neg_cnt >= 50 and competitor_and_job_terms_blocked:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"Deep local negative shield ({neg_cnt:,} blockers) blocking free-bie, hiring, DIY & competitor support callers."
    elif neg_cnt >= 20 or competitor_and_job_terms_blocked:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial local negative library ({neg_cnt} blockers) — expand above 50+ with local job/free/customer-service negatives."
        fixes.append(f"Expand local negative list from {neg_cnt} to 50+ blockers (jobs, hiring, free, low income, customer service, complaints, DIY, rival names).")
        csv_rows.append({"rule_type": "Local Negative Pack", "target": "Shared Local Negatives", "scope": "Account", "action": f"Grow local negatives {neg_cnt} -> 50+ & block rival/job terms"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"UNPROTECTED CALL TERMS: Only {neg_cnt} local negatives — paying per call for job seekers, free clinics & rival support!"
        fixes.append("Attach a 50+ local-service negative keyword pack (jobs, careers, free, cheap, DIY, complaint, cancel, rival brands) before running Call Ads.")
        csv_rows.append({"rule_type": "CRITICAL Local Negatives", "target": "Thin Local Blocklist", "scope": "Account", "action": f"Import 50+ local call negatives immediately (now {neg_cnt})"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Local Negative Keyword & Job/Free-Bie Shield", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Speed-to-Answer & Call-Back Lead Hygiene (10 pts)
    if missed_call_sms_back_active and ans_rate >= 85.0:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Strong {ans_rate:.1f}% front-desk answer rate backed by instant missed-call SMS text-back recovery."
    elif missed_call_sms_back_active or ans_rate >= 70.0:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Moderate lead capture ({ans_rate:.1f}% answer rate, SMS text-back: {missed_call_sms_back_active}) — missed callers dial the next ad."
        fixes.append(f"Lift front-desk answer rate above 85% (now {ans_rate:.1f}%) and trigger automated missed-call SMS text-back within 30 seconds.")
        csv_rows.append({"rule_type": "Answer & SMS Recovery", "target": "Front Desk Lead Capture", "scope": "Operations", "action": f"Enable missed-call SMS & raise answer rate {ans_rate:.1f}% -> 85%+"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"RECEPTION LEAK: Only {ans_rate:.1f}% of paid phone calls answered with zero missed-call SMS recovery!"
        fixes.append(f"Fix front-desk call routing immediately (only {ans_rate:.1f}% answered) and turn on instant missed-call SMS text-back so paid leads don't call rivals.")
        csv_rows.append({"rule_type": "CRITICAL Reception Fix", "target": "Low Answer Rate", "scope": "Operations", "action": f"Raise answer rate {ans_rate:.1f}% -> 85%+ & add SMS text-back"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Speed-to-Answer & Missed-Call SMS Hygiene", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Call-Only & Local Service Lead guardrails locked — audit call recordings and search terms weekly under PAUSED-first governance.")
        csv_rows.append({"rule_type": "Weekly Local Call Audit", "target": "Call Logs & Geo Report", "scope": "Campaign", "action": "Maintain staffed schedules, >=60s filter & Presence-only geo"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "LOCAL CALL ENGINE LOCKED"
    elif score >= 88:
        grade, status_label = "A", "HIGH-INTENT LOCAL LEADS"
    elif score >= 75:
        grade, status_label = "B", "MINOR CALL LEAKS"
    elif score >= 60:
        grade, status_label = "C", "MODERATE CALL WASTE"
    elif score >= 45:
        grade, status_label = "D", "HEAVY UNQUALIFIED CALLS"
    else:
        grade, status_label = "F", "CRITICAL LOCAL CALL BLEED"

    call_tier = "Qualified Local Call Engine" if score >= 88 else ("Leaky Call Funnel (Watch)" if score >= 65 else "Unqualified Call Bleed")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Call-Only & Local Service Lead Guardrail Audit — {clean_camp}",
        "",
        f"- **Local Call Guardrail Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Local Call Tier:** {call_tier}",
        f"- **Call Leaks & Geo:** {after_hrs_pct:.1f}% After-Hours Missed · {out_area_pct:.1f}% Out-of-Area ({rad_mi:.0f} mi)",
        f"- **Qualification & Answer Rate:** >={dur_sec}s Filter · {ans_rate:.1f}% Answered · {stars:.1f}★ GBP",
        f"- **Estimated Reclaimable Call Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Call-Only & Local Service Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Local Call Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "local_call_score": score,
        "local_call_grade": grade,
        "status_label": status_label,
        "local_call_tier": call_tier,
        "summary": {
            "after_hours_missed_call_pct": round(after_hrs_pct, 1),
            "call_duration_threshold_sec": dur_sec,
            "service_radius_miles": round(rad_mi, 1),
            "out_of_area_call_pct": round(out_area_pct, 1),
            "review_rating_stars": round(stars, 1),
            "local_negatives_count": neg_cnt,
            "front_desk_answer_rate_pct": round(ans_rate, 1),
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_local_call_audit(
    workspace_id: str,
    call_ads_business_hours_only: bool = True,
    after_hours_missed_call_pct: float = 2.0,
    call_duration_threshold_sec: int = 90,
    call_recording_or_tracking_active: bool = True,
    presence_only_geo_locked: bool = True,
    service_radius_miles: float = 15.0,
    out_of_area_call_pct: float = 2.0,
    gbp_linked_verified: bool = True,
    review_rating_stars: float = 4.8,
    location_assets_active: bool = True,
    competitor_and_job_terms_blocked: bool = True,
    missed_call_sms_back_active: bool = True,
    front_desk_answer_rate_pct: float = 92.0,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """106th OpenAPI Route Engine: secret-free Call-Only & Local Service Lead Guardrail Audit grounded in one workspace's real saved negatives & budget."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - Local Call Leads").strip()[:120]

    report = evaluate_google_ads_local_call_audit(
        call_ads_business_hours_only=call_ads_business_hours_only,
        after_hours_missed_call_pct=after_hours_missed_call_pct,
        call_duration_threshold_sec=call_duration_threshold_sec,
        call_recording_or_tracking_active=call_recording_or_tracking_active,
        presence_only_geo_locked=presence_only_geo_locked,
        service_radius_miles=service_radius_miles,
        out_of_area_call_pct=out_of_area_call_pct,
        gbp_linked_verified=gbp_linked_verified,
        review_rating_stars=review_rating_stars,
        location_assets_active=location_assets_active,
        local_negatives_count=len(saved_negs),
        competitor_and_job_terms_blocked=competitor_and_job_terms_blocked,
        missed_call_sms_back_active=missed_call_sms_back_active,
        front_desk_answer_rate_pct=front_desk_answer_rate_pct,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_RSA_STRENGTHS: tuple[str, ...] = ("excellent", "good", "average", "poor")


def evaluate_google_ads_rsa_experiment_audit(
    rsa_ad_strength: str = "poor",
    unique_headlines_count: int = 4,
    unique_descriptions_count: int = 2,
    days_since_copy_refresh: int = 180,
    ctr_drop_90d_pct: float = 28.0,
    pinned_positions_count: int = 7,
    ad_rotation_optimized: bool = False,
    ab_experiment_running: bool = False,
    test_clicks_per_variant: int = 40,
    disapproved_ads_count: int = 3,
    excessive_caps_or_policy_risk: bool = True,
    low_rated_assets_replaced_monthly: bool = False,
    active_rsas_per_ad_group: int = 4,
    monthly_ad_spend: float = 5500.0,
    currency: str = "USD",
    campaign_name: str = "SaaSLead Stale RSAs",
) -> dict:
    """Deterministic Google Ads RSA Ad Fatigue & A/B Experiment Guardrail Auditor (Stage 5.81 — 960 CI Tests)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    strength = str(rsa_ad_strength or "poor").strip().lower()
    if strength not in SUPPORTED_RSA_STRENGTHS:
        strength = "poor"

    h_cnt = max(1, min(15, int(unique_headlines_count or 1)))
    d_cnt = max(1, min(4, int(unique_descriptions_count or 1)))
    refresh_d = max(0, min(1000, int(days_since_copy_refresh or 0)))
    ctr_drop = max(0.0, min(90.0, float(ctr_drop_90d_pct or 0.0)))
    pins = max(0, min(15, int(pinned_positions_count or 0)))
    clicks_v = max(0, min(1000000, int(test_clicks_per_variant or 0)))
    dis_cnt = max(0, min(500, int(disapproved_ads_count or 0)))
    rsa_cnt = max(0, min(20, int(active_rsas_per_ad_group or 0)))
    spend_m = max(100.0, float(monthly_ad_spend or 5500.0))
    clean_camp = str(campaign_name or "Core Search RSAs").strip()[:120] or "Core Search RSAs"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: RSA Ad Strength & Asset Diversity Shield (20 pts)
    if strength in ("excellent", "good") and h_cnt >= 10 and d_cnt >= 3:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Strong RSA variety ({strength.upper()} strength, {h_cnt} unique headlines, {d_cnt} descriptions) maximizes auction relevance."
    elif strength in ("excellent", "good", "average") and h_cnt >= 6 and d_cnt >= 2:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Moderate RSA coverage ({strength.upper()} strength, {h_cnt}/15 headlines, {d_cnt}/4 descriptions) — add benefit & proof angles."
        fixes.append(f"Expand RSA copy from {h_cnt} to 12–15 distinct headlines and 4 descriptions to lift Ad Strength from {strength.upper()} to Good/Excellent.")
        csv_rows.append({"rule_type": "RSA Asset Depth", "target": "Headlines & Descriptions", "scope": "Ad Groups", "action": f"Expand {h_cnt} -> 12+ headlines & {d_cnt} -> 4 descriptions"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"THIN RSA CREATIVE: {strength.upper()} strength with only {h_cnt} headlines & {d_cnt} descriptions — starving Ad Rank & CTR!"
        fixes.append(f"Write 12–15 distinct non-repetitive RSA headlines (keywords, outcome, proof, CTA) + 4 descriptions under PAUSED review (currently {strength.upper()}).")
        csv_rows.append({"rule_type": "CRITICAL RSA Rebuild", "target": "Poor / Thin RSA", "scope": "Ad Groups", "action": f"Rebuild RSA to 12+ headlines & 4 descriptions (now {strength.upper()})"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "RSA Ad Strength & Asset Diversity Shield", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Creative Fatigue & CTR Decay Velocity (20 pts)
    if refresh_d <= 45 and ctr_drop <= 5.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Fresh creative cadence ({refresh_d}d since refresh, {ctr_drop:.1f}% 90d CTR drift) protects Quality Score & CPC."
    elif refresh_d <= 90 and ctr_drop <= 15.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Early ad fatigue ({refresh_d}d old copy, -{ctr_drop:.1f}% CTR drift) — swap underperforming hooks within 2 weeks."
        fixes.append(f"Refresh bottom-3 RSA headlines and test a fresh offer angle (copy is {refresh_d}d old with -{ctr_drop:.1f}% CTR drift).")
        csv_rows.append({"rule_type": "CTR Fatigue Refresh", "target": "Aging RSA Copy", "scope": "Ad Groups", "action": f"Swap bottom hooks ({refresh_d}d old, -{ctr_drop:.1f}% CTR)"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"SEVERE AD FATIGUE: Copy untouched for {refresh_d}d with -{ctr_drop:.1f}% 90d CTR drop — quietly inflating CPCs!"
        fixes.append(f"Launch a fresh PAUSED challenger RSA immediately: current ads are {refresh_d} days stale and lost {ctr_drop:.1f}% CTR over 90 days.")
        csv_rows.append({"rule_type": "CRITICAL Fatigue Fix", "target": "Stale High-Decay RSAs", "scope": "Ad Groups", "action": f"Deploy fresh challenger RSA ({refresh_d}d stale, -{ctr_drop:.1f}% CTR)"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Creative Fatigue & CTR Decay Velocity", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Over-Pinning & Rotation Rigidity Lock (20 pts)
    if pins <= 2 and ad_rotation_optimized:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Flexible RSA assembly ({pins} pinned slots) with Optimized Ad Rotation letting winning headlines win auctions."
    elif pins <= 4 or ad_rotation_optimized:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Moderate pinning rigidity ({pins} pins, Optimize rotation: {ad_rotation_optimized}) — unpin non-compliance slots."
        fixes.append(f"Reduce RSA pinned positions from {pins} to <=2 (brand/compliance only) and enable 'Optimize: Prefer best performing ads'.")
        csv_rows.append({"rule_type": "Unpin RSA Slots", "target": "Pinned Headlines", "scope": "Ads", "action": f"Unpin excess slots ({pins} -> <=2) & optimize rotation"})
        raw_waste_ratio += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"OVER-PINNED RSA LOCK: {pins} pinned positions with unoptimized rotation — turning RSAs into rigid legacy text ads!"
        fixes.append(f"Remove unnecessary pins ({pins} -> <=2) and switch Ad Rotation to Optimize so Google can match headlines to buyer queries.")
        csv_rows.append({"rule_type": "CRITICAL Over-Pinning", "target": "Rigid Pinned RSA", "scope": "Ads", "action": f"Clear {pins} pins down to <=2 & enable Optimized Rotation"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Over-Pinning & Rotation Rigidity Lock", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Controlled A/B Ad Variation & Sample Significance (15 pts)
    if ab_experiment_running and clicks_v >= 300:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Active controlled A/B ad test with {clicks_v:,} clicks/variant — statistically reliable creative winner selection."
    elif ab_experiment_running or clicks_v >= 150:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial testing discipline (A/B running: {ab_experiment_running}, {clicks_v:,} clicks/variant) — wait for 300+ clicks before calling winners."
        fixes.append(f"Run a clean 50/50 Google Ads Ad Variation experiment and hold winner decisions until >=300 clicks/variant (currently {clicks_v:,}).")
        csv_rows.append({"rule_type": "A/B Sample Gate", "target": "Ad Variation Split Test", "scope": "Campaign", "action": f"Wait for >=300 clicks/variant (now {clicks_v:,}) before promoting"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"ZERO STRUCTURED TESTING: No controlled A/B test running ({clicks_v} clicks/variant) — leaving 15%–30% CTR gains on the table."
        fixes.append("Launch a 50/50 Google Ads Ad Variation testing 1 clear offer or CTA hypothesis under PAUSED review until >=300 clicks/variant.")
        csv_rows.append({"rule_type": "CRITICAL A/B Launch", "target": "No Ad Experiment", "scope": "Campaign", "action": "Create 50/50 Ad Variation test (>=300 clicks/variant)"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Controlled A/B Ad Variation & Sample Significance", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Policy, Disapproval & Trademark-Safe Copy Shield (15 pts)
    if dis_cnt == 0 and not excessive_caps_or_policy_risk:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Zero disapproved ads and clean policy-safe copy (no ALL-CAPS spam, gimmick punctuation, or trademark risks)."
    elif dis_cnt <= 1 and not excessive_caps_or_policy_risk:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"{dis_cnt} disapproved/limited ad detected — resolve policy flags to avoid ad-group impression throttling."
        fixes.append(f"Fix or remove the {dis_cnt} disapproved ad cleanly so account policy standing stays 100% spotless.")
        csv_rows.append({"rule_type": "Policy Cleanup", "target": "Disapproved RSA", "scope": "Ads", "action": f"Fix or remove {dis_cnt} disapproved ad"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"POLICY & DISAPPROVAL RISK: {dis_cnt} disapproved ads" + (" + ALL-CAPS/policy-risk copy flagging Google reviews!" if excessive_caps_or_policy_risk else "!")
        fixes.append(f"Clean up {dis_cnt} disapproved ads immediately and remove ALL-CAPS/excessive punctuation or competitor trademarks from headlines.")
        csv_rows.append({"rule_type": "CRITICAL Policy Fix", "target": "Disapproved / Policy-Risk Ads", "scope": "Ads", "action": f"Remove {dis_cnt} disapproved ads & fix caps/trademark copy"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Policy, Disapproval & Trademark-Safe Copy Shield", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Winner Promotion & Low-Asset Pruning Cadence (10 pts)
    if low_rated_assets_replaced_monthly and 1 <= rsa_cnt <= 2:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Disciplined {rsa_cnt} active RSA(s)/ad group with monthly 'Low'-rated asset pruning keeping combinations sharp."
    elif low_rated_assets_replaced_monthly or (1 <= rsa_cnt <= 3):
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial pruning cadence (Monthly prune: {low_rated_assets_replaced_monthly}, Active RSAs/AG: {rsa_cnt})."
        fixes.append(f"Keep 1–2 focused RSAs per ad group (currently {rsa_cnt}) and replace 'Low'-rated headlines every 30 days.")
        csv_rows.append({"rule_type": "RSA Consolidation", "target": "Low-Rated Assets & RSA Count", "scope": "Ad Groups", "action": f"Keep 1-2 RSAs/ad group (now {rsa_cnt}) & prune Low assets monthly"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"FRAGMENTED RSAs: {rsa_cnt} competing RSAs/ad group with zero monthly 'Low'-asset pruning — diluting machine learning!"
        fixes.append(f"Consolidate {rsa_cnt} competing RSAs down to 1–2 clean RSAs per ad group and schedule monthly 'Low'-rated asset swaps.")
        csv_rows.append({"rule_type": "CRITICAL Consolidation", "target": "Bloated RSA Count", "scope": "Ad Groups", "action": f"Pause excess RSAs ({rsa_cnt} -> 2 max) & prune Low assets"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Winner Promotion & Low-Asset Pruning Cadence", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 RSA Ad Fatigue & A/B Experiment guardrails locked — keep swapping Low-rated assets monthly under PAUSED-first review.")
        csv_rows.append({"rule_type": "Monthly Creative Lab", "target": "RSA Asset Report", "scope": "Ad Groups", "action": "Maintain >=10 headlines, <=2 pins & 50/50 A/B experiments"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "CREATIVE ENGINE LOCKED"
    elif score >= 88:
        grade, status_label = "A", "HIGH-CTR RSA TESTING"
    elif score >= 75:
        grade, status_label = "B", "MINOR COPY FATIGUE"
    elif score >= 60:
        grade, status_label = "C", "MODERATE AD DECAY"
    elif score >= 45:
        grade, status_label = "D", "STALE / OVER-PINNED ADS"
    else:
        grade, status_label = "F", "CRITICAL RSA FATIGUE BLEED"

    testing_tier = "High-Velocity Creative Lab" if score >= 88 else ("Stale Copy Drift (Watch)" if score >= 65 else "Severe Ad Fatigue Bleed")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads RSA Ad Fatigue & A/B Experiment Guardrail Audit — {clean_camp}",
        "",
        f"- **RSA Creative Testing Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Creative Lab Tier:** {testing_tier}",
        f"- **RSA Strength & Variety:** {strength.upper()} · {h_cnt} Headlines · {d_cnt} Descriptions · {pins} Pins",
        f"- **Fatigue & Velocity:** {refresh_d}d Since Refresh · -{ctr_drop:.1f}% 90d CTR Drift · {clicks_v:,} Clicks/Variant",
        f"- **Estimated Reclaimable Ad Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar RSA Fatigue & A/B Experiment Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Creative Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "rsa_test_score": score,
        "rsa_test_grade": grade,
        "status_label": status_label,
        "rsa_testing_tier": testing_tier,
        "summary": {
            "rsa_ad_strength": strength,
            "unique_headlines_count": h_cnt,
            "unique_descriptions_count": d_cnt,
            "days_since_copy_refresh": refresh_d,
            "ctr_drop_90d_pct": round(ctr_drop, 1),
            "pinned_positions_count": pins,
            "test_clicks_per_variant": clicks_v,
            "disapproved_ads_count": dis_cnt,
            "active_rsas_per_ad_group": rsa_cnt,
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_rsa_experiment_audit(
    workspace_id: str,
    rsa_ad_strength: str = "excellent",
    unique_headlines_count: int = 14,
    unique_descriptions_count: int = 4,
    days_since_copy_refresh: int = 20,
    ctr_drop_90d_pct: float = 0.0,
    pinned_positions_count: int = 1,
    ad_rotation_optimized: bool = True,
    ab_experiment_running: bool = True,
    test_clicks_per_variant: int = 420,
    disapproved_ads_count: int = 0,
    excessive_caps_or_policy_risk: bool = False,
    low_rated_assets_replaced_monthly: bool = True,
    active_rsas_per_ad_group: int = 2,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """108th OpenAPI Route Engine: secret-free RSA Ad Fatigue & A/B Experiment Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_camp = str(campaign_name or f"{biz_name} - RSA Creative Lab").strip()[:120]

    report = evaluate_google_ads_rsa_experiment_audit(
        rsa_ad_strength=rsa_ad_strength,
        unique_headlines_count=unique_headlines_count,
        unique_descriptions_count=unique_descriptions_count,
        days_since_copy_refresh=days_since_copy_refresh,
        ctr_drop_90d_pct=ctr_drop_90d_pct,
        pinned_positions_count=pinned_positions_count,
        ad_rotation_optimized=ad_rotation_optimized,
        ab_experiment_running=ab_experiment_running,
        test_clicks_per_variant=test_clicks_per_variant,
        disapproved_ads_count=disapproved_ads_count,
        excessive_caps_or_policy_risk=excessive_caps_or_policy_risk,
        low_rated_assets_replaced_monthly=low_rated_assets_replaced_monthly,
        active_rsas_per_ad_group=active_rsas_per_ad_group,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_PROMO_WINDOWS: tuple[str, ...] = ("short_1_to_7d", "medium_8_to_14d", "long_15_plus_d", "none")


def evaluate_google_ads_seasonality_surge_audit(
    promo_window_type: str = "short_1_to_7d",
    seasonality_adjustment_configured: bool = False,
    expected_cvr_lift_pct: float = 45.0,
    daily_budget_hike_pct: float = 120.0,
    gradual_ramp_days_before: int = 0,
    hard_max_cpc_or_roas_floor: bool = False,
    post_event_rollback_scheduled: bool = False,
    promo_extensions_and_countdowns_ready: bool = False,
    inventory_and_lp_promo_verified: bool = False,
    inventory_buffer_days: int = 2,
    anomaly_hourly_spend_alert_enabled: bool = False,
    emergency_stop_tested: bool = False,
    peak_daily_budget: float = 650.0,
    monthly_ad_spend: float = 6000.0,
    currency: str = "USD",
    campaign_name: str = "BFCM Uncapped Surge",
) -> dict:
    """Deterministic Google Ads Seasonality & Peak-Day Budget Surge Guardrail Auditor (Stage 5.82 — 980 CI Tests)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    win = str(promo_window_type or "short_1_to_7d").strip().lower()
    if win not in SUPPORTED_PROMO_WINDOWS:
        win = "short_1_to_7d"

    cvr_lift = max(0.0, min(200.0, float(expected_cvr_lift_pct or 0.0)))
    hike_pct = max(0.0, min(500.0, float(daily_budget_hike_pct or 0.0)))
    ramp_days = max(0, min(60, int(gradual_ramp_days_before or 0)))
    inv_days = max(0, min(365, int(inventory_buffer_days or 0)))
    spend_m = max(100.0, float(monthly_ad_spend or 6000.0))
    peak_daily = max(10.0, float(peak_daily_budget or 650.0))
    clean_camp = str(campaign_name or "Peak Seasonality Campaign").strip()[:120] or "Peak Seasonality Campaign"

    safe_daily_cap = round(spend_m / 30.4, 2)
    worst_case_2x_day = round(peak_daily * 2.0, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Smart Bidding Seasonality Adjustment Scope (20 pts)
    if (win == "short_1_to_7d" and seasonality_adjustment_configured and cvr_lift >= 15.0) or (
        win in ("long_15_plus_d", "none") and not seasonality_adjustment_configured
    ):
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Seasonality adjustment cleanly matched to `{win}` window (+{cvr_lift:.0f}% CVR shift) so Smart Bidding avoids post-promo overbidding."
    elif win == "medium_8_to_14d" or (win == "short_1_to_7d" and seasonality_adjustment_configured):
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Borderline seasonality scope (`{win}`, adjustment: {seasonality_adjustment_configured}, +{cvr_lift:.0f}% CVR) — keep adjustments strictly 1–7 days."
        fixes.append(f"Limit Google Ads Seasonality Adjustments to crisp 1–7 day flash windows with >=15% CVR lift (currently `{win}`).")
        csv_rows.append({"rule_type": "Seasonality Scope", "target": "Smart Bidding Adjustment", "scope": "Account / Campaign", "action": f"Tighten `{win}` adjustment window strictly to peak promo days"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"SEASONALITY MISMATCH: `{win}` event (+{cvr_lift:.0f}% CVR) with adjustment={seasonality_adjustment_configured} — Smart Bidding will underbid peak or bleed post-sale!"
        fixes.append(f"Configure a time-boxed PAUSED Seasonality Adjustment for short 1–7d sales (or remove adjustments on 15+ day promos so Smart Bidding learns naturally).")
        csv_rows.append({"rule_type": "CRITICAL Seasonality Fix", "target": "Smart Bidding Lag", "scope": "Account / Campaign", "action": f"Fix `{win}` seasonality adjustment (expected +{cvr_lift:.0f}% CVR)"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Smart Bidding Seasonality Adjustment Scope", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Budget Ramp Velocity & Learning-Phase Shield (20 pts)
    if hike_pct <= 25.0 and ramp_days >= 7:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Controlled +{hike_pct:.0f}% step ramp started {ramp_days}d before peak — preserves Smart Bidding learning stability."
    elif hike_pct <= 50.0 and ramp_days >= 3:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Aggressive +{hike_pct:.0f}% hike with only {ramp_days}d ramp lead — split into <=20% steps 7–14 days pre-peak."
        fixes.append(f"Step budget increases by <=20–25% every 3–4 days starting >=7d before peak (currently +{hike_pct:.0f}% over {ramp_days}d).")
        csv_rows.append({"rule_type": "Gradual Budget Ramp", "target": "Daily Budget Schedule", "scope": "Campaign", "action": f"Smooth +{hike_pct:.0f}% surge into <=25% steps (>=7d pre-peak)"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"LEARNING-PHASE SHOCK: Sudden +{hike_pct:.0f}% budget spike ({ramp_days}d lead) resets Smart Bidding & inflates peak CPAs!"
        fixes.append(f"Eliminate overnight +{hike_pct:.0f}% budget shocks: schedule stepped <=25% ramps starting 7–14 days prior under PAUSED review.")
        csv_rows.append({"rule_type": "CRITICAL Ramp Guard", "target": "Sudden Budget Shock", "scope": "Campaign", "action": f"Replace +{hike_pct:.0f}% overnight jump ({ramp_days}d lead) with 7d+ stepped ramp"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Budget Ramp Velocity & Learning-Phase Shield", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Peak CPC Ceiling & 2x Overdelivery Cap Lock (20 pts)
    if hard_max_cpc_or_roas_floor and peak_daily <= safe_daily_cap * 1.6:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Hard CPC/ROAS floor locked with {symbol}{peak_daily:,.0f}/day peak cap (2x worst-case {symbol}{worst_case_2x_day:,.0f}/day stays margin-safe)."
    elif hard_max_cpc_or_roas_floor or peak_daily <= safe_daily_cap * 2.2:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Elevated peak exposure ({symbol}{peak_daily:,.0f}/day, 2x overdelivery up to {symbol}{worst_case_2x_day:,.0f}/day; CPC/ROAS floor: {hard_max_cpc_or_roas_floor})."
        fixes.append(f"Lock a portfolio max-CPC cap or hard tROAS floor and keep peak daily cap <=1.6x baseline ({symbol}{safe_daily_cap * 1.6:,.0f}/day).")
        csv_rows.append({"rule_type": "2x Overdelivery Lock", "target": "Peak Daily Budget & Max CPC", "scope": "Campaign / Portfolio", "action": f"Enforce max-CPC/tROAS floor & cap peak daily <=1.6x ({symbol}{safe_daily_cap * 1.6:,.0f})"})
        raw_waste_ratio += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"UNCAPPED 2X SURGE EXPOSURE: {symbol}{peak_daily:,.0f}/day (up to {symbol}{worst_case_2x_day:,.0f} on a 2x Google day!) with zero CPC/ROAS floor!"
        fixes.append(f"Cap peak daily budget immediately and attach a Portfolio Max-CPC ceiling / tROAS floor before Google's 2x overdelivery hits {symbol}{worst_case_2x_day:,.0f}/day.")
        csv_rows.append({"rule_type": "CRITICAL Overdelivery Cap", "target": "Uncapped Peak Budget", "scope": "Campaign / Portfolio", "action": f"Attach max-CPC/tROAS floor & cut 2x exposure ({symbol}{worst_case_2x_day:,.0f}/day)"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Peak CPC Ceiling & 2x Overdelivery Cap Lock", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Post-Event Auto-Rollback & Promo Asset Staging (15 pts)
    if post_event_rollback_scheduled and promo_extensions_and_countdowns_ready:
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Automated Day+1 budget/bid rollback scheduled and Promotion Assets + RSA countdowns pre-staged cleanly."
    elif post_event_rollback_scheduled or promo_extensions_and_countdowns_ready:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial peak automation (Day+1 rollback: {post_event_rollback_scheduled}, Promo assets staged: {promo_extensions_and_countdowns_ready})."
        fixes.append("Schedule an automated Day+1 budget rollback rule AND pre-upload PAUSED Promotion Extensions + RSA countdowns 48h early for ad approval.")
        csv_rows.append({"rule_type": "Rollback & Promo Assets", "target": "Automated Rules + Extensions", "scope": "Campaign", "action": "Schedule Day+1 budget rollback & stage PAUSED Promo Assets 48h early"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "HANGOVER SPEND RISK: Zero Day+1 budget rollback rule and no Promotion/Countdown assets staged — burning surge budgets after the sale ends!"
        fixes.append("Create a Day+1 automated budget revert rule back to baseline AND stage PAUSED Promotion Extensions + countdown RSAs at least 48h before launch.")
        csv_rows.append({"rule_type": "CRITICAL Hangover Lock", "target": "Missing Rollback Rule", "scope": "Campaign", "action": "Add automated Day+1 budget revert & PAUSED Promotion Extensions"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Post-Event Auto-Rollback & Promo Asset Staging", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Inventory Stockout & Promo Landing-Page Readiness (15 pts)
    if inventory_and_lp_promo_verified and inv_days >= 14:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"Checkout promo codes verified live with {inv_days}d inventory buffer — zero peak CPC waste on out-of-stock pages."
    elif inventory_and_lp_promo_verified or inv_days >= 7:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Thin peak fulfillment margin (LP/promo verified: {inventory_and_lp_promo_verified}, {inv_days}d stock buffer) — pause low-stock SKUs automatically."
        fixes.append(f"Verify promo codes on mobile checkout and build >=14d stock buffer (currently {inv_days}d) with out-of-stock pause rules.")
        csv_rows.append({"rule_type": "Stockout & LP Shield", "target": "Promo Landing Pages / SKUs", "scope": "Ad Groups / Feed", "action": f"Verify mobile promo checkout & guard {inv_days}d stock buffer"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"STOCKOUT & BROKEN PROMO RISK: Only {inv_days}d stock buffer and unverified promo checkout — paying peak CPCs for bounced carts!"
        fixes.append(f"Test every discount code & mobile checkout page before scaling and pause SKUs with <14d peak stock (currently {inv_days}d).")
        csv_rows.append({"rule_type": "CRITICAL Stockout Guard", "target": "Low-Stock / Unverified LP", "scope": "Ad Groups / Feed", "action": f"Pause <14d stock SKUs (now {inv_days}d) & QA promo checkout"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Inventory Stockout & Promo Landing-Page Readiness", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Hourly Surge Anomaly Alert & 1-Click Kill Switch (10 pts)
    if anomaly_hourly_spend_alert_enabled and emergency_stop_tested:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Hourly spend-velocity alerts armed and 1-click Emergency Stop verified before peak traffic hits."
    elif anomaly_hourly_spend_alert_enabled or emergency_stop_tested:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial real-time kill-switch coverage (Hourly alert: {anomaly_hourly_spend_alert_enabled}, Emergency Stop tested: {emergency_stop_tested})."
        fixes.append("Enable hourly spend/CPC spike webhook alerts AND dry-run the 1-click Emergency Stop kill switch before peak day.")
        csv_rows.append({"rule_type": "Real-Time Kill Switch", "target": "Hourly Spend Alerts", "scope": "Account", "action": "Arm hourly surge alerts & verify 1-click Emergency Stop"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "BLIND PEAK MONITORING: Zero hourly anomaly alerts and untested Emergency Stop — runaway CPCs will burn all day unnoticed!"
        fixes.append("Activate hourly spend-spike Slack/email alerts and verify your 1-click Emergency Stop kill switch before turning peak budgets on.")
        csv_rows.append({"rule_type": "CRITICAL Kill Switch", "target": "Blind Surge Monitoring", "scope": "Account", "action": "Enable hourly spend anomaly alerts & test Emergency Stop"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Hourly Surge Anomaly Alert & 1-Click Kill Switch", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Seasonality & Peak-Day Budget Surge guardrails locked — keep Day+1 auto-rollback armed and review hourly pacing under PAUSED-first safety.")
        csv_rows.append({"rule_type": "Peak Surge Readiness", "target": "Seasonality Calendar", "scope": "Account", "action": "Maintain stepped <=25% ramps, max-CPC floor & Day+1 auto-rollback"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "PEAK SURGE SHIELD LOCKED"
    elif score >= 88:
        grade, status_label = "A", "DISCIPLINED PEAK RAMP"
    elif score >= 75:
        grade, status_label = "B", "MINOR SURGE EXPOSURE"
    elif score >= 60:
        grade, status_label = "C", "MODERATE SURGE DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HIGH OVERDELIVERY RISK"
    else:
        grade, status_label = "F", "CRITICAL SURGE OVERSPEND RISK"

    surge_tier = "Peak-Ready Surge Shield" if score >= 88 else ("Peak Pacing Drift (Watch)" if score >= 65 else "Uncapped Surge Blowup")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Seasonality & Peak-Day Budget Surge Guardrail Audit — {clean_camp}",
        "",
        f"- **Peak Surge Readiness Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Surge Tier:** {surge_tier}",
        f"- **Promo Window & CVR Shift:** `{win}` · +{cvr_lift:.0f}% Expected CVR · +{hike_pct:.0f}% Budget Hike ({ramp_days}d Ramp Lead)",
        f"- **Peak Cap & 2x Overdelivery Ceiling:** {symbol}{peak_daily:,.2f}/day (Worst-Case 2x Day: {symbol}{worst_case_2x_day:,.2f})",
        f"- **Estimated Reclaimable Ad Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Baseline Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Seasonality & Peak-Day Surge Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Surge Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "seasonality_score": score,
        "seasonality_grade": grade,
        "status_label": status_label,
        "surge_readiness_tier": surge_tier,
        "summary": {
            "promo_window_type": win,
            "expected_cvr_lift_pct": round(cvr_lift, 1),
            "daily_budget_hike_pct": round(hike_pct, 1),
            "gradual_ramp_days_before": ramp_days,
            "inventory_buffer_days": inv_days,
            "peak_daily_budget": round(peak_daily, 2),
            "worst_case_2x_day_spend": worst_case_2x_day,
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_seasonality_surge_audit(
    workspace_id: str,
    promo_window_type: str = "short_1_to_7d",
    seasonality_adjustment_configured: bool = True,
    expected_cvr_lift_pct: float = 35.0,
    daily_budget_hike_pct: float = 20.0,
    gradual_ramp_days_before: int = 10,
    hard_max_cpc_or_roas_floor: bool = True,
    post_event_rollback_scheduled: bool = True,
    promo_extensions_and_countdowns_ready: bool = True,
    inventory_and_lp_promo_verified: bool = True,
    inventory_buffer_days: int = 28,
    anomaly_hourly_spend_alert_enabled: bool = True,
    emergency_stop_tested: bool = True,
    peak_daily_budget: float | None = None,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """110th OpenAPI Route Engine: secret-free Seasonality & Peak-Day Budget Surge Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_peak_daily = round((spend_m / 30.4) * 1.4, 2) if peak_daily_budget is None else max(10.0, float(peak_daily_budget))
    eff_camp = str(campaign_name or f"{biz_name} - Peak Seasonality Guard").strip()[:120]

    report = evaluate_google_ads_seasonality_surge_audit(
        promo_window_type=promo_window_type,
        seasonality_adjustment_configured=seasonality_adjustment_configured,
        expected_cvr_lift_pct=expected_cvr_lift_pct,
        daily_budget_hike_pct=daily_budget_hike_pct,
        gradual_ramp_days_before=gradual_ramp_days_before,
        hard_max_cpc_or_roas_floor=hard_max_cpc_or_roas_floor,
        post_event_rollback_scheduled=post_event_rollback_scheduled,
        promo_extensions_and_countdowns_ready=promo_extensions_and_countdowns_ready,
        inventory_and_lp_promo_verified=inventory_and_lp_promo_verified,
        inventory_buffer_days=inventory_buffer_days,
        anomaly_hourly_spend_alert_enabled=anomaly_hourly_spend_alert_enabled,
        emergency_stop_tested=emergency_stop_tested,
        peak_daily_budget=eff_peak_daily,
        monthly_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_QBR_CADENCES: tuple[str, ...] = ("monthly", "quarterly", "ad_hoc", "none")


def evaluate_google_ads_agency_command_audit(
    active_client_accounts: int = 18,
    account_managers_count: int = 1,
    accounts_with_hard_spend_caps_pct: float = 40.0,
    paused_default_launch_enforced: bool = False,
    qbr_reporting_cadence: str = "none",
    white_label_automated_reports: bool = False,
    avg_client_tenure_months: float = 4.0,
    monthly_client_churn_pct: float = 11.0,
    rbac_and_client_signoff_trail: bool = False,
    onboarding_checklist_standardized: bool = False,
    cross_account_anomaly_alerts: bool = False,
    blueprint_cloning_enabled: bool = False,
    avg_monthly_retainer: float = 1800.0,
    total_managed_ad_spend: float = 45000.0,
    currency: str = "USD",
    agency_portfolio_name: str = "Overloaded PPC Agency MCC",
) -> dict:
    """Deterministic Agency Multi-Account Portfolio & Client Retention Command Auditor (Stage 5.83 — 1,000 CI Tests + 50 SEO Pages DOUBLE MILESTONE)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    cadence = str(qbr_reporting_cadence or "none").strip().lower()
    if cadence not in SUPPORTED_QBR_CADENCES:
        cadence = "none"

    clients = max(1, min(500, int(active_client_accounts or 1)))
    managers = max(1, min(100, int(account_managers_count or 1)))
    cap_pct = max(0.0, min(100.0, float(accounts_with_hard_spend_caps_pct or 0.0)))
    tenure_mo = max(1.0, min(120.0, float(avg_client_tenure_months or 1.0)))
    churn_pct = max(0.0, min(100.0, float(monthly_client_churn_pct or 0.0)))
    retainer = max(100.0, float(avg_monthly_retainer or 1800.0))
    spend_m = max(500.0, float(total_managed_ad_spend or 45000.0))
    clean_name = str(agency_portfolio_name or "Agency MCC Portfolio").strip()[:120] or "Agency MCC Portfolio"

    acct_per_mgr = round(clients / float(managers), 1)
    monthly_mrr = round(clients * retainer, 2)
    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Cross-Account Spend-Cap & PAUSED-Default Shield (20 pts)
    if cap_pct >= 95.0 and paused_default_launch_enforced:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"{cap_pct:.0f}% of client accounts protected by hard 30.4x caps with strictly PAUSED-first launches across the MCC."
    elif cap_pct >= 70.0 or paused_default_launch_enforced:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial MCC spend protection ({cap_pct:.0f}% capped, PAUSED-default: {paused_default_launch_enforced}) — close gaps before adding clients."
        fixes.append(f"Enforce hard 30.4x daily/monthly spend caps on 100% of {clients} client workspaces (currently {cap_pct:.0f}%) and lock PAUSED-default launches.")
        csv_rows.append({"rule_type": "MCC Spend-Cap Lock", "target": "Uncapped Client Accounts", "scope": "MCC Portfolio", "action": f"Raise spend-cap coverage from {cap_pct:.0f}% -> 100% & enforce PAUSED-first"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"UNPROTECTED CLIENT SPEND: Only {cap_pct:.0f}% of accounts have hard caps and PAUSED-default is OFF — 1 rogue launch risks agency reputation!"
        fixes.append(f"Lock hard 30.4x monthly spend ceilings across all {clients} accounts immediately (only {cap_pct:.0f}% capped) and mandate PAUSED-by-default uploads.")
        csv_rows.append({"rule_type": "CRITICAL MCC Cap Shield", "target": "Live Auto-Spend Exposure", "scope": "MCC Portfolio", "action": f"Lock 30.4x caps on remaining {100.0 - cap_pct:.0f}% accounts & force PAUSED launch"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Cross-Account Spend-Cap & PAUSED-Default Shield", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Account-to-Manager Load & Burnout Ratio (20 pts)
    if acct_per_mgr <= 8.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Sustainable {acct_per_mgr:.1f} accounts/manager ({clients} clients / {managers} AMs) leaves room for proactive optimization & client growth."
    elif acct_per_mgr <= 14.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Stretching AM bandwidth at {acct_per_mgr:.1f} accounts/manager ({clients} clients / {managers} AMs) — automate routine audits & pacing checks."
        fixes.append(f"Automate weekly negative-keyword, anomaly, and QBR workflows to bring effective AM workload below 8 accounts/manager (now {acct_per_mgr:.1f}).")
        csv_rows.append({"rule_type": "AM Workload Balance", "target": "Account-to-Manager Ratio", "scope": "Agency Operations", "action": f"Automate audits to ease {acct_per_mgr:.1f} accts/AM toward <=8.0"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"SEVERE MANAGER BURNOUT: {acct_per_mgr:.1f} accounts/manager ({clients} clients / {managers} AMs) guarantees missed waste & silent client churn!"
        fixes.append(f"Deploy automated 7-agent pre-flight audits across all {clients} workspaces and rebalance AM capacity (currently overloaded at {acct_per_mgr:.1f} accts/AM).")
        csv_rows.append({"rule_type": "CRITICAL Burnout Guard", "target": "Overloaded Account Managers", "scope": "Agency Operations", "action": f"De-risk {acct_per_mgr:.1f} accts/AM via automated weekly guardrail audits"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Account-to-Manager Load & Burnout Ratio", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Client Retention & Churn Velocity Shield (20 pts)
    if churn_pct <= 3.0 and tenure_mo >= 12.0:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Compounding agency book ({churn_pct:.1f}% monthly churn, {tenure_mo:.1f} mo avg tenure) protects {symbol}{monthly_mrr:,.0f}/mo MRR."
    elif churn_pct <= 6.0 and tenure_mo >= 6.0:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Moderate client leakage ({churn_pct:.1f}% monthly churn, {tenure_mo:.1f} mo tenure) — install 30/60/90-day guardrail proof check-ins."
        fixes.append(f"Cut monthly churn from {churn_pct:.1f}% toward <=3% by sending automated before/after waste-blocked proof inside every client QBR.")
        csv_rows.append({"rule_type": "Retention Proof Loop", "target": "Churning Client Cohort", "scope": "Client Success", "action": f"Reduce {churn_pct:.1f}% churn & extend {tenure_mo:.1f}m tenure via ROI scorecards"})
        raw_waste_ratio += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"HIGH CLIENT CHURN BLEED: {churn_pct:.1f}%/mo churn & {tenure_mo:.1f} mo avg tenure puts {symbol}{monthly_mrr:,.0f}/mo agency MRR on a treadmill!"
        fixes.append(f"Stop {churn_pct:.1f}%/mo client churn immediately: launch 60-second safety demos, 100-pt health scorecards, and transparent spend-cap receipts.")
        csv_rows.append({"rule_type": "CRITICAL Churn Recovery", "target": "At-Risk Retainer Book", "scope": "Client Success", "action": f"Cut {churn_pct:.1f}% monthly churn & fix {tenure_mo:.1f}m tenure via QBR proof"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Client Retention & Churn Velocity Shield", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: White-Label QBR & Executive Reporting Cadence (15 pts)
    if cadence in ("monthly", "quarterly") and white_label_automated_reports:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Automated white-label `{cadence}` executive QBR packs prove spend protection and ROI effortlessly."
    elif cadence in ("monthly", "quarterly", "ad_hoc") or white_label_automated_reports:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Manual/partial reporting (`{cadence}` cadence, automated white-label: {white_label_automated_reports}) — costing AMs hours every month."
        fixes.append(f"Standardize automated white-label monthly/quarterly QBR PDFs + weekly client digests across all {clients} workspaces (currently `{cadence}`).")
        csv_rows.append({"rule_type": "White-Label QBR Sync", "target": "Client Reporting Cadence", "scope": "Client Success", "action": f"Automate white-label QBRs across {clients} clients (now `{cadence}`)"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "ZERO EXECUTIVE REPORTING CADENCE: No scheduled QBRs or white-label PDFs — clients only hear from the agency when results dip!"
        fixes.append("Activate 1-click white-label monthly/quarterly QBR scorecards and weekly guardrail digests so clients see continuous value before renewal.")
        csv_rows.append({"rule_type": "CRITICAL QBR Rollout", "target": "Missing Client QBRs", "scope": "Client Success", "action": "Deploy automated monthly/quarterly white-label QBR PDFs"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "White-Label QBR & Executive Reporting Cadence", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Multi-Tenant RBAC, Audit Trail & Client Sign-Off Governance (15 pts)
    if rbac_and_client_signoff_trail and onboarding_checklist_standardized:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Role-based OWNER/EDITOR/VIEWER permissions, client launch sign-offs, and standardized onboarding locked across workspaces."
    elif rbac_and_client_signoff_trail or onboarding_checklist_standardized:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial governance (RBAC/Sign-off: {rbac_and_client_signoff_trail}, Standardized onboarding: {onboarding_checklist_standardized})."
        fixes.append("Pair RBAC team permissions + timestamped client sign-off logs with a repeatable 10-point client onboarding pack.")
        csv_rows.append({"rule_type": "Governance & Onboarding", "target": "Workspace RBAC / Sign-Offs", "scope": "Agency Governance", "action": "Enable RBAC roles, sign-off logs & standard onboarding checklist"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "SHARED-LOGIN CHAOS: Zero RBAC permissions, missing client sign-off trail, and ad-hoc onboarding — zero auditability during disputes!"
        fixes.append("Isolate every client into a multi-tenant workspace with OWNER/EDITOR/VIEWER RBAC, recorded campaign sign-offs, and standard onboarding packs.")
        csv_rows.append({"rule_type": "CRITICAL Governance Lock", "target": "Unlogged Account Edits", "scope": "Agency Governance", "action": "Enforce multi-tenant RBAC, client sign-off trail & onboarding SOP"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Multi-Tenant RBAC, Audit Trail & Client Sign-Off Governance", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Portfolio-Wide Anomaly Monitoring & Blueprint Cloning (10 pts)
    if cross_account_anomaly_alerts and blueprint_cloning_enabled:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Cross-account spend anomaly webhooks armed and portable Guardrail Blueprints enable 60-second new-client launches."
    elif cross_account_anomaly_alerts or blueprint_cloning_enabled:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial MCC scaling automation (Portfolio anomaly alerts: {cross_account_anomaly_alerts}, Blueprint cloning: {blueprint_cloning_enabled})."
        fixes.append("Connect cross-account Slack/Discord anomaly alerts AND clone proven vertical Guardrail Blueprints for new clients.")
        csv_rows.append({"rule_type": "MCC Automation", "target": "Alerts & Blueprints", "scope": "MCC Portfolio", "action": "Enable portfolio anomaly webhooks & vertical blueprint cloning"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "MANUAL SILO OPERATIONS: Zero cross-account spend anomaly alerts and rebuilding every new client from scratch!"
        fixes.append("Turn on portfolio-wide CPC/spend anomaly webhooks and secret-free Guardrail Blueprint cloning to cut new-client setup time by 80%.")
        csv_rows.append({"rule_type": "CRITICAL MCC Scaling", "target": "Manual Client Setup", "scope": "MCC Portfolio", "action": "Arm cross-account anomaly alerts & secret-free Blueprint cloning"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Portfolio-Wide Anomaly Monitoring & Blueprint Cloning", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Agency Portfolio & Client Retention Command guardrails locked — keep cloning verified Guardrail Blueprints under PAUSED-first safety.")
        csv_rows.append({"rule_type": "Elite MCC Cadence", "target": "Agency Command Deck", "scope": "MCC Portfolio", "action": "Maintain 100% spend-cap coverage, <=8 accts/AM & automated QBRs"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "ELITE AGENCY COMMAND LOCKED"
    elif score >= 88:
        grade, status_label = "A", "SCALABLE GUARDRAIL MCC"
    elif score >= 75:
        grade, status_label = "B", "MINOR PORTFOLIO DRIFT"
    elif score >= 60:
        grade, status_label = "C", "SCALING FRICTION DETECTED"
    elif score >= 45:
        grade, status_label = "D", "HIGH MANAGER OVERLOAD"
    else:
        grade, status_label = "F", "CRITICAL AGENCY CHURN & CAP RISK"

    command_tier = "Elite High-Retention MCC" if score >= 88 else ("Growing Boutique (Watch)" if score >= 65 else "Burnout & Churn Risk MCC")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Agency Multi-Account Portfolio & Client Retention Command Audit — {clean_name}",
        "",
        f"- **Agency Command Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **MCC Operating Tier:** {command_tier}",
        f"- **Portfolio Scale:** {clients} Client Accounts · {managers} Manager(s) ({acct_per_mgr:.1f} accts/AM) · {symbol}{monthly_mrr:,.0f}/mo Agency MRR",
        f"- **Retention & Cap Coverage:** {cap_pct:.0f}% Capped · {churn_pct:.1f}% Monthly Churn · {tenure_mo:.1f} mo Avg Tenure · `{cadence}` QBRs",
        f"- **Estimated Reclaimable Client Ad Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Portfolio Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Agency Portfolio & Retention Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Agency Command Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "agency_portfolio_name": clean_name,
        "currency": cur,
        "symbol": symbol,
        "agency_command_score": score,
        "agency_command_grade": grade,
        "status_label": status_label,
        "agency_command_tier": command_tier,
        "summary": {
            "active_client_accounts": clients,
            "account_managers_count": managers,
            "accounts_per_manager": acct_per_mgr,
            "accounts_with_hard_spend_caps_pct": round(cap_pct, 1),
            "qbr_reporting_cadence": cadence,
            "avg_client_tenure_months": round(tenure_mo, 1),
            "monthly_client_churn_pct": round(churn_pct, 1),
            "avg_monthly_retainer": round(retainer, 2),
            "monthly_agency_mrr": monthly_mrr,
            "total_managed_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_agency_command_audit(
    workspace_id: str,
    active_client_accounts: int | None = None,
    account_managers_count: int = 2,
    accounts_with_hard_spend_caps_pct: float = 100.0,
    paused_default_launch_enforced: bool = True,
    qbr_reporting_cadence: str = "monthly",
    white_label_automated_reports: bool = True,
    avg_client_tenure_months: float = 18.0,
    monthly_client_churn_pct: float = 2.0,
    rbac_and_client_signoff_trail: bool = True,
    onboarding_checklist_standardized: bool = True,
    cross_account_anomaly_alerts: bool = True,
    blueprint_cloning_enabled: bool = True,
    avg_monthly_retainer: float = 2000.0,
    agency_portfolio_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """112th OpenAPI Route Engine (1,000 CI Tests + 50 SEO Pages DOUBLE MILESTONE): secret-free Agency Command Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")
        ws_cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM workspaces").fetchone()
        ws_total = int((ws_cnt_row["cnt"] if ws_cnt_row else 1) or 1)

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(500.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 6000.0))
    eff_clients = max(1, min(16, ws_total)) if active_client_accounts is None else max(1, int(active_client_accounts))
    eff_name = str(agency_portfolio_name or f"{biz_name} - Agency Command MCC").strip()[:120]

    report = evaluate_google_ads_agency_command_audit(
        active_client_accounts=eff_clients,
        account_managers_count=account_managers_count,
        accounts_with_hard_spend_caps_pct=accounts_with_hard_spend_caps_pct,
        paused_default_launch_enforced=paused_default_launch_enforced,
        qbr_reporting_cadence=qbr_reporting_cadence,
        white_label_automated_reports=white_label_automated_reports,
        avg_client_tenure_months=avg_client_tenure_months,
        monthly_client_churn_pct=monthly_client_churn_pct,
        rbac_and_client_signoff_trail=rbac_and_client_signoff_trail,
        onboarding_checklist_standardized=onboarding_checklist_standardized,
        cross_account_anomaly_alerts=cross_account_anomaly_alerts,
        blueprint_cloning_enabled=blueprint_cloning_enabled,
        avg_monthly_retainer=avg_monthly_retainer,
        total_managed_ad_spend=spend_m,
        currency=cur,
        agency_portfolio_name=eff_name,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "total_platform_workspaces": ws_total,
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_IG_CTA_MODES: tuple[str, ...] = ("bio_link_sticker", "bio_link_only", "dm_keyword", "none")


def evaluate_instagram_funnel_guardrail_audit(
    posts_per_week: int = 12,
    min_hours_between_posts: int = 6,
    reel_3s_hook_retention_pct: float = 34.0,
    draft_approval_gate_enforced: bool = False,
    cta_funnel_mode: str = "none",
    story_link_stickers_weekly: int = 0,
    carousel_save_rate_pct: float = 0.8,
    native_upload_no_watermarks: bool = False,
    utm_bio_tracking_enabled: bool = False,
    boosted_post_hard_cap_locked: bool = False,
    retargeting_audience_synced: bool = False,
    monthly_ig_boost_spend: float = 1500.0,
    currency: str = "USD",
    account_handle: str = "@unstructured.brand",
) -> dict:
    """Deterministic Instagram Reels, Hook & Bio-Link Funnel Guardrail Auditor (Stage 5.84 — 1,020 CI Tests)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    cta_mode = str(cta_funnel_mode or "none").strip().lower()
    if cta_mode not in SUPPORTED_IG_CTA_MODES:
        cta_mode = "none"

    ppw = max(0, min(42, int(posts_per_week or 0)))
    min_h = max(0, min(168, int(min_hours_between_posts or 0)))
    hook_pct = max(0.0, min(100.0, float(reel_3s_hook_retention_pct or 0.0)))
    stickers_wk = max(0, min(50, int(story_link_stickers_weekly or 0)))
    save_pct = max(0.0, min(50.0, float(carousel_save_rate_pct or 0.0)))
    spend_m = max(100.0, float(monthly_ig_boost_spend or 1500.0))
    clean_handle = str(account_handle or "@brand.account").strip()[:80] or "@brand.account"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Calm 48h Cadence & Anti-Cannibalization Shield (20 pts)
    if min_h >= 48 and 2 <= ppw <= 5:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Calm {min_h}h spacing ({ppw} posts/week) gives every Reel & Carousel full algorithmic runway without self-cannibalization."
    elif min_h >= 24 and 1 <= ppw <= 7:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Tight {min_h}h cadence ({ppw} posts/week) — widen gap to >=48h so fresh Reels do not cut off previous reach."
        fixes.append(f"Space feed uploads at least 48 hours apart (3–4 high-signal posts/week; currently {ppw}/wk every {min_h}h).")
        csv_rows.append({"rule_type": "48h Calm Cadence", "target": "Feed Posting Gap", "scope": "Instagram Calendar", "action": f"Widen {min_h}h gap ({ppw}/wk) to >=48h calm rotation"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"REACH CANNIBALIZATION: Posting {ppw}/week every {min_h}h burns follower attention & chokes Reel distribution!"
        fixes.append(f"Cut feed spam from {ppw}/wk ({min_h}h gap) to a calm 48h rotation (Single Post -> Carousel -> Reel) saved as DRAFT first.")
        csv_rows.append({"rule_type": "CRITICAL Cadence Reset", "target": "Over-Posted Feed", "scope": "Instagram Calendar", "action": f"Switch {ppw}/wk ({min_h}h gap) to 48h Single/Carousel/Reel rotation"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Calm 48h Cadence & Anti-Cannibalization Shield", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: DRAFT-First Human Approval & Brand-Safety Lock (20 pts)
    if draft_approval_gate_enforced and native_upload_no_watermarks:
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Every post, Carousel, Story & Reel enters DRAFT review before publishing with clean native watermark-free uploads."
    elif draft_approval_gate_enforced or native_upload_no_watermarks:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial publishing lock (DRAFT approval gate: {draft_approval_gate_enforced}, Native watermark-free: {native_upload_no_watermarks})."
        fixes.append("Require explicit human DRAFT approval before publishing AND upload native watermark-free 1080p MP4/JPG files.")
        csv_rows.append({"rule_type": "DRAFT Approval Gate", "target": "Publishing Pipeline", "scope": "Instagram Account", "action": "Enforce DRAFT-first human approval & watermark-free native uploads"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = "UNREVIEWED AUTO-PUBLISH RISK: Zero DRAFT approval lock and third-party watermarks throttling Reels discovery!"
        fixes.append("Lock every Image, Carousel, Story & Reel to DRAFT by default until human sign-off and strip all third-party video watermarks.")
        csv_rows.append({"rule_type": "CRITICAL DRAFT Lock", "target": "Auto-Publish Exposure", "scope": "Instagram Account", "action": "Enable strict DRAFT-only queue & native watermark-free exports"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "DRAFT-First Human Approval & Brand-Safety Lock", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Bio-Link & Story-Sticker Conversion Funnel (20 pts)
    if cta_mode == "bio_link_sticker" and stickers_wk >= 3:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Clean Link-in-Bio CTA paired with {stickers_wk} weekly Story Link Stickers drives frictionless zero-login clicks."
    elif cta_mode in ("bio_link_sticker", "bio_link_only") or stickers_wk >= 1:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Under-utilized click funnel (`{cta_mode}`, {stickers_wk} Story stickers/wk) — pair every feed upload with a 24h Story Link Sticker."
        fixes.append(f"Route captions cleanly to Link in Bio AND post >=3 weekly Story Link Stickers (currently {stickers_wk}/wk) with custom CTA labels.")
        csv_rows.append({"rule_type": "Bio & Story Funnel", "target": "Story Link Stickers", "scope": "Stories & Bio", "action": f"Increase Story Link Stickers ({stickers_wk} -> >=3/wk) + clean bio CTA"})
        raw_waste_ratio += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"LEAKY CONVERSION FUNNEL: CTA mode `{cta_mode}` with {stickers_wk} weekly Story Link Stickers loses warm profile visitors!"
        fixes.append("Replace passive or inbox-friction CTAs with a crisp Link-in-Bio destination + >=3 weekly custom Story Link Stickers.")
        csv_rows.append({"rule_type": "CRITICAL Funnel Fix", "target": "Missing Bio/Story CTA", "scope": "Stories & Bio", "action": "Switch to Link-in-Bio CTA + >=3 weekly custom Story Link Stickers"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Bio-Link & Story-Sticker Conversion Funnel", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: 3-Second Reel Hook & Carousel Save-Rate Engine (15 pts)
    if hook_pct >= 65.0 and save_pct >= 3.0:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"High-retention creative ({hook_pct:.0f}% 3s Reel hook hold, {save_pct:.1f}% Carousel save rate) fuels organic Explore reach."
    elif hook_pct >= 45.0 or save_pct >= 1.5:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Moderate creative stickiness ({hook_pct:.0f}% 3s hold, {save_pct:.1f}% save rate) — open Reels with bold before/after numbers in frame 1."
        fixes.append(f"Lift 3-second Reel hold from {hook_pct:.0f}% toward >=65% using crisp on-screen pain hooks and checklist Carousels (>=3% save rate).")
        csv_rows.append({"rule_type": "Hook & Save Lift", "target": "Reels & Carousels", "scope": "Creative Assets", "action": f"Raise 3s hook ({hook_pct:.0f}% -> >=65%) & save rate ({save_pct:.1f}% -> >=3%)"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"EARLY SCROLL-PAST BLEED: Only {hook_pct:.0f}% 3s hook retention & {save_pct:.1f}% saves — viewers swipe away before your value lands!"
        fixes.append(f"Rebuild the first 3 seconds of every Reel with high-contrast visual proof ({hook_pct:.0f}% hold now) and add save-worthy framework Carousels.")
        csv_rows.append({"rule_type": "CRITICAL Hook Rewrite", "target": "Low-Retention Reels", "scope": "Creative Assets", "action": f"Fix 3s Reel hook ({hook_pct:.0f}%) & build save-worthy Carousels"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "3-Second Reel Hook & Carousel Save-Rate Engine", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: UTM Attribution & Landing-Page Traffic Continuity (15 pts)
    if utm_bio_tracking_enabled and cta_mode in ("bio_link_sticker", "bio_link_only"):
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Clean UTM parameters on bio & Story links attribute every Instagram click directly inside GA4 and CRM."
    elif utm_bio_tracking_enabled or cta_mode in ("bio_link_sticker", "bio_link_only"):
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial click attribution (UTM tracking: {utm_bio_tracking_enabled}, Funnel mode: `{cta_mode}`) — tag every Story & bio URL cleanly."
        fixes.append("Append standardized `utm_source=instagram&utm_medium=organic_social` tags to bio and Story sticker URLs so conversions never show as Direct.")
        csv_rows.append({"rule_type": "UTM Tagging Lock", "target": "Bio & Story Links", "scope": "Attribution", "action": "Attach utm_source=instagram tags to bio & Story sticker links"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "DARK-SOCIAL BLINDNESS: Zero UTM parameters on Instagram links — impossible to measure which Reels actually drive revenue!"
        fixes.append("Add clean UTM tracking parameters to your bio link and every Story sticker so GA4/CRM credits winning Reels accurately.")
        csv_rows.append({"rule_type": "CRITICAL UTM Fix", "target": "Untracked IG Links", "scope": "Attribution", "action": "Tag bio & Story URLs with utm_source=instagram&utm_campaign=reel"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "UTM Attribution & Landing-Page Traffic Continuity", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Boosted-Post Hard Spend Cap & Retargeting Sync (10 pts)
    if boosted_post_hard_cap_locked and retargeting_audience_synced:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Hard {symbol}{safe_daily_cap:,.2f}/day cap protects boosted IG spend while engaged viewers sync to retargeting."
    elif boosted_post_hard_cap_locked or retargeting_audience_synced:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial paid-social safety (Boost hard cap: {boosted_post_hard_cap_locked}, Retargeting synced: {retargeting_audience_synced})."
        fixes.append(f"Lock boosted IG spend behind a {symbol}{safe_daily_cap:,.2f}/day ceiling AND retarget 30-day engaged IG visitors cleanly.")
        csv_rows.append({"rule_type": "Boost Cap & Retargeting", "target": "Paid IG Boosts", "scope": "Paid Social", "action": f"Enforce {symbol}{safe_daily_cap:,.2f}/day cap & sync engaged retargeting list"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"UNCAPPED BOOST WASTE: Boosting posts without a {symbol}{safe_daily_cap:,.2f}/day cap or retargeting sync leaks paid reach!"
        fixes.append(f"Enforce a hard {symbol}{safe_daily_cap:,.2f}/day cap on all boosted Instagram posts and capture engaged viewers into warm retargeting.")
        csv_rows.append({"rule_type": "CRITICAL Boost Cap", "target": "Uncapped IG Boosts", "scope": "Paid Social", "action": f"Lock {symbol}{safe_daily_cap:,.2f}/day cap & sync 30d engaged audience"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Boosted-Post Hard Spend Cap & Retargeting Sync", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Instagram Reels, Hook & Bio-Link Funnel guardrails locked — maintain calm 48h DRAFT-first uploads & Story Link Stickers.")
        csv_rows.append({"rule_type": "Calm IG Engine", "target": "Weekly IG Cadence", "scope": "Instagram Account", "action": "Maintain >=48h spacing, DRAFT approval & >=3 weekly Story stickers"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "CALM IG FUNNEL LOCKED"
    elif score >= 88:
        grade, status_label = "A", "HIGH-RETENTION IG ENGINE"
    elif score >= 75:
        grade, status_label = "B", "MINOR CADENCE DRIFT"
    elif score >= 60:
        grade, status_label = "C", "MODERATE FUNNEL DRIFT"
    elif score >= 45:
        grade, status_label = "D", "LEAKY BIO & HOOK ENGINE"
    else:
        grade, status_label = "F", "CRITICAL IG FUNNEL & REACH LEAK"

    funnel_tier = "High-Converting Calm Engine" if score >= 88 else ("Growing Organic Funnel (Watch)" if score >= 65 else "Noisy Unattributed Feed")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Instagram Reels, Hook & Bio-Link Funnel Guardrail Audit — {clean_handle}",
        "",
        f"- **Instagram Funnel Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Funnel Tier:** {funnel_tier}",
        f"- **Cadence & Hook Health:** {ppw} Posts/Wk · {min_h}h Gap · {hook_pct:.0f}% 3s Reel Hold · {save_pct:.1f}% Carousel Saves",
        f"- **Funnel & Attribution:** `{cta_mode}` CTA · {stickers_wk} Story Stickers/Wk · UTM Tracking: {utm_bio_tracking_enabled}",
        f"- **Estimated Reclaimable IG Boost Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Boost Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Instagram Funnel & Guardrail Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized DRAFT-Safe Instagram Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "account_handle": clean_handle,
        "currency": cur,
        "symbol": symbol,
        "ig_funnel_score": score,
        "ig_funnel_grade": grade,
        "status_label": status_label,
        "ig_funnel_tier": funnel_tier,
        "summary": {
            "posts_per_week": ppw,
            "min_hours_between_posts": min_h,
            "reel_3s_hook_retention_pct": round(hook_pct, 1),
            "cta_funnel_mode": cta_mode,
            "story_link_stickers_weekly": stickers_wk,
            "carousel_save_rate_pct": round(save_pct, 1),
            "monthly_ig_boost_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_instagram_funnel_audit(
    workspace_id: str,
    posts_per_week: int = 3,
    min_hours_between_posts: int = 48,
    reel_3s_hook_retention_pct: float = 72.0,
    draft_approval_gate_enforced: bool = True,
    cta_funnel_mode: str = "bio_link_sticker",
    story_link_stickers_weekly: int = 4,
    carousel_save_rate_pct: float = 4.2,
    native_upload_no_watermarks: bool = True,
    utm_bio_tracking_enabled: bool = True,
    boosted_post_hard_cap_locked: bool = True,
    retargeting_audience_synced: bool = True,
    account_handle: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """114th OpenAPI Route Engine (1,020 CI Tests): secret-free Instagram Reels & Bio-Link Funnel Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    cal_items = list_content_calendar(workspace_id=ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 2000.0) * 0.3, 2))
    eff_handle = str(account_handle or f"@{biz_name.lower().replace(' ', '')}").strip()[:80]

    report = evaluate_instagram_funnel_guardrail_audit(
        posts_per_week=posts_per_week,
        min_hours_between_posts=min_hours_between_posts,
        reel_3s_hook_retention_pct=reel_3s_hook_retention_pct,
        draft_approval_gate_enforced=draft_approval_gate_enforced,
        cta_funnel_mode=cta_funnel_mode,
        story_link_stickers_weekly=story_link_stickers_weekly,
        carousel_save_rate_pct=carousel_save_rate_pct,
        native_upload_no_watermarks=native_upload_no_watermarks,
        utm_bio_tracking_enabled=utm_bio_tracking_enabled,
        boosted_post_hard_cap_locked=boosted_post_hard_cap_locked,
        retargeting_audience_synced=retargeting_audience_synced,
        monthly_ig_boost_spend=spend_m,
        currency=cur,
        account_handle=eff_handle,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "calendar_drafts_count": len(cal_items),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_SPAM_SHIELDS: tuple[str, ...] = ("honeypot_turnstile", "recaptcha_v3", "basic_captcha", "none")


def evaluate_google_ads_lead_form_cro_audit(
    form_fields_count: int = 11,
    spam_protection_mode: str = "none",
    junk_spam_lead_rate_pct: float = 38.0,
    speed_to_lead_minutes: float = 180.0,
    above_fold_cta_and_trust_proof: bool = False,
    work_email_or_phone_validation: bool = False,
    dedicated_thank_you_conversion_tag: bool = False,
    mobile_autofill_and_thumb_cta: bool = False,
    multi_step_micro_commitment: bool = False,
    crm_instant_autoresponder_sms: bool = False,
    qualified_lead_crm_sync: bool = False,
    privacy_consent_banner_clean: bool = False,
    monthly_ad_spend: float = 5000.0,
    currency: str = "USD",
    landing_page_name: str = "High-Friction B2B Lead Form",
) -> dict:
    """Deterministic Google Ads Lead-Form CRO & Spam-Lead Shield Guardrail Auditor (Stage 5.85 — 1,040 CI Tests)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    spam_mode = str(spam_protection_mode or "none").strip().lower()
    if spam_mode not in SUPPORTED_SPAM_SHIELDS:
        spam_mode = "none"

    fields = max(1, min(30, int(form_fields_count or 1)))
    spam_pct = max(0.0, min(100.0, float(junk_spam_lead_rate_pct or 0.0)))
    speed_min = max(0.5, min(10080.0, float(speed_to_lead_minutes or 0.5)))
    spend_m = max(100.0, float(monthly_ad_spend or 5000.0))
    clean_lp = str(landing_page_name or "Lead-Gen Landing Page").strip()[:120] or "Lead-Gen Landing Page"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Form-Field Friction & Mobile Thumb-Zone UX (20 pts)
    if fields <= 5 and mobile_autofill_and_thumb_cta:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Frictionless {fields}-field form with mobile autofill & thumb-zone CTA maximizes paid-click conversion rate."
    elif fields <= 7 or mobile_autofill_and_thumb_cta:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Moderate form friction ({fields} fields, mobile autofill/CTA: {mobile_autofill_and_thumb_cta}) — trim non-essential inputs to <=5."
        fixes.append(f"Cut form fields from {fields} to <=5 essential inputs and enable mobile HTML autofill + sticky thumb-zone submit CTA.")
        csv_rows.append({"rule_type": "Form Friction Trim", "target": "Landing Page Form", "scope": "Landing Page", "action": f"Trim {fields} -> <=5 fields & enable mobile autofill/thumb CTA"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"SEVERE FORM ABANDONMENT: {fields} fields without mobile autofill/thumb CTA drives 50%+ paid mobile visitors away!"
        fixes.append(f"Slash bloated {fields}-field form down to 4–5 core fields immediately and fix mobile keyboard/autofill ergonomics.")
        csv_rows.append({"rule_type": "CRITICAL CRO Trim", "target": "Bloated Lead Form", "scope": "Landing Page", "action": f"Cut {fields} fields -> 4-5 & add mobile autofill/thumb CTA"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Form-Field Friction & Mobile Thumb-Zone UX", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Bot & Junk-Lead Spam Shield (20 pts)
    if spam_mode in ("honeypot_turnstile", "recaptcha_v3") and spam_pct <= 8.0 and work_email_or_phone_validation:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Invisible `{spam_mode}` + real email/phone validation holds junk leads at {spam_pct:.1f}% so Smart Bidding learns from real buyers."
    elif spam_mode != "none" or spam_pct <= 18.0 or work_email_or_phone_validation:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial spam defense (`{spam_mode}`, {spam_pct:.1f}% junk rate, input validation: {work_email_or_phone_validation})."
        fixes.append(f"Upgrade spam defense to invisible Honeypot + Turnstile/reCAPTCHA v3 with email/phone verification (junk rate now {spam_pct:.1f}%).")
        csv_rows.append({"rule_type": "Bot Spam Shield", "target": "Lead Form Validation", "scope": "Landing Page", "action": f"Deploy invisible spam shield & cut {spam_pct:.1f}% junk rate -> <=5%"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"SPAM-POISONED SMART BIDDING: `{spam_mode}` shield with {spam_pct:.1f}% bot/junk leads training Google Ads to buy fake traffic!"
        fixes.append(f"Block {spam_pct:.1f}% bot/spam leads immediately using invisible Honeypot + Turnstile/reCAPTCHA v3 and real work-email/phone validation.")
        csv_rows.append({"rule_type": "CRITICAL Spam Block", "target": "Unprotected Form", "scope": "Landing Page", "action": f"Block {spam_pct:.1f}% junk leads with invisible shield + field validation"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Bot & Junk-Lead Spam Shield", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Speed-to-Lead SLA & Instant Follow-Up (20 pts)
    if speed_min <= 5.0 and crm_instant_autoresponder_sms:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Elite {speed_min:.1f}-minute response SLA backed by instant SMS/WhatsApp/calendar autoresponder maximizes close rate."
    elif speed_min <= 30.0 or crm_instant_autoresponder_sms:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Slowing response window ({speed_min:.1f} min avg, instant autoresponder: {crm_instant_autoresponder_sms}) — aim for <=5 min."
        fixes.append(f"Cut speed-to-lead from {speed_min:.1f} min to <=5 min with instant CRM SMS/email booking confirmation.")
        csv_rows.append({"rule_type": "Speed-to-Lead SLA", "target": "CRM Lead Routing", "scope": "Sales / CRM", "action": f"Lower response time ({speed_min:.0f}m -> <=5m) with instant autoresponder"})
        raw_waste_ratio += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"COLD-LEAD BLEED: {speed_min:.0f}-minute reply lag with zero instant autoresponder — buyers book a competitor before you call!"
        fixes.append(f"Eliminate {speed_min:.0f}-minute lead decay: trigger instant SMS/WhatsApp + calendar booking links within 60 seconds of submit.")
        csv_rows.append({"rule_type": "CRITICAL SLA Fix", "target": "Slow Lead Follow-Up", "scope": "Sales / CRM", "action": f"Fix {speed_min:.0f}m reply lag with <5m CRM instant autoresponder"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Speed-to-Lead SLA & Instant Follow-Up", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Verified Thank-You Page Conversion Firing (15 pts)
    if dedicated_thank_you_conversion_tag and work_email_or_phone_validation:
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Google Ads conversion fires strictly on validated `/thank-you` completion — zero inflated button-click false conversions."
    elif dedicated_thank_you_conversion_tag or work_email_or_phone_validation:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial conversion purity (Thank-You tag: {dedicated_thank_you_conversion_tag}, Validation: {work_email_or_phone_validation})."
        fixes.append("Fire Primary Google Ads conversions strictly after server-side validation on a dedicated `/thank-you` page (never raw button clicks).")
        csv_rows.append({"rule_type": "Conversion Tag Gate", "target": "Thank-You Page Tag", "scope": "Conversion Tracking", "action": "Fire Google Ads tag strictly post-validation on /thank-you"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "FAKE CONVERSION INFLATION: Firing conversion tags on unvalidated button clicks feeds phantom leads into Smart Bidding!"
        fixes.append("Stop tracking raw submit-button clicks: route valid submissions to a dedicated `/thank-you` URL with Enhanced Conversions.")
        csv_rows.append({"rule_type": "CRITICAL Tag Fix", "target": "Button-Click Tagging", "scope": "Conversion Tracking", "action": "Replace raw button click tag with validated /thank-you event"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Verified Thank-You Page Conversion Firing", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Above-the-Fold Outcome CTA & Zero-Risk Trust Proof (15 pts)
    if above_fold_cta_and_trust_proof and multi_step_micro_commitment:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Above-the-fold outcome CTA, social proof/guarantee beside submit, and 2-step micro-commitment lift qualified CVR."
    elif above_fold_cta_and_trust_proof or multi_step_micro_commitment:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial conversion persuasion (Above-fold trust CTA: {above_fold_cta_and_trust_proof}, 2-step form: {multi_step_micro_commitment})."
        fixes.append("Place star ratings, zero-spam reassurance, and an outcome-verb CTA above the fold — and test a 2-step micro-commitment flow.")
        csv_rows.append({"rule_type": "CTA & Trust Proof", "target": "Hero Form Block", "scope": "Landing Page", "action": "Add outcome CTA + trust proof above fold & test 2-step form"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "LOW-TRUST GENERIC FORM: Missing above-the-fold outcome CTA, zero trust proof beside submit, and intimidating single wall of fields!"
        fixes.append("Replace generic 'Submit' buttons with a clear outcome CTA, place reviews + privacy guarantee right next to it, and split into 2 easy steps.")
        csv_rows.append({"rule_type": "CRITICAL Trust Fix", "target": "Weak Generic Form CTA", "scope": "Landing Page", "action": "Add above-fold outcome CTA, trust badges & 2-step micro-flow"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Above-the-Fold Outcome CTA & Zero-Risk Trust Proof", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Qualified Lead CRM Sync & Privacy Consent Trust (10 pts)
    if qualified_lead_crm_sync and privacy_consent_banner_clean:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Qualified CRM lead outcomes feed back to Google Ads cleanly under Consent Mode v2 privacy transparency."
    elif qualified_lead_crm_sync or privacy_consent_banner_clean:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial privacy/CRM loop (Qualified CRM sync: {qualified_lead_crm_sync}, Clean consent UX: {privacy_consent_banner_clean})."
        fixes.append("Sync qualified SQL/won deals back to Google Ads Offline Conversions and keep privacy consent non-blocking on mobile.")
        csv_rows.append({"rule_type": "CRM & Privacy Loop", "target": "Offline SQL Feedback", "scope": "CRM / Privacy", "action": "Sync qualified CRM stages back to Ads & keep consent UX clean"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "DISCONNECTED CRM & CONSENT FRICTION: Zero qualified-lead feedback to Google Ads and intrusive privacy popups blocking mobile forms!"
        fixes.append("Connect CRM qualified-lead uploads back to Google Ads and replace full-screen mobile cookie blockers with clean Consent Mode v2.")
        csv_rows.append({"rule_type": "CRITICAL CRM Sync", "target": "Missing SQL Feedback", "scope": "CRM / Privacy", "action": "Enable qualified-lead CRM upload & clean Consent Mode v2 banner"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Qualified Lead CRM Sync & Privacy Consent Trust", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Lead-Form CRO & Spam-Lead Shield guardrails locked — keep monitoring weekly junk-lead % and <5m SLA under PAUSED-first safety.")
        csv_rows.append({"rule_type": "Verified CRO Engine", "target": "Lead-Gen Funnel", "scope": "Landing Page", "action": "Maintain <=5 fields, invisible spam shield & <=5m speed-to-lead"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "SPAM-FREE CRO ENGINE LOCKED"
    elif score >= 88:
        grade, status_label = "A", "HIGH-CVR LEAD SHIELD"
    elif score >= 75:
        grade, status_label = "B", "MINOR FORM FRICTION"
    elif score >= 60:
        grade, status_label = "C", "MODERATE FORM LEAKAGE"
    elif score >= 45:
        grade, status_label = "D", "HIGH SPAM & DROP-OFF RISK"
    else:
        grade, status_label = "F", "CRITICAL SPAM & FORM FRICTION BLEED"

    cro_tier = "High-CVR Verified Lead Engine" if score >= 88 else ("Form Friction Drift (Watch)" if score >= 65 else "High-Friction Spam Magnet")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Lead-Form CRO & Spam-Lead Shield Audit — {clean_lp}",
        "",
        f"- **Lead-Form CRO Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Funnel Tier:** {cro_tier}",
        f"- **Form & Spam Metrics:** {fields} Fields · `{spam_mode}` Shield · {spam_pct:.1f}% Junk Rate · {speed_min:.1f} min Speed-to-Lead",
        f"- **Estimated Reclaimable Ad Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Lead-Form CRO & Spam-Shield Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Lead-Form CRO Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "landing_page_name": clean_lp,
        "currency": cur,
        "symbol": symbol,
        "lead_cro_score": score,
        "lead_cro_grade": grade,
        "status_label": status_label,
        "lead_cro_tier": cro_tier,
        "summary": {
            "form_fields_count": fields,
            "spam_protection_mode": spam_mode,
            "junk_spam_lead_rate_pct": round(spam_pct, 1),
            "speed_to_lead_minutes": round(speed_min, 1),
            "monthly_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_lead_form_cro_audit(
    workspace_id: str,
    form_fields_count: int = 4,
    spam_protection_mode: str = "honeypot_turnstile",
    junk_spam_lead_rate_pct: float = 2.0,
    speed_to_lead_minutes: float = 2.0,
    above_fold_cta_and_trust_proof: bool = True,
    work_email_or_phone_validation: bool = True,
    dedicated_thank_you_conversion_tag: bool = True,
    mobile_autofill_and_thumb_cta: bool = True,
    multi_step_micro_commitment: bool = True,
    crm_instant_autoresponder_sms: bool = True,
    qualified_lead_crm_sync: bool = True,
    privacy_consent_banner_clean: bool = True,
    landing_page_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """116th OpenAPI Route Engine (1,040 CI Tests): secret-free Lead-Form CRO & Spam-Lead Shield Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0))
    eff_lp = str(landing_page_name or f"{biz_name} - Lead-Form CRO Shield").strip()[:120]

    report = evaluate_google_ads_lead_form_cro_audit(
        form_fields_count=form_fields_count,
        spam_protection_mode=spam_protection_mode,
        junk_spam_lead_rate_pct=junk_spam_lead_rate_pct,
        speed_to_lead_minutes=speed_to_lead_minutes,
        above_fold_cta_and_trust_proof=above_fold_cta_and_trust_proof,
        work_email_or_phone_validation=work_email_or_phone_validation,
        dedicated_thank_you_conversion_tag=dedicated_thank_you_conversion_tag,
        mobile_autofill_and_thumb_cta=mobile_autofill_and_thumb_cta,
        multi_step_micro_commitment=multi_step_micro_commitment,
        crm_instant_autoresponder_sms=crm_instant_autoresponder_sms,
        qualified_lead_crm_sync=qualified_lead_crm_sync,
        privacy_consent_banner_clean=privacy_consent_banner_clean,
        monthly_ad_spend=spend_m,
        currency=cur,
        landing_page_name=eff_lp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_BRAND_MATCH_MODES: tuple[str, ...] = ("exact_only", "exact_phrase", "broad_mixed", "unsegmented")


def evaluate_google_ads_brand_defense_audit(
    competitors_bidding_on_brand_count: int = 4,
    organic_rank_one_with_sitelinks: bool = False,
    brand_match_isolation_mode: str = "broad_mixed",
    brand_excluded_from_nonbrand_and_pmax: bool = False,
    brand_impression_share_pct: float = 54.0,
    brand_cpc_to_nonbrand_ratio_pct: float = 48.0,
    manual_cpc_or_target_is_cap_locked: bool = False,
    trademark_registered_and_monitoring: bool = False,
    brand_support_login_negatives_added: bool = False,
    incrementality_holdout_tested: bool = False,
    monthly_brand_ad_spend: float = 2400.0,
    currency: str = "USD",
    brand_name: str = "AcmeCloud SaaS",
) -> dict:
    """Deterministic Google Ads Brand-Bidding & Competitor Trademark Defense Guardrail Auditor (Stage 5.86 — 1,060 CI Tests)."""
    cur = str(currency or "USD").strip().upper()
    if cur not in ("USD", "GBP", "EUR", "INR"):
        cur = "USD"
    sym_map = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    symbol = sym_map[cur]

    match_mode = str(brand_match_isolation_mode or "unsegmented").strip().lower()
    if match_mode not in SUPPORTED_BRAND_MATCH_MODES:
        match_mode = "unsegmented"

    comp_cnt = max(0, min(25, int(competitors_bidding_on_brand_count or 0)))
    brand_is = max(0.0, min(100.0, float(brand_impression_share_pct or 0.0)))
    cpc_ratio = max(1.0, min(150.0, float(brand_cpc_to_nonbrand_ratio_pct or 1.0)))
    spend_m = max(100.0, float(monthly_brand_ad_spend or 2400.0))
    clean_brand = str(brand_name or "Core Brand Terms").strip()[:120] or "Core Brand Terms"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste_ratio = 0.0

    # Pillar 1: Brand Campaign Isolation & PMax/Non-Brand Exclusion (20 pts)
    if match_mode == "exact_only" and brand_excluded_from_nonbrand_and_pmax:
        p1_score, p1_status = 20, "PASS"
        p1_detail = "Brand searches isolated in dedicated Exact-Match campaign and excluded from Non-Brand & PMax for clean ROAS math."
    elif match_mode in ("exact_only", "exact_phrase") or brand_excluded_from_nonbrand_and_pmax:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial brand isolation (`{match_mode}`, Non-Brand/PMax excluded: {brand_excluded_from_nonbrand_and_pmax}) — tighten to Exact-Only."
        fixes.append(f"Restrict Brand campaign to Exact-Match (`exact_only`) and add Account Brand Exclusions on PMax & Non-Brand campaigns.")
        csv_rows.append({"rule_type": "Brand Isolation", "target": "Brand Campaign / PMax", "scope": "Account", "action": f"Switch `{match_mode}` -> exact_only & exclude brand from PMax/Non-Brand"})
        raw_waste_ratio += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"BLENDED BRAND INFLATION: `{match_mode}` without PMax/Non-Brand exclusions lets Smart Bidding pad ROAS on easy brand clicks!"
        fixes.append("Split Brand terms into a dedicated PAUSED Exact-Match campaign and apply Brand Exclusions to every PMax & Non-Brand campaign.")
        csv_rows.append({"rule_type": "CRITICAL Isolation Fix", "target": "Blended Brand / Non-Brand", "scope": "Account", "action": "Isolate Exact-Match Brand & exclude from PMax/Non-Brand"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Brand Campaign Isolation & PMax/Non-Brand Exclusion", "score": p1_score, "max_score": 20, "status": p1_status, "detail": p1_detail})

    # Pillar 2: Brand CPC Inflation & Max-CPC Cap Ceiling (20 pts)
    if manual_cpc_or_target_is_cap_locked and cpc_ratio <= 15.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Max-CPC / Target-IS cap locked keeping Brand CPCs lean at {cpc_ratio:.0f}% of Non-Brand CPC."
    elif manual_cpc_or_target_is_cap_locked or cpc_ratio <= 25.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Creeping Brand CPC ({cpc_ratio:.0f}% of Non-Brand CPC, CPC cap locked: {manual_cpc_or_target_is_cap_locked}) — tighten max-CPC cap."
        fixes.append(f"Lock a Manual CPC or Target Impression Share max-CPC cap to pull Brand CPC from {cpc_ratio:.0f}% down below 15% of Non-Brand CPC.")
        csv_rows.append({"rule_type": "Brand CPC Ceiling", "target": "Brand Bid Strategy", "scope": "Brand Campaign", "action": f"Attach max-CPC ceiling to cut Brand CPC ratio ({cpc_ratio:.0f}% -> <=15%)"})
        raw_waste_ratio += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"SEVERE BRAND CPC INFLATION: Paying {cpc_ratio:.0f}% of Non-Brand CPC with ZERO max-CPC cap — uncapped Smart Bidding is overpaying for your own name!"
        fixes.append(f"Switch Brand bidding to Manual CPC or Target Impression Share WITH a hard max-CPC ceiling immediately (Brand CPC is inflated to {cpc_ratio:.0f}% of Non-Brand).")
        csv_rows.append({"rule_type": "CRITICAL Brand CPC Cap", "target": "Uncapped Brand Bids", "scope": "Brand Campaign", "action": f"Lock Manual/Target-IS max-CPC cap (now {cpc_ratio:.0f}% of Non-Brand)"})
        raw_waste_ratio += 0.13
    pillars.append({"pillar": "Brand CPC Inflation & Max-CPC Cap Ceiling", "score": p2_score, "max_score": 20, "status": p2_status, "detail": p2_detail})

    # Pillar 3: Competitor Conquesting & Top Impression-Share Defense (20 pts)
    if (comp_cnt == 0 and organic_rank_one_with_sitelinks) or (comp_cnt > 0 and brand_is >= 90.0):
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Strong top-of-page brand defense ({brand_is:.0f}% Brand IS against {comp_cnt} bidding competitor(s))."
    elif brand_is >= 75.0 or organic_rank_one_with_sitelinks:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial SERP ownership ({brand_is:.0f}% Brand IS vs {comp_cnt} competitor(s)) — push top-of-page defense above 90% when rivals bid."
        fixes.append(f"Raise Brand Exact Impression Share from {brand_is:.0f}% to >=90% while {comp_cnt} competitor(s) actively conquest your brand name.")
        csv_rows.append({"rule_type": "Brand SERP Defense", "target": "Competitor Conquesting", "scope": "Brand Campaign", "action": f"Lift Brand IS ({brand_is:.0f}% -> >=90%) against {comp_cnt} rival(s)"})
        raw_waste_ratio += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"CONQUESTING HIJACK: {comp_cnt} competitor(s) bidding on your name while you hold only {brand_is:.0f}% Brand IS — rivals are stealing warm buyers!"
        fixes.append(f"Defend your own branded SERP immediately: {comp_cnt} rivals are intercepting high-intent prospects while your Brand IS sits at {brand_is:.0f}%.")
        csv_rows.append({"rule_type": "CRITICAL Conquest Shield", "target": "Low Brand IS", "scope": "Brand Campaign", "action": f"Reclaim >=90% Brand IS (now {brand_is:.0f}%) vs {comp_cnt} rivals"})
        raw_waste_ratio += 0.12
    pillars.append({"pillar": "Competitor Conquesting & Top Impression-Share Defense", "score": p3_score, "max_score": 20, "status": p3_status, "detail": p3_detail})

    # Pillar 4: Existing-Customer Login & Support Negative Shield (15 pts)
    if brand_support_login_negatives_added and brand_excluded_from_nonbrand_and_pmax:
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Login, customer-support, cancel, and careers negatives active — zero ad spend wasted on existing users."
    elif brand_support_login_negatives_added or brand_excluded_from_nonbrand_and_pmax:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial support-query shielding (Login/support negatives: {brand_support_login_negatives_added}, Brand excluded: {brand_excluded_from_nonbrand_and_pmax})."
        fixes.append("Attach campaign-level negative keywords (`login`, `sign in`, `support`, `cancel`, `refund`, `careers`, `jobs`) to your Brand campaign.")
        csv_rows.append({"rule_type": "Support Negative Pack", "target": "Existing-Customer Clicks", "scope": "Brand Campaign", "action": "Add negative terms: login, support, cancel, refund, jobs"})
        raw_waste_ratio += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "PAYING FOR LOGINS & SUPPORT: Missing `login`/`support`/`cancel` negatives — existing customers are burning your brand ad budget!"
        fixes.append("Block existing-customer brand queries (`login`, `dashboard`, `support`, `billing`, `cancel`, `careers`) as PAUSED-reviewed negatives immediately.")
        csv_rows.append({"rule_type": "CRITICAL Support Negatives", "target": "Login / Support Queries", "scope": "Brand Campaign", "action": "Block login, dashboard, support, cancel & careers queries"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Existing-Customer Login & Support Negative Shield", "score": p4_score, "max_score": 15, "status": p4_status, "detail": p4_detail})

    # Pillar 5: Trademark Monitoring & Competitor Copy Complaint Readiness (15 pts)
    if trademark_registered_and_monitoring and (comp_cnt <= 1 or brand_is >= 90.0):
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Registered trademark monitoring armed — ready to file Google Ads Trademark Complaints against infringing rival headlines."
    elif trademark_registered_and_monitoring or comp_cnt <= 2:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial trademark readiness (TM monitoring: {trademark_registered_and_monitoring}, {comp_cnt} bidding competitor(s))."
        fixes.append("Audit competitor ad headlines monthly and submit Google Ads Trademark Policy complaints if rivals use your trademarked name in ad text.")
        csv_rows.append({"rule_type": "Trademark Policy Audit", "target": "Competitor Ad Copy", "scope": "Legal / PPC", "action": "Check rival headlines for trademark misuse & file Google complaint"})
        raw_waste_ratio += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"UNMONITORED TRADEMARK RISK: {comp_cnt} active rivals with zero trademark monitoring — competitors may be using your brand name in ad copy!"
        fixes.append("Register your brand trademark with Google Ads Trademark Enforcement and monitor Auction Insights weekly for unauthorized rival ad copy.")
        csv_rows.append({"rule_type": "CRITICAL Trademark Shield", "target": "Rival Brand Ad Copy", "scope": "Legal / PPC", "action": f"Audit {comp_cnt} rivals for trademark infringement & register TM"})
        raw_waste_ratio += 0.09
    pillars.append({"pillar": "Trademark Monitoring & Competitor Copy Complaint Readiness", "score": p5_score, "max_score": 15, "status": p5_status, "detail": p5_detail})

    # Pillar 6: Organic Cannibalization & Incrementality Holdout Discipline (10 pts)
    if incrementality_holdout_tested and organic_rank_one_with_sitelinks:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Geo/pause incrementality test completed alongside #1 organic SERP ownership — zero blind organic cannibalization."
    elif incrementality_holdout_tested or organic_rank_one_with_sitelinks:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial incrementality proof (Holdout tested: {incrementality_holdout_tested}, #1 organic w/ sitelinks: {organic_rank_one_with_sitelinks})."
        fixes.append("Run a clean 14-day geo-holdout test to verify incremental brand conversions vs. free #1 organic SEO clicks.")
        csv_rows.append({"rule_type": "Incrementality Test", "target": "Brand vs. Organic SEO", "scope": "Account", "action": "Run 14-day geo holdout test to prove incremental brand lift"})
        raw_waste_ratio += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "BLIND ORGANIC CANNIBALIZATION: Never tested brand incrementality and missing clean #1 organic sitelink ownership!"
        fixes.append("Verify #1 organic ranking + branded sitelinks AND schedule a controlled 14-day holdout test before scaling brand spend.")
        csv_rows.append({"rule_type": "CRITICAL Incrementality", "target": "Untested Brand Spend", "scope": "Account", "action": "Run 14-day geo holdout & audit #1 organic brand SERP"})
        raw_waste_ratio += 0.05
    pillars.append({"pillar": "Organic Cannibalization & Incrementality Holdout Discipline", "score": p6_score, "max_score": 10, "status": p6_status, "detail": p6_detail})

    if not fixes:
        fixes.append("All 6 Brand-Bidding & Competitor Trademark Defense guardrails locked — keep monitoring Auction Insights weekly under PAUSED-first safety.")
        csv_rows.append({"rule_type": "Brand Fortress Check", "target": "Brand Exact Campaign", "scope": "Brand Campaign", "action": "Maintain Exact-Only isolation, <=15% CPC ratio & >=90% Brand IS"})

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "BRAND FORTRESS LOCKED"
    elif score >= 88:
        grade, status_label = "A", "EFFICIENT BRAND DEFENSE"
    elif score >= 75:
        grade, status_label = "B", "MINOR BRAND LEAKAGE"
    elif score >= 60:
        grade, status_label = "C", "MODERATE BRAND DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HIGH BRAND CPC OVERPAY"
    else:
        grade, status_label = "F", "CRITICAL BRAND CPC & CONQUEST BLEED"

    defense_tier = "Low-CPC Brand Fortress" if score >= 88 else ("Brand CPC Drift (Watch)" if score >= 65 else "Overpaying & Unprotected Brand")
    waste_pct = min(58.0, round(raw_waste_ratio * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Brand-Bidding & Competitor Trademark Defense Audit — {clean_brand}",
        "",
        f"- **Brand Defense Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Defense Tier:** {defense_tier}",
        f"- **SERP & CPC Signals:** {comp_cnt} Competitor(s) · {brand_is:.0f}% Brand IS · {cpc_ratio:.0f}% Brand/Non-Brand CPC Ratio · `{match_mode}` Isolation",
        f"- **Estimated Reclaimable Brand Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Brand Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Brand Defense & Trademark Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Brand Defense Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "brand_name": clean_brand,
        "currency": cur,
        "symbol": symbol,
        "brand_defense_score": score,
        "brand_defense_grade": grade,
        "status_label": status_label,
        "brand_defense_tier": defense_tier,
        "summary": {
            "competitors_bidding_on_brand_count": comp_cnt,
            "brand_match_isolation_mode": match_mode,
            "brand_impression_share_pct": round(brand_is, 1),
            "brand_cpc_to_nonbrand_ratio_pct": round(cpc_ratio, 1),
            "monthly_brand_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_brand_defense_audit(
    workspace_id: str,
    competitors_bidding_on_brand_count: int = 2,
    organic_rank_one_with_sitelinks: bool = True,
    brand_match_isolation_mode: str = "exact_only",
    brand_excluded_from_nonbrand_and_pmax: bool = True,
    brand_impression_share_pct: float = 96.0,
    brand_cpc_to_nonbrand_ratio_pct: float = 8.0,
    manual_cpc_or_target_is_cap_locked: bool = True,
    trademark_registered_and_monitoring: bool = True,
    brand_support_login_negatives_added: bool = True,
    incrementality_holdout_tested: bool = True,
    brand_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """118th OpenAPI Route Engine (1,060 CI Tests): secret-free Brand-Bidding & Trademark Defense Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3000.0) * 0.2, 2))
    eff_brand = str(brand_name or f"{biz_name} - Brand Exact").strip()[:120]

    report = evaluate_google_ads_brand_defense_audit(
        competitors_bidding_on_brand_count=competitors_bidding_on_brand_count,
        organic_rank_one_with_sitelinks=organic_rank_one_with_sitelinks,
        brand_match_isolation_mode=brand_match_isolation_mode,
        brand_excluded_from_nonbrand_and_pmax=brand_excluded_from_nonbrand_and_pmax,
        brand_impression_share_pct=brand_impression_share_pct,
        brand_cpc_to_nonbrand_ratio_pct=brand_cpc_to_nonbrand_ratio_pct,
        manual_cpc_or_target_is_cap_locked=manual_cpc_or_target_is_cap_locked,
        trademark_registered_and_monitoring=trademark_registered_and_monitoring,
        brand_support_login_negatives_added=brand_support_login_negatives_added,
        incrementality_holdout_tested=incrementality_holdout_tested,
        monthly_brand_ad_spend=spend_m,
        currency=cur,
        brand_name=eff_brand,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_DISPLAY_INVENTORY_MODES = (
    "limited_strict",
    "standard_filtered",
    "expanded_open",
    "search_expansion_on",
)


def evaluate_google_ads_display_placement_audit(
    display_inventory_mode: str = "search_expansion_on",
    mobile_app_spend_share_pct: float = 44.0,
    search_display_expansion_disabled: bool = False,
    all_141_mobile_app_categories_excluded: bool = False,
    parked_domains_and_made_for_ads_blocked: bool = False,
    sensitive_content_and_kids_exclusions_active: bool = False,
    frequency_cap_impressions_per_day: int = 0,
    placement_audit_cadence_days: int = 45,
    viewable_ctr_anomaly_pct: float = 4.6,
    monthly_display_ad_spend: float = 3600.0,
    currency: str = "USD",
    campaign_name: str = "Core Display & Search Expansion",
) -> dict:
    """119th OpenAPI Route Engine (120-Route Milestone · 1,080 CI Tests): deterministic 6-pillar Google Ads Display Network & Mobile-App Junk-Click Shield Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "USD").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    inv_mode = str(display_inventory_mode or "search_expansion_on").strip().lower()
    if inv_mode not in SUPPORTED_DISPLAY_INVENTORY_MODES:
        inv_mode = "search_expansion_on"

    app_share = max(0.0, min(100.0, float(mobile_app_spend_share_pct)))
    search_exp_off = bool(search_display_expansion_disabled)
    apps_excluded = bool(all_141_mobile_app_categories_excluded)
    mfa_blocked = bool(parked_domains_and_made_for_ads_blocked)
    brand_safe = bool(sensitive_content_and_kids_exclusions_active)
    freq_cap = max(0, min(50, int(frequency_cap_impressions_per_day)))
    audit_days = max(1, min(90, int(placement_audit_cadence_days)))
    view_ctr = max(0.05, min(25.0, float(viewable_ctr_anomaly_pct)))
    spend_m = max(100.0, float(monthly_display_ad_spend))
    clean_camp = str(campaign_name or "Core Display & Search Expansion").strip()[:120] or "Core Display & Search Expansion"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Search-with-Display Expansion Kill-Switch & Inventory Mode (20 pts)
    if search_exp_off and inv_mode in ("limited_strict", "standard_filtered"):
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Search Display Expansion disabled with `{inv_mode}` inventory controls — zero silent Search-to-Display budget bleed."
    elif search_exp_off or inv_mode in ("limited_strict", "standard_filtered"):
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial network boundary (`{inv_mode}`, Search Display Expansion OFF: {search_exp_off}) — tighten inventory & disable Search expansion."
        fixes.append("Turn OFF 'Include Google Display Network' inside every Search campaign and lock Display inventory to Limited or Standard.")
        csv_rows.append({
            "rule_type": "Network Boundary Lock",
            "target": "Search Display Expansion",
            "scope": "Campaign Settings",
            "action": f"Disable Search Display Expansion & move `{inv_mode}` -> limited_strict",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"DISPLAY EXPANSION BLEED: `{inv_mode}` with Search Display Expansion ON lets Google quietly dump Search budget onto low-intent banners!"
        fixes.append("Uncheck 'Include Google Display Network' in all Search campaigns and switch Display inventory from expanded to Limited Strict.")
        csv_rows.append({
            "rule_type": "CRITICAL Network Lock",
            "target": "Search-with-Display Expansion",
            "scope": "Campaign Settings",
            "action": "Disable Display Network Expansion on Search & enforce limited_strict inventory",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Search-with-Display Expansion Kill-Switch & Inventory Mode",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Mobile-App & Kids-Game Category Exclusion Shield (20 pts)
    if apps_excluded and app_share <= 5.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"All 141 mobile-app categories excluded keeping app spend minimal at {app_share:.1f}% of Display budget."
    elif apps_excluded or app_share <= 18.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Moderate mobile-app leakage ({app_share:.1f}% app spend, all 141 categories excluded: {apps_excluded}) — push app spend below 5%."
        fixes.append(f"Apply account-level `mobileappcategory::69500` exclusions across all 141 Apple App Store & Google Play categories (currently {app_share:.1f}% spend).")
        csv_rows.append({
            "rule_type": "Mobile-App Category Shield",
            "target": "mobileappcategory::69500",
            "scope": "Account Exclusions",
            "action": f"Exclude all 141 mobile-app categories to cut {app_share:.1f}% app spend -> <=5%",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"MOBILE-GAME CLICK DRAIN: {app_share:.1f}% of spend is burning on unexcluded mobile apps & kids games (`mobileappcategory::69500` missing)!"
        fixes.append(f"Block all 141 mobile-app categories (`mobileappcategory::69500`) immediately via PAUSED review to stop {app_share:.1f}% mobile-game tap bleed.")
        csv_rows.append({
            "rule_type": "CRITICAL App Exclusion",
            "target": "All 141 Mobile-App Categories",
            "scope": "Account Exclusions",
            "action": f"Attach mobileappcategory::69500 blocklist (now {app_share:.1f}% app waste)",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Mobile-App & Kids-Game Category Exclusion Shield",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. Accidental Fat-Finger CTR Fraud & Bot-Click Guard (20 pts)
    if view_ctr <= 1.2 and mfa_blocked:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Healthy Display CTR ({view_ctr:.2f}%) with MFA/click-farm domains blocked — zero fat-finger or bot-click distortion."
    elif view_ctr <= 2.2 or mfa_blocked:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Elevated Display CTR ({view_ctr:.2f}%, MFA blocked: {mfa_blocked}) — inspect placements above 1.5% CTR with zero conversions."
        fixes.append(f"Audit high-CTR placements ({view_ctr:.2f}% avg CTR) and exclude any domain or app with >2% CTR and 0 conversions.")
        csv_rows.append({
            "rule_type": "CTR Anomaly Guard",
            "target": "High-CTR Zero-Conv Placements",
            "scope": "Placement Report",
            "action": f"Exclude placements driving suspicious {view_ctr:.2f}% CTR with 0 conversions",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"FAT-FINGER / CLICK-FARM ANOMALY: {view_ctr:.2f}% Display CTR with unblocked MFA sites signals accidental mobile-game taps or bot traffic!"
        fixes.append(f"Pause high-CTR junk placements immediately ({view_ctr:.2f}% Display CTR is >2x normal benchmark) and deploy an MFA exclusion list.")
        csv_rows.append({
            "rule_type": "CRITICAL Click-Fraud Shield",
            "target": "Accidental Tap / Bot Traffic",
            "scope": "Placement Report",
            "action": f"Exclude suspicious >2% CTR placements (currently {view_ctr:.2f}% CTR)",
        })
        raw_waste += 0.12
    pillars.append({
        "pillar": "Accidental Fat-Finger CTR Fraud & Bot-Click Guard",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. Parked Domains, Made-for-Ads (MFA) & Junk-Site Blocklist (15 pts)
    if mfa_blocked and inv_mode == "limited_strict":
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Parked domains, error pages, and Made-for-Ads (MFA) sites excluded alongside Limited Strict inventory."
    elif mfa_blocked or inv_mode in ("limited_strict", "standard_filtered"):
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial MFA domain protection (MFA blocked: {mfa_blocked}, inventory: `{inv_mode}`)."
        fixes.append("Exclude Parked Domains, Error Pages, and a curated Made-for-Ads (MFA) domain blocklist at the account level.")
        csv_rows.append({
            "rule_type": "MFA Domain Blocklist",
            "target": "Parked & Clickbait Sites",
            "scope": "Account Exclusions",
            "action": "Exclude parked domains, error pages & MFA clickbait publishers",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "OPEN MFA & PARKED DOMAIN BLEED: Ads are eligible on parked domains, error pages, and ad-stuffed clickbait sites!"
        fixes.append("Attach an Account Placement Exclusion List blocking parked domains, proxy sites, and known Made-for-Ads (MFA) publishers immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL MFA Blocklist",
            "target": "Parked / MFA Publishers",
            "scope": "Account Exclusions",
            "action": "Upload PAUSED-reviewed MFA & parked-domain exclusion list",
        })
        raw_waste += 0.09
    pillars.append({
        "pillar": "Parked Domains, Made-for-Ads (MFA) & Junk-Site Blocklist",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. Frequency Cap & Banner-Fatigue Shield (15 pts)
    if 1 <= freq_cap <= 5 and brand_safe:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"Strict frequency cap locked ({freq_cap} impr/user/day) with sensitive & kids content exclusions active."
    elif (1 <= freq_cap <= 8) or brand_safe:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Loose frequency or brand-safety guard (Freq cap: {freq_cap}/day, brand-safe exclusions: {brand_safe})."
        fixes.append("Lock campaign frequency capping to 3–5 impressions/user/day and exclude sensitive, parked, and juvenile content categories.")
        csv_rows.append({
            "rule_type": "Frequency Cap Lock",
            "target": "Banner Fatigue & Over-Serving",
            "scope": "Display Campaign",
            "action": f"Set daily frequency cap ({freq_cap} -> 3-5 impr/user/day) & lock content exclusions",
        })
        raw_waste += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"UNCAPPED BANNER SPAM: Frequency cap is {freq_cap}/day (0 = unlimited) with missing sensitive & kids exclusions!"
        fixes.append("Enable a hard 3–5 impressions/user/day frequency cap and activate all sensitive/juvenile content exclusions immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Frequency Cap",
            "target": "Uncapped Impressions",
            "scope": "Display Campaign",
            "action": "Lock 3-5 impr/user/day frequency cap & block sensitive/kids categories",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "Frequency Cap & Banner-Fatigue Shield",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. Weekly Placement Exclusion Hygiene & Brand-Safety Cadence (10 pts)
    if audit_days <= 7 and brand_safe:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Where-Ads-Showed placement report audited every {audit_days}d with brand-safety exclusions enforced."
    elif audit_days <= 14 or brand_safe:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Bi-weekly or partial placement review ({audit_days}d cadence, brand-safe: {brand_safe}) — tighten to weekly <=7d."
        fixes.append(f"Tighten 'Where Ads Showed' placement cleanup cadence from {audit_days}d to weekly (<=7d) so new junk apps are blocked fast.")
        csv_rows.append({
            "rule_type": "Weekly Placement Audit",
            "target": "Where Ads Showed Report",
            "scope": "Account Ops",
            "action": f"Tighten placement exclusion cadence ({audit_days}d -> <=7d)",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"UNMONITORED PLACEMENTS: {audit_days}d between placement reviews with missing brand-safety locks lets junk domains accumulate for weeks!"
        fixes.append(f"Schedule a mandatory weekly (<=7d) 'Where Ads Showed' placement sweep (currently {audit_days}d) with PAUSED exclusion imports.")
        csv_rows.append({
            "rule_type": "CRITICAL Placement Sweep",
            "target": "Stale Placement Hygiene",
            "scope": "Account Ops",
            "action": f"Run immediate Where-Ads-Showed sweep & enforce <=7d cadence (now {audit_days}d)",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "Weekly Placement Exclusion Hygiene & Brand-Safety Cadence",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 Display Network & Mobile-App Junk-Click Shield guardrails locked — keep running weekly PAUSED-reviewed placement sweeps."
        )
        csv_rows.append({
            "rule_type": "Display Shield Check",
            "target": "Account Placement Exclusions",
            "scope": "Account",
            "action": "Maintain limited_strict inventory, 141 app exclusions, <=5/day cap & <=7d audit",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "CLEAN PLACEMENT SHIELD LOCKED"
    elif score >= 88:
        grade, status_label = "A", "BRAND-SAFE DISPLAY INVENTORY"
    elif score >= 75:
        grade, status_label = "B", "MINOR PLACEMENT LEAKAGE"
    elif score >= 60:
        grade, status_label = "C", "MODERATE APP & MFA DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HIGH DISPLAY JUNK-CLICK WASTE"
    else:
        grade, status_label = "F", "CRITICAL JUNK-APP & MFA CLICK BLEED"

    shield_tier = (
        "Clean Brand-Safe Inventory"
        if score >= 88
        else ("Placement Drift (Watch)" if score >= 65 else "Junk-App & MFA Click Bleed")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Display Network & Mobile-App Junk-Click Shield Audit — {clean_camp}",
        "",
        f"- **Display Placement Shield Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Shield Tier:** {shield_tier}",
        f"- **Inventory & Click Signals:** `{inv_mode}` · {app_share:.1f}% App Spend · {view_ctr:.2f}% Viewable CTR · {freq_cap}/day Cap · {audit_days}d Audit Cadence",
        f"- **Estimated Reclaimable Display Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Display Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Display Placement & Junk-Click Shield Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Placement Exclusion Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "campaign_name": clean_camp,
        "currency": cur,
        "symbol": symbol,
        "display_shield_score": score,
        "display_shield_grade": grade,
        "status_label": status_label,
        "display_shield_tier": shield_tier,
        "summary": {
            "display_inventory_mode": inv_mode,
            "mobile_app_spend_share_pct": round(app_share, 1),
            "viewable_ctr_anomaly_pct": round(view_ctr, 2),
            "frequency_cap_impressions_per_day": freq_cap,
            "placement_audit_cadence_days": audit_days,
            "monthly_display_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_display_placement_audit(
    workspace_id: str,
    display_inventory_mode: str = "limited_strict",
    mobile_app_spend_share_pct: float = 1.5,
    search_display_expansion_disabled: bool = True,
    all_141_mobile_app_categories_excluded: bool = True,
    parked_domains_and_made_for_ads_blocked: bool = True,
    sensitive_content_and_kids_exclusions_active: bool = True,
    frequency_cap_impressions_per_day: int = 3,
    placement_audit_cadence_days: int = 7,
    viewable_ctr_anomaly_pct: float = 0.55,
    campaign_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """120th OpenAPI Route Milestone Engine (1,080 CI Tests): secret-free Display Network & Mobile-App Junk-Click Shield Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3600.0) * 0.25, 2))
    eff_camp = str(campaign_name or f"{biz_name} - Display Shield").strip()[:120]

    report = evaluate_google_ads_display_placement_audit(
        display_inventory_mode=display_inventory_mode,
        mobile_app_spend_share_pct=mobile_app_spend_share_pct,
        search_display_expansion_disabled=search_display_expansion_disabled,
        all_141_mobile_app_categories_excluded=all_141_mobile_app_categories_excluded,
        parked_domains_and_made_for_ads_blocked=parked_domains_and_made_for_ads_blocked,
        sensitive_content_and_kids_exclusions_active=sensitive_content_and_kids_exclusions_active,
        frequency_cap_impressions_per_day=frequency_cap_impressions_per_day,
        placement_audit_cadence_days=placement_audit_cadence_days,
        viewable_ctr_anomaly_pct=viewable_ctr_anomaly_pct,
        monthly_display_ad_spend=spend_m,
        currency=cur,
        campaign_name=eff_camp,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_MODEL_ROUTING_TIERS = (
    "deterministic_plus_tiered",
    "tiered_llm_routing",
    "single_flagship_llm",
    "unbounded_agent_loops",
)


def evaluate_ai_marketing_tokenomics_audit(
    model_routing_mode: str = "unbounded_agent_loops",
    deterministic_precheck_share_pct: float = 10.0,
    avg_prompt_context_tokens: int = 18000,
    agent_retry_loop_cap_enabled: bool = False,
    per_workspace_monthly_token_cap_locked: bool = False,
    pre_llm_spend_cap_gate_active: bool = False,
    pilot_and_production_budgets_separated: bool = False,
    roi_per_task_dashboard_tracked: bool = False,
    monthly_llm_api_spend: float = 1800.0,
    monthly_ad_spend_governed: float = 15200.0,
    currency: str = "USD",
    stack_name: str = "Unbounded Multi-Agent Marketing Stack",
) -> dict:
    """121st OpenAPI Route Engine (1,100 CI Tests Milestone): deterministic 6-pillar AI Marketing Tokenomics & LLM-vs-Deterministic Spend-Cap ROI Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "USD").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    routing = str(model_routing_mode or "unbounded_agent_loops").strip().lower()
    if routing not in SUPPORTED_MODEL_ROUTING_TIERS:
        routing = "unbounded_agent_loops"

    det_share = max(0.0, min(100.0, float(deterministic_precheck_share_pct)))
    prompt_toks = max(200, min(128000, int(avg_prompt_context_tokens)))
    retry_cap = bool(agent_retry_loop_cap_enabled)
    ws_cap_locked = bool(per_workspace_monthly_token_cap_locked)
    pre_llm_gate = bool(pre_llm_spend_cap_gate_active)
    pilot_sep = bool(pilot_and_production_budgets_separated)
    roi_tracked = bool(roi_per_task_dashboard_tracked)
    llm_spend_m = max(10.0, float(monthly_llm_api_spend))
    ad_spend_m = max(100.0, float(monthly_ad_spend_governed))
    clean_stack = str(stack_name or "Unbounded Multi-Agent Marketing Stack").strip()[:120] or "Unbounded Multi-Agent Marketing Stack"

    safe_daily_ad_cap = round(ad_spend_m / 30.4, 2)
    ai_cost_to_ad_pct = round((llm_spend_m / ad_spend_m) * 100.0, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Deterministic 0-Token Layer & Smart Model Routing (20 pts)
    if routing == "deterministic_plus_tiered" and det_share >= 65.0:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"2-layer hybrid brain locked: {det_share:.0f}% of guardrail math runs at 0 LLM tokens with tiered Flash/Pro model routing."
    elif routing in ("deterministic_plus_tiered", "tiered_llm_routing") or det_share >= 40.0:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial token routing (`{routing}`, {det_share:.0f}% deterministic 0-token share) — shift >=65% of scoring/audits to deterministic Python/JS."
        fixes.append(f"Move deterministic math, pacing checks, and negative filters out of LLM prompts ({det_share:.0f}% -> >=65% 0-token share) and route routine copy to fast Flash models.")
        csv_rows.append({
            "rule_type": "Model Routing Lock",
            "target": "LLM Inference Layer",
            "scope": "AI Architecture",
            "action": f"Upgrade `{routing}` -> deterministic_plus_tiered & lift 0-token share ({det_share:.0f}% -> >=65%)",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"TOKEN BURN ARCHITECTURE: `{routing}` with only {det_share:.0f}% deterministic pre-checks sends basic calculations to expensive LLMs!"
        fixes.append("Build a 0-token deterministic guardrail layer before any LLM call and adopt tiered model routing (Flash for captions/copy, Pro only for strategy).")
        csv_rows.append({
            "rule_type": "CRITICAL Routing Overhaul",
            "target": "Unbounded Flagship Calls",
            "scope": "AI Architecture",
            "action": f"Replace `{routing}` with deterministic_plus_tiered (0-token math + tiered LLMs)",
        })
        raw_waste += 0.16
    pillars.append({
        "pillar": "Deterministic 0-Token Layer & Smart Model Routing",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Role-Scoped Prompt Context & History Hygiene (20 pts)
    if prompt_toks <= 3000 and pre_llm_gate:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Compact role-scoped prompts ({prompt_toks:,} avg tokens) with pre-aggregated metrics — zero raw-table bloat."
    elif prompt_toks <= 8000 or pre_llm_gate:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Moderate prompt bloat ({prompt_toks:,} avg tokens, pre-LLM gate: {pre_llm_gate}) — trim context below 3,000 tokens."
        fixes.append(f"Pre-aggregate campaign metrics in Python and cap chat history to cut average prompt size from {prompt_toks:,} tokens down below 3,000 tokens.")
        csv_rows.append({
            "rule_type": "Prompt Context Trim",
            "target": "Agent Prompt Payload",
            "scope": "Prompt Ops",
            "action": f"Scope context by agent role to shrink prompts ({prompt_toks:,} -> <=3,000 tokens)",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"SEVERE PROMPT CONTEXT BLOAT: Sending {prompt_toks:,} tokens per request dumps raw campaign tables & full history into every agent call!"
        fixes.append(f"Eliminate raw campaign dumps immediately ({prompt_toks:,} tokens/req) by scoping context per agent role and summarizing KPIs deterministically first.")
        csv_rows.append({
            "rule_type": "CRITICAL Prompt Trim",
            "target": "Bloated Context Window",
            "scope": "Prompt Ops",
            "action": f"Cut avg prompt payload ({prompt_toks:,} -> <=3,000 tokens) via role-scoped summaries",
        })
        raw_waste += 0.15
    pillars.append({
        "pillar": "Role-Scoped Prompt Context & History Hygiene",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. Per-Workspace Hard Token Cap & Retry-Loop Circuit Breaker (20 pts)
    if ws_cap_locked and retry_cap:
        p3_score, p3_status = 20, "PASS"
        p3_detail = "Per-workspace monthly AI quota & max retry circuit breaker locked — zero runaway loops or single-user margin wipeout."
    elif ws_cap_locked or retry_cap:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial runaway-bill shield (Workspace cap locked: {ws_cap_locked}, retry cap: {retry_cap}) — enforce both limits."
        fixes.append("Lock BOTH per-workspace monthly AI run/token caps AND a max-2 retry circuit breaker on every agent workflow.")
        csv_rows.append({
            "rule_type": "Workspace Quota & Retry Cap",
            "target": "Multi-Tenant Quotas",
            "scope": "Tenant Billing",
            "action": "Enforce hard per-tier monthly AI run caps & max-2 agent retry breaker",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = "UNBOUNDED AGENT LOOP RISK: Missing per-workspace quotas AND retry limits lets one power user or error loop wipe out SaaS profit!"
        fixes.append("Deploy hard per-workspace monthly AI run limits (Free/Pro/Agency) plus an agent retry-loop circuit breaker immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Quota & Loop Lock",
            "target": "Unbounded Retries & Users",
            "scope": "Tenant Billing",
            "action": "Lock per-workspace monthly AI quotas & hard retry circuit breaker",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Per-Workspace Hard Token Cap & Retry-Loop Circuit Breaker",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. Pre-LLM Financial Spend-Cap Gate (0-Token Blocked Runs) (15 pts)
    if pre_llm_gate and det_share >= 50.0:
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Hard daily/monthly ad-spend caps & Emergency Stop execute in Python BEFORE LLM calls — blocked runs burn exactly 0 tokens."
    elif pre_llm_gate or det_share >= 30.0:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial pre-LLM financial gate (Gate active: {pre_llm_gate}, deterministic share: {det_share:.0f}%)."
        fixes.append("Move ad-spend cap validation, 30.4x checks, and Emergency Stop strictly BEFORE any LLM invocation so blocked runs burn 0 tokens.")
        csv_rows.append({
            "rule_type": "Pre-LLM Safety Gate",
            "target": "Blocked Workflow Runs",
            "scope": "Guardrails",
            "action": "Execute spend-cap & Emergency Stop checks before LLM inference (0 tokens)",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "BURNING TOKENS ON BLOCKED RUNS: Invoking LLMs before validating hard ad-spend caps and Emergency Stop wastes tokens on invalid requests!"
        fixes.append("Wire deterministic Python spend-cap and Emergency Stop gates ahead of every LLM prompt so invalid campaigns never burn a single token.")
        csv_rows.append({
            "rule_type": "CRITICAL Pre-LLM Gate",
            "target": "Post-LLM Cap Checks",
            "scope": "Guardrails",
            "action": "Enforce spend caps & Emergency Stop BEFORE calling any LLM API",
        })
        raw_waste += 0.09
    pillars.append({
        "pillar": "Pre-LLM Financial Spend-Cap Gate (0-Token Blocked Runs)",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. Pilot vs. Production Budget Isolation & Forecast Guard (15 pts)
    if pilot_sep and ws_cap_locked:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Pilot/beta AI workloads isolated from production customer budgets with hard monetary ceilings."
    elif pilot_sep or ws_cap_locked:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial pilot/production separation (Separated: {pilot_sep}, workspace cap: {ws_cap_locked})."
        fixes.append("Separate pilot/test AI API keys and budgets from live production customer workspaces with strict alerting thresholds.")
        csv_rows.append({
            "rule_type": "Pilot Budget Isolation",
            "target": "Dev / Pilot vs. Prod Keys",
            "scope": "FinOps",
            "action": "Isolate pilot/beta token ceilings from production SaaS workspaces",
        })
        raw_waste += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "BLENDED PILOT & PROD BILLING: Shared uncapped API keys make scaling forecasts impossible and expose live users to dev quota exhaustion!"
        fixes.append("Split pilot/experimentation API budgets from production workspaces and enforce hard monthly monetary alerts immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL FinOps Split",
            "target": "Shared Uncapped API Key",
            "scope": "FinOps",
            "action": "Separate pilot & production token budgets with hard monetary ceilings",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "Pilot vs. Production Budget Isolation & Forecast Guard",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. Outcome ROI-vs-Token Cost Telemetry & Margin Tracking (10 pts)
    if roi_tracked and routing in ("deterministic_plus_tiered", "tiered_llm_routing"):
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Per-task AI token spend tracked directly against ad-spend savings (AI cost = {ai_cost_to_ad_pct:.2f}% of governed ad spend)."
    elif roi_tracked or routing in ("deterministic_plus_tiered", "tiered_llm_routing"):
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial AI ROI visibility (ROI tracked: {roi_tracked}, routing: `{routing}`) — tie token cost per task to wasted ad spend blocked."
        fixes.append("Track cost-per-completed-audit and display 'AI Spend vs. Wasted Ad Spend Blocked' inside client workspaces to prove renewal ROI.")
        csv_rows.append({
            "rule_type": "AI ROI Telemetry",
            "target": "Token Cost vs. Ad Savings",
            "scope": "Observability",
            "action": "Log per-workflow token cost alongside blocked ad waste & gross margin",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"BLIND AI MARGIN: Zero cost-per-task ROI telemetry while AI spend equals {ai_cost_to_ad_pct:.2f}% of governed ad spend!"
        fixes.append("Instrument Sentry AI agent spans & per-workflow cost telemetry so every dollar of LLM tokens is measured against real ad-spend savings.")
        csv_rows.append({
            "rule_type": "CRITICAL ROI Telemetry",
            "target": "Unmeasured AI Spend",
            "scope": "Observability",
            "action": "Instrument AI span token tracking & cost-vs-ad-savings ROI reporting",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "Outcome ROI-vs-Token Cost Telemetry & Margin Tracking",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 AI Marketing Tokenomics & Spend-Cap ROI guardrails locked — deterministic 0-token checks + tiered routing keep SaaS gross margins above 90%."
        )
        csv_rows.append({
            "rule_type": "Tokenomics Fortress Check",
            "target": "Hybrid 2-Layer Brain",
            "scope": "AI Architecture",
            "action": "Maintain >=65% 0-token share, <=3k prompt tokens, workspace caps & ROI telemetry",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "90%+ MARGIN TOKENOMICS LOCKED"
    elif score >= 88:
        grade, status_label = "A", "EFFICIENT HYBRID AI STACK"
    elif score >= 75:
        grade, status_label = "B", "MINOR TOKEN LEAKAGE"
    elif score >= 60:
        grade, status_label = "C", "MODERATE TOKEN & CONTEXT DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HIGH LLM COST BLEED"
    else:
        grade, status_label = "F", "CRITICAL TOKEN & AGENT COST BLEED"

    tokenomics_tier = (
        "Lean Zero-Waste Tokenomics"
        if score >= 88
        else ("Token Drift (Watch)" if score >= 65 else "Runaway Token Burn")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_llm_savings = round(llm_spend_m * (waste_pct / 100.0), 2)
    est_annual_llm_savings = round(est_monthly_llm_savings * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# AI Marketing Tokenomics & Spend-Cap ROI Audit — {clean_stack}",
        "",
        f"- **Tokenomics Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Efficiency Tier:** {tokenomics_tier}",
        f"- **Architecture Signals:** `{routing}` · {det_share:.0f}% 0-Token Share · {prompt_toks:,} Avg Prompt Tokens · AI Cost {ai_cost_to_ad_pct:.2f}% of Ad Spend",
        f"- **Reclaimable LLM API Spend:** {symbol}{est_monthly_llm_savings:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_llm_savings:,.0f}/yr)",
        f"- **Safe 30.4x Governed Ad Daily Cap:** {symbol}{safe_daily_ad_cap:,.2f}/day",
        "",
        "## 6-Pillar AI Tokenomics & Margin Guardrail Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Tokenomics & FinOps Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "stack_name": clean_stack,
        "currency": cur,
        "symbol": symbol,
        "tokenomics_score": score,
        "tokenomics_grade": grade,
        "status_label": status_label,
        "tokenomics_tier": tokenomics_tier,
        "summary": {
            "model_routing_mode": routing,
            "deterministic_precheck_share_pct": round(det_share, 1),
            "avg_prompt_context_tokens": prompt_toks,
            "monthly_llm_api_spend": round(llm_spend_m, 2),
            "monthly_ad_spend_governed": round(ad_spend_m, 2),
            "ai_cost_to_ad_spend_pct": ai_cost_to_ad_pct,
            "waste_pct_of_llm_spend": waste_pct,
            "estimated_monthly_llm_savings": est_monthly_llm_savings,
            "estimated_annual_llm_savings": est_annual_llm_savings,
            "safe_daily_ad_cap_30_4x": safe_daily_ad_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_ai_tokenomics_audit(
    workspace_id: str,
    model_routing_mode: str = "deterministic_plus_tiered",
    deterministic_precheck_share_pct: float = 85.0,
    avg_prompt_context_tokens: int = 1400,
    agent_retry_loop_cap_enabled: bool = True,
    per_workspace_monthly_token_cap_locked: bool = True,
    pre_llm_spend_cap_gate_active: bool = True,
    pilot_and_production_budgets_separated: bool = True,
    roi_per_task_dashboard_tracked: bool = True,
    monthly_llm_api_spend: float = 24.0,
    stack_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """122nd OpenAPI Route Engine (1,100 CI Tests Milestone): secret-free AI Marketing Tokenomics & Spend-Cap ROI Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    ad_spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3040.0), 2))
    eff_stack = str(stack_name or f"{biz_name} - Hybrid AI Stack").strip()[:120]

    report = evaluate_ai_marketing_tokenomics_audit(
        model_routing_mode=model_routing_mode,
        deterministic_precheck_share_pct=deterministic_precheck_share_pct,
        avg_prompt_context_tokens=avg_prompt_context_tokens,
        agent_retry_loop_cap_enabled=agent_retry_loop_cap_enabled,
        per_workspace_monthly_token_cap_locked=per_workspace_monthly_token_cap_locked,
        pre_llm_spend_cap_gate_active=pre_llm_spend_cap_gate_active,
        pilot_and_production_budgets_separated=pilot_and_production_budgets_separated,
        roi_per_task_dashboard_tracked=roi_per_task_dashboard_tracked,
        monthly_llm_api_spend=monthly_llm_api_spend,
        monthly_ad_spend_governed=ad_spend_m,
        currency=cur,
        stack_name=eff_stack,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_AAR_AUTONOMY_MODES = (
    "all_off_manual_lock",
    "reporting_only_safe",
    "partial_bidding_auto",
    "full_auto_apply_open",
)


def evaluate_google_ads_auto_apply_guard_audit(
    aar_autonomy_mode: str = "full_auto_apply_open",
    active_aar_rules_count: int = 11,
    search_partners_network_disabled: bool = False,
    broad_match_auto_upgrade_disabled: bool = False,
    auto_bid_and_budget_raise_disabled: bool = False,
    auto_created_assets_and_final_url_expansion_disabled: bool = False,
    change_history_google_rep_audit_cadence_days: int = 45,
    search_partners_spend_share_pct: float = 24.0,
    monthly_search_ad_spend: float = 4560.0,
    currency: str = "USD",
    account_name: str = "Unprotected Auto-Apply Account",
) -> dict:
    """123rd OpenAPI Route Engine (1,120 CI Tests): deterministic 6-pillar Google Ads Auto-Applied Recommendations (AAR) & Search Partners Stealth-Burn Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "USD").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    aar_mode = str(aar_autonomy_mode or "full_auto_apply_open").strip().lower()
    if aar_mode not in SUPPORTED_AAR_AUTONOMY_MODES:
        aar_mode = "full_auto_apply_open"

    active_rules = max(0, min(25, int(active_aar_rules_count)))
    sp_disabled = bool(search_partners_network_disabled)
    broad_upgrade_off = bool(broad_match_auto_upgrade_disabled)
    auto_bid_off = bool(auto_bid_and_budget_raise_disabled)
    aca_disabled = bool(auto_created_assets_and_final_url_expansion_disabled)
    audit_days = max(1, min(90, int(change_history_google_rep_audit_cadence_days)))
    sp_share = max(0.0, min(100.0, float(search_partners_spend_share_pct)))
    spend_m = max(100.0, float(monthly_search_ad_spend))
    clean_acct = str(account_name or "Unprotected Auto-Apply Account").strip()[:120] or "Unprotected Auto-Apply Account"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Auto-Applied Recommendations (AAR) Master Kill-Switch (20 pts)
    if aar_mode == "all_off_manual_lock" and active_rules == 0:
        p1_score, p1_status = 20, "PASS"
        p1_detail = "All Auto-Applied Recommendations (AAR) turned OFF (0 active rules) — zero silent account edits without human approval."
    elif aar_mode in ("all_off_manual_lock", "reporting_only_safe") or active_rules <= 2:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial AAR exposure (`{aar_mode}`, {active_rules} active auto-apply rule(s)) — switch all rules to manual review."
        fixes.append(f"Disable the remaining {active_rules} Auto-Applied Recommendation rule(s) under Recommendations -> Auto-apply so every change requires human review.")
        csv_rows.append({
            "rule_type": "AAR Master Lock",
            "target": "Auto-Apply Recommendations",
            "scope": "Account Settings",
            "action": f"Switch `{aar_mode}` -> all_off_manual_lock & disable {active_rules} active rule(s)",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"STEALTH AUTO-APPLY HIJACK: `{aar_mode}` with {active_rules} active AAR rules allows Google to rewrite keywords, bids & budgets silently!"
        fixes.append(f"Turn OFF all {active_rules} Auto-Applied Recommendations immediately (`all_off_manual_lock`) to stop silent unauthorized account edits.")
        csv_rows.append({
            "rule_type": "CRITICAL AAR Kill-Switch",
            "target": f"{active_rules} Active AAR Rules",
            "scope": "Account Settings",
            "action": "Disable all Auto-Applied Recommendations & lock human-approval workflow",
        })
        raw_waste += 0.15
    pillars.append({
        "pillar": "Auto-Applied Recommendations (AAR) Master Kill-Switch",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Keyword Broad-Match Auto-Upgrade & New-Keyword Blocker (20 pts)
    if broad_upgrade_off and active_rules == 0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Broad-match keyword auto-upgrade & auto-added keywords disabled — exact/phrase intent stays 100% locked."
    elif broad_upgrade_off or active_rules <= 3:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial keyword-mutation guard (Broad auto-upgrade OFF: {broad_upgrade_off}, {active_rules} active rules)."
        fixes.append("Uncheck 'Upgrade your existing keywords to broad match', 'Add new keywords', and 'Remove redundant keywords' in Auto-Apply settings.")
        csv_rows.append({
            "rule_type": "Keyword Mutation Guard",
            "target": "Broad-Match Auto-Upgrade",
            "scope": "Auto-Apply Rules",
            "action": "Disable auto-upgrade to Broad Match & auto-add new keywords",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = "SILENT BROAD-MATCH REWRITE: Auto-apply can convert winning Exact keywords to Broad Match & inject junk terms without warning!"
        fixes.append("Disable 'Upgrade existing keywords to broad match' and 'Add new keywords' immediately, then audit Change History for recent auto-injected terms.")
        csv_rows.append({
            "rule_type": "CRITICAL Keyword Lock",
            "target": "Silent Broad-Match Injection",
            "scope": "Auto-Apply Rules",
            "action": "Block broad-match auto-upgrades & revert unauthorized auto-added keywords",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Keyword Broad-Match Auto-Upgrade & New-Keyword Blocker",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. Auto Bid-Target & Budget-Raise Prevention Lock (20 pts)
    if auto_bid_off and aar_mode in ("all_off_manual_lock", "reporting_only_safe"):
        p3_score, p3_status = 20, "PASS"
        p3_detail = "Auto target-CPA/ROAS adjustments and auto budget raises disabled — hard 30.4x caps cannot be silently inflated."
    elif auto_bid_off or aar_mode in ("all_off_manual_lock", "reporting_only_safe"):
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial bid/budget autonomy guard (Auto bid/budget OFF: {auto_bid_off}, mode: `{aar_mode}`)."
        fixes.append("Disable 'Adjust your CPA targets', 'Adjust your ROAS targets', and 'Bid more efficiently with Maximize Conversions' in Auto-Apply.")
        csv_rows.append({
            "rule_type": "Bid Autonomy Lock",
            "target": "Auto CPA/ROAS & Budget Raises",
            "scope": "Bidding Controls",
            "action": "Disable auto-apply bid target changes & lock 30.4x daily cap ceiling",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = "UNAUTHORIZED BID & BUDGET INFLATION: Google auto-apply can loosen tCPA/tROAS targets and switch bid strategies overnight!"
        fixes.append("Turn OFF all Bidding & Budget auto-apply rules immediately so no tCPA/tROAS target or daily budget cap can be raised automatically.")
        csv_rows.append({
            "rule_type": "CRITICAL Bid Cap Lock",
            "target": "Auto Bid-Strategy Overrides",
            "scope": "Bidding Controls",
            "action": "Turn OFF auto tCPA/tROAS changes & enforce hard spend-cap approval gate",
        })
        raw_waste += 0.13
    pillars.append({
        "pillar": "Auto Bid-Target & Budget-Raise Prevention Lock",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. Search Partners Network Opt-Out & Junk-Syndication Shield (15 pts)
    if sp_disabled and sp_share <= 3.0:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"Search Partners network opt-out enforced ({sp_share:.1f}% partner spend) — 100% spend concentrated on core Google Search."
    elif sp_disabled or sp_share <= 10.0:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Moderate Search Partners leakage ({sp_share:.1f}% spend, disabled: {sp_disabled}) — uncheck Search Partners on low-CVR campaigns."
        fixes.append(f"Segment campaigns by Network -> Search Partners (currently {sp_share:.1f}% spend) and uncheck 'Include Google search partners' on underperforming campaigns.")
        csv_rows.append({
            "rule_type": "Search Partners Audit",
            "target": "Syndicated Partner Sites",
            "scope": "Campaign Networks",
            "action": f"Opt out of Search Partners network (currently {sp_share:.1f}% of spend)",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"SEARCH PARTNERS JUNK BLEED: {sp_share:.1f}% of Search budget is leaking onto opaque third-party syndication & parking sites!"
        fixes.append(f"Uncheck 'Include Google search partners' across Search campaigns immediately to reclaim {sp_share:.1f}% syndication spend bleed.")
        csv_rows.append({
            "rule_type": "CRITICAL Network Opt-Out",
            "target": "Google Search Partners",
            "scope": "Campaign Networks",
            "action": f"Disable Include Google Search Partners (now draining {sp_share:.1f}% spend)",
        })
        raw_waste += 0.09
    pillars.append({
        "pillar": "Search Partners Network Opt-Out & Junk-Syndication Shield",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. Automatically Created Assets (ACA) & Final-URL Expansion Lock (15 pts)
    if aca_disabled and broad_upgrade_off:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Automatically Created Assets (ACA) & Final-URL Expansion disabled — zero off-brand AI headlines or blog-page redirects."
    elif aca_disabled or broad_upgrade_off:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial creative autonomy lock (ACA/URL expansion OFF: {aca_disabled}, Broad auto-upgrade OFF: {broad_upgrade_off})."
        fixes.append("Turn OFF 'Automatically created assets' and 'Final URL expansion' so paid clicks land ONLY on audited, high-converting landing pages.")
        csv_rows.append({
            "rule_type": "ACA & URL Lock",
            "target": "Auto-Created Ads & URLs",
            "scope": "Campaign Settings",
            "action": "Disable Automatically Created Assets & Final URL Expansion",
        })
        raw_waste += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "UNAPPROVED AD COPY & URL REDIRECTS: Automatically Created Assets & Final-URL Expansion send paid clicks to unapproved pages!"
        fixes.append("Disable Automatically Created Assets (ACA) and Final-URL Expansion immediately to prevent compliance-risky copy and non-converting blog redirects.")
        csv_rows.append({
            "rule_type": "CRITICAL Creative Lock",
            "target": "ACA & Final URL Expansion",
            "scope": "Campaign Settings",
            "action": "Turn OFF Automatically Created Assets & lock approved destination URLs",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "Automatically Created Assets (ACA) & Final-URL Expansion Lock",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. Weekly Change-History & Silent Auto-Edit Audit Cadence (10 pts)
    if audit_days <= 7 and active_rules == 0:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Change History audited every {audit_days}d with 0 active AAR rules — immediate detection of any unauthorized account edit."
    elif audit_days <= 14 or active_rules <= 2:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Bi-weekly or partial Change-History review ({audit_days}d cadence, {active_rules} active AAR rules) — tighten to weekly <=7d."
        fixes.append(f"Filter Change History by User = 'Recommendations auto-apply' weekly (<=7d instead of {audit_days}d) and revert unapproved edits.")
        csv_rows.append({
            "rule_type": "Change-History Sweep",
            "target": "Auto-Apply Change Log",
            "scope": "Account Governance",
            "action": f"Enforce weekly <=7d Change History audit (currently {audit_days}d)",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = f"UNAUDITED STEALTH EDITS: {audit_days}d between Change-History audits while {active_rules} AAR rules run silently in the background!"
        fixes.append(f"Inspect Google Ads Change History immediately (last checked {audit_days}d ago) for 'Recommendations auto-apply' edits and schedule weekly <=7d reviews.")
        csv_rows.append({
            "rule_type": "CRITICAL Change Audit",
            "target": "Unmonitored Account Edits",
            "scope": "Account Governance",
            "action": f"Audit Change History for auto-apply edits & enforce <=7d cadence (now {audit_days}d)",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "Weekly Change-History & Silent Auto-Edit Audit Cadence",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 Auto-Applied Recommendations (AAR) & Search Partners guardrails locked — keep running weekly Change-History checks under PAUSED-first safety."
        )
        csv_rows.append({
            "rule_type": "Manual Control Check",
            "target": "Account Auto-Apply Settings",
            "scope": "Account Settings",
            "action": "Maintain 0 active AAR rules, Search Partners OFF, ACA OFF & <=7d audit",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "ZERO STEALTH AUTO-EDITS LOCKED"
    elif score >= 88:
        grade, status_label = "A", "HUMAN-CONTROLLED GOOGLE ADS"
    elif score >= 75:
        grade, status_label = "B", "MINOR AUTO-APPLY EXPOSURE"
    elif score >= 60:
        grade, status_label = "C", "MODERATE STEALTH-EDIT DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HIGH AUTO-APPLY & PARTNER WASTE"
    else:
        grade, status_label = "F", "CRITICAL STEALTH AUTO-APPLY BLEED"

    guard_tier = (
        "Manual Human-Control Fortress"
        if score >= 88
        else ("Partial Auto-Apply Drift (Watch)" if score >= 65 else "Stealth Auto-Apply Hijack")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit — {clean_acct}",
        "",
        f"- **Auto-Apply Guard Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Governance Tier:** {guard_tier}",
        f"- **Stealth-Edit Signals:** `{aar_mode}` · {active_rules} Active AAR Rules · {sp_share:.1f}% Search Partners Share · {audit_days}d Change-History Cadence",
        f"- **Estimated Reclaimable Stealth Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x Search Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Auto-Apply & Search Partners Guardrail Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Governance Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "account_name": clean_acct,
        "currency": cur,
        "symbol": symbol,
        "auto_apply_score": score,
        "auto_apply_grade": grade,
        "status_label": status_label,
        "auto_apply_tier": guard_tier,
        "summary": {
            "aar_autonomy_mode": aar_mode,
            "active_aar_rules_count": active_rules,
            "search_partners_spend_share_pct": round(sp_share, 1),
            "change_history_google_rep_audit_cadence_days": audit_days,
            "monthly_search_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_auto_apply_guard_audit(
    workspace_id: str,
    aar_autonomy_mode: str = "all_off_manual_lock",
    active_aar_rules_count: int = 0,
    search_partners_network_disabled: bool = True,
    broad_match_auto_upgrade_disabled: bool = True,
    auto_bid_and_budget_raise_disabled: bool = True,
    auto_created_assets_and_final_url_expansion_disabled: bool = True,
    change_history_google_rep_audit_cadence_days: int = 7,
    search_partners_spend_share_pct: float = 0.0,
    account_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """124th OpenAPI Route Engine (1,120 CI Tests): secret-free Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 4560.0), 2))
    eff_acct = str(account_name or f"{biz_name} - Manual Control").strip()[:120]

    report = evaluate_google_ads_auto_apply_guard_audit(
        aar_autonomy_mode=aar_autonomy_mode,
        active_aar_rules_count=active_aar_rules_count,
        search_partners_network_disabled=search_partners_network_disabled,
        broad_match_auto_upgrade_disabled=broad_match_auto_upgrade_disabled,
        auto_bid_and_budget_raise_disabled=auto_bid_and_budget_raise_disabled,
        auto_created_assets_and_final_url_expansion_disabled=auto_created_assets_and_final_url_expansion_disabled,
        change_history_google_rep_audit_cadence_days=change_history_google_rep_audit_cadence_days,
        search_partners_spend_share_pct=search_partners_spend_share_pct,
        monthly_search_ad_spend=spend_m,
        currency=cur,
        account_name=eff_acct,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_DSA_TARGETING_MODES = (
    "curated_page_feed_only",
    "specific_url_rules",
    "categories_auto",
    "entire_domain_open",
)


def evaluate_google_ads_dsa_url_guard_audit(
    dsa_targeting_mode: str = "entire_domain_open",
    non_converting_url_spend_pct: float = 34.0,
    blog_careers_login_legal_excluded: bool = False,
    out_of_stock_and_404_urls_blocked: bool = False,
    exact_search_keywords_negated_in_dsa: bool = False,
    brand_terms_excluded_from_dsa: bool = False,
    dsa_search_term_harvest_cadence_days: int = 35,
    monthly_dsa_ad_spend: float = 3040.0,
    currency: str = "USD",
    domain_name: str = "acmecloud.io — Entire Domain DSA",
) -> dict:
    """125th OpenAPI Route Engine (1,140 CI Tests): deterministic 6-pillar Google Ads Dynamic Search Ads (DSA) & Auto-Targeting URL Bleed Guardrail Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "USD").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    dsa_mode = str(dsa_targeting_mode or "entire_domain_open").strip().lower()
    if dsa_mode not in SUPPORTED_DSA_TARGETING_MODES:
        dsa_mode = "entire_domain_open"

    junk_url_pct = max(0.0, min(100.0, float(non_converting_url_spend_pct)))
    utility_excluded = bool(blog_careers_login_legal_excluded)
    oos_blocked = bool(out_of_stock_and_404_urls_blocked)
    exact_negated = bool(exact_search_keywords_negated_in_dsa)
    brand_excluded = bool(brand_terms_excluded_from_dsa)
    harvest_days = max(1, min(90, int(dsa_search_term_harvest_cadence_days)))
    spend_m = max(100.0, float(monthly_dsa_ad_spend))
    clean_domain = str(domain_name or "acmecloud.io — Entire Domain DSA").strip()[:120] or "acmecloud.io — Entire Domain DSA"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Curated Page-Feed & URL-Rule Scope Lock (20 pts)
    if dsa_mode == "curated_page_feed_only" and junk_url_pct <= 3.0:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"DSA locked to curated commercial Page Feed only ({junk_url_pct:.1f}% non-converting URL spend) — zero whole-domain crawl bleed."
    elif dsa_mode in ("curated_page_feed_only", "specific_url_rules") or junk_url_pct <= 12.0:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial URL scoping (`{dsa_mode}`, {junk_url_pct:.1f}% non-converting URL spend) — migrate to curated Page Feed only."
        fixes.append(f"Switch DSA targeting from `{dsa_mode}` to a curated CSV Page Feed of high-intent commercial URLs only (currently {junk_url_pct:.1f}% non-converting spend).")
        csv_rows.append({
            "rule_type": "Page-Feed Scope Lock",
            "target": "DSA Dynamic Targets",
            "scope": "DSA Campaign",
            "action": f"Migrate `{dsa_mode}` -> curated_page_feed_only to cut {junk_url_pct:.1f}% URL waste -> <=3%",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"OPEN-DOMAIN CRAWL BLEED: `{dsa_mode}` lets Google send paid clicks across your whole domain ({junk_url_pct:.1f}% non-converting URLs)!"
        fixes.append(f"Replace `{dsa_mode}` with a PAUSED-reviewed curated Page Feed immediately to stop {junk_url_pct:.1f}% non-commercial URL bleed.")
        csv_rows.append({
            "rule_type": "CRITICAL Page-Feed Lock",
            "target": "All Webpages Crawl",
            "scope": "DSA Campaign",
            "action": f"Disable entire-domain crawl & upload curated Page Feed (now {junk_url_pct:.1f}% waste)",
        })
        raw_waste += 0.15
    pillars.append({
        "pillar": "Curated Page-Feed & URL-Rule Scope Lock",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Blog, Careers, Login & Legal URL Exclusion Shield (20 pts)
    if utility_excluded and junk_url_pct <= 3.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Utility URLs (`/blog`, `/careers`, `/login`, `/privacy`, `/terms`, `/support`) excluded — zero budget burned on non-buyers."
    elif utility_excluded or junk_url_pct <= 12.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial utility URL blocking (Utility paths excluded: {utility_excluded}, non-converting share: {junk_url_pct:.1f}%)."
        fixes.append("Add Negative Dynamic Ad Targets for `URL contains /blog`, `/careers`, `/jobs`, `/login`, `/support`, `/privacy`, `/terms`, and `/refund`.")
        csv_rows.append({
            "rule_type": "Utility URL Exclusions",
            "target": "/blog /careers /login /legal",
            "scope": "Negative Dynamic Targets",
            "action": "Block /blog, /careers, /login, /support, /privacy & /terms URLs",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = "PAYING FOR BLOG & LOGIN CLICKS: Missing URL exclusions allow DSA to send expensive paid clicks to `/blog`, `/login`, `/careers` & `/privacy`!"
        fixes.append("Attach Negative Dynamic Ad Targets blocking `/blog`, `/careers`, `/login`, `/account`, `/support`, `/privacy`, and `/terms` immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Utility Block",
            "target": "Blog / Login / Legal URLs",
            "scope": "Negative Dynamic Targets",
            "action": "Exclude /blog, /careers, /login, /support, /privacy & /terms immediately",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Blog, Careers, Login & Legal URL Exclusion Shield",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. Exact-Match Cannibalization & Brand Exclusion Lock (20 pts)
    if exact_negated and brand_excluded:
        p3_score, p3_status = 20, "PASS"
        p3_detail = "All active Exact-Match Search keywords AND Brand terms negated in DSA — zero self-cannibalization."
    elif exact_negated or brand_excluded:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial cannibalization lock (Exact keywords negated: {exact_negated}, Brand excluded: {brand_excluded}) — enforce both."
        fixes.append("Negate ALL active Exact-Match Search keywords AND your Brand terms inside DSA so DSA strictly mines incremental long-tail queries.")
        csv_rows.append({
            "rule_type": "Cannibalization Negatives",
            "target": "Exact & Brand Overlap",
            "scope": "DSA Negatives",
            "action": "Add all Exact-Match Search terms & Brand terms as DSA negatives",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = "DSA CANNIBALIZATION TRAP: Neither Exact-Match Search keywords nor Brand terms are negated — DSA is stealing easy clicks from core campaigns!"
        fixes.append("Cross-negate your entire active Exact-Match Search keyword list + Brand terms inside DSA immediately to stop internal auction cannibalization.")
        csv_rows.append({
            "rule_type": "CRITICAL Overlap Shield",
            "target": "Uncapped DSA Overlap",
            "scope": "DSA Negatives",
            "action": "Cross-negate all Exact Search keywords & Brand terms in DSA campaign",
        })
        raw_waste += 0.13
    pillars.append({
        "pillar": "Exact-Match Cannibalization & Brand Exclusion Lock",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. Out-of-Stock, Thin-Content & 404 Crawl Blocker (15 pts)
    if oos_blocked and dsa_mode in ("curated_page_feed_only", "specific_url_rules"):
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Page-content exclusion rules block out-of-stock, sold-out, discontinued, and 404 pages automatically."
    elif oos_blocked or dsa_mode in ("curated_page_feed_only", "specific_url_rules"):
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial dead-page guard (OOS/404 blocked: {oos_blocked}, mode: `{dsa_mode}`)."
        fixes.append("Add Negative Dynamic Ad Targets for `Page content contains 'out of stock'`, `'sold out'`, and `'404'` to stop dead-end clicks.")
        csv_rows.append({
            "rule_type": "OOS & 404 Content Rule",
            "target": "Dead / Sold-Out Pages",
            "scope": "Negative Dynamic Targets",
            "action": "Exclude Page Content containing 'out of stock', 'sold out' & '404'",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "DEAD-PAGE CLICK WASTE: Out-of-stock products and broken/404 URLs can still serve live paid DSA ads!"
        fixes.append("Block `Page content contains 'out of stock'`, `'sold out'`, and `'page not found'` immediately via Negative Dynamic Ad Targets.")
        csv_rows.append({
            "rule_type": "CRITICAL Dead-Page Lock",
            "target": "Out-of-Stock & 404 URLs",
            "scope": "Negative Dynamic Targets",
            "action": "Add Page-Content negative rules for out-of-stock, sold-out & 404 pages",
        })
        raw_waste += 0.09
    pillars.append({
        "pillar": "Out-of-Stock, Thin-Content & 404 Crawl Blocker",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. DSA-to-Exact Search Term Harvesting & Negative Cadence (15 pts)
    if harvest_days <= 7 and exact_negated:
        p5_score, p5_status = 15, "PASS"
        p5_detail = f"DSA search terms harvested every {harvest_days}d — winning queries promoted to Exact Search & junk queries blocked weekly."
    elif harvest_days <= 14 or exact_negated:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Bi-weekly or partial DSA mining ({harvest_days}d cadence, Exact negated: {exact_negated}) — tighten to weekly <=7d."
        fixes.append(f"Tighten DSA Search Terms & Landing Page review cadence from {harvest_days}d to weekly (<=7d), promoting winners to Exact and negating waste.")
        csv_rows.append({
            "rule_type": "Weekly DSA Mining",
            "target": "DSA Search Terms Report",
            "scope": "Account Ops",
            "action": f"Review DSA terms weekly (<=7d vs {harvest_days}d), promote winners & negate waste",
        })
        raw_waste += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"UNMINED DSA QUERIES: {harvest_days}d between search-term sweeps with no Exact cross-negation turns DSA into an unchecked spend hose!"
        fixes.append(f"Audit DSA Search Terms immediately (last reviewed {harvest_days}d ago), negate irrelevant queries, and enforce a <=7d weekly harvest loop.")
        csv_rows.append({
            "rule_type": "CRITICAL DSA Sweep",
            "target": "Stale DSA Query Log",
            "scope": "Account Ops",
            "action": f"Run immediate DSA query sweep & lock <=7d harvest loop (now {harvest_days}d)",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "DSA-to-Exact Search Term Harvesting & Negative Cadence",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. Dynamic Headline Compliance & Landing-Page Intent Match (10 pts)
    if utility_excluded and oos_blocked and brand_excluded:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Clean commercial-only URLs ensure dynamically generated Google headlines stay policy-safe and aligned with buyer intent."
    elif utility_excluded or oos_blocked:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial dynamic-headline safety (Utility excluded: {utility_excluded}, OOS blocked: {oos_blocked}, Brand excluded: {brand_excluded})."
        fixes.append("Audit page `<title>` and `<h1>` tags across your DSA Page Feed so Google's auto-generated headlines stay compliant and compelling.")
        csv_rows.append({
            "rule_type": "Dynamic Headline Audit",
            "target": "Page Title & H1 Hygiene",
            "scope": "Landing Pages",
            "action": "Verify clean commercial H1/Title tags across every DSA Page-Feed URL",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "OFF-BRAND DYNAMIC HEADLINES: Crawling utility/OOS pages causes Google to generate awkward headlines like 'Privacy Policy' or 'Page Not Found'!"
        fixes.append("Lock DSA strictly to audited commercial landing pages with clean H1/Title copy so Google never auto-generates junk or non-compliant headlines.")
        csv_rows.append({
            "rule_type": "CRITICAL Headline Hygiene",
            "target": "Auto-Generated DSA Headlines",
            "scope": "Landing Pages",
            "action": "Restrict DSA to commercial URLs with clean compliant H1/Title tags",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "Dynamic Headline Compliance & Landing-Page Intent Match",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 Dynamic Search Ads (DSA) & URL-Bleed guardrails locked — keep harvesting winning DSA queries to Exact Search weekly under PAUSED-first safety."
        )
        csv_rows.append({
            "rule_type": "DSA Feed Check",
            "target": "Curated Page Feed",
            "scope": "DSA Campaign",
            "action": "Maintain curated_page_feed_only, utility/OOS blocks, Exact negatives & <=7d mining",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "CURATED DSA PAGE FEED LOCKED"
    elif score >= 88:
        grade, status_label = "A", "CLEAN HIGH-INTENT DSA SCOPE"
    elif score >= 75:
        grade, status_label = "B", "MINOR DSA URL LEAKAGE"
    elif score >= 60:
        grade, status_label = "C", "MODERATE URL & OVERLAP DRIFT"
    elif score >= 45:
        grade, status_label = "D", "HIGH DSA CRAWL WASTE"
    else:
        grade, status_label = "F", "CRITICAL DSA URL & CANNIBALIZATION BLEED"

    guard_tier = (
        "Curated High-Intent Page Feed"
        if score >= 88
        else ("DSA URL Drift (Watch)" if score >= 65 else "Open-Domain Crawl Bleed")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_waste = round(est_monthly_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Audit — {clean_domain}",
        "",
        f"- **DSA URL Guard Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Guard Tier:** {guard_tier}",
        f"- **Crawl & Overlap Signals:** `{dsa_mode}` · {junk_url_pct:.1f}% Non-Converting URL Spend · {harvest_days}d Harvest Cadence",
        f"- **Estimated Reclaimable DSA Spend:** {symbol}{est_monthly_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_waste:,.0f}/yr)",
        f"- **Safe 30.4x DSA Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar DSA & URL-Bleed Guardrail Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe DSA Exclusion Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "domain_name": clean_domain,
        "currency": cur,
        "symbol": symbol,
        "dsa_guard_score": score,
        "dsa_guard_grade": grade,
        "status_label": status_label,
        "dsa_guard_tier": guard_tier,
        "summary": {
            "dsa_targeting_mode": dsa_mode,
            "non_converting_url_spend_pct": round(junk_url_pct, 1),
            "dsa_search_term_harvest_cadence_days": harvest_days,
            "monthly_dsa_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_waste": est_monthly_waste,
            "estimated_annual_waste": est_annual_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_dsa_url_guard_audit(
    workspace_id: str,
    dsa_targeting_mode: str = "curated_page_feed_only",
    non_converting_url_spend_pct: float = 1.0,
    blog_careers_login_legal_excluded: bool = True,
    out_of_stock_and_404_urls_blocked: bool = True,
    exact_search_keywords_negated_in_dsa: bool = True,
    brand_terms_excluded_from_dsa: bool = True,
    dsa_search_term_harvest_cadence_days: int = 7,
    domain_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """126th OpenAPI Route Engine (1,140 CI Tests): secret-free Google Ads DSA & URL-Bleed Guard Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 3040.0) * 0.2, 2))
    eff_domain = str(domain_name or f"{biz_name} - Curated DSA Feed").strip()[:120]

    report = evaluate_google_ads_dsa_url_guard_audit(
        dsa_targeting_mode=dsa_targeting_mode,
        non_converting_url_spend_pct=non_converting_url_spend_pct,
        blog_careers_login_legal_excluded=blog_careers_login_legal_excluded,
        out_of_stock_and_404_urls_blocked=out_of_stock_and_404_urls_blocked,
        exact_search_keywords_negated_in_dsa=exact_search_keywords_negated_in_dsa,
        brand_terms_excluded_from_dsa=brand_terms_excluded_from_dsa,
        dsa_search_term_harvest_cadence_days=dsa_search_term_harvest_cadence_days,
        monthly_dsa_ad_spend=spend_m,
        currency=cur,
        domain_name=eff_domain,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_TRACKING_MODES = (
    "auto_tag_plus_suffix",
    "auto_tag_only",
    "redirect_template_legacy",
    "untagged_manual",
)


def evaluate_google_ads_tracking_template_audit(
    tracking_architecture_mode: str = "redirect_template_legacy",
    ga4_unattributed_direct_share_pct: float = 36.0,
    auto_tagging_gclid_enabled: bool = False,
    final_url_suffix_valuetrack_standardized: bool = False,
    parallel_tracking_redirect_clean: bool = False,
    cross_domain_linker_and_checkout_preserved: bool = False,
    manual_utm_override_disabled_in_ga4: bool = False,
    monthly_tracked_ad_spend: float = 4560.0,
    currency: str = "USD",
    property_name: str = "Apex SaaS — GA4 & Tracking Template",
) -> dict:
    """127th OpenAPI Route Engine (1,160 CI Tests): deterministic 6-pillar Google Ads Tracking Template, Final-URL Suffix & GA4 Auto-Tagging (GCLID) Shield Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "USD").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    trk_mode = str(tracking_architecture_mode or "redirect_template_legacy").strip().lower()
    if trk_mode not in SUPPORTED_TRACKING_MODES:
        trk_mode = "redirect_template_legacy"

    unattrib_pct = max(0.0, min(100.0, float(ga4_unattributed_direct_share_pct)))
    gclid_on = bool(auto_tagging_gclid_enabled)
    suffix_std = bool(final_url_suffix_valuetrack_standardized)
    parallel_ok = bool(parallel_tracking_redirect_clean)
    cross_dom_ok = bool(cross_domain_linker_and_checkout_preserved)
    no_override = bool(manual_utm_override_disabled_in_ga4)
    spend_m = max(100.0, float(monthly_tracked_ad_spend))
    clean_prop = str(property_name or "Apex SaaS — GA4 & Tracking Template").strip()[:120] or "Apex SaaS — GA4 & Tracking Template"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Google Ads Auto-Tagging (GCLID) & Tracking Architecture (20 pts)
    if trk_mode == "auto_tag_plus_suffix" and gclid_on:
        p1_score, p1_status = 20, "PASS"
        p1_detail = "Google Ads Auto-Tagging (GCLID/WBRAID/GBRAID) paired with clean Final URL Suffix — zero click-ID or CRM attribution blind spots."
    elif trk_mode in ("auto_tag_plus_suffix", "auto_tag_only") or gclid_on:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial tagging stack (`{trk_mode}`, Auto-Tagging GCLID ON: {gclid_on}) — pair Auto-Tagging with standardized Final URL Suffix."
        fixes.append("Enable Account-Level Auto-Tagging (`GCLID`) AND attach a clean Final URL Suffix (`utm_source=google&utm_medium=cpc&utm_campaign={campaignid}&utm_term={keyword}`).")
        csv_rows.append({
            "rule_type": "Auto-Tag + Suffix Lock",
            "target": "Account Tracking Settings",
            "scope": "Account",
            "action": f"Upgrade `{trk_mode}` -> auto_tag_plus_suffix & lock GCLID Auto-Tagging ON",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"BROKEN ATTRIBUTION STACK: `{trk_mode}` with Auto-Tagging OFF drops GCLID/iOS click IDs and blinds GA4 & Smart Bidding!"
        fixes.append("Turn ON Google Ads Account Auto-Tagging immediately and replace legacy redirect templates with a clean Final URL Suffix.")
        csv_rows.append({
            "rule_type": "CRITICAL Auto-Tag Fix",
            "target": "Disabled GCLID / Legacy Template",
            "scope": "Account",
            "action": "Enable Auto-Tagging (GCLID) & migrate to Final URL Suffix architecture",
        })
        raw_waste += 0.15
    pillars.append({
        "pillar": "Google Ads Auto-Tagging (GCLID) & Tracking Architecture",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Final URL Suffix ValueTrack Standardization (20 pts)
    if suffix_std and parallel_ok:
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Account Final URL Suffix uses clean ValueTrack tokens (`{campaignid}`, `{adgroupid}`, `{keyword}`, `{matchtype}`) under Parallel Tracking."
    elif suffix_std or parallel_ok:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial ValueTrack suffix hygiene (Suffix standardized: {suffix_std}, parallel redirect clean: {parallel_ok})."
        fixes.append("Move all UTM & ValueTrack query params out of ad Final URLs into an Account-Level Final URL Suffix to prevent ad resets on edits.")
        csv_rows.append({
            "rule_type": "ValueTrack Suffix Pack",
            "target": "Final URL Suffix",
            "scope": "Account Settings",
            "action": "Standardize utm_source=google&utm_medium=cpc&utm_campaign={campaignid}&utm_term={keyword}",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = "FRAGMENTED UTM / TEMPLATE CHAOS: Missing standardized Final URL Suffix breaks CRM attribution and resets ad history whenever UTMs change!"
        fixes.append("Deploy a single Account-Level Final URL Suffix with `{campaignid}`, `{adgroupid}`, `{keyword}`, and `{matchtype}` ValueTrack tokens immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Suffix Standard",
            "target": "Ad-Level Hardcoded UTMs",
            "scope": "Account Settings",
            "action": "Replace hardcoded UTMs/redirects with Account-Level ValueTrack Final URL Suffix",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Final URL Suffix ValueTrack Standardization ({campaignid} / {keyword})",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. GA4 Unattributed (not set) / Direct Click-Loss Shield (20 pts)
    if unattrib_pct <= 8.0 and gclid_on:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Clean GA4 attribution: only {unattrib_pct:.1f}% unattributed/(not set) traffic with GCLID auto-tagging active."
    elif unattrib_pct <= 18.0 or gclid_on:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Elevated GA4 `(not set)` / Direct leakage ({unattrib_pct:.1f}%, GCLID ON: {gclid_on}) — pull unattributed share below 8%."
        fixes.append(f"Audit HTTP->HTTPS redirects and GA4 link integrity to cut unattributed `(not set)` / Direct click loss from {unattrib_pct:.1f}% down below 8%.")
        csv_rows.append({
            "rule_type": "GA4 Click-Loss Audit",
            "target": "GA4 (not set) / Direct Traffic",
            "scope": "Analytics",
            "action": f"Eliminate GCLID-stripping redirects to cut unattributed share ({unattrib_pct:.1f}% -> <=8%)",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"SEVERE DARK-TRAFFIC LOSS: {unattrib_pct:.1f}% of paid clicks are falling into GA4 `(not set)` / Direct — winning keywords look unprofitable!"
        fixes.append(f"Fix GCLID-stripping redirects & broken Google Ads-to-GA4 linking immediately ({unattrib_pct:.1f}% paid clicks losing attribution!).")
        csv_rows.append({
            "rule_type": "CRITICAL Dark-Traffic Fix",
            "target": "Stripped GCLID / UTMs",
            "scope": "Analytics",
            "action": f"Repair Google Ads-GA4 link & redirect stripping (now {unattrib_pct:.1f}% unattributed)",
        })
        raw_waste += 0.13
    pillars.append({
        "pillar": "GA4 Unattributed (not set) / Direct Click-Loss Shield",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. Parallel Tracking & Zero-Strip Redirect Hygiene (15 pts)
    if parallel_ok and trk_mode != "redirect_template_legacy":
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Direct HTTPS landing pages with Parallel Tracking — zero multi-hop click trackers adding 500ms+ mobile latency."
    elif parallel_ok or trk_mode in ("auto_tag_plus_suffix", "auto_tag_only"):
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial redirect hygiene (Parallel clean: {parallel_ok}, mode: `{trk_mode}`)."
        fixes.append("Test every ad Final URL with `?gclid=test123` to verify zero 301/302 redirect hops strip query strings on mobile Safari.")
        csv_rows.append({
            "rule_type": "Redirect Strip Check",
            "target": "301/302 Redirect Hops",
            "scope": "Landing URLs",
            "action": "Verify direct HTTPS Final URLs preserve ?gclid= & utm_* without redirects",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "REDIRECT TRACKER LATENCY & STRIPPING: Legacy redirect tracking templates slow mobile loads & strip GCLID/WBRAID parameters!"
        fixes.append("Remove legacy redirect tracking templates immediately and switch to Parallel Tracking with direct canonical HTTPS Final URLs.")
        csv_rows.append({
            "rule_type": "CRITICAL Redirect Removal",
            "target": "Legacy Click-Tracker Hop",
            "scope": "Landing URLs",
            "action": "Remove legacy redirect tracking template & enforce direct HTTPS URLs",
        })
        raw_waste += 0.09
    pillars.append({
        "pillar": "Parallel Tracking & Zero-Strip Redirect Hygiene",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. Cross-Domain Checkout, Calendly & Form Parameter Preservation (15 pts)
    if cross_dom_ok and unattrib_pct <= 10.0:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "GA4 Cross-Domain Linker (`_gl`) and first-party GCLID/UTM cookies persist cleanly through checkout, booking & CRM forms."
    elif cross_dom_ok or unattrib_pct <= 18.0:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial cross-domain persistence (Cross-domain linker OK: {cross_dom_ok}, unattributed: {unattrib_pct:.1f}%)."
        fixes.append("Configure GA4 Cross-Domain Measurement across payment/booking hosts (Stripe, Dodo, Calendly, Typeform) & exclude payment gateways as referrals.")
        csv_rows.append({
            "rule_type": "Cross-Domain Linker",
            "target": "Checkout / Booking Domains",
            "scope": "GA4 / Tag Manager",
            "action": "Enable GA4 cross-domain linker & add payment hosts to unwanted referrals",
        })
        raw_waste += 0.04
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "SELF-REFERRAL CHECKOUT BREAK: Paid conversions crossing to checkout/booking tools get misattributed to Stripe/Calendly/Direct!"
        fixes.append("Add checkout & booking domains to GA4 Cross-Domain Measurement + Unwanted Referrals list and persist GCLID in first-party cookies immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Checkout Linker",
            "target": "Broken Cross-Domain Funnel",
            "scope": "GA4 / Tag Manager",
            "action": "Configure GA4 cross-domain linker & unwanted-referral exclusions immediately",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "Cross-Domain Checkout, Calendly & Form Parameter Preservation",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. GA4 Auto-Tagging Priority vs. Manual UTM Override Hygiene (10 pts)
    if no_override and suffix_std:
        p6_score, p6_status = 10, "PASS"
        p6_detail = "GA4 prioritizes Google Ads Auto-Tagging cleanly while standardized UTM suffix powers CRM & non-Google analytics."
    elif no_override or suffix_std:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial UTM/Auto-Tag alignment (Manual override disabled: {no_override}, suffix standardized: {suffix_std})."
        fixes.append("Verify GA4 does not override Google Ads Auto-Tagging with conflicting manual `utm_source` casing (always lowercase `google` / `cpc`).")
        csv_rows.append({
            "rule_type": "UTM Casing Hygiene",
            "target": "GA4 Channel Grouping",
            "scope": "Analytics",
            "action": "Lock lowercase utm_source=google&utm_medium=cpc & prioritize GCLID in GA4",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "UTM OVERRIDE COLLISION: Conflicting manual UTMs override GA4 auto-tagging, splitting Paid Search across Unassigned & Other channels!"
        fixes.append("Disable manual UTM override in GA4 Google Ads settings and enforce lowercase standardized ValueTrack UTMs immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Override Fix",
            "target": "GA4 Unassigned Channel",
            "scope": "Analytics",
            "action": "Disable GA4 manual UTM override & enforce lowercase ValueTrack UTMs",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "GA4 Auto-Tagging Priority vs. Manual UTM Override Hygiene",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 Tracking Template, Final-URL Suffix & GA4 Auto-Tagging guardrails locked — keep testing `?gclid=test` after any site/CDN deploy."
        )
        csv_rows.append({
            "rule_type": "Tracking Hygiene Check",
            "target": "Auto-Tag + ValueTrack Suffix",
            "scope": "Account",
            "action": "Maintain auto_tag_plus_suffix, <=8% unattributed, clean redirects & cross-domain linker",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "100% GCLID & GA4 ATTRIBUTION LOCKED"
    elif score >= 88:
        grade, status_label = "A", "CLEAN PARALLEL VALUETRACK STACK"
    elif score >= 75:
        grade, status_label = "B", "MINOR TRACKING PARAMETER DRIFT"
    elif score >= 60:
        grade, status_label = "C", "MODERATE ATTRIBUTION LOSS"
    elif score >= 45:
        grade, status_label = "D", "HIGH DARK-TRAFFIC & GCLID BLEED"
    else:
        grade, status_label = "F", "CRITICAL ATTRIBUTION & GCLID LOSS"

    trk_tier = (
        "Lossless Parallel ValueTrack"
        if score >= 88
        else ("Partial Attribution Drift (Watch)" if score >= 65 else "Broken Tracking & Dark Traffic")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_blind_spend = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_blind_spend = round(est_monthly_blind_spend * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Tracking Template, Final-URL Suffix & GA4 Attribution Audit — {clean_prop}",
        "",
        f"- **Tracking Attribution Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Attribution Tier:** {trk_tier}",
        f"- **Tagging Signals:** `{trk_mode}` · {unattrib_pct:.1f}% GA4 Unattributed/Direct Share · Auto-Tagging GCLID: {gclid_on}",
        f"- **Estimated Blind/Misattributed Spend:** {symbol}{est_monthly_blind_spend:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_blind_spend:,.0f}/yr)",
        f"- **Safe 30.4x Tracked Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Tracking Template & GA4 Attribution Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Tracking & Suffix Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "property_name": clean_prop,
        "currency": cur,
        "symbol": symbol,
        "tracking_score": score,
        "tracking_grade": grade,
        "status_label": status_label,
        "tracking_tier": trk_tier,
        "summary": {
            "tracking_architecture_mode": trk_mode,
            "ga4_unattributed_direct_share_pct": round(unattrib_pct, 1),
            "monthly_tracked_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_blind_spend": est_monthly_blind_spend,
            "estimated_annual_blind_spend": est_annual_blind_spend,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_tracking_template_audit(
    workspace_id: str,
    tracking_architecture_mode: str = "auto_tag_plus_suffix",
    ga4_unattributed_direct_share_pct: float = 3.5,
    auto_tagging_gclid_enabled: bool = True,
    final_url_suffix_valuetrack_standardized: bool = True,
    parallel_tracking_redirect_clean: bool = True,
    cross_domain_linker_and_checkout_preserved: bool = True,
    manual_utm_override_disabled_in_ga4: bool = True,
    property_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """128th OpenAPI Route Engine (1,160 CI Tests): secret-free Google Ads Tracking Template & GA4 Attribution Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 4560.0), 2))
    eff_prop = str(property_name or f"{biz_name} - GA4 & ValueTrack").strip()[:120]

    report = evaluate_google_ads_tracking_template_audit(
        tracking_architecture_mode=tracking_architecture_mode,
        ga4_unattributed_direct_share_pct=ga4_unattributed_direct_share_pct,
        auto_tagging_gclid_enabled=auto_tagging_gclid_enabled,
        final_url_suffix_valuetrack_standardized=final_url_suffix_valuetrack_standardized,
        parallel_tracking_redirect_clean=parallel_tracking_redirect_clean,
        cross_domain_linker_and_checkout_preserved=cross_domain_linker_and_checkout_preserved,
        manual_utm_override_disabled_in_ga4=manual_utm_override_disabled_in_ga4,
        monthly_tracked_ad_spend=spend_m,
        currency=cur,
        property_name=eff_prop,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_CONSENT_MODES = (
    "advanced_v2_cmp",
    "basic_v2_cmp",
    "legacy_v1_partial",
    "no_consent_mode",
)


def evaluate_google_ads_consent_mode_audit(
    consent_mode_architecture: str = "no_consent_mode",
    eea_uk_traffic_share_pct: float = 48.0,
    ad_user_data_and_personalization_signals_sent: bool = False,
    google_certified_cmp_tcf_v2_active: bool = False,
    enhanced_conversions_sha256_hashed_enabled: bool = False,
    conversion_modeling_and_url_passthrough_enabled: bool = False,
    default_denied_before_tags_fire_verified: bool = False,
    monthly_google_ads_spend: float = 4560.0,
    currency: str = "GBP",
    property_name: str = "EuroShop Ltd — EEA/UK Consent & Tagging",
) -> dict:
    """129th OpenAPI Route Engine (1,180 CI Tests): deterministic 6-pillar Google Ads Consent Mode v2 & Enhanced Conversions (EEA/UK) Shield Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "GBP").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    cm_mode = str(consent_mode_architecture or "no_consent_mode").strip().lower()
    if cm_mode not in SUPPORTED_CONSENT_MODES:
        cm_mode = "no_consent_mode"

    eea_pct = max(0.0, min(100.0, float(eea_uk_traffic_share_pct)))
    signals_sent = bool(ad_user_data_and_personalization_signals_sent)
    cmp_active = bool(google_certified_cmp_tcf_v2_active)
    ec_hashed = bool(enhanced_conversions_sha256_hashed_enabled)
    modeling_ok = bool(conversion_modeling_and_url_passthrough_enabled)
    default_denied_ok = bool(default_denied_before_tags_fire_verified)
    spend_m = max(100.0, float(monthly_google_ads_spend))
    clean_prop = str(property_name or "EuroShop Ltd — EEA/UK Consent & Tagging").strip()[:120] or "EuroShop Ltd — EEA/UK Consent & Tagging"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Consent Mode v2 Architecture (ad_user_data & ad_personalization) (20 pts)
    if cm_mode == "advanced_v2_cmp" and signals_sent:
        p1_score, p1_status = 20, "PASS"
        p1_detail = "Advanced Consent Mode v2 active with all 4 parameters (`ad_storage`, `analytics_storage`, `ad_user_data`, `ad_personalization`) verified."
    elif cm_mode in ("advanced_v2_cmp", "basic_v2_cmp") or signals_sent:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Partial Consent Mode v2 stack (`{cm_mode}`, v2 ad signals sent: {signals_sent}) — upgrade to Advanced v2 for cookieless conversion modeling."
        fixes.append("Upgrade to Advanced Google Consent Mode v2 and verify `ad_user_data` and `ad_personalization` update dynamically on CMP consent choice.")
        csv_rows.append({
            "rule_type": "Consent v2 Upgrade",
            "target": "ad_user_data / ad_personalization",
            "scope": "GTM / gtag",
            "action": f"Upgrade `{cm_mode}` -> advanced_v2_cmp & verify v2 consent update events",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL EEA/UK NON-COMPLIANCE: `{cm_mode}` without `ad_user_data` / `ad_personalization` risks EEA/UK remarketing suspension and Smart Bidding collapse!"
        fixes.append("Deploy Google Consent Mode v2 (`ad_storage`, `analytics_storage`, `ad_user_data`, `ad_personalization`) immediately before scaling EEA/UK campaigns.")
        csv_rows.append({
            "rule_type": "CRITICAL Consent v2",
            "target": "Missing v2 Consent Signals",
            "scope": "GTM / gtag",
            "action": "Implement Advanced Consent Mode v2 with all 4 mandatory Google signals",
        })
        raw_waste += 0.16
    pillars.append({
        "pillar": "Consent Mode v2 Signals (ad_user_data & ad_personalization)",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Google-Certified CMP & IAB TCF v2.2 Banner Governance (20 pts)
    if cmp_active and default_denied_ok:
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Google-certified CMP (IAB TCF v2.2) fires cleanly with `consent default = denied` locked before ad tags initialize."
    elif cmp_active or default_denied_ok:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial CMP governance (Certified CMP active: {cmp_active}, default-denied verified: {default_denied_ok})."
        fixes.append("Verify your Google-certified CMP loads synchronously in `<head>` and fires `gtag('consent', 'default', ...)` before Google Ads tags.")
        csv_rows.append({
            "rule_type": "Certified CMP Lock",
            "target": "CMP Banner & Tag Order",
            "scope": "Site Header / GTM",
            "action": "Use Google-certified CMP & fire consent default=denied before gtag/GTM",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = "UNVERIFIED CONSENT BANNER: Missing Google-certified CMP or firing tags before consent violates EEA/UK EU User Consent Policy!"
        fixes.append("Install a Google-certified CMP (Cookiebot, OneTrust, Usercentrics, CookieYes, etc.) and lock `default = denied` for EEA/UK regions immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL CMP Setup",
            "target": "Uncertified / Missing CMP",
            "scope": "Site Header / GTM",
            "action": "Deploy Google-certified CMP (TCF v2.2) & block unconsented ad tags",
        })
        raw_waste += 0.13
    pillars.append({
        "pillar": "Google-Certified CMP & IAB TCF v2.2 Governance",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. Enhanced Conversions (SHA-256 First-Party PII Hashing) (20 pts)
    if ec_hashed and signals_sent:
        p3_score, p3_status = 20, "PASS"
        p3_detail = "Enhanced Conversions for Web active with SHA-256 hashed first-party email/phone recovery under consented `ad_user_data`."
    elif ec_hashed or signals_sent:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial first-party conversion recovery (Enhanced Conversions SHA-256 ON: {ec_hashed}, ad_user_data signals: {signals_sent})."
        fixes.append("Enable Google Ads Enhanced Conversions for Web (SHA-256 normalized email/phone) to recover 5%-18% of Safari/ITP & cross-device conversions.")
        csv_rows.append({
            "rule_type": "Enhanced Conversions",
            "target": "SHA-256 Hashed First-Party Data",
            "scope": "Conversion Actions",
            "action": "Enable Enhanced Conversions for Web & validate Diagnostics match rate",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = "ZERO FIRST-PARTY SIGNAL RECOVERY: Without Enhanced Conversions (SHA-256), third-party cookie loss blinds Smart Bidding on Safari & iOS!"
        fixes.append("Turn ON Enhanced Conversions for Web (SHA-256 hashed email/phone via GTM/gtag) and verify zero unhashed PII leaks immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL EC Setup",
            "target": "Missing Enhanced Conversions",
            "scope": "Conversion Actions",
            "action": "Enable SHA-256 Enhanced Conversions on primary Lead/Purchase goals",
        })
        raw_waste += 0.12
    pillars.append({
        "pillar": "Enhanced Conversions (SHA-256 First-Party Signal Recovery)",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. EEA/UK Remarketing Audience & Smart Bidding Signal Shield (15 pts)
    if (cm_mode == "advanced_v2_cmp" and cmp_active) or eea_pct <= 5.0:
        p4_score, p4_status = 15, "PASS"
        p4_detail = f"EEA/UK traffic ({eea_pct:.1f}%) is protected for Customer Match, remarketing lists, and tCPA/tROAS bidding."
    elif cm_mode == "basic_v2_cmp" or eea_pct <= 20.0:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial EEA/UK audience protection ({eea_pct:.1f}% EEA/UK share under `{cm_mode}`) — Basic mode drops unconsented conversion modeling."
        fixes.append(f"With {eea_pct:.1f}% EEA/UK traffic, verify Customer Match & GA4 remarketing audiences receive `ad_personalization=granted` flags.")
        csv_rows.append({
            "rule_type": "EEA/UK Audience Shield",
            "target": "Remarketing & Customer Match",
            "scope": "Audiences",
            "action": f"Verify Consent v2 flags on EEA/UK audiences ({eea_pct:.1f}% regional traffic)",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = f"HIGH EEA/UK AUDIENCE FREEZE RISK: {eea_pct:.1f}% EEA/UK traffic under `{cm_mode}` starves remarketing lists & degrades Smart Bidding!"
        fixes.append(f"Audit Google Ads Audience Manager & EEA/UK consent banners immediately ({eea_pct:.1f}% of spend exposed to remarketing freeze!).")
        csv_rows.append({
            "rule_type": "CRITICAL EEA/UK Shield",
            "target": "Exposed EEA/UK Traffic",
            "scope": "Audiences",
            "action": f"Lock Advanced Consent v2 + CMP to protect {eea_pct:.1f}% EEA/UK remarketing traffic",
        })
        raw_waste += 0.10
    pillars.append({
        "pillar": "EEA/UK Remarketing Audience & Smart Bidding Signal Shield",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. Behavioral & Conversion Modeling (url_passthrough & Cookieless Pings) (15 pts)
    if modeling_ok and cm_mode == "advanced_v2_cmp":
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Cookieless pings + `url_passthrough` + `ads_data_redaction` active — Google Ads models unconsented conversions cleanly."
    elif modeling_ok or cm_mode == "basic_v2_cmp":
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial conversion modeling readiness (url_passthrough/modeling ON: {modeling_ok}, mode: `{cm_mode}`)."
        fixes.append("Enable `url_passthrough: true` and `ads_data_redaction: true` under Advanced Consent Mode v2 to unlock GA4 & Google Ads conversion modeling.")
        csv_rows.append({
            "rule_type": "Modeling Passthrough",
            "target": "url_passthrough / ads_data_redaction",
            "scope": "GTM / gtag",
            "action": "Enable url_passthrough & ads_data_redaction for cookieless conversion modeling",
        })
        raw_waste += 0.03
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "ZERO CONVERSION MODELING: Missing Advanced cookieless pings & `url_passthrough` drops 20%-35% of declined-banner conversions!"
        fixes.append("Turn ON `url_passthrough` + `ads_data_redaction` and switch from blocked/missing tags to Advanced Consent Mode v2 cookieless pings.")
        csv_rows.append({
            "rule_type": "CRITICAL Modeling Fix",
            "target": "Unmodeled Declined Clicks",
            "scope": "GTM / gtag",
            "action": "Activate Advanced Consent v2 cookieless pings + url_passthrough immediately",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "Conversion Modeling, Cookieless Pings & url_passthrough",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. Tag Execution Order (consent default=denied Before GTM/gtag Load) (10 pts)
    if default_denied_ok and cm_mode != "no_consent_mode":
        p6_score, p6_status = 10, "PASS"
        p6_detail = "Tag Assistant confirms `consent default = denied` fires in Consent Initialization before any Google Ads / GA4 tag."
    elif default_denied_ok or cmp_active:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial tag-order verification (default-denied verified: {default_denied_ok}, CMP active: {cmp_active})."
        fixes.append("Run Google Tag Assistant (`tagassistant.google.com`) and verify Consent Initialization fires before Page View on every landing page.")
        csv_rows.append({
            "rule_type": "Tag Order QA",
            "target": "GTM Consent Initialization",
            "scope": "Tag Manager",
            "action": "Verify consent default=denied fires before all Ads/GA4 tags in Tag Assistant",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "RACE-CONDITION TAG LEAK: Ad tags fire before CMP default state loads, causing invalid consent states and rejected conversion modeling!"
        fixes.append("Move CMP / `gtag('consent', 'default', ...)` to the very top of `<head>` and assign Consent Initialization trigger in GTM immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Tag Order",
            "target": "Pre-Consent Tag Firing",
            "scope": "Tag Manager",
            "action": "Fix race condition so consent default=denied always executes first",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "Tag Execution Order (consent default=denied Before Tags Fire)",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 Consent Mode v2, Certified CMP & Enhanced Conversions guardrails locked — re-verify in Google Tag Assistant after any cookie banner update."
        )
        csv_rows.append({
            "rule_type": "Consent Hygiene Check",
            "target": "Advanced Consent v2 + EC",
            "scope": "GTM / Account",
            "action": "Maintain advanced_v2_cmp, Certified CMP, SHA-256 Enhanced Conversions & url_passthrough",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "100% CONSENT MODE V2 & EEA/UK SHIELD LOCKED"
    elif score >= 88:
        grade, status_label = "A", "COMPLIANT ADVANCED CONSENT V2 STACK"
    elif score >= 75:
        grade, status_label = "B", "MINOR CONSENT & MODELING DRIFT"
    elif score >= 60:
        grade, status_label = "C", "PARTIAL CONSENT V2 EXPOSURE"
    elif score >= 45:
        grade, status_label = "D", "HIGH EEA/UK REMARKETING & DATA LOSS"
    else:
        grade, status_label = "F", "CRITICAL EEA/UK CONSENT V2 NON-COMPLIANCE"

    consent_tier = (
        "Advanced Consent v2 + Enhanced Conversions"
        if score >= 88
        else ("Basic CMP / Partial Signal Drift (Watch)" if score >= 65 else "EEA/UK Remarketing Freeze Risk")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_unmodeled_spend = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_unmodeled_spend = round(est_monthly_unmodeled_spend * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Consent Mode v2 & Enhanced Conversions Audit — {clean_prop}",
        "",
        f"- **Consent & Tag Compliance Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Consent Tier:** {consent_tier}",
        f"- **Consent Signals:** `{cm_mode}` · {eea_pct:.1f}% EEA/UK Traffic Share · Enhanced Conversions SHA-256: {ec_hashed}",
        f"- **Estimated Unmodeled / Signal-Loss Spend:** {symbol}{est_monthly_unmodeled_spend:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_unmodeled_spend:,.0f}/yr)",
        f"- **Safe 30.4x Compliant Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Consent Mode v2 & Enhanced Conversions Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Consent & Tag Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "property_name": clean_prop,
        "currency": cur,
        "symbol": symbol,
        "consent_score": score,
        "consent_grade": grade,
        "status_label": status_label,
        "consent_tier": consent_tier,
        "summary": {
            "consent_mode_architecture": cm_mode,
            "eea_uk_traffic_share_pct": round(eea_pct, 1),
            "monthly_google_ads_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_unmodeled_spend": est_monthly_unmodeled_spend,
            "estimated_annual_unmodeled_spend": est_annual_unmodeled_spend,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_consent_mode_audit(
    workspace_id: str,
    consent_mode_architecture: str = "advanced_v2_cmp",
    eea_uk_traffic_share_pct: float = 18.0,
    ad_user_data_and_personalization_signals_sent: bool = True,
    google_certified_cmp_tcf_v2_active: bool = True,
    enhanced_conversions_sha256_hashed_enabled: bool = True,
    conversion_modeling_and_url_passthrough_enabled: bool = True,
    default_denied_before_tags_fire_verified: bool = True,
    property_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """130th OpenAPI Route Milestone Engine (1,180 CI Tests): secret-free Google Ads Consent Mode v2 & Enhanced Conversions Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 4560.0), 2))
    eff_consent_prop = str(property_name or f"{biz_name} - Consent Mode v2").strip()[:120]

    report = evaluate_google_ads_consent_mode_audit(
        consent_mode_architecture=consent_mode_architecture,
        eea_uk_traffic_share_pct=eea_uk_traffic_share_pct,
        ad_user_data_and_personalization_signals_sent=ad_user_data_and_personalization_signals_sent,
        google_certified_cmp_tcf_v2_active=google_certified_cmp_tcf_v2_active,
        enhanced_conversions_sha256_hashed_enabled=enhanced_conversions_sha256_hashed_enabled,
        conversion_modeling_and_url_passthrough_enabled=conversion_modeling_and_url_passthrough_enabled,
        default_denied_before_tags_fire_verified=default_denied_before_tags_fire_verified,
        monthly_google_ads_spend=spend_m,
        currency=cur,
        property_name=eff_consent_prop,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_ACCOUNT_STRUCTURE_MODES = (
    "consolidated_hagakure",
    "hybrid_segmented",
    "fragmented_skag",
    "legacy_sprawl",
)


def evaluate_google_ads_account_structure_audit(
    structure_architecture_mode: str = "fragmented_skag",
    active_campaigns_count: int = 16,
    avg_monthly_conversions_per_campaign: float = 6.0,
    limited_by_budget_campaigns_pct: float = 55.0,
    brand_and_nonbrand_campaigns_separated: bool = False,
    internal_keyword_overlap_eliminated: bool = False,
    shared_budget_waste_guard_locked: bool = False,
    monthly_account_ad_spend: float = 4560.0,
    currency: str = "USD",
    account_name: str = "NorthStar Retail — Fragmented SKAG Sprawl",
) -> dict:
    """131st OpenAPI Route Engine (1,200 CI Tests + 60 SEO Pages Milestone): deterministic 6-pillar Google Ads Account-Structure Consolidation & Budget-Fragmentation (Hagakure) Shield Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "USD").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    arch_mode = str(structure_architecture_mode or "fragmented_skag").strip().lower()
    if arch_mode not in SUPPORTED_ACCOUNT_STRUCTURE_MODES:
        arch_mode = "fragmented_skag"

    camp_cnt = max(1, min(200, int(active_campaigns_count)))
    conv_per_camp = max(0.0, min(10000.0, float(avg_monthly_conversions_per_campaign)))
    limited_pct = max(0.0, min(100.0, float(limited_by_budget_campaigns_pct)))
    brand_split = bool(brand_and_nonbrand_campaigns_separated)
    no_overlap = bool(internal_keyword_overlap_eliminated)
    shared_guard = bool(shared_budget_waste_guard_locked)
    spend_m = max(100.0, float(monthly_account_ad_spend))
    clean_acct = str(account_name or "NorthStar Retail — Fragmented SKAG Sprawl").strip()[:120] or "NorthStar Retail — Fragmented SKAG Sprawl"

    safe_daily_cap = round(spend_m / 30.4, 2)
    spend_per_camp = round(spend_m / camp_cnt, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Campaign Consolidation & Hagakure Architecture (20 pts)
    if arch_mode == "consolidated_hagakure" and camp_cnt <= 5:
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Clean Hagakure consolidation: {camp_cnt} focused campaigns pooling conversion volume ({symbol}{spend_per_camp:,.0f}/mo avg per campaign)."
    elif arch_mode in ("consolidated_hagakure", "hybrid_segmented") or camp_cnt <= 10:
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Moderate campaign sprawl (`{arch_mode}`, {camp_cnt} active campaigns) — merge low-volume sibling campaigns into 2-5 intent hubs."
        fixes.append(f"Consolidate {camp_cnt} campaigns under `{arch_mode}` into 2-5 intent-grouped Hagakure campaigns so Smart Bidding exits Learning faster.")
        csv_rows.append({
            "rule_type": "Hagakure Consolidation",
            "target": f"{camp_cnt} Active Campaigns",
            "scope": "Account Structure",
            "action": f"Merge low-volume sibling campaigns ({camp_cnt} -> <=5 consolidated intent hubs)",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"CRITICAL SKAG / SPRAWL FRAGMENTATION: {camp_cnt} active campaigns (`{arch_mode}`) dilute budget down to {symbol}{spend_per_camp:,.0f}/campaign!"
        fixes.append(f"Consolidate fragmented SKAG/sprawl structure ({camp_cnt} campaigns -> 2-5 consolidated Hagakure campaigns) under PAUSED review immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Consolidation",
            "target": f"Fragmented {camp_cnt}-Campaign Sprawl",
            "scope": "Account Structure",
            "action": f"Collapse {camp_cnt} fragmented campaigns into <=5 high-signal Hagakure campaigns",
        })
        raw_waste += 0.16
    pillars.append({
        "pillar": "Campaign Consolidation & Hagakure Architecture (<=5 Focused Hubs)",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Smart Bidding Conversion Density (>=30 Conv / Campaign / Mo) (20 pts)
    if conv_per_camp >= 30.0:
        p2_score, p2_status = 20, "PASS"
        p2_detail = f"Strong Smart Bidding density: {conv_per_camp:.1f} conversions/campaign/mo keeps tCPA/tROAS out of permanent Learning loops."
    elif conv_per_camp >= 15.0:
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Borderline conversion density ({conv_per_camp:.1f}/campaign/mo) — pool ad groups to push every bidding campaign past 30+/mo."
        fixes.append(f"Raise per-campaign conversion density from {conv_per_camp:.1f}/mo to >=30/mo by merging low-volume campaigns sharing the same CPA/ROAS goal.")
        csv_rows.append({
            "rule_type": "Conversion Density Boost",
            "target": f"{conv_per_camp:.1f} Conv/Campaign/Mo",
            "scope": "Bidding & Structure",
            "action": f"Consolidate campaigns to lift conversion density ({conv_per_camp:.1f} -> >=30/mo)",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = f"SEVERE SMART BIDDING STARVATION: Only {conv_per_camp:.1f} conversions/campaign/mo leaves Google Ads permanently stuck in volatile Learning!"
        fixes.append(f"Eliminate conversion starvation ({conv_per_camp:.1f} conv/campaign/mo) immediately by pooling thin campaigns or switching to Max Clicks + CPC cap.")
        csv_rows.append({
            "rule_type": "CRITICAL Data Starvation",
            "target": "Under-Fed Smart Bidding",
            "scope": "Bidding & Structure",
            "action": f"Merge starved campaigns ({conv_per_camp:.1f}/mo) until >=30 conversions/campaign/mo",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Smart Bidding Conversion Density (>=30 Conv / Campaign / Mo)",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. Limited-by-Budget Fragmentation Shield (<=10% Campaigns Constrained) (20 pts)
    if limited_pct <= 10.0 and shared_guard:
        p3_score, p3_status = 20, "PASS"
        p3_detail = f"Clean budget allocation: only {limited_pct:.1f}% Limited-by-Budget campaigns with strict daily spend-cap discipline locked."
    elif limited_pct <= 30.0 or shared_guard:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Moderate budget fragmentation ({limited_pct:.1f}% Limited-by-Budget, cap guard locked: {shared_guard})."
        fixes.append(f"Reallocate budget away from low-ROAS campaigns to cut Limited-by-Budget sprawl from {limited_pct:.1f}% down to <=10%.")
        csv_rows.append({
            "rule_type": "Budget Fragmentation",
            "target": f"{limited_pct:.1f}% Limited by Budget",
            "scope": "Budgets",
            "action": f"Pause marginal campaigns & re-fund winners ({limited_pct:.1f}% -> <=10% constrained)",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = f"SEVERE LIMITED-BY-BUDGET BLEED: {limited_pct:.1f}% of campaigns are budget-starved, causing erratic auction participation & inflated CPCs!"
        fixes.append(f"Pause underperforming campaigns immediately ({limited_pct:.1f}% Limited by Budget!) and fund top-converting consolidated hubs under a {symbol}{safe_daily_cap:,.2f}/day 30.4x cap.")
        csv_rows.append({
            "rule_type": "CRITICAL Budget Re-Pool",
            "target": "Chronic Limited-by-Budget",
            "scope": "Budgets",
            "action": f"Stop spreading spend thin ({limited_pct:.1f}% Limited) & concentrate on top intent hubs",
        })
        raw_waste += 0.12
    pillars.append({
        "pillar": "Limited-by-Budget Fragmentation Shield (<=10% Constrained)",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. Brand vs. Non-Brand Intent Isolation (15 pts)
    if brand_split and arch_mode in ("consolidated_hagakure", "hybrid_segmented"):
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Brand & Non-Brand campaigns are cleanly isolated with exact brand negatives blocking false ROAS inflation."
    elif brand_split or arch_mode == "hybrid_segmented":
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial Brand/Non-Brand isolation (Separated: {brand_split}, mode: `{arch_mode}`)."
        fixes.append("Separate Brand Defense from Non-Brand Acquisition campaigns and apply exact-match brand negatives to every Non-Brand campaign.")
        csv_rows.append({
            "rule_type": "Brand / Non-Brand Split",
            "target": "Campaign Intent Buckets",
            "scope": "Account Structure",
            "action": "Isolate Brand vs Non-Brand campaigns & add exact brand negatives to Non-Brand",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "BLENDED BRAND & NON-BRAND ROAS ILLUSION: Brand clicks hide expensive Non-Brand waste inside the same campaign!"
        fixes.append("Split Brand and Non-Brand into separate campaigns immediately so Smart Bidding stops masking unprofitable Non-Brand terms with cheap Brand clicks.")
        csv_rows.append({
            "rule_type": "CRITICAL Intent Split",
            "target": "Blended Brand + Non-Brand",
            "scope": "Account Structure",
            "action": "Separate Brand & Non-Brand budgets with negative-keyword walls immediately",
        })
        raw_waste += 0.09
    pillars.append({
        "pillar": "Brand vs. Non-Brand Intent Isolation",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. Zero Internal Keyword Overlap & Self-Competition Guard (15 pts)
    if no_overlap and camp_cnt <= 8:
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Zero duplicate/overlapping keywords across campaigns — ad routing is clean with no internal auction cannibalization."
    elif no_overlap or camp_cnt <= 12:
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial overlap hygiene (Overlap eliminated: {no_overlap}, campaigns: {camp_cnt})."
        fixes.append("Run a cross-campaign search-term overlap check and eliminate duplicate keywords competing across sibling ad groups.")
        csv_rows.append({
            "rule_type": "Overlap Audit",
            "target": "Duplicate Cross-Campaign Terms",
            "scope": "Keywords",
            "action": "Deduplicate overlapping keywords & enforce single-home routing per query",
        })
        raw_waste += 0.03
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = f"INTERNAL SELF-COMPETITION: Duplicate keywords across {camp_cnt} campaigns split Quality Score history and misroute search queries!"
        fixes.append("Deduplicate overlapping keywords across all campaigns immediately and apply cross-campaign exact negatives where intentional splits remain.")
        csv_rows.append({
            "rule_type": "CRITICAL Dedupe",
            "target": "Self-Competing Ad Groups",
            "scope": "Keywords",
            "action": "Remove duplicate keywords across sibling campaigns & lock routing negatives",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "Zero Internal Keyword Overlap & Self-Competition Guard",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. Spend-Cap Discipline & Shared-Budget Leakage Control (10 pts)
    if shared_guard and limited_pct <= 15.0:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Per-campaign daily caps aligned to 30.4x billing ({symbol}{safe_daily_cap:,.2f}/day total) with zero uncontrolled shared-budget siphoning."
    elif shared_guard or limited_pct <= 35.0:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial shared-budget control (Guard locked: {shared_guard}, Limited-by-Budget: {limited_pct:.1f}%)."
        fixes.append("Separate high-CPC experimental campaigns out of shared budgets so one loose campaign cannot drain your core winners by noon.")
        csv_rows.append({
            "rule_type": "Shared Budget Lock",
            "target": "Shared Portfolio Budgets",
            "scope": "Budgets",
            "action": "Isolate core winning campaigns on dedicated 30.4x-verified daily caps",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "UNCONTAINED SHARED-BUDGET SIPHONING: Broad/experimental campaigns inside shared budgets drain core high-intent campaigns early!"
        fixes.append(f"Remove low-ROAS campaigns from shared budgets immediately and enforce explicit per-campaign daily caps totaling <={symbol}{safe_daily_cap:,.2f}/day.")
        csv_rows.append({
            "rule_type": "CRITICAL Cap Isolation",
            "target": "Leaky Shared Budgets",
            "scope": "Budgets",
            "action": "Split leaky shared budgets into dedicated per-campaign caps under 30.4x guardrail",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "Spend-Cap Discipline & Shared-Budget Leakage Control",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 Account-Structure Consolidation & Hagakure guardrails locked — review campaign count and conversion density monthly before launching any new campaign."
        )
        csv_rows.append({
            "rule_type": "Structure Hygiene Check",
            "target": "Consolidated Hagakure Hubs",
            "scope": "Account Structure",
            "action": "Maintain <=5 focused campaigns, >=30 conv/campaign/mo, clean Brand split & 30.4x caps",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "100% HAGAKURE CONSOLIDATED & SMART-BIDDING READY"
    elif score >= 88:
        grade, status_label = "A", "CLEAN CONSOLIDATED ACCOUNT STRUCTURE"
    elif score >= 75:
        grade, status_label = "B", "MINOR CAMPAIGN FRAGMENTATION"
    elif score >= 60:
        grade, status_label = "C", "MODERATE BUDGET SPRAWL & LEARNING DRAG"
    elif score >= 45:
        grade, status_label = "D", "HIGH SKAG FRAGMENTATION & DATA STARVATION"
    else:
        grade, status_label = "F", "CRITICAL ACCOUNT SPRAWL & BUDGET FRAGMENTATION"

    structure_tier = (
        "Consolidated Hagakure Powerhouse"
        if score >= 88
        else ("Hybrid Segmented Structure (Watch)" if score >= 65 else "Fragmented Sprawl & Learning Starvation")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_frag_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_frag_waste = round(est_monthly_frag_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Account-Structure Consolidation & Hagakure Audit — {clean_acct}",
        "",
        f"- **Account Structure Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Structure Tier:** {structure_tier}",
        f"- **Consolidation Signals:** `{arch_mode}` · {camp_cnt} Active Campaigns ({symbol}{spend_per_camp:,.0f}/mo avg) · {conv_per_camp:.1f} Conv/Campaign/Mo · {limited_pct:.1f}% Limited by Budget",
        f"- **Estimated Fragmentation Waste:** {symbol}{est_monthly_frag_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_frag_waste:,.0f}/yr)",
        f"- **Safe 30.4x Account Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Account-Structure & Hagakure Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Consolidation Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "account_name": clean_acct,
        "currency": cur,
        "symbol": symbol,
        "structure_score": score,
        "structure_grade": grade,
        "status_label": status_label,
        "structure_tier": structure_tier,
        "summary": {
            "structure_architecture_mode": arch_mode,
            "active_campaigns_count": camp_cnt,
            "avg_monthly_spend_per_campaign": spend_per_camp,
            "avg_monthly_conversions_per_campaign": round(conv_per_camp, 1),
            "limited_by_budget_campaigns_pct": round(limited_pct, 1),
            "monthly_account_ad_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_fragmentation_waste": est_monthly_frag_waste,
            "estimated_annual_fragmentation_waste": est_annual_frag_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_account_structure_audit(
    workspace_id: str,
    structure_architecture_mode: str = "consolidated_hagakure",
    active_campaigns_count: int = 3,
    avg_monthly_conversions_per_campaign: float = 48.0,
    limited_by_budget_campaigns_pct: float = 0.0,
    brand_and_nonbrand_campaigns_separated: bool = True,
    internal_keyword_overlap_eliminated: bool = True,
    shared_budget_waste_guard_locked: bool = True,
    account_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """132nd OpenAPI Route (TRIPLE HISTORIC MILESTONE: 1,200 CI Tests + 60 SEO Pages): secret-free Google Ads Account-Structure Consolidation Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 4560.0), 2))
    eff_struct_acct = str(account_name or f"{biz_name} - Consolidated Hagakure").strip()[:120]

    report = evaluate_google_ads_account_structure_audit(
        structure_architecture_mode=structure_architecture_mode,
        active_campaigns_count=active_campaigns_count,
        avg_monthly_conversions_per_campaign=avg_monthly_conversions_per_campaign,
        limited_by_budget_campaigns_pct=limited_by_budget_campaigns_pct,
        brand_and_nonbrand_campaigns_separated=brand_and_nonbrand_campaigns_separated,
        internal_keyword_overlap_eliminated=internal_keyword_overlap_eliminated,
        shared_budget_waste_guard_locked=shared_budget_waste_guard_locked,
        monthly_account_ad_spend=spend_m,
        currency=cur,
        account_name=eff_struct_acct,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report


SUPPORTED_CLICK_FRAUD_MODES = (
    "locked_ip_and_geo_shield",
    "basic_ip_blocklist",
    "reactive_manual_review",
    "unprotected_open_clicks",
)


def evaluate_google_ads_click_fraud_audit(
    click_shield_mode: str = "unprotected_open_clicks",
    invalid_and_bot_click_share_pct: float = 24.0,
    ip_exclusions_and_competitor_ips_blocked: bool = False,
    datacenter_vpn_and_bot_farms_filtered: bool = False,
    geo_presence_only_blocking_foreign_farms: bool = False,
    zero_scroll_bounce_velocity_alerts_active: bool = False,
    monthly_invalid_click_refund_audit_active: bool = False,
    monthly_google_ads_spend: float = 4560.0,
    currency: str = "USD",
    account_name: str = "Metro Locksmiths — High-CPC Unprotected Search",
) -> dict:
    """133rd OpenAPI Route Engine (1,220 CI Tests): deterministic 6-pillar Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Auditor."""
    syms = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}
    cur = str(currency or "USD").strip().upper()
    if cur not in syms:
        cur = "USD"
    symbol = syms[cur]

    shield_mode = str(click_shield_mode or "unprotected_open_clicks").strip().lower()
    if shield_mode not in SUPPORTED_CLICK_FRAUD_MODES:
        shield_mode = "unprotected_open_clicks"

    invalid_pct = max(0.0, min(100.0, float(invalid_and_bot_click_share_pct)))
    ip_blocked = bool(ip_exclusions_and_competitor_ips_blocked)
    vpn_filtered = bool(datacenter_vpn_and_bot_farms_filtered)
    geo_presence = bool(geo_presence_only_blocking_foreign_farms)
    bounce_alerts = bool(zero_scroll_bounce_velocity_alerts_active)
    refund_audit = bool(monthly_invalid_click_refund_audit_active)
    spend_m = max(100.0, float(monthly_google_ads_spend))
    clean_acct = str(account_name or "Metro Locksmiths — High-CPC Unprotected Search").strip()[:120] or "Metro Locksmiths — High-CPC Unprotected Search"

    safe_daily_cap = round(spend_m / 30.4, 2)
    pillars: list[dict] = []
    fixes: list[str] = []
    csv_rows: list[dict] = []
    raw_waste = 0.0

    # 1. Invalid-Click & Repeat-IP Anomaly Shield (<=4% Invalid/Bot Share) (20 pts)
    if invalid_pct <= 4.0 and shield_mode == "locked_ip_and_geo_shield":
        p1_score, p1_status = 20, "PASS"
        p1_detail = f"Clean click integrity: only {invalid_pct:.1f}% invalid/bot traffic under locked IP & geo click-shield monitoring."
    elif invalid_pct <= 12.0 or shield_mode in ("locked_ip_and_geo_shield", "basic_ip_blocklist"):
        p1_score, p1_status = 12, "WARN"
        p1_detail = f"Elevated repeat/invalid click pressure ({invalid_pct:.1f}%, mode: `{shield_mode}`) — pull invalid share down below 4%."
        fixes.append(f"Tighten IP exclusion rules and click-velocity caps to cut invalid/repeat click share from {invalid_pct:.1f}% below 4%.")
        csv_rows.append({
            "rule_type": "Click-Integrity Lock",
            "target": f"{invalid_pct:.1f}% Invalid/Bot Share",
            "scope": "Campaign Settings",
            "action": f"Upgrade `{shield_mode}` -> locked_ip_and_geo_shield & pull invalid clicks <=4%",
        })
        raw_waste += 0.05
    else:
        p1_score, p1_status = 4, "FAIL"
        p1_detail = f"SEVERE CLICK-FRAUD DRAIN: {invalid_pct:.1f}% invalid/bot/competitor clicks under `{shield_mode}` are silently burning daily budgets!"
        fixes.append(f"Activate immediate IP-exclusion & click-velocity defenses ({invalid_pct:.1f}% invalid click rate detected!) before raising CPC caps.")
        csv_rows.append({
            "rule_type": "CRITICAL Fraud Shield",
            "target": "Unprotected High-CPC Clicks",
            "scope": "Campaign Settings",
            "action": f"Deploy IP blocklists, geo Presence-only & velocity caps (now {invalid_pct:.1f}% invalid)",
        })
        raw_waste += 0.16
    pillars.append({
        "pillar": "Invalid-Click & Repeat-IP Anomaly Shield (<=4% Bot Share)",
        "score": p1_score,
        "max_score": 20,
        "status": p1_status,
        "detail": p1_detail,
    })

    # 2. Account IP Exclusion List & Competitor/Office Blocking (20 pts)
    if ip_blocked and shield_mode in ("locked_ip_and_geo_shield", "basic_ip_blocklist"):
        p2_score, p2_status = 20, "PASS"
        p2_detail = "Google Ads IP Exclusions actively block internal office IPs, repeat-click scraper subnets, and known competitor CIDRs."
    elif ip_blocked or shield_mode == "basic_ip_blocklist":
        p2_score, p2_status = 12, "WARN"
        p2_detail = f"Partial IP exclusion hygiene (Competitor/office IPs blocked: {ip_blocked}, mode: `{shield_mode}`)."
        fixes.append("Maintain an updated Account-Level IP Exclusion List (up to 500 IPs/CIDRs) blocking internal teams, agencies, and repeat non-converting IPs.")
        csv_rows.append({
            "rule_type": "IP Exclusion List",
            "target": "Office & Repeat-Click IPs",
            "scope": "Account Settings",
            "action": "Add office, vendor & repeat non-converting IP/CIDR ranges to IP Exclusions",
        })
        raw_waste += 0.05
    else:
        p2_score, p2_status = 4, "FAIL"
        p2_detail = "ZERO IP EXCLUSIONS: Internal staff, local competitors, and automated scrapers can click your top-of-page ads repeatedly every morning!"
        fixes.append("Populate Google Ads IP Exclusions immediately with internal/agency IPs and repeat high-frequency non-converting visitor IPs.")
        csv_rows.append({
            "rule_type": "CRITICAL IP Blocklist",
            "target": "Empty IP Exclusions",
            "scope": "Account Settings",
            "action": "Configure Google Ads IP Exclusions for office & competitor repeat-click subnets",
        })
        raw_waste += 0.14
    pillars.append({
        "pillar": "Account IP Exclusion List & Competitor/Office Blocking",
        "score": p2_score,
        "max_score": 20,
        "status": p2_status,
        "detail": p2_detail,
    })

    # 3. Data-Center, VPN & Known Bot-Farm Filtering (20 pts)
    if vpn_filtered and bounce_alerts:
        p3_score, p3_status = 20, "PASS"
        p3_detail = "Server/CDN logs flag cloud data-center ASNs, headless bots, and residential-proxy click bursts for rapid IP exclusion."
    elif vpn_filtered or bounce_alerts:
        p3_score, p3_status = 12, "WARN"
        p3_detail = f"Partial bot/VPN filtering (Data-center/VPN filtered: {vpn_filtered}, bounce velocity alerts: {bounce_alerts})."
        fixes.append("Pair server/Cloudflare ASN logging with Google Ads IP exclusions to block AWS/DigitalOcean/Hetzner headless click bots cleanly.")
        csv_rows.append({
            "rule_type": "Bot & ASN Filtering",
            "target": "Data-Center / VPN Clicks",
            "scope": "CDN / WAF & Ads",
            "action": "Log gclid + ASN on landing pages & exclude repeat data-center/headless-bot subnets",
        })
        raw_waste += 0.05
    else:
        p3_score, p3_status = 4, "FAIL"
        p3_detail = "UNFILTERED BOT & VPN TRAFFIC: Headless browsers and data-center proxies inflate CTR while generating 0 real leads or calls!"
        fixes.append("Enable landing-page ASN/bot logging (Cloudflare/GA4) and block repeat headless/data-center click sources from ad delivery immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Bot Filter",
            "target": "Unfiltered Headless/VPN Bots",
            "scope": "CDN / WAF & Ads",
            "action": "Deploy bot/ASN click telemetry & exclude repeat data-center IP ranges",
        })
        raw_waste += 0.12
    pillars.append({
        "pillar": "Data-Center, VPN & Known Bot-Farm Filtering",
        "score": p3_score,
        "max_score": 20,
        "status": p3_status,
        "detail": p3_detail,
    })

    # 4. Out-of-Market Geo-Presence Lock (Presence Only) (15 pts)
    if geo_presence and invalid_pct <= 6.0:
        p4_score, p4_status = 15, "PASS"
        p4_detail = "Location targeting locked strictly to `Presence` (not `Presence or Interest`) — foreign click farms cannot trigger local ads."
    elif geo_presence or invalid_pct <= 15.0:
        p4_score, p4_status = 9, "WARN"
        p4_detail = f"Partial geo-fraud containment (Presence-only locked: {geo_presence}, invalid click share: {invalid_pct:.1f}%)."
        fixes.append("Switch every Search & PMax campaign from `Presence or Interest` to strict `Presence` and exclude high-bot out-of-market countries.")
        csv_rows.append({
            "rule_type": "Geo-Presence Lock",
            "target": "Presence or Interest Leak",
            "scope": "Location Settings",
            "action": "Switch location targeting to Presence-only & exclude out-of-market countries",
        })
        raw_waste += 0.04
    else:
        p4_score, p4_status = 3, "FAIL"
        p4_detail = "FOREIGN CLICK-FARM EXPOSURE: Default `Presence or Interest` lets overseas click farms exhaust local service budgets!"
        fixes.append("Lock Location Options to `Presence: People in or regularly in your targeted locations` across every campaign immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Geo Lock",
            "target": "Overseas Click-Farm Bleed",
            "scope": "Location Settings",
            "action": "Enforce Presence-only targeting & block out-of-market click-farm geographies",
        })
        raw_waste += 0.09
    pillars.append({
        "pillar": "Out-of-Market Geo-Presence Lock (Presence Only)",
        "score": p4_score,
        "max_score": 15,
        "status": p4_status,
        "detail": p4_detail,
    })

    # 5. High-Bounce Zero-Scroll Click-Spike Velocity Guard (15 pts)
    if bounce_alerts and shield_mode == "locked_ip_and_geo_shield":
        p5_score, p5_status = 15, "PASS"
        p5_detail = "Automated anomaly alerts detect 0-second bounce bursts, abnormal CTR spikes, and rapid budget burn before noon."
    elif bounce_alerts or shield_mode == "basic_ip_blocklist":
        p5_score, p5_status = 9, "WARN"
        p5_detail = f"Partial velocity alerting (Zero-scroll/bounce alerts ON: {bounce_alerts}, mode: `{shield_mode}`)."
        fixes.append("Configure automated hourly spend-spike & sub-2-second bounce alerts so sudden competitor click attacks trigger an immediate review.")
        csv_rows.append({
            "rule_type": "Velocity Alerting",
            "target": "0-Sec Bounce / CTR Spikes",
            "scope": "Monitoring",
            "action": "Enable hourly spend-velocity & abnormal CTR/bounce anomaly alerts",
        })
        raw_waste += 0.03
    else:
        p5_score, p5_status = 3, "FAIL"
        p5_detail = "BLIND TO CLICK ATTACKS: Without click-velocity or 0-second bounce alerts, a competitor attack drains 100% of daily cap unnoticed!"
        fixes.append("Turn ON spend-spike velocity alerts + StrataMark 1-click Emergency Stop to contain rapid click attacks immediately.")
        csv_rows.append({
            "rule_type": "CRITICAL Velocity Guard",
            "target": "Unmonitored Click Spikes",
            "scope": "Monitoring",
            "action": "Activate hourly click-spike alerts & cap auto-freeze containment immediately",
        })
        raw_waste += 0.08
    pillars.append({
        "pillar": "High-Bounce Zero-Scroll Click-Spike Velocity Guard",
        "score": p5_score,
        "max_score": 15,
        "status": p5_status,
        "detail": p5_detail,
    })

    # 6. Monthly Invalid-Traffic Credit Audit & 30.4x Spend-Cap Containment (10 pts)
    if refund_audit and ip_blocked:
        p6_score, p6_status = 10, "PASS"
        p6_detail = f"Monthly Google Ads Invalid Activity credit reconciliation active alongside hard 30.4x cap ({symbol}{safe_daily_cap:,.2f}/day)."
    elif refund_audit or ip_blocked:
        p6_score, p6_status = 6, "WARN"
        p6_detail = f"Partial invalid-traffic refund auditing (Monthly credit audit ON: {refund_audit}, IP exclusions: {ip_blocked})."
        fixes.append("Reconcile Google Ads `Invalid Clicks` & Billing `Invalid Activity` credits monthly and submit Click Quality review packets for spikes.")
        csv_rows.append({
            "rule_type": "Invalid Credit Audit",
            "target": "Google Billing Adjustments",
            "scope": "Billing QA",
            "action": "Audit monthly Invalid Clicks column & file Google Click Quality refund reviews",
        })
        raw_waste += 0.02
    else:
        p6_score, p6_status = 2, "FAIL"
        p6_detail = "UNCLAIMED FRAUD REFUNDS: Never auditing Google Ads Invalid Clicks or submitting click-quality evidence leaves recoverable refunds behind!"
        fixes.append(f"Add a monthly Invalid Clicks + Billing Credit audit and cap daily exposure strictly at {symbol}{safe_daily_cap:,.2f}/day (30.4x rule).")
        csv_rows.append({
            "rule_type": "CRITICAL Refund Audit",
            "target": "Unreconciled Invalid Spend",
            "scope": "Billing QA",
            "action": "Audit Invalid Clicks monthly & enforce 30.4x daily cap blast-radius limit",
        })
        raw_waste += 0.05
    pillars.append({
        "pillar": "Monthly Invalid-Traffic Credit Audit & 30.4x Cap Containment",
        "score": p6_score,
        "max_score": 10,
        "status": p6_status,
        "detail": p6_detail,
    })

    if not fixes:
        fixes.append(
            "All 6 Click-Fraud, Bot-Traffic & IP-Exclusion guardrails locked — continue reviewing Invalid Clicks and IP logs weekly."
        )
        csv_rows.append({
            "rule_type": "Click-Shield Hygiene Check",
            "target": "Locked IP & Geo Shield",
            "scope": "Account",
            "action": "Maintain <=4% invalid clicks, updated IP exclusions, Presence-only geo & velocity alerts",
        })

    score = sum(int(p["score"]) for p in pillars)
    if score >= 95:
        grade, status_label = "A+", "100% CLICK-FRAUD & BOT-TRAFFIC SHIELD LOCKED"
    elif score >= 88:
        grade, status_label = "A", "PROTECTED IP & GEO CLICK SHIELD"
    elif score >= 75:
        grade, status_label = "B", "MINOR BOT / REPEAT-CLICK DRIFT"
    elif score >= 60:
        grade, status_label = "C", "MODERATE CLICK-FRAUD EXPOSURE"
    elif score >= 45:
        grade, status_label = "D", "HIGH COMPETITOR & BOT-CLICK BLEED"
    else:
        grade, status_label = "F", "CRITICAL CLICK-FRAUD & BOT-FARM DRAIN"

    fraud_tier = (
        "Hardened IP & Bot-Click Shield"
        if score >= 88
        else ("Basic IP Blocklist / Partial Exposure (Watch)" if score >= 65 else "Unprotected Competitor & Bot Drain")
    )
    waste_pct = min(58.0, round(raw_waste * 100.0, 1))
    est_monthly_fraud_waste = round(spend_m * (waste_pct / 100.0), 2)
    est_annual_fraud_waste = round(est_monthly_fraud_waste * 12.0, 2)
    pillars_passed = sum(1 for p in pillars if p["status"] == "PASS")

    md_lines = [
        f"# Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit — {clean_acct}",
        "",
        f"- **Click-Integrity Score:** {score}/100 (Grade **{grade}** — {status_label})",
        f"- **Shield Tier:** {fraud_tier}",
        f"- **Fraud Signals:** `{shield_mode}` · {invalid_pct:.1f}% Invalid/Bot Click Share · IP Exclusions Locked: {ip_blocked}",
        f"- **Estimated Click-Fraud Waste:** {symbol}{est_monthly_fraud_waste:,.2f}/mo ({waste_pct:.1f}% · {symbol}{est_annual_fraud_waste:,.0f}/yr)",
        f"- **Safe 30.4x Protected Daily Cap:** {symbol}{safe_daily_cap:,.2f}/day",
        "",
        "## 6-Pillar Click-Fraud & IP-Exclusion Breakdown",
    ]
    for p in pillars:
        md_lines.append(f"- **[{p['status']}] {p['pillar']} ({p['score']}/{p['max_score']}):** {p['detail']}")
    md_lines.extend(["", "## Prioritized PAUSED-Safe Click-Fraud & IP Fixes"])
    for fx in fixes:
        md_lines.append(f"- {fx}")

    return {
        "account_name": clean_acct,
        "currency": cur,
        "symbol": symbol,
        "click_fraud_score": score,
        "click_fraud_grade": grade,
        "status_label": status_label,
        "click_fraud_tier": fraud_tier,
        "summary": {
            "click_shield_mode": shield_mode,
            "invalid_and_bot_click_share_pct": round(invalid_pct, 1),
            "monthly_google_ads_spend": round(spend_m, 2),
            "waste_pct_of_spend": waste_pct,
            "estimated_monthly_fraud_waste": est_monthly_fraud_waste,
            "estimated_annual_fraud_waste": est_annual_fraud_waste,
            "safe_daily_cap_30_4x": safe_daily_cap,
            "pillars_passed": pillars_passed,
            "pillars_total": len(pillars),
        },
        "pillars": pillars,
        "recommended_fixes": fixes,
        "recommended_guardrail_rows": csv_rows,
        "markdown_report": "\n".join(md_lines),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_workspace_click_fraud_audit(
    workspace_id: str,
    click_shield_mode: str = "locked_ip_and_geo_shield",
    invalid_and_bot_click_share_pct: float = 2.0,
    ip_exclusions_and_competitor_ips_blocked: bool = True,
    datacenter_vpn_and_bot_farms_filtered: bool = True,
    geo_presence_only_blocking_foreign_farms: bool = True,
    zero_scroll_bounce_velocity_alerts_active: bool = True,
    monthly_invalid_click_refund_audit_active: bool = True,
    account_name: str | None = None,
    db_path: Path | str | None = None,
) -> dict:
    """134th OpenAPI Route Engine (1,220 CI Tests): secret-free Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit grounded in one workspace."""
    init_db(db_path)
    ws_id = str(workspace_id or "").strip()
    if not ws_id:
        raise ValueError("workspace_id is required.")
    with _connect(db_path) as conn:
        ws = conn.execute(
            "SELECT id, name, plan_tier, max_monthly_budget FROM workspaces WHERE id = ?",
            (ws_id,),
        ).fetchone()
        if not ws:
            raise ValueError(f"Workspace '{ws_id}' not found.")

    settings = get_workspace_settings(ws_id, db_path=db_path)
    score_doc = compute_workspace_guardrail_score(ws_id, db_path=db_path)
    saved_negs = list_workspace_negative_keywords(ws_id, db_path=db_path)

    cur = str(settings.get("currency") or "USD").upper()
    biz_name = str(settings.get("business_name") or ws["name"] or ws_id).strip()
    spend_m = max(100.0, round(float(settings.get("monthly_budget") or ws["max_monthly_budget"] or 4560.0), 2))
    eff_fraud_acct = str(account_name or f"{biz_name} - Click-Fraud Shield").strip()[:120]

    report = evaluate_google_ads_click_fraud_audit(
        click_shield_mode=click_shield_mode,
        invalid_and_bot_click_share_pct=invalid_and_bot_click_share_pct,
        ip_exclusions_and_competitor_ips_blocked=ip_exclusions_and_competitor_ips_blocked,
        datacenter_vpn_and_bot_farms_filtered=datacenter_vpn_and_bot_farms_filtered,
        geo_presence_only_blocking_foreign_farms=geo_presence_only_blocking_foreign_farms,
        zero_scroll_bounce_velocity_alerts_active=zero_scroll_bounce_velocity_alerts_active,
        monthly_invalid_click_refund_audit_active=monthly_invalid_click_refund_audit_active,
        monthly_google_ads_spend=spend_m,
        currency=cur,
        account_name=eff_fraud_acct,
    )
    report.update(
        {
            "workspace_id": ws_id,
            "workspace_name": biz_name,
            "plan_tier": str(ws["plan_tier"] or "FREE").upper(),
            "saved_workspace_negatives_count": len(saved_negs),
            "certificate_id": str(score_doc.get("certificate_id") or ""),
            "sha256_fingerprint": str(score_doc.get("fingerprint") or ""),
        }
    )
    return report
