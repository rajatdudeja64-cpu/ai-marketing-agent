import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_LOG_FILE = Path("activity_log.jsonl")
LOG_FILE = DEFAULT_LOG_FILE


def get_default_db_path() -> Path | str:
    """Return PostgreSQL DATABASE_URL in production when configured, else local SQLite.

    Whenever LOG_FILE is redirected (e.g. unit tests using a TemporaryDirectory),
    this ALWAYS returns a local SQLite file next to LOG_FILE so tests can never
    write to a live cloud database.
    """
    if LOG_FILE == DEFAULT_LOG_FILE:
        from database.backend import get_database_url, is_postgres_url
        url = get_database_url()
        if is_postgres_url(url):
            return url
    return LOG_FILE.with_name("marketing_agent.db")


def log_activity(action: str, details: dict, status: str = "INFO") -> None:
    """Save every agent action and approval decision to a local audit log and SQLite."""
    ts = datetime.now(timezone.utc).isoformat()
    entry = {
        "timestamp": ts,
        "status": status,
        "action": action,
        "details": details,
    }
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    try:
        from database.db import DEFAULT_WORKSPACE_ID, save_activity_event
        ws_id = DEFAULT_WORKSPACE_ID
        if isinstance(details, dict) and details.get("workspace_id"):
            ws_id = str(details.get("workspace_id")).strip() or DEFAULT_WORKSPACE_ID
        save_activity_event(ts, status, action, details, workspace_id=ws_id, db_path=get_default_db_path())
    except Exception:
        pass


def check_budget_guardrail(
    requested_monthly: float,
    max_monthly: float,
    max_daily: float,
    emergency_stop: bool = False,
) -> tuple[bool, str]:
    """Block any campaign if Emergency Stop is active or budget exceeds caps."""
    if emergency_stop:
        log_activity("BUDGET_CHECK", {"reason": "Emergency stop active"}, status="BLOCKED")
        return False, "BLOCKED: Emergency Stop is active. All campaign actions are paused."

    if requested_monthly <= 0:
        return False, "BLOCKED: Monthly budget must be greater than 0."

    if requested_monthly > max_monthly:
        msg = f"BLOCKED: Requested monthly budget ({requested_monthly:,.0f}) exceeds your hard limit ({max_monthly:,.0f})."
        log_activity("BUDGET_CHECK", {"requested": requested_monthly, "max_monthly": max_monthly}, status="BLOCKED")
        return False, msg

    estimated_daily = requested_monthly / 30
    if estimated_daily > max_daily:
        msg = f"BLOCKED: Estimated daily spend ({estimated_daily:,.0f}/day) exceeds your daily cap ({max_daily:,.0f}/day)."
        log_activity("BUDGET_CHECK", {"estimated_daily": estimated_daily, "max_daily": max_daily}, status="BLOCKED")
        return False, msg

    log_activity("BUDGET_CHECK", {"requested": requested_monthly, "estimated_daily": round(estimated_daily, 2)}, status="APPROVED")
    return True, f"PASSED: Budget within limits (~{estimated_daily:,.0f}/day)."


def validate_landing_url(url: str) -> tuple[bool, str]:
    """Validate that a Google Ads landing page URL uses http(s) and includes a host."""
    cleaned = (url or "").strip()
    if not cleaned:
        return False, "BLOCKED: Landing Page URL is required."
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False, "BLOCKED: Landing Page URL must start with http:// or https:// and include a valid domain."
    if "." not in parsed.netloc and parsed.hostname != "localhost":
        return False, "BLOCKED: Landing Page URL must include a valid domain name (e.g., https://www.milkbasket.com)."
    return True, cleaned


def validate_google_ads_copy(headlines: list[str], descriptions: list[str]) -> list[str]:
    """Return a list of Google Ads RSA copy issues (30/90 char rule and minimum asset counts)."""
    issues = []
    unique_headlines = set()
    for h in headlines:
        text = str(h).strip()
        if not text:
            issues.append("Empty headline found.")
            continue
        unique_headlines.add(text)
        if len(text) > 30:
            issues.append(f"Headline too long ({len(text)}/30 chars): '{text}'")

    unique_descriptions = set()
    for d in descriptions:
        text = str(d).strip()
        if not text:
            issues.append("Empty description found.")
            continue
        unique_descriptions.add(text)
        if len(text) > 90:
            issues.append(f"Description too long ({len(text)}/90 chars): '{text}'")

    if len(unique_headlines) < 3:
        issues.append(f"Google Ads requires at least 3 unique headlines (found {len(unique_headlines)}).")
    if len(unique_descriptions) < 2:
        issues.append(f"Google Ads requires at least 2 unique descriptions (found {len(unique_descriptions)}).")
    return issues


def check_instagram_publish_guardrail(
    caption: str,
    image_url: str,
    human_approved: bool = False,
    emergency_stop: bool = False,
) -> tuple[bool, str]:
    """Enforce Emergency Stop, explicit human approval, and Instagram caption/media limits."""
    if emergency_stop:
        log_activity("INSTAGRAM_PUBLISH_CHECK", {"reason": "Emergency stop active"}, status="BLOCKED")
        return False, "BLOCKED: Emergency Stop is active. Instagram publishing is paused."

    if not human_approved:
        log_activity("INSTAGRAM_PUBLISH_CHECK", {"reason": "Missing human approval"}, status="BLOCKED")
        return False, "BLOCKED: Explicit human approval is required before publishing to Instagram."

    cleaned_caption = (caption or "").strip()
    if not cleaned_caption:
        return False, "BLOCKED: Instagram caption cannot be empty."
    if len(cleaned_caption) > 2200:
        return False, f"BLOCKED: Instagram caption exceeds 2,200 characters ({len(cleaned_caption)}/2200)."

    hashtag_count = sum(1 for word in cleaned_caption.split() if word.startswith("#") and len(word) > 1)
    if hashtag_count > 30:
        return False, f"BLOCKED: Instagram allows at most 30 hashtags per post (found {hashtag_count})."

    url_ok, url_or_err = validate_landing_url(image_url)
    if not url_ok:
        return False, url_or_err.replace("Landing Page URL", "Image URL")
    if not url_or_err.startswith("https://"):
        return False, "BLOCKED: Instagram Image URL must use https:// so Meta can fetch the image."

    log_activity(
        "INSTAGRAM_PUBLISH_CHECK",
        {"caption_length": len(cleaned_caption), "hashtags": hashtag_count},
        status="APPROVED",
    )
    return True, "PASSED: Instagram post passed all safety and approval checks."


ALLOWED_INSTAGRAM_POST_TYPES = {"IMAGE", "CAROUSEL", "STORIES", "REELS"}


def check_instagram_media_guardrail(
    post_type: str,
    caption: str,
    media_urls: list[str],
    human_approved: bool = False,
    emergency_stop: bool = False,
) -> tuple[bool, str]:
    """Validate safety & Meta limits for Single Image, Carousel (2-10), Story, or Reel."""
    if emergency_stop:
        log_activity("INSTAGRAM_PUBLISH_CHECK", {"reason": "Emergency stop active"}, status="BLOCKED")
        return False, "BLOCKED: Emergency Stop is active. Instagram publishing is paused."

    if not human_approved:
        log_activity("INSTAGRAM_PUBLISH_CHECK", {"reason": "Missing human approval"}, status="BLOCKED")
        return False, "BLOCKED: Explicit human approval is required before publishing to Instagram."

    fmt = str(post_type or "").upper().strip()
    if fmt not in ALLOWED_INSTAGRAM_POST_TYPES:
        return False, f"BLOCKED: Unsupported Instagram format '{fmt}'. Choose IMAGE, CAROUSEL, STORIES, or REELS."

    cleaned_caption = (caption or "").strip()
    hashtag_count = sum(1 for word in cleaned_caption.split() if word.startswith("#") and len(word) > 1)
    if fmt != "STORIES":
        if not cleaned_caption:
            return False, "BLOCKED: Instagram caption cannot be empty."
        if len(cleaned_caption) > 2200:
            return False, f"BLOCKED: Instagram caption exceeds 2,200 characters ({len(cleaned_caption)}/2200)."
        if hashtag_count > 30:
            return False, f"BLOCKED: Instagram allows at most 30 hashtags per post (found {hashtag_count})."

    cleaned_urls = [str(u).strip() for u in (media_urls or []) if str(u).strip()]
    if fmt == "CAROUSEL":
        if len(cleaned_urls) < 2 or len(cleaned_urls) > 10:
            return False, f"BLOCKED: Instagram Carousels require between 2 and 10 media URLs (found {len(cleaned_urls)})."
    else:
        if len(cleaned_urls) != 1:
            return False, f"BLOCKED: {fmt} requires exactly 1 public HTTPS media URL (found {len(cleaned_urls)})."

    for idx, raw_url in enumerate(cleaned_urls, 1):
        url_ok, url_or_err = validate_landing_url(raw_url)
        if not url_ok:
            return False, url_or_err.replace("Landing Page URL", f"Media URL #{idx}")
        if not url_or_err.startswith("https://"):
            return False, f"BLOCKED: Media URL #{idx} must use https:// so Meta can fetch it."

    log_activity(
        "INSTAGRAM_PUBLISH_CHECK",
        {"post_type": fmt, "media_count": len(cleaned_urls), "caption_length": len(cleaned_caption), "hashtags": hashtag_count},
        status="APPROVED",
    )
    return True, f"PASSED: Instagram {fmt} passed all safety and approval checks."


ALLOWED_OPTIMIZATION_ACTIONS = {"PAUSE_CAMPAIGN", "ADD_NEGATIVE_KEYWORDS"}


def check_optimization_guardrail(
    action_type: str,
    campaign_id: str,
    human_approved: bool = False,
    emergency_stop: bool = False,
) -> tuple[bool, str]:
    """Allow only safe, explicitly human-approved optimization actions (never budget increases)."""
    if emergency_stop:
        log_activity("OPTIMIZATION_CHECK", {"action_type": action_type, "reason": "Emergency stop active"}, status="BLOCKED")
        return False, "BLOCKED: Emergency Stop is active. Optimization actions are paused."

    if not human_approved:
        log_activity("OPTIMIZATION_CHECK", {"action_type": action_type, "reason": "Missing human approval"}, status="BLOCKED")
        return False, "BLOCKED: Explicit human approval is required before modifying a live campaign."

    normalized = str(action_type or "").upper().strip()
    if normalized not in ALLOWED_OPTIMIZATION_ACTIONS:
        log_activity("OPTIMIZATION_CHECK", {"action_type": normalized, "reason": "Action not permitted"}, status="BLOCKED")
        return False, f"BLOCKED: Optimization action '{normalized}' is not permitted (only pausing or adding negative keywords is allowed)."

    cleaned_id = str(campaign_id or "").strip()
    if not cleaned_id.isdigit():
        return False, "BLOCKED: Campaign ID must be a valid numeric Google Ads campaign ID."

    log_activity("OPTIMIZATION_CHECK", {"action_type": normalized, "campaign_id": cleaned_id}, status="APPROVED")
    return True, f"PASSED: Approved {normalized} for campaign {cleaned_id}."


def check_workspace_quota(workspace_id: str = "default", db_path: Path | str | None = None) -> tuple[bool, str]:
    """Enforce monthly workflow run quota for a customer SaaS workspace."""
    from database.db import get_workspace_usage

    usage = get_workspace_usage(workspace_id, db_path=db_path or get_default_db_path())
    if usage["runs_this_month"] >= usage["monthly_run_limit"]:
        msg = (
            f"BLOCKED: Workspace '{usage['workspace_name']}' ({usage['plan_tier']} plan) reached its monthly "
            f"limit of {usage['monthly_run_limit']} workflow runs. Upgrade plan tier to continue."
        )
        log_activity("WORKSPACE_QUOTA_CHECK", usage, status="BLOCKED")
        return False, msg
    return True, (
        f"PASSED: Workspace quota OK ({usage['runs_this_month']}/{usage['monthly_run_limit']} runs used this month)."
    )
