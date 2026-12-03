"""One-command, idempotent SQLite -> PostgreSQL migration helper (Stage 5.4).

Usage (once you have a free Supabase or Neon DATABASE_URL):
    DATABASE_URL="postgresql://..." ./venv/bin/python -m database.migrate_to_postgres
"""

from pathlib import Path
import sys

from database.auth import init_auth_db
from database.backend import DB_FILE, connect_db, get_database_url, is_postgres_url
from database.db import init_db


def migrate_sqlite_to_postgres(
    sqlite_path: Path | str = DB_FILE,
    postgres_url: str | None = None,
) -> dict:
    """Copy workspaces, users, workflow_runs, performance_snapshots, and content_calendar
    from local SQLite into PostgreSQL without duplicating existing records.
    """
    src = Path(sqlite_path)
    if not src.exists():
        raise FileNotFoundError(f"Source SQLite database not found: {src}")

    target_url = (postgres_url or get_database_url()).strip()
    if not is_postgres_url(target_url):
        raise ValueError("A valid postgres:// or postgresql:// DATABASE_URL is required.")

    init_auth_db(src)
    init_auth_db(target_url)

    counts = {
        "workspaces": 0,
        "users": 0,
        "workflow_runs": 0,
        "performance_snapshots": 0,
        "content_calendar": 0,
    }

    with connect_db(src) as s_conn:
        workspaces = s_conn.execute("SELECT * FROM workspaces").fetchall()
        users = s_conn.execute("SELECT * FROM users").fetchall()
        runs = s_conn.execute("SELECT * FROM workflow_runs").fetchall()
        snaps = s_conn.execute("SELECT * FROM performance_snapshots").fetchall()
        cal = s_conn.execute("SELECT * FROM content_calendar").fetchall()

    with connect_db(target_url) as t_conn:
        for ws in workspaces:
            t_conn.execute(
                """
                INSERT INTO workspaces (
                    id, name, plan_tier, monthly_run_limit,
                    max_monthly_budget, max_daily_budget, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    ws["id"],
                    ws["name"],
                    ws["plan_tier"],
                    ws["monthly_run_limit"],
                    ws["max_monthly_budget"],
                    ws["max_daily_budget"],
                    ws["created_at"],
                ),
            )
            counts["workspaces"] += 1

        for u in users:
            t_conn.execute(
                """
                INSERT INTO users (email, full_name, password_hash, workspace_id, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (email) DO NOTHING
                """,
                (u["email"], u["full_name"], u["password_hash"], u["workspace_id"], u["role"], u["created_at"]),
            )
            counts["users"] += 1

        existing_runs = {
            (r["workspace_id"], r["created_at"], r["business_name"])
            for r in t_conn.execute("SELECT workspace_id, created_at, business_name FROM workflow_runs").fetchall()
        }
        for r in runs:
            key = (r["workspace_id"], r["created_at"], r["business_name"])
            if key in existing_runs:
                continue
            t_conn.execute(
                """
                INSERT INTO workflow_runs (
                    created_at, workspace_id, business_name, strategy_name, currency,
                    monthly_budget, google_ads_budget, instagram_budget,
                    keywords_count, instagram_posts_count, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["created_at"], r["workspace_id"], r["business_name"], r["strategy_name"],
                    r["currency"], r["monthly_budget"], r["google_ads_budget"], r["instagram_budget"],
                    r["keywords_count"], r["instagram_posts_count"], r["payload_json"],
                ),
            )
            counts["workflow_runs"] += 1

        existing_snaps = {
            (s["workspace_id"], s["created_at"], s["business_name"])
            for s in t_conn.execute("SELECT workspace_id, created_at, business_name FROM performance_snapshots").fetchall()
        }
        for s in snaps:
            key = (s["workspace_id"], s["created_at"], s["business_name"])
            if key in existing_snaps:
                continue
            t_conn.execute(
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
                    s["created_at"], s["workspace_id"], s["business_name"],
                    s["google_ads_campaigns"], s["google_ads_impressions_30d"],
                    s["google_ads_clicks_30d"], s["google_ads_ctr_percent"], s["google_ads_cost_30d"],
                    s["instagram_username"], s["instagram_followers"], s["instagram_avg_engagement"],
                    s["health_score"], s["executive_summary"],
                ),
            )
            counts["performance_snapshots"] += 1

        existing_cal = {
            (c["workspace_id"], c["scheduled_date"], c["caption"])
            for c in t_conn.execute("SELECT workspace_id, scheduled_date, caption FROM content_calendar").fetchall()
        }
        for c in cal:
            key = (c["workspace_id"], c["scheduled_date"], c["caption"])
            if key in existing_cal:
                continue
            t_conn.execute(
                """
                INSERT INTO content_calendar (
                    created_at, workspace_id, business_name, scheduled_date, platform,
                    format, visual_idea, caption, status, published_media_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    c["created_at"], c["workspace_id"], c["business_name"], c["scheduled_date"],
                    c["platform"], c["format"], c["visual_idea"], c["caption"],
                    c["status"], c["published_media_id"],
                ),
            )
            counts["content_calendar"] += 1

    return counts


def main() -> int:
    try:
        summary = migrate_sqlite_to_postgres()
    except Exception as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 1
    print("Migration to PostgreSQL complete:", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
