"""Controlled Optimization Agent (Stage 10 — Human-Approved Spend-Protection Actions).

Executes only explicitly human-approved risk-reducing optimizations on Google Ads:
1. Pause an underperforming campaign.
2. Add campaign-level negative keywords to block wasted spend.

Never increases budgets, never enables paused campaigns, and never runs without approval.
"""

from integrations.google_ads import add_campaign_negative_keywords, pause_campaign
from safety.guardrails import check_optimization_guardrail, log_activity


def execute_approved_pause_campaign(
    customer_id: str,
    login_customer_id: str,
    campaign_id: str,
    campaign_name: str = "",
    human_approved: bool = False,
    emergency_stop: bool = False,
) -> dict:
    """Re-verify guardrails and explicit human approval, then pause a Google Ads campaign."""
    allowed, msg = check_optimization_guardrail(
        action_type="PAUSE_CAMPAIGN",
        campaign_id=campaign_id,
        human_approved=human_approved,
        emergency_stop=emergency_stop,
    )
    if not allowed:
        return {"success": False, "message": msg}

    result = pause_campaign(
        customer_id=customer_id,
        login_customer_id=login_customer_id,
        campaign_id=campaign_id,
    )
    log_activity(
        "OPTIMIZATION_CAMPAIGN_PAUSED",
        {
            "customer_id": customer_id,
            "campaign_id": result["campaign_id"],
            "campaign_name": campaign_name,
            "campaign_resource": result["campaign_resource"],
            "status": "PAUSED",
        },
        status="EXECUTED",
    )
    return {
        "success": True,
        "message": f"Campaign {campaign_name or result['campaign_id']} has been safely PAUSED.",
        "data": result,
    }


def execute_approved_negative_keywords(
    customer_id: str,
    login_customer_id: str,
    campaign_id: str,
    negative_keywords: list[str],
    campaign_name: str = "",
    human_approved: bool = False,
    emergency_stop: bool = False,
) -> dict:
    """Re-verify guardrails and explicit human approval, then add negative keywords."""
    allowed, msg = check_optimization_guardrail(
        action_type="ADD_NEGATIVE_KEYWORDS",
        campaign_id=campaign_id,
        human_approved=human_approved,
        emergency_stop=emergency_stop,
    )
    if not allowed:
        return {"success": False, "message": msg}

    cleaned = [str(k).strip() for k in (negative_keywords or []) if str(k).strip()]
    if not cleaned:
        return {"success": False, "message": "BLOCKED: Enter at least one negative keyword to add."}

    result = add_campaign_negative_keywords(
        customer_id=customer_id,
        login_customer_id=login_customer_id,
        campaign_id=campaign_id,
        negative_keywords=cleaned,
    )
    log_activity(
        "OPTIMIZATION_NEGATIVES_ADDED",
        {
            "customer_id": customer_id,
            "campaign_id": result["campaign_id"],
            "campaign_name": campaign_name,
            "negative_keywords_added": result["negative_keywords_added"],
        },
        status="EXECUTED",
    )
    return {
        "success": True,
        "message": (
            f"Added {result['negative_keywords_added']} phrase-match negative keyword(s) "
            f"to {campaign_name or result['campaign_id']}."
        ),
        "data": result,
    }
