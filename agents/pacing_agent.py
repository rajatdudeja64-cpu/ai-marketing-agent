"""Smart Google Ads Budget Pacing & Overspend Forecaster (Stage 5.22).

Zero-cost, deterministic financial guardrail calculator that detects over-pacing,
early budget exhaustion, and under-delivery before a campaign blows its hard monthly cap.
"""

from safety.guardrails import log_activity


def forecast_budget_pacing(
    monthly_budget_cap: float,
    spend_to_date: float,
    current_day: int,
    days_in_month: int = 30,
    conversions_to_date: int = 0,
    currency: str = "USD",
    workspace_id: str | None = None,
) -> dict:
    """Compute exact end-of-month spend projection, overspend risk, and safe daily cap."""
    cap = float(monthly_budget_cap)
    spent = float(spend_to_date)
    day = int(current_day)
    total_days = int(days_in_month)
    conversions = int(conversions_to_date)
    cur = (str(currency or "USD").strip().upper() or "USD")[:10]

    if cap <= 0:
        raise ValueError("Monthly budget cap must be greater than 0.")
    if spent < 0:
        raise ValueError("Spend to date cannot be negative.")
    if total_days < 28 or total_days > 31:
        raise ValueError("Days in month must be between 28 and 31.")
    if day < 1 or day > total_days:
        raise ValueError(f"Current day must be between 1 and {total_days}.")
    if conversions < 0:
        raise ValueError("Conversions to date cannot be negative.")

    expected_spend_to_date = round(cap * (day / total_days), 2)
    current_daily_burn = round(spent / day, 2)
    projected_month_end_spend = round(current_daily_burn * total_days, 2)
    projected_variance = round(projected_month_end_spend - cap, 2)
    pacing_index_pct = round((spent / expected_spend_to_date) * 100.0, 1) if expected_spend_to_date > 0 else 0.0

    remaining_budget = round(max(0.0, cap - spent), 2)
    remaining_days = max(0, total_days - day)
    if remaining_budget <= 0:
        recommended_daily_cap = 0.0
    elif remaining_days > 0:
        recommended_daily_cap = round(remaining_budget / remaining_days, 2)
    else:
        recommended_daily_cap = remaining_budget

    if remaining_budget <= 0:
        days_until_exhaustion: float | None = 0.0
    elif current_daily_burn > 0:
        days_until_exhaustion = round(remaining_budget / current_daily_burn, 1)
    else:
        days_until_exhaustion = None

    overspend_pct = round(((projected_month_end_spend - cap) / cap) * 100.0, 1)

    if spent >= cap:
        status = "BUDGET_EXHAUSTED"
        risk_level = "CRITICAL"
    elif pacing_index_pct > 110.0:
        status = "OVER_PACING"
        risk_level = "HIGH" if overspend_pct >= 20.0 else "MEDIUM"
    elif pacing_index_pct < 85.0:
        status = "UNDER_PACING"
        risk_level = "LOW"
    else:
        status = "ON_TRACK"
        risk_level = "HEALTHY"

    pause_recommended = status == "BUDGET_EXHAUSTED" or overspend_pct >= 20.0

    projected_conversions = round((conversions / day) * total_days, 1) if conversions > 0 else 0.0
    current_cpa = round(spent / conversions, 2) if conversions > 0 else None

    recommendations: list[str] = []
    if status == "BUDGET_EXHAUSTED":
        recommendations.append(
            f"Hard monthly cap ({cur} {cap:,.2f}) is already reached. Pause active Google Ads campaigns immediately."
        )
        recommendations.append("Keep Emergency Stop enabled or wait until next month's billing cycle resets.")
    elif status == "OVER_PACING":
        recommendations.append(
            f"Projected to overspend by {cur} {max(0.0, projected_variance):,.2f} ({overspend_pct:+.1f}%). "
            f"Lower your daily cap from {cur} {current_daily_burn:,.2f}/day to {cur} {recommended_daily_cap:,.2f}/day."
        )
        if days_until_exhaustion is not None and days_until_exhaustion < remaining_days:
            recommendations.append(
                f"At your current burn rate, budget runs out in ~{days_until_exhaustion} days "
                f"({round(remaining_days - days_until_exhaustion, 1)} days before month end)."
            )
        if pause_recommended:
            recommendations.append("Run the Spend-Leak Auditor and pause broad-match ad groups immediately.")
    elif status == "UNDER_PACING":
        recommendations.append(
            f"Campaigns are under-spending ({pacing_index_pct}% of ideal pace). "
            f"You can safely raise daily cap up to {cur} {recommended_daily_cap:,.2f}/day across top Exact/Phrase winners."
        )
        recommendations.append("Check ad impressions and search lost IS (rank) before widening match types.")
    else:
        recommendations.append(
            f"Pacing is healthy ({pacing_index_pct}% of target). Maintain ~{cur} {recommended_daily_cap:,.2f}/day "
            "for the rest of the month."
        )

    report = {
        "currency": cur,
        "monthly_budget_cap": round(cap, 2),
        "spend_to_date": round(spent, 2),
        "current_day": day,
        "days_in_month": total_days,
        "remaining_days": remaining_days,
        "expected_spend_to_date": expected_spend_to_date,
        "current_daily_burn": current_daily_burn,
        "projected_month_end_spend": projected_month_end_spend,
        "projected_variance": projected_variance,
        "overspend_pct": overspend_pct,
        "pacing_index_pct": pacing_index_pct,
        "remaining_budget": remaining_budget,
        "recommended_daily_cap": recommended_daily_cap,
        "days_until_exhaustion": days_until_exhaustion,
        "status": status,
        "risk_level": risk_level,
        "pause_recommended": pause_recommended,
        "conversions_to_date": conversions,
        "projected_conversions": projected_conversions,
        "current_cpa": current_cpa,
        "recommendations": recommendations,
    }

    details = {
        "currency": cur,
        "monthly_budget_cap": round(cap, 2),
        "spend_to_date": round(spent, 2),
        "status": status,
        "pacing_index_pct": pacing_index_pct,
        "pause_recommended": pause_recommended,
    }
    if workspace_id:
        details["workspace_id"] = workspace_id
    log_activity("BUDGET_PACING_FORECAST", details, status="WARNING" if pause_recommended else "COMPLETED")
    return report
