"""Instagram Agent — safe caption builder and human-approved post publisher."""

from integrations.instagram import publish_image_post
from safety.guardrails import check_instagram_publish_guardrail, log_activity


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
