"""Meta / Instagram Graph API integration (Stages 4 & 5).

Read-only profile & media helpers plus human-approved image publishing via
Meta's 2-step Media Container API. Never call publish_image_post directly
without passing safety.guardrails.check_instagram_publish_guardrail first.
"""

import os
from dotenv import load_dotenv
import requests
from safety.guardrails import log_activity

load_dotenv()

GRAPH_API_VERSION = "v24.0"
FACEBOOK_GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
INSTAGRAM_GRAPH_BASE = f"https://graph.instagram.com/{GRAPH_API_VERSION}"

PROFILE_FIELDS_FULL = (
    "id,username,name,biography,followers_count,follows_count,media_count,profile_picture_url"
)
PROFILE_FIELDS_BASIC = "id,username,media_count"

MEDIA_FIELDS_FULL = "id,caption,media_type,permalink,timestamp,like_count,comments_count"
MEDIA_FIELDS_BASIC = "id,caption,media_type,permalink,timestamp"


def _get_env_or_secret(key: str) -> str | None:
    load_dotenv(override=False)
    value = os.getenv(key)
    if value and value.strip():
        return value.strip()
    try:
        import streamlit as st
        secret_val = st.secrets.get(key)
        if secret_val and str(secret_val).strip():
            return str(secret_val).strip()
    except Exception:
        pass
    return None


def is_instagram_configured() -> bool:
    """Return True when a non-placeholder INSTAGRAM_ACCESS_TOKEN is available."""
    token = _get_env_or_secret("INSTAGRAM_ACCESS_TOKEN") or ""
    return bool(token) and token not in ("PASTE_YOUR_IG_TOKEN_HERE", "YOUR_TOKEN_HERE")


def _get_access_token() -> str:
    token = _get_env_or_secret("INSTAGRAM_ACCESS_TOKEN")
    if not token or token in ("PASTE_YOUR_IG_TOKEN_HERE", "YOUR_TOKEN_HERE"):
        raise ValueError(
            "INSTAGRAM_ACCESS_TOKEN is missing in your .env file (or Streamlit secrets)."
        )
    return token


def _api_base_for_token(token: str) -> str:
    # Instagram Login tokens start with 'IG'; Unified/Facebook Login tokens start with 'EAA'
    if token.startswith("IG"):
        return INSTAGRAM_GRAPH_BASE
    return FACEBOOK_GRAPH_BASE


def _sanitize_error(message: str, token: str) -> str:
    if token and token in message:
        return message.replace(token, "[REDACTED]")
    return message


def _graph_get(path: str, token: str, params: dict | None = None, base_url: str | None = None) -> dict:
    base = base_url or _api_base_for_token(token)
    url = f"{base}/{path.lstrip('/')}"
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.get(url, headers=headers, params=params or {}, timeout=20)
    if not resp.ok:
        detail = ""
        try:
            err = resp.json().get("error", {})
            detail = err.get("message") or resp.text
        except Exception:
            detail = resp.text
        safe_detail = _sanitize_error(str(detail), token)
        raise RuntimeError(f"Instagram API error ({resp.status_code}): {safe_detail}")
    return resp.json()


def _graph_post(path: str, token: str, payload: dict | None = None, base_url: str | None = None) -> dict:
    base = base_url or _api_base_for_token(token)
    url = f"{base}/{path.lstrip('/')}"
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.post(url, headers=headers, data=payload or {}, timeout=30)
    if not resp.ok:
        detail = ""
        try:
            err = resp.json().get("error", {})
            detail = err.get("message") or resp.text
        except Exception:
            detail = resp.text
        safe_detail = _sanitize_error(str(detail), token)
        raise RuntimeError(f"Instagram API error ({resp.status_code}): {safe_detail}")
    return resp.json()


def _resolve_account_node(token: str, account_id: str | None = None) -> str:
    explicit = (account_id or _get_env_or_secret("INSTAGRAM_ACCOUNT_ID") or "").strip()
    if explicit:
        return explicit
    if token.startswith("IG"):
        return "me"

    # Auto-discover linked Instagram Business Account via Facebook Pages when no ID is set
    pages = _graph_get(
        "me/accounts",
        token,
        params={"fields": "id,name,instagram_business_account{id,username}"},
        base_url=FACEBOOK_GRAPH_BASE,
    )
    for page in pages.get("data", []):
        ig_acc = page.get("instagram_business_account")
        if isinstance(ig_acc, dict) and ig_acc.get("id"):
            return str(ig_acc["id"])
    raise RuntimeError(
        "No linked Instagram account ID found. Set INSTAGRAM_ACCOUNT_ID in .env."
    )


def get_instagram_profile(account_id: str | None = None) -> dict:
    """Fetch read-only Instagram account profile details."""
    token = _get_access_token()
    node = _resolve_account_node(token, account_id=account_id)
    try:
        return _graph_get(node, token, params={"fields": PROFILE_FIELDS_FULL})
    except RuntimeError:
        return _graph_get(node, token, params={"fields": PROFILE_FIELDS_BASIC})


def list_recent_media(account_id: str | None = None, limit: int = 10) -> list[dict]:
    """Fetch read-only list of recent Instagram posts."""
    token = _get_access_token()
    node = _resolve_account_node(token, account_id=account_id)
    safe_limit = max(1, min(int(limit), 50))
    try:
        data = _graph_get(
            f"{node}/media",
            token,
            params={"fields": MEDIA_FIELDS_FULL, "limit": safe_limit},
        )
    except RuntimeError:
        data = _graph_get(
            f"{node}/media",
            token,
            params={"fields": MEDIA_FIELDS_BASIC, "limit": safe_limit},
        )
    return data.get("data", [])


def fetch_instagram_overview(account_id: str | None = None, media_limit: int = 10) -> dict:
    """Fetch read-only profile + recent posts and record a safe audit log entry."""
    profile = get_instagram_profile(account_id=account_id)
    media = list_recent_media(account_id=profile.get("id") or account_id, limit=media_limit)
    formatted_media = []
    for item in media:
        caption = (item.get("caption") or "").strip()
        formatted_media.append(
            {
                "Media ID": item.get("id", ""),
                "Type": item.get("media_type", ""),
                "Caption": (caption[:100] + "...") if len(caption) > 100 else caption,
                "Likes": item.get("like_count", ""),
                "Comments": item.get("comments_count", ""),
                "Timestamp": item.get("timestamp", ""),
                "Permalink": item.get("permalink", ""),
            }
        )
    log_activity(
        "INSTAGRAM_READ_OVERVIEW",
        {
            "username": profile.get("username", ""),
            "account_id": profile.get("id", ""),
            "posts_fetched": len(formatted_media),
        },
        status="COMPLETED",
    )
    return {
        "profile": profile,
        "recent_media": formatted_media,
    }


def summarize_instagram_account(overview: dict | None) -> str:
    """Compact read-only summary of the connected Instagram account for AI agents."""
    if not overview:
        return ""
    profile = overview.get("profile") or {}
    username = profile.get("username", "unknown")
    followers = profile.get("followers_count", "n/a")
    media_count = profile.get("media_count", "n/a")
    lines = [f"Instagram @{username} | followers: {followers} | total posts: {media_count}"]
    for post in (overview.get("recent_media") or [])[:5]:
        lines.append(
            f"- [{post.get('Type', '')}] {post.get('Caption', '') or '(no caption)'} "
            f"| likes: {post.get('Likes', 'n/a')} | comments: {post.get('Comments', 'n/a')}"
        )
    return "\n".join(lines)


def publish_image_post(
    caption: str,
    image_url: str,
    account_id: str | None = None,
) -> dict:
    """Publish a single image post to Instagram using Meta's 2-step Container API.

    Callers MUST enforce human approval and safety guardrails via
    agents.instagram_agent.execute_approved_instagram_post before invoking this.
    """
    token = _get_access_token()
    node = _resolve_account_node(token, account_id=account_id)

    container = _graph_post(
        f"{node}/media",
        token,
        payload={
            "image_url": image_url.strip(),
            "caption": caption.strip(),
        },
    )
    creation_id = container.get("id")
    if not creation_id:
        raise RuntimeError("Instagram media container creation did not return an id.")

    published = _graph_post(
        f"{node}/media_publish",
        token,
        payload={"creation_id": str(creation_id)},
    )
    media_id = published.get("id")
    if not media_id:
        raise RuntimeError("Instagram media publish did not return a published media id.")

    return {
        "account_id": node,
        "creation_id": str(creation_id),
        "media_id": str(media_id),
    }
