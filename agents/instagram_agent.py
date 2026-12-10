"""Instagram Agent — safe caption builder and human-approved post publisher."""

from integrations.instagram import (
    publish_carousel_post,
    publish_image_post,
    publish_reel,
    publish_story,
)
from safety.guardrails import (
    check_instagram_media_guardrail,
    check_instagram_publish_guardrail,
    log_activity,
)


def build_instagram_caption(caption: str, hashtags: list[str] | None = None) -> str:
    """Combine post caption and hashtags cleanly without duplicating existing tags."""
    base = (caption or "").strip()
    tags = []
    seen = set()
    existing_lower = base.lower()
    for raw in hashtags or []:
        tag = str(raw).strip()
        if not tag:
            continue
        if not tag.startswith("#"):
            tag = f"#{tag.lstrip('#')}"
        key = tag.lower()
        if key not in seen and key not in existing_lower:
            seen.add(key)
            tags.append(tag)
    if not tags:
        return base
    return f"{base}\n\n{' '.join(tags)}" if base else " ".join(tags)


def execute_approved_instagram_post(
    caption: str,
    image_url: str,
    account_id: str | None = None,
    human_approved: bool = False,
    emergency_stop: bool = False,
) -> dict:
    """Re-verify safety guardrails & explicit human approval, then publish one image post."""
    allowed, msg = check_instagram_publish_guardrail(
        caption=caption,
        image_url=image_url,
        human_approved=human_approved,
        emergency_stop=emergency_stop,
    )
    if not allowed:
        return {"success": False, "message": msg}

    result = publish_image_post(
        caption=caption.strip(),
        image_url=image_url.strip(),
        account_id=(account_id or "").strip() or None,
    )
    log_activity(
        "INSTAGRAM_POST_PUBLISHED",
        {
            "account_id": result["account_id"],
            "creation_id": result["creation_id"],
            "media_id": result["media_id"],
            "caption_length": len(caption.strip()),
        },
        status="EXECUTED",
    )
    return {
        "success": True,
        "message": f"Published Instagram post successfully! Media ID: {result['media_id']}",
        "data": result,
    }


def execute_approved_instagram_media(
    post_type: str,
    caption: str,
    media_urls: list[str],
    account_id: str | None = None,
    share_to_feed: bool = True,
    is_story_video: bool = False,
    cover_url: str | None = None,
    human_approved: bool = False,
    emergency_stop: bool = False,
    access_token: str | None = None,
) -> dict:
    """Re-verify safety guardrails & explicit human approval, then publish Image, Carousel, Story, or Reel."""
    fmt = str(post_type or "IMAGE").upper().strip()
    allowed, msg = check_instagram_media_guardrail(
        post_type=fmt,
        caption=caption,
        media_urls=media_urls,
        human_approved=human_approved,
        emergency_stop=emergency_stop,
    )
    if not allowed:
        return {"success": False, "message": msg}

    cleaned_urls = [str(u).strip() for u in media_urls if str(u).strip()]
    cleaned_account = (account_id or "").strip() or None

    if fmt == "IMAGE":
        result = publish_image_post(
            caption=caption.strip(),
            image_url=cleaned_urls[0],
            account_id=cleaned_account,
            access_token=access_token,
        )
        friendly = "Single Image post"
    elif fmt == "CAROUSEL":
        result = publish_carousel_post(
            caption=caption.strip(),
            media_urls=cleaned_urls,
            account_id=cleaned_account,
            access_token=access_token,
        )
        friendly = f"{len(cleaned_urls)}-slide Carousel"
    elif fmt == "STORIES":
        result = publish_story(
            media_url=cleaned_urls[0],
            is_video=is_story_video,
            account_id=cleaned_account,
            access_token=access_token,
        )
        friendly = "Story"
    else:
        result = publish_reel(
            caption=caption.strip(),
            video_url=cleaned_urls[0],
            share_to_feed=share_to_feed,
            cover_url=(cover_url or "").strip() or None,
            account_id=cleaned_account,
            access_token=access_token,
        )
        friendly = "Reel"

    log_activity(
        "INSTAGRAM_POST_PUBLISHED",
        {
            "post_type": fmt,
            "media_count": len(cleaned_urls),
            "account_id": result["account_id"],
            "creation_id": result["creation_id"],
            "media_id": result["media_id"],
            "caption_length": len((caption or "").strip()),
        },
        status="EXECUTED",
    )
    return {
        "success": True,
        "message": f"Published Instagram {friendly} successfully! Media ID: {result['media_id']}",
        "data": result,
    }
