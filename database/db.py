"""Lightweight local SQLite persistence for the AI Marketing Agent (Stage 7).

Uses Python's built-in sqlite3 module ($0 cost, zero external server).
Stores workflow runs, cross-channel performance snapshots, and activity events.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

DB_FILE = Path("marketing_agent.db")


@contextmanager
def _connect(db_path: Path | str | None = None):
    path = Path(db_path) if db_path is not None else DB_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """Create database tables if they do not exist."""
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS workflow_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                business_name TEXT NOT NULL,
                strategy_name TEXT NOT NULL,
                currency TEXT NOT NULL,
                monthly_budget REAL NOT NULL,
                google_ads_budget REAL NOT NULL,
                instagram_budget REAL NOT NULL,
                keywords_count INTEGER NOT NULL,
                instagram_posts_count INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS performance_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                business_name TEXT NOT NULL,
                google_ads_campaigns INTEGER NOT NULL,
                google_ads_impressions_30d INTEGER NOT NULL,
                google_ads_clicks_30d INTEGER NOT NULL,
                google_ads_ctr_percent REAL NOT NULL,
                google_ads_cost_30d REAL NOT NULL,
                instagram_username TEXT NOT NULL,
                instagram_followers INTEGER NOT NULL,
                instagram_avg_engagement REAL NOT NULL,
                health_score INTEGER,
                executive_summary TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS activity_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                status TEXT NOT NULL,
                action TEXT NOT NULL,
                details_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS content_calendar (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                business_name TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                platform TEXT NOT NULL,
                format TEXT NOT NULL,
                visual_idea TEXT NOT NULL,
                caption TEXT NOT NULL,
                status TEXT NOT NULL,
                published_media_id TEXT NOT NULL
            );
            """
        )


def save_activity_event(
    timestamp: str,
    status: str,
    action: str,
    details: dict,
    db_path: Path | str | None = None,
) -> int:
    """Persist an audit event to SQLite."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO activity_events (timestamp, status, action, details_json)
            VALUES (?, ?, ?, ?)
            """,
            (timestamp, status, action, json.dumps(details, ensure_ascii=False)),
        )
        return int(cur.lastrowid)


def save_workflow_run(
    business: dict,
    strategy: dict,
    research: dict,
    content: dict,
    db_path: Path | str | None = None,
) -> int:
    """Persist a completed multi-agent marketing plan."""
    init_db(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    payload = {
        "business": business,
        "strategy": strategy,
        "research": research,
        "content": content,
    }
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO workflow_runs (
                created_at, business_name, strategy_name, currency,
                monthly_budget, google_ads_budget, instagram_budget,
                keywords_count, instagram_posts_count, payload_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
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
        return int(cur.lastrowid)


def save_performance_snapshot(
    business_name: str,
    snapshot: dict,
    health_score: int | None = None,
    executive_summary: str = "",
    db_path: Path | str | None = None,
) -> int:
    """Persist a cross-channel Google Ads + Instagram KPI snapshot."""
    init_db(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    gads = snapshot.get("google_ads") or {}
    ig = snapshot.get("instagram") or {}
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO performance_snapshots (
                created_at, business_name,
                google_ads_campaigns, google_ads_impressions_30d,
                google_ads_clicks_30d, google_ads_ctr_percent, google_ads_cost_30d,
                instagram_username, instagram_followers, instagram_avg_engagement,
                health_score, executive_summary
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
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
        return int(cur.lastrowid)


def list_workflow_runs(limit: int = 15, db_path: Path | str | None = None) -> list[dict]:
    """Return recent saved workflow runs for the dashboard."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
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


def list_performance_snapshots(limit: int = 15, db_path: Path | str | None = None) -> list[dict]:
    """Return recent saved cross-channel KPI snapshots for trend tracking."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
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


def list_activity_events(limit: int = 20, db_path: Path | str | None = None) -> list[dict]:
    """Return recent persisted audit events from SQLite."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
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
            cur = conn.execute(
                """
                INSERT INTO content_calendar (
                    created_at, business_name, scheduled_date, platform,
                    format, visual_idea, caption, status, published_media_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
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
            inserted_ids.append(int(cur.lastrowid))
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


def list_content_calendar(limit: int = 20, db_path: Path | str | None = None) -> list[dict]:
    """Return scheduled content calendar items ordered by date."""
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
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
