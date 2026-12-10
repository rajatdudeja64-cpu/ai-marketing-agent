"""Meta / Instagram Graph API integration (Stages 4 & 5).

Read-only profile & media helpers plus human-approved image publishing via
Meta's 2-step Media Container API. Never call publish_image_post directly
without passing safety.guardrails.check_instagram_publish_guardrail first.
"""

import os
import time
from urllib.parse import urlparse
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
INSIGHTS_METRICS_PRIMARY = "views,reach,saved,shares,total_interactions"
INSIGHTS_METRICS_FALLBACK = "reach,saved,shares"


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


def _get_access_token(explicit_token: str | None = None) -> str:
    if explicit_token is not None:
        cleaned = str(explicit_token).strip()
        if not cleaned or cleaned in ("PASTE_YOUR_IG_TOKEN_HERE", "YOUR_TOKEN_HERE"):
            raise ValueError("Workspace Instagram access token is missing or invalid.")
        return cleaned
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


def get_instagram_profile(account_id: str | None = None, access_token: str | None = None) -> dict:
    """Fetch read-only Instagram account profile details."""
    token = _get_access_token(access_token)
    node = _resolve_account_node(token, account_id=account_id)
    try:
        return _graph_get(node, token, params={"fields": PROFILE_FIELDS_FULL})
    except RuntimeError:
        return _graph_get(node, token, params={"fields": PROFILE_FIELDS_BASIC})


def list_recent_media(account_id: str | None = None, limit: int = 10, access_token: str | None = None) -> list[dict]:
    """Fetch read-only list of recent Instagram posts."""
    token = _get_access_token(access_token)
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


def get_granted_permissions(access_token: str | None = None) -> list[str]:
    """Return granted Meta permission names for the current access token (read-only)."""
    token = _get_access_token(access_token)
    if token.startswith("IG"):
        return []
    try:
        res = _graph_get("me/permissions", token, base_url=FACEBOOK_GRAPH_BASE)
    except RuntimeError:
        return []
    return sorted(
        str(row.get("permission", ""))
        for row in res.get("data", [])
        if row.get("status") == "granted" and row.get("permission")
    )


def fetch_media_insights(media_id: str, access_token: str | None = None) -> dict:
    """Fetch read-only per-post Instagram Insights (views, reach, saved, shares).

    Degrades gracefully when `instagram_manage_insights` is not yet granted.
    """
    token = _get_access_token(access_token)
    cleaned_id = str(media_id or "").strip()
    if not cleaned_id:
        return {"available": False, "reason": "Missing media ID."}

    data = None
    last_err = ""
    for metric_set in (INSIGHTS_METRICS_PRIMARY, INSIGHTS_METRICS_FALLBACK):
        try:
            data = _graph_get(f"{cleaned_id}/insights", token, params={"metric": metric_set})
            break
        except RuntimeError as e:
            last_err = str(e)
            if "(#10)" in last_err or "permission" in last_err.lower():
                return {
                    "available": False,
                    "reason": "Grant instagram_manage_insights in Meta for Developers to unlock Reach, Views, Saves & Shares.",
                }
            continue

    if not data:
        return {"available": False, "reason": last_err or "Insights unavailable for this post."}

    parsed = {"available": True, "views": 0, "reach": 0, "saved": 0, "shares": 0, "total_interactions": 0}
    for metric in data.get("data", []):
        name = str(metric.get("name", ""))
        values = metric.get("values") or []
        val = values[0].get("value", 0) if values and isinstance(values[0], dict) else 0
        if name in parsed:
            parsed[name] = int(val or 0)
    return parsed


def fetch_instagram_overview(
    account_id: str | None = None,
    media_limit: int = 10,
    include_insights: bool = True,
    access_token: str | None = None,
) -> dict:
    """Fetch read-only profile + recent posts (+ per-post insights when permitted)."""
    profile = get_instagram_profile(account_id=account_id, access_token=access_token)
    media = list_recent_media(account_id=profile.get("id") or account_id, limit=media_limit, access_token=access_token)

    insights_enabled = False
    insights_note = ""
    if include_insights and media:
        perms = get_granted_permissions(access_token=access_token)
        if perms and "instagram_manage_insights" not in perms:
            insights_note = (
                "Likes & Comments are live. To unlock Reach, Views, Saves, and Shares, "
                "enable `instagram_manage_insights` in Meta for Developers → Use cases → Customize → Generate token."
            )
            include_insights = False

    formatted_media = []
    for item in media:
        caption = (item.get("caption") or "").strip()
        media_id = str(item.get("id", ""))
        ins = {}
        if include_insights and media_id:
            ins = fetch_media_insights(media_id, access_token=access_token)
            if ins.get("available"):
                insights_enabled = True
            elif not insights_note and ins.get("reason"):
                insights_note = ins["reason"]
                include_insights = False
        formatted_media.append(
            {
                "Media ID": media_id,
                "Type": item.get("media_type", ""),
                "Caption": (caption[:100] + "...") if len(caption) > 100 else caption,
                "Likes": item.get("like_count", ""),
                "Comments": item.get("comments_count", ""),
                "Reach": ins.get("reach", "") if ins.get("available") else "",
                "Views": ins.get("views", "") if ins.get("available") else "",
                "Saves": ins.get("saved", "") if ins.get("available") else "",
                "Shares": ins.get("shares", "") if ins.get("available") else "",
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
            "insights_enabled": insights_enabled,
        },
        status="COMPLETED",
    )
    return {
        "profile": profile,
        "recent_media": formatted_media,
        "insights_enabled": insights_enabled,
        "insights_note": insights_note,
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
        extras = []
        if post.get("Reach") not in (None, ""):
            extras.append(f"reach: {post['Reach']}")
        if post.get("Views") not in (None, ""):
            extras.append(f"views: {post['Views']}")
        if post.get("Saves") not in (None, ""):
            extras.append(f"saves: {post['Saves']}")
        if post.get("Shares") not in (None, ""):
            extras.append(f"shares: {post['Shares']}")
        extra_str = (" | " + " | ".join(extras)) if extras else ""
        lines.append(
            f"- [{post.get('Type', '')}] {post.get('Caption', '') or '(no caption)'} "
            f"| likes: {post.get('Likes', 'n/a')} | comments: {post.get('Comments', 'n/a')}{extra_str}"
        )
    return "\n".join(lines)


def publish_image_post(
    caption: str,
    image_url: str,
    account_id: str | None = None,
    access_token: str | None = None,
) -> dict:
    """Publish a single image post to Instagram using Meta's 2-step Container API.

    Callers MUST enforce human approval and safety guardrails via
    agents.instagram_agent.execute_approved_instagram_post before invoking this.
    """
    token = _get_access_token(access_token)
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
        "post_type": "IMAGE",
    }


def _looks_like_video_url(url: str) -> bool:
    path = (urlparse(str(url or "")).path or "").lower()
    return path.endswith((".mp4", ".mov", ".m4v"))


def _wait_for_container_ready(
    creation_id: str,
    token: str,
    max_attempts: int = 40,
    sleep_seconds: float = 3.0,
) -> str:
    """Poll Meta container processing status until FINISHED (up to 120s for Reels/Videos)."""
    cid = str(creation_id).strip()
    last_status = "IN_PROGRESS"
    for attempt in range(max_attempts):
        info = _graph_get(cid, token, params={"fields": "status_code,status"})
        code = str(info.get("status_code") or "").upper()
        last_status = code or str(info.get("status") or "UNKNOWN")
        if code in ("FINISHED", "PUBLISHED"):
            return code
        if code in ("ERROR", "EXPIRED"):
            detail = info.get("status") or code
            raise RuntimeError(f"Instagram media container failed ({code}): {detail}")
        if attempt + 1 < max_attempts and sleep_seconds > 0:
            time.sleep(sleep_seconds)
    raise RuntimeError(f"Timed out waiting for Instagram media processing (last status: {last_status}).")


def publish_carousel_post(
    caption: str,
    media_urls: list[str],
    account_id: str | None = None,
    access_token: str | None = None,
) -> dict:
    """Publish a multi-slide Instagram Carousel (2-10 items) via Meta's Container API."""
    token = _get_access_token(access_token)
    node = _resolve_account_node(token, account_id=account_id)
    cleaned_urls = [str(u).strip() for u in (media_urls or []) if str(u).strip()]
    if len(cleaned_urls) < 2 or len(cleaned_urls) > 10:
        raise ValueError("Carousel requires between 2 and 10 media URLs.")

    child_ids: list[str] = []
    for url in cleaned_urls:
        is_vid = _looks_like_video_url(url)
        child_payload = {"is_carousel_item": "true"}
        if is_vid:
            child_payload["media_type"] = "VIDEO"
            child_payload["video_url"] = url
        else:
            child_payload["image_url"] = url
        child = _graph_post(f"{node}/media", token, payload=child_payload)
        cid = child.get("id")
        if not cid:
            raise RuntimeError("Instagram carousel child container did not return an id.")
        if is_vid:
            _wait_for_container_ready(str(cid), token)
        child_ids.append(str(cid))

    parent = _graph_post(
        f"{node}/media",
        token,
        payload={
            "media_type": "CAROUSEL",
            "children": ",".join(child_ids),
            "caption": caption.strip(),
        },
    )
    creation_id = parent.get("id")
    if not creation_id:
        raise RuntimeError("Instagram carousel parent container did not return an id.")

    _wait_for_container_ready(str(creation_id), token)
    published = _graph_post(
        f"{node}/media_publish",
        token,
        payload={"creation_id": str(creation_id)},
    )
    media_id = published.get("id")
    if not media_id:
        raise RuntimeError("Instagram carousel publish did not return a published media id.")

    return {
        "account_id": node,
        "creation_id": str(creation_id),
        "child_ids": child_ids,
        "media_id": str(media_id),
        "post_type": "CAROUSEL",
    }


def publish_story(
    media_url: str,
    is_video: bool = False,
    account_id: str | None = None,
    access_token: str | None = None,
) -> dict:
    """Publish an Instagram Story (image or video) via Meta's Container API."""
    token = _get_access_token(access_token)
    node = _resolve_account_node(token, account_id=account_id)
    cleaned_url = str(media_url or "").strip()
    use_video = bool(is_video) or _looks_like_video_url(cleaned_url)

    payload = {"media_type": "STORIES"}
    if use_video:
        payload["video_url"] = cleaned_url
    else:
        payload["image_url"] = cleaned_url

    container = _graph_post(f"{node}/media", token, payload=payload)
    creation_id = container.get("id")
    if not creation_id:
        raise RuntimeError("Instagram Story container creation did not return an id.")

    _wait_for_container_ready(str(creation_id), token)
    published = _graph_post(
        f"{node}/media_publish",
        token,
        payload={"creation_id": str(creation_id)},
    )
    media_id = published.get("id")
    if not media_id:
        raise RuntimeError("Instagram Story publish did not return a published media id.")

    return {
        "account_id": node,
        "creation_id": str(creation_id),
        "media_id": str(media_id),
        "post_type": "STORIES",
    }


def publish_reel(
    caption: str,
    video_url: str,
    share_to_feed: bool = True,
    cover_url: str | None = None,
    account_id: str | None = None,
    access_token: str | None = None,
) -> dict:
    """Publish an Instagram Reel (vertical MP4 video) via Meta's Container API."""
    token = _get_access_token(access_token)
    node = _resolve_account_node(token, account_id=account_id)

    payload = {
        "media_type": "REELS",
        "video_url": str(video_url or "").strip(),
        "caption": caption.strip(),
        "share_to_feed": "true" if share_to_feed else "false",
    }
    if cover_url and str(cover_url).strip():
        payload["cover_url"] = str(cover_url).strip()

    container = _graph_post(f"{node}/media", token, payload=payload)
    creation_id = container.get("id")
    if not creation_id:
        raise RuntimeError("Instagram Reel container creation did not return an id.")

    _wait_for_container_ready(str(creation_id), token)
    published = _graph_post(
        f"{node}/media_publish",
        token,
        payload={"creation_id": str(creation_id)},
    )
    media_id = published.get("id")
    if not media_id:
        raise RuntimeError("Instagram Reel publish did not return a published media id.")

    return {
        "account_id": node,
        "creation_id": str(creation_id),
        "media_id": str(media_id),
        "post_type": "REELS",
    }
