"""Zero-cost deterministic Google Ads Break-Even ROAS & Max-CPC Profit Calculator.

Helps founders, e-commerce brands, and PPC agencies know their exact break-even ROAS,
break-even CPA, max profitable CPC, and safe target CPC (25% margin buffer) before bidding.
"""

from __future__ import annotations

from safety.guardrails import log_activity

_SUPPORTED_CURRENCIES = {"USD", "GBP", "EUR", "INR"}


def calculate_roas_and_max_cpc(
    avg_order_value: float,
    gross_margin_pct: float,
    conversion_rate_pct: float,
    monthly_ad_spend: float = 2000.0,
    current_cpc: float = 2.5,
    currency: str = "USD",
    workspace_id: str | None = None,
) -> dict:
    """Compute break-even ROAS, max profitable CPC, safe target CPC, and monthly net profit."""
    aov = float(avg_order_value)
    margin_pct = float(gross_margin_pct)
    conv_pct = float(conversion_rate_pct)
    spend = max(0.0, float(monthly_ad_spend))
    cpc = float(current_cpc)

    if aov <= 0:
        raise ValueError("Average order value / customer LTV must be greater than 0.")
    if margin_pct <= 0 or margin_pct > 100:
        raise ValueError("Gross profit margin (%) must be between 0.1 and 100.")
    if conv_pct <= 0 or conv_pct > 100:
        raise ValueError("Landing page conversion rate (%) must be between 0.1 and 100.")
    if cpc <= 0:
        raise ValueError("Current average CPC must be greater than 0.")

    cur = str(currency or "USD").strip().upper()
    if cur not in _SUPPORTED_CURRENCIES:
        cur = "USD"

    margin_ratio = margin_pct / 100.0
    conv_ratio = conv_pct / 100.0

    gross_profit_per_sale = round(aov * margin_ratio, 2)
    break_even_cpa = gross_profit_per_sale
    break_even_roas = round(1.0 / margin_ratio, 2)
    max_profitable_cpc = round(break_even_cpa * conv_ratio, 2)
    safe_target_cpc = round(max_profitable_cpc * 0.75, 2)

    est_clicks = int(round(spend / cpc)) if spend > 0 else 0
    est_orders = round(est_clicks * conv_ratio, 1)
    est_revenue = round(est_orders * aov, 2)
    est_gross_profit = round(est_orders * gross_profit_per_sale, 2)
    projected_net_profit = round(est_gross_profit - spend, 2)
    projected_roas = round(est_revenue / spend, 2) if spend > 0 else 0.0

    if cpc <= safe_target_cpc:
        status = "PROFITABLE"
    elif cpc <= max_profitable_cpc:
        status = "BREAK_EVEN_RISK"
    else:
        status = "LOSING_MONEY"

    recommendations: list[str] = []
    if status == "LOSING_MONEY":
        recommendations.append(
            f"CPC GUARDRAIL ALERT: Current CPC ({cur} {cpc:.2f}) exceeds your max break-even CPC ({cur} {max_profitable_cpc:.2f}). "
            f"Lower bids to <= {cur} {safe_target_cpc:.2f} or raise landing-page conversion rate before scaling."
        )
    elif status == "BREAK_EVEN_RISK":
        recommendations.append(
            f"THIN MARGIN BUFFER: Current CPC ({cur} {cpc:.2f}) is close to break-even ({cur} {max_profitable_cpc:.2f}). "
            f"Target <= {cur} {safe_target_cpc:.2f} to lock in a 25% profit cushion."
        )
    else:
        recommendations.append(
            f"PROFITABLE UNIT ECONOMICS: Current CPC ({cur} {cpc:.2f}) stays safely under your {cur} {safe_target_cpc:.2f} target cap "
            f"(projected {projected_roas:.2f}x ROAS vs {break_even_roas:.2f}x break-even)."
        )

    if conv_pct < 2.0:
        recommendations.append(
            "CONVERSION LEVER: Raising landing-page conversion rate from under 2% to 3% increases your max profitable CPC by 50%+."
        )

    log_activity(
        "ROAS_PROFIT_CALCULATED",
        {
            "workspace_id": workspace_id or "default",
            "currency": cur,
            "break_even_roas": break_even_roas,
            "max_profitable_cpc": max_profitable_cpc,
            "status": status,
        },
        status="COMPLETED",
    )

    return {
        "currency": cur,
        "avg_order_value": round(aov, 2),
        "gross_margin_pct": round(margin_pct, 2),
        "conversion_rate_pct": round(conv_pct, 2),
        "monthly_ad_spend": round(spend, 2),
        "current_cpc": round(cpc, 2),
        "gross_profit_per_sale": gross_profit_per_sale,
        "break_even_cpa": break_even_cpa,
        "break_even_roas": break_even_roas,
        "max_profitable_cpc": max_profitable_cpc,
        "safe_target_cpc": safe_target_cpc,
        "estimated_monthly_clicks": est_clicks,
        "estimated_monthly_orders": est_orders,
        "estimated_monthly_revenue": est_revenue,
        "estimated_monthly_gross_profit": est_gross_profit,
        "projected_net_profit": projected_net_profit,
        "projected_roas": projected_roas,
        "status": status,
        "recommendations": recommendations,
    }
