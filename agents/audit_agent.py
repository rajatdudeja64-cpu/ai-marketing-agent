"""Google Ads Spend-Leak & Negative Keyword Auditor (Stage 5.18).

Pure, deterministic, $0-cost diagnostic engine that scores Google Ads spend
efficiency, flags broad-match and non-buyer keyword leaks, estimates monthly
and annual wasted spend across USD/GBP/EUR/INR, and generates a ready-to-import
blocking negative keyword list.
"""

from safety.guardrails import log_activity

SUPPORTED_CURRENCIES = ("USD", "GBP", "EUR", "INR")
SUPPORTED_INDUSTRIES = (
    "SaaS / B2B",
    "E-Commerce / D2C",
    "Local Service",
    "Agency / Consulting",
    "General",
)

_WASTE_TRIGGERS = (
    "free",
    "job",
    "jobs",
    "salary",
    "internship",
    "career",
    "course",
    "tutorial",
    "pdf",
    "diy",
    "cheap",
    "login",
    "youtube",
    "reddit",
    "wiki",
    "definition",
    "what is",
    "how to",
    "template",
    "resume",
    "crack",
    "torrent",
)

_UNIVERSAL_NEGATIVES = [
    "free",
    "jobs",
    "internship",
    "salary",
    "career",
    "tutorial",
    "course",
    "pdf",
    "youtube",
    "reddit",
    "definition",
    "login",
]

_INDUSTRY_NEGATIVES = {
    "SaaS / B2B": ["open source", "github", "student discount", "crack", "template", "api docs"],
    "E-Commerce / D2C": ["diy", "second hand", "used", "wholesale", "alibaba", "cheap"],
    "Local Service": ["diy", "how to fix", "training", "certification", "salary", "cheap"],
    "Agency / Consulting": ["intern", "freelance jobs", "free template", "case study pdf", "course", "salary"],
    "General": ["diy", "cheap", "template", "used", "what is", "how to"],
}


def parse_keyword_list(raw_keywords: str | list[str] | None) -> list[str]:
    """Normalize newline- or comma-separated keywords into a deduplicated list."""
    if raw_keywords is None:
        return []
    if isinstance(raw_keywords, str):
        parts = [
            chunk.strip()
            for line in raw_keywords.splitlines()
            for chunk in line.split(",")
            if chunk.strip()
        ]
    else:
        parts = [str(item).strip() for item in raw_keywords if str(item).strip()]

    cleaned: list[str] = []
    seen: set[str] = set()
    for kw in parts:
        key = kw.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(kw)
    return cleaned


def audit_google_ads_spend(
    monthly_spend: float,
    avg_cpc: float,
    ctr_percent: float,
    conversion_rate_percent: float,
    keywords: str | list[str] | None = None,
    currency: str = "USD",
    industry: str = "SaaS / B2B",
    workspace_id: str | None = None,
) -> dict:
    """Analyze Google Ads efficiency, flag keyword leaks, and return negative blockers."""
    spend = float(monthly_spend)
    cpc = float(avg_cpc)
    ctr = float(ctr_percent)
    conv = float(conversion_rate_percent)

    if spend <= 0:
        raise ValueError("Monthly Google Ads spend must be greater than 0.")
    if cpc <= 0:
        raise ValueError("Average CPC must be greater than 0.")
    if not (0.0 <= ctr <= 100.0):
        raise ValueError("CTR (%) must be between 0 and 100.")
    if not (0.0 <= conv <= 100.0):
        raise ValueError("Conversion Rate (%) must be between 0 and 100.")

    cur = str(currency or "USD").upper().strip()
    if cur not in SUPPORTED_CURRENCIES:
        cur = "USD"
    ind = str(industry or "SaaS / B2B").strip()
    if ind not in SUPPORTED_INDUSTRIES:
        ind = "General"

    kw_list = parse_keyword_list(keywords)
    flagged: list[dict] = []
    waste_pct = 6.0  # Baseline search-term leakage before negative pruning
    priority_fixes: list[str] = []

    # 1. Keyword intent & broad-match inspection
    broad_count = 0
    trigger_count = 0
    detected_triggers: list[str] = []
    for kw in kw_list:
        lower_kw = kw.lower()
        words = [w for w in lower_kw.split() if w]
        matched_trigger = next((t for t in _WASTE_TRIGGERS if t in lower_kw), None)
        if matched_trigger:
            trigger_count += 1
            detected_triggers.append(matched_trigger)
            flagged.append(
                {
                    "Keyword": kw,
                    "Severity": "HIGH",
                    "Issue": f"Contains non-buyer intent term ('{matched_trigger}') that drains budget on freebie/job seekers.",
                }
            )
        elif len(words) == 1:
            broad_count += 1
            flagged.append(
                {
                    "Keyword": kw,
                    "Severity": "MEDIUM",
                    "Issue": "Single-word broad keyword — attracts unqualified clicks; switch to 2–4 word Exact/Phrase intent.",
                }
            )

    if kw_list:
        broad_ratio = broad_count / len(kw_list)
        if broad_count > 0:
            waste_pct += min(18.0, round(8.0 + broad_ratio * 12.0, 1))
            priority_fixes.append(
                f"Replace {broad_count} overly broad single-word keyword(s) with 2–4 word Phrase or Exact buyer-intent terms."
            )
        if trigger_count > 0:
            waste_pct += min(20.0, trigger_count * 7.0)
            priority_fixes.append(
                f"Pause {trigger_count} active keyword(s) containing non-buyer terms ({', '.join(sorted(set(detected_triggers))[:4])}) immediately."
            )
    else:
        waste_pct += 6.0
        priority_fixes.append(
            "Add your active Search keywords to run keyword-level waste detection and tighten Exact/Phrase targeting."
        )

    # 2. CTR relevance diagnostic
    if ctr < 1.0:
        waste_pct += 14.0
        priority_fixes.append(
            f"CTR is very low ({ctr:.2f}%). Split ad groups by tighter intent and match headlines directly to search queries."
        )
    elif ctr < 2.0:
        waste_pct += 8.0
        priority_fixes.append(
            f"CTR ({ctr:.2f}%) is below the 2.0%+ healthy Search benchmark. Refresh RSA headlines with clear offers."
        )

    # 3. Conversion-rate funnel diagnostic
    if conv < 1.0:
        waste_pct += 13.0
        priority_fixes.append(
            f"Conversion rate is critically low ({conv:.2f}%). Audit landing page speed, offer clarity, and lead-form friction before scaling spend."
        )
    elif conv < 2.5:
        waste_pct += 6.0
        priority_fixes.append(
            f"Conversion rate ({conv:.2f}%) has room to grow. Align your landing page headline 1:1 with your top Google Ads headline."
        )

    waste_pct = round(min(65.0, max(5.0, waste_pct)), 1)
    efficiency_score = int(max(20, min(96, round(100.0 - waste_pct * 1.15))))
    risk_level = "HIGH" if waste_pct >= 30.0 else ("MEDIUM" if waste_pct >= 18.0 else "LOW")

    monthly_waste = round(spend * (waste_pct / 100.0), 2)
    annual_waste = round(monthly_waste * 12.0, 2)
    est_clicks = int(round(spend / cpc))
    est_wasted_clicks = int(round(monthly_waste / cpc))
    recoverable_conversions = round((est_wasted_clicks * max(conv, 2.0)) / 100.0, 1)

    # Always recommend hard financial guardrails as final safety step
    daily_cap = round(spend / 30.0, 2)
    priority_fixes.append(
        f"Enforce a hard daily spend cap ({cur} {daily_cap:,.2f}/day) and launch every new test campaign PAUSED by default."
    )

    # Deduplicated negative blockers (detected triggers first, then industry + universal)
    negatives: list[str] = []
    seen_neg: set[str] = set()
    for term in [*detected_triggers, *_INDUSTRY_NEGATIVES.get(ind, []), *_UNIVERSAL_NEGATIVES]:
        clean = str(term).strip().lower()
        if clean and clean not in seen_neg:
            seen_neg.add(clean)
            negatives.append(clean)

    summary = {
        "currency": cur,
        "industry": ind,
        "monthly_spend": round(spend, 2),
        "avg_cpc": round(cpc, 2),
        "ctr_percent": round(ctr, 2),
        "conversion_rate_percent": round(conv, 2),
        "keywords_scanned": len(kw_list),
        "efficiency_score": efficiency_score,
        "risk_level": risk_level,
        "waste_percent": waste_pct,
        "estimated_monthly_waste": monthly_waste,
        "estimated_annual_waste": annual_waste,
        "estimated_monthly_clicks": est_clicks,
        "estimated_wasted_clicks": est_wasted_clicks,
        "estimated_recoverable_conversions": recoverable_conversions,
        "flagged_keywords": flagged,
        "recommended_negative_keywords": negatives,
        "priority_fixes": priority_fixes,
    }

    log_activity(
        "SPEND_LEAK_AUDIT_RUN",
        {
            "workspace_id": workspace_id or "default",
            "currency": cur,
            "industry": ind,
            "monthly_spend": round(spend, 2),
            "efficiency_score": efficiency_score,
            "waste_percent": waste_pct,
            "flagged_count": len(flagged),
        },
        status="COMPLETED",
    )
    return summary
