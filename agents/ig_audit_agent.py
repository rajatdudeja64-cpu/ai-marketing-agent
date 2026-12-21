"""Zero-cost deterministic Instagram Engagement Rate, Virality & Bio-CTA Health Auditor.

Evaluates engagement rate, save/share virality ratio, weekly Reel/Carousel cadence,
and bio-link CTA safety (flagging risky 'DM keyword' prompts that can trigger IG
messaging restrictions) with a 0-100 Account Health Score and 7-day calm blueprint.
"""

from __future__ import annotations

from safety.guardrails import log_activity

SUPPORTED_CTA_MODES = ("LINK_IN_BIO", "DM_KEYWORD", "NONE")


def audit_instagram_account_health(
    followers: int,
    avg_likes: float,
    avg_comments: float = 0.0,
    avg_saves_shares: float = 0.0,
    weekly_reels: int = 2,
    weekly_carousels: int = 1,
    cta_mode: str = "LINK_IN_BIO",
    workspace_id: str | None = None,
) -> dict:
    """Compute Instagram Engagement Rate, Virality Ratio, Account Health Score, and fixes."""
    fol = int(followers)
    if fol <= 0:
        raise ValueError("Follower count must be greater than 0.")
    likes = max(0.0, float(avg_likes))
    comments = max(0.0, float(avg_comments))
    saves_shares = max(0.0, float(avg_saves_shares))
    reels = max(0, min(21, int(weekly_reels)))
    carousels = max(0, min(21, int(weekly_carousels)))
    cta = str(cta_mode or "LINK_IN_BIO").strip().upper()
    if cta not in SUPPORTED_CTA_MODES:
        cta = "LINK_IN_BIO"

    total_interactions = likes + comments + saves_shares
    engagement_rate_pct = round((total_interactions / fol) * 100.0, 2)
    virality_ratio_pct = round((saves_shares / total_interactions) * 100.0, 1) if total_interactions > 0 else 0.0
    weekly_feed_posts = reels + carousels

    # Estimated organic Reel discovery reach multiplier
    reel_boost = 1.45 if reels >= 2 else (1.15 if reels == 1 else 0.75)
    est_reach_per_reel = int(round(max(fol * 0.08, total_interactions * 14.0) * reel_boost))

    score = 0
    fixes: list[str] = []

    # 1. Engagement rate (35 pts)
    if engagement_rate_pct >= 3.5:
        score += 35
    elif engagement_rate_pct >= 1.8:
        score += 26
    elif engagement_rate_pct >= 0.8:
        score += 18
        fixes.append("ENGAGEMENT — Strengthen your first 2-second Reel hook and slide-1 Carousel contrast to lift ER above 2%.")
    else:
        score += 9
        fixes.append("LOW ENGAGEMENT — Shift toward 15-20s problem/solution Reels with crisp captions and native Story polls.")

    # 2. Save/Share Virality Ratio (25 pts)
    if virality_ratio_pct >= 25.0:
        score += 25
    elif virality_ratio_pct >= 12.0:
        score += 18
    else:
        score += 8
        fixes.append("SAVES & SHARES — Add checklist Carousels ('Save this before launching') so non-followers bookmark & share.")

    # 3. Format & Cadence Balance (25 pts)
    if reels >= 2 and carousels >= 1 and weekly_feed_posts <= 5:
        score += 25
    elif reels == 0:
        score += 8
        fixes.append("NO REELS — Reels drive 3x-6x higher non-follower reach than static posts; schedule 2 short Reels/week.")
    elif weekly_feed_posts > 6:
        score += 14
        fixes.append("BURNOUT / OVER-POSTING — Space Feed posts 48 hours apart (2 Reels + 1 Carousel + 3 Stories/week) instead of daily feed spam.")
    else:
        score += 17
        fixes.append("FORMAT MIX — Pair 2 discovery Reels with 1 saveable 5-slide Carousel each week for balanced reach + trust.")

    # 4. Bio-Link CTA Safety Hygiene (15 pts)
    if cta == "LINK_IN_BIO":
        score += 15
    elif cta == "DM_KEYWORD":
        score += 5
        fixes.append("DM RESTRICTION RISK — Replace 'DM us / Comment keyword' automation triggers with clean 'Link in Bio' CTAs to avoid IG messaging restrictions.")
    else:
        score += 7
        fixes.append("MISSING CTA — Add one clear, consistent 'Try Free via Link in Bio' CTA on Slide 5 and Reel endings.")

    score = max(0, min(100, score))
    if score >= 85:
        grade = "A"
    elif score >= 72:
        grade = "B"
    elif score >= 58:
        grade = "C"
    elif score >= 42:
        grade = "D"
    else:
        grade = "F"

    blueprint = [
        "Mon: Interactive Poll Story (Rest Feed)",
        "Tue: 15s Studio Discovery Reel (8:30 PM IST / 3 PM UK / 10 AM EST)",
        "Wed: Re-share Tuesday Reel to Story + Link Sticker",
        "Thu: 5-Slide Saveable Playbook Carousel",
        "Fri: Highlight Story Update (Rest Feed)",
        "Sat: 15s Product Proof / Demo Reel",
        "Sun: Rest Feed or Single Pricing Anchor Post",
    ]

    log_activity(
        "INSTAGRAM_HEALTH_AUDIT_COMPLETED",
        {
            "workspace_id": workspace_id or "default",
            "followers": fol,
            "engagement_rate_pct": engagement_rate_pct,
            "health_score": score,
            "cta_mode": cta,
        },
        status="COMPLETED",
    )

    return {
        "followers": fol,
        "engagement_rate_pct": engagement_rate_pct,
        "virality_ratio_pct": virality_ratio_pct,
        "estimated_reach_per_reel": est_reach_per_reel,
        "health_score": score,
        "grade": grade,
        "cta_mode": cta,
        "weekly_feed_posts": weekly_feed_posts,
        "priority_fixes": fixes,
        "recommended_blueprint": blueprint,
    }
