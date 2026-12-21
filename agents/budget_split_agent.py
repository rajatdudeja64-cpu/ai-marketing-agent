"""Zero-cost Cross-Channel Ad Budget Allocator & Guardrail Cap Planner (Google Ads + Instagram)."""

from __future__ import annotations

import csv
import io
from safety.guardrails import log_activity

SUPPORTED_CURRENCIES = ("USD", "GBP", "EUR", "INR")
SUPPORTED_GOALS = ("LEADS", "SALES", "BRAND_AWARENESS")
SUPPORTED_BUSINESS_TYPES = ("LOCAL_SERVICE", "SAAS_B2B", "ECOMMERCE", "COACH_CREATOR")

# Base Google Ads share (%) before goal & video adjustments
_BASE_GOOGLE_SHARE = {
    "LOCAL_SERVICE": 70,
    "SAAS_B2B": 65,
    "ECOMMERCE": 55,
    "COACH_CREATOR": 35,
}

_GOAL_GOOGLE_DELTA = {
    "LEADS": 5,
    "SALES": 0,
    "BRAND_AWARENESS": -20,
}

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: object) -> str:
    txt = str(value if value is not None else "").replace("\r", " ").replace("\n", " ").strip()
    if txt and txt[0] in _FORMULA_PREFIXES:
        return "'" + txt
    return txt


def _build_budget_plan_csv(report: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Channel",
            "Allocation (%)",
            "Hard Monthly Cap",
            "Hard Daily Cap",
            "Currency",
            "Default Launch State",
            "Primary Campaign Focus",
        ]
    )
    writer.writerow(
        [
            "Google Ads (Search)",
            f"{report['google_ads_share_pct']}%",
            f"{report['google_monthly_cap']:.2f}",
            f"{report['google_daily_cap']:.2f}",
            _safe_csv_cell(report["currency"]),
            "PAUSED",
            _safe_csv_cell(report["google_campaign_focus"]),
        ]
    )
    writer.writerow(
        [
            "Instagram (Reels & Carousels)",
            f"{report['instagram_share_pct']}%",
            f"{report['instagram_monthly_cap']:.2f}",
            f"{report['instagram_daily_cap']:.2f}",
            _safe_csv_cell(report["currency"]),
            "DRAFT",
            _safe_csv_cell(report["instagram_content_focus"]),
        ]
    )
    return buf.getvalue()


def allocate_cross_channel_budget(
    *,
    monthly_budget: float,
    goal: str = "LEADS",
    business_type: str = "LOCAL_SERVICE",
    currency: str = "USD",
    avg_cpc: float = 2.5,
    has_video_assets: bool = True,
    hard_daily_cap_override: float | None = None,
    workspace_id: str | None = None,
) -> dict:
    """Split a monthly marketing budget across Google Ads (PAUSED) & Instagram (DRAFT) with hard caps."""
    budget = float(monthly_budget)
    if budget < 50:
        raise ValueError("monthly_budget must be at least 50.")

    cpc = float(avg_cpc)
    if cpc <= 0:
        raise ValueError("avg_cpc must be greater than 0.")

    norm_goal = str(goal or "LEADS").strip().upper().replace(" ", "_")
    if norm_goal not in SUPPORTED_GOALS:
        norm_goal = "LEADS"

    norm_biz = str(business_type or "LOCAL_SERVICE").strip().upper().replace(" ", "_").replace("/", "_")
    if norm_biz not in SUPPORTED_BUSINESS_TYPES:
        norm_biz = "LOCAL_SERVICE"

    norm_cur = str(currency or "USD").strip().upper()
    if norm_cur not in SUPPORTED_CURRENCIES:
        norm_cur = "USD"

    google_pct = _BASE_GOOGLE_SHARE[norm_biz] + _GOAL_GOOGLE_DELTA[norm_goal]
    if not has_video_assets:
        google_pct += 10
    google_pct = max(20, min(85, int(google_pct)))
    ig_pct = 100 - google_pct

    google_monthly = round(budget * (google_pct / 100.0), 2)
    ig_monthly = round(budget - google_monthly, 2)
    google_daily = round(google_monthly / 30.0, 2)
    ig_daily = round(ig_monthly / 30.0, 2)
    combined_daily = round(google_daily + ig_daily, 2)

    guardrail_warnings: list[str] = []
    cap_clamped = False
    if hard_daily_cap_override is not None:
        override = float(hard_daily_cap_override)
        if override <= 0:
            raise ValueError("hard_daily_cap_override must be greater than 0.")
        if combined_daily > override:
            cap_clamped = True
            scale = override / combined_daily
            google_daily = round(google_daily * scale, 2)
            ig_daily = round(max(0.0, override - google_daily), 2)
            google_monthly = round(google_daily * 30.0, 2)
            ig_monthly = round(ig_daily * 30.0, 2)
            combined_daily = round(google_daily + ig_daily, 2)
            guardrail_warnings.append(
                f"HARD DAILY CAP ENFORCED — Daily caps clamped to {norm_cur} {override:,.2f}/day "
                f"(effective monthly cap {norm_cur} {google_monthly + ig_monthly:,.2f})."
            )

    if budget < 300 and norm_cur in ("USD", "GBP", "EUR"):
        guardrail_warnings.append(
            "LEAN BUDGET — Under 300/month, prioritize Exact-Match Google Search + organic Instagram Reels before boosting paid Instagram ads."
        )
    if not has_video_assets:
        guardrail_warnings.append(
            "NO SHORT VIDEO ASSETS — Shifted +10% to high-intent Google Search; pair with 5-slide saveable Instagram Carousels until Reels are ready."
        )
    if cpc > google_daily and google_daily > 0:
        guardrail_warnings.append(
            f"CPC > DAILY CAP — Avg CPC ({norm_cur} {cpc:.2f}) exceeds Google daily cap ({norm_cur} {google_daily:.2f}); tighten to long-tail [Exact] keywords."
        )

    est_google_clicks = int(round(google_monthly / cpc))
    # Conservative CPM-equivalent estimate for combined organic+promoted Reels/Carousels reach
    cpm_factor = 6.0 if norm_cur in ("USD", "GBP", "EUR") else 220.0
    est_ig_reach = int(round((ig_monthly / cpm_factor) * 1000))

    google_focus = (
        "High-Intent [Exact] & \"Phrase\" Search + Blocking Negative Keywords (Starts PAUSED)"
        if norm_goal in ("LEADS", "SALES")
        else "Brand + Category Discovery Search with Hard Daily Cap (Starts PAUSED)"
    )
    ig_focus = (
        "2 Discovery Reels + 1 Saveable Carousel + 3 Stories/wk · Link-in-Bio CTA (Starts DRAFT)"
        if has_video_assets
        else "2 Saveable 5-Slide Carousels + 3 Interactive Stories/wk · Link-in-Bio CTA (Starts DRAFT)"
    )

    report = {
        "currency": norm_cur,
        "goal": norm_goal,
        "business_type": norm_biz,
        "requested_monthly_budget": round(budget, 2),
        "effective_monthly_cap": round(google_monthly + ig_monthly, 2),
        "combined_daily_cap": combined_daily,
        "cap_clamped": cap_clamped,
        "google_ads_share_pct": google_pct,
        "instagram_share_pct": ig_pct,
        "google_monthly_cap": google_monthly,
        "google_daily_cap": google_daily,
        "instagram_monthly_cap": ig_monthly,
        "instagram_daily_cap": ig_daily,
        "avg_cpc": round(cpc, 2),
        "estimated_monthly_google_clicks": est_google_clicks,
        "estimated_monthly_ig_reach": est_ig_reach,
        "google_default_status": "PAUSED",
        "instagram_default_status": "DRAFT",
        "google_campaign_focus": google_focus,
        "instagram_content_focus": ig_focus,
        "guardrail_warnings": guardrail_warnings,
    }
    report["budget_plan_csv"] = _build_budget_plan_csv(report)

    log_activity(
        "CROSS_CHANNEL_BUDGET_ALLOCATED",
        {
            "workspace_id": workspace_id or "default",
            "currency": norm_cur,
            "goal": norm_goal,
            "business_type": norm_biz,
            "google_ads_share_pct": google_pct,
            "instagram_share_pct": ig_pct,
            "effective_monthly_cap": report["effective_monthly_cap"],
        },
        status="COMPLETED",
    )
    return report
