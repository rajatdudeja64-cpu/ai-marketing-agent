"""Performance Monitoring & AI Optimization Agent (Stage 6 — Read-Only).

Computes deterministic KPIs from loaded Google Ads and Instagram data, then asks
Gemini for prioritized optimization recommendations. Never modifies campaigns,
budgets, or Instagram posts.
"""

import json

from agents.ads_agent import summarize_live_campaigns
from agents.llm import ask_gemini_json
from database.db import save_performance_snapshot
from integrations.instagram import summarize_instagram_account
from safety.guardrails import get_default_db_path, log_activity


def _to_float(value) -> float:
    if value in (None, ""):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = str(value).replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _to_int(value) -> int:
    return int(_to_float(value))


def compute_performance_snapshot(
    live_campaigns: list[dict] | None = None,
    instagram_overview: dict | None = None,
) -> dict:
    """Compute exact, deterministic cross-channel KPIs from loaded data."""
    campaigns = live_campaigns or []
    enabled = sum(1 for c in campaigns if str(c.get("Status", "")).upper() == "ENABLED")
    paused = sum(1 for c in campaigns if str(c.get("Status", "")).upper() == "PAUSED")
    impressions = sum(_to_int(c.get("Impressions (30d)")) for c in campaigns)
    clicks = sum(_to_int(c.get("Clicks (30d)")) for c in campaigns)
    cost = round(sum(_to_float(c.get("Cost (30d)")) for c in campaigns), 2)
    ctr = round((clicks / impressions) * 100.0, 2) if impressions > 0 else 0.0
    avg_cpc = round(cost / clicks, 2) if clicks > 0 else 0.0

    underperforming = []
    for c in campaigns:
        status = str(c.get("Status", "")).upper()
        c_impr = _to_int(c.get("Impressions (30d)"))
        c_clicks = _to_int(c.get("Clicks (30d)"))
        c_cost = _to_float(c.get("Cost (30d)"))
        c_ctr = round((c_clicks / c_impr) * 100.0, 2) if c_impr > 0 else 0.0
        if status == "ENABLED" and c_impr >= 100 and c_ctr < 1.0:
            underperforming.append(
                f"{c.get('Campaign Name', 'Unnamed')} (Low CTR: {c_ctr:.2f}% across {c_impr:,} impressions)"
            )
        elif status == "ENABLED" and c_cost > 0 and c_clicks == 0:
            underperforming.append(
                f"{c.get('Campaign Name', 'Unnamed')} (Spent {c_cost:,.2f} with 0 clicks)"
            )

    ig_profile = (instagram_overview or {}).get("profile") or {}
    ig_media = (instagram_overview or {}).get("recent_media") or []
    followers = _to_int(ig_profile.get("followers_count"))
    total_posts = _to_int(ig_profile.get("media_count"))
    sampled_posts = len(ig_media)
    total_likes = sum(_to_int(p.get("Likes")) for p in ig_media)
    total_comments = sum(_to_int(p.get("Comments")) for p in ig_media)
    total_reach = sum(_to_int(p.get("Reach")) for p in ig_media)
    total_views = sum(_to_int(p.get("Views")) for p in ig_media)
    total_saves = sum(_to_int(p.get("Saves")) for p in ig_media)
    total_shares = sum(_to_int(p.get("Shares")) for p in ig_media)
    avg_engagement = (
        round((total_likes + total_comments + total_saves + total_shares) / sampled_posts, 2)
        if sampled_posts > 0
        else 0.0
    )
    engagement_rate = (
        round((avg_engagement / followers) * 100.0, 2)
        if followers > 0 and sampled_posts > 0
        else 0.0
    )

    return {
        "google_ads": {
            "loaded": bool(campaigns),
            "total_campaigns": len(campaigns),
            "enabled_campaigns": enabled,
            "paused_campaigns": paused,
            "impressions_30d": impressions,
            "clicks_30d": clicks,
            "ctr_percent": ctr,
            "cost_30d": cost,
            "avg_cpc_30d": avg_cpc,
            "underperforming_campaigns": underperforming,
        },
        "instagram": {
            "loaded": bool(ig_profile),
            "username": ig_profile.get("username", ""),
            "followers": followers,
            "total_posts": total_posts,
            "sampled_posts": sampled_posts,
            "total_likes": total_likes,
            "total_comments": total_comments,
            "total_reach": total_reach,
            "total_views": total_views,
            "total_saves": total_saves,
            "total_shares": total_shares,
            "insights_enabled": bool((instagram_overview or {}).get("insights_enabled")),
            "avg_engagement_per_post": avg_engagement,
            "engagement_rate_percent": engagement_rate,
        },
    }


def run_analytics_agent(
    business: dict,
    live_campaigns: list[dict] | None = None,
    instagram_overview: dict | None = None,
    workspace_id: str = "default",
) -> dict:
    """Analyze loaded Google Ads & Instagram performance and return read-only recommendations."""
    snapshot = compute_performance_snapshot(live_campaigns, instagram_overview)
    gads_summary = summarize_live_campaigns(live_campaigns or [], limit=25)
    ig_summary = summarize_instagram_account(instagram_overview)

    prompt = f"""
You are the Performance Monitoring & Optimization Agent in an autonomous marketing platform.
You are strictly READ-ONLY: provide analysis and actionable recommendations for human approval.
Never invent metrics that contradict the verified KPI snapshot below.

Return ONLY valid JSON with these exact keys:
- "executive_summary": string (2 concise sentences summarizing current marketing health)
- "health_score": integer from 1 to 100
- "top_wins": list of 2 to 3 short strings
- "priority_recommendations": list of 4 objects, each with:
  - "channel": "Google Ads" | "Instagram" | "Cross-Channel"
  - "priority": "High" | "Medium" | "Low"
  - "action": string (specific, practical next action)
  - "expected_impact": string (concise expected result)
  - "requires_approval": boolean (true if it spends money, edits live ads, or publishes content)
- "next_7_day_checklist": list of 3 short actionable checklist items

Business:
- Name: {business.get('name', '')}
- Product/Service: {business.get('product', '')}
- Audience: {business.get('audience', '')}
- Goal: {business.get('goal', '')}
- Currency: {business.get('currency', 'INR')}

Verified KPI Snapshot:
{json.dumps(snapshot, ensure_ascii=False)}

Google Ads Sample:
{gads_summary or "None loaded."}

Instagram Account Sample:
{ig_summary or "None loaded."}
"""
    raw = ask_gemini_json(prompt)

    score_raw = raw.get("health_score", 50)
    try:
        score = max(1, min(100, int(float(score_raw))))
    except (TypeError, ValueError):
        score = 50

    recs = raw.get("priority_recommendations")
    if not isinstance(recs, list):
        recs = []
    normalized_recs = []
    for item in recs:
        if not isinstance(item, dict):
            continue
        normalized_recs.append(
            {
                "Channel": str(item.get("channel", "Cross-Channel")),
                "Priority": str(item.get("priority", "Medium")),
                "Recommended Action": str(item.get("action", "")),
                "Expected Impact": str(item.get("expected_impact", "")),
                "Requires Approval": "Yes" if item.get("requires_approval", True) else "No",
            }
        )

    top_wins = raw.get("top_wins") if isinstance(raw.get("top_wins"), list) else []
    checklist = (
        raw.get("next_7_day_checklist")
        if isinstance(raw.get("next_7_day_checklist"), list)
        else []
    )
    analysis = {
        "executive_summary": str(raw.get("executive_summary") or "Performance snapshot analyzed."),
        "health_score": score,
        "top_wins": [str(w) for w in top_wins if str(w).strip()],
        "priority_recommendations": normalized_recs,
        "next_7_day_checklist": [str(c) for c in checklist if str(c).strip()],
    }

    snapshot_id = save_performance_snapshot(
        business_name=business.get("name", ""),
        snapshot=snapshot,
        health_score=score,
        executive_summary=analysis["executive_summary"],
        workspace_id=workspace_id,
        db_path=get_default_db_path(),
    )
    log_activity(
        "ANALYTICS_AGENT",
        {
            "business": business.get("name", ""),
            "google_ads_campaigns": snapshot["google_ads"]["total_campaigns"],
            "instagram_connected": snapshot["instagram"]["loaded"],
            "health_score": score,
            "recommendations": len(normalized_recs),
            "snapshot_id": snapshot_id,
        },
        status="COMPLETED",
    )
    return {
        "snapshot_id": snapshot_id,
        "snapshot": snapshot,
        "analysis": analysis,
    }
