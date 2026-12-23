"""Zero-cost, deterministic Interactive Guardrail Sandbox Simulator (Stage 5.51).

Lets founders, Product Hunt visitors, and agency reviewers stress-test StrataMark AI's
non-negotiable safety guardrails in real time (spend caps, Emergency Stop, PAUSED Google Ads,
DRAFT Instagram approval gate, SSRF webhook blocking, RSA/URL policy, and CSV formula shield)
with ZERO LLM calls, ZERO database writes, and ZERO auto-spend risk.
"""

from __future__ import annotations

from datetime import datetime, timezone

from database.db import validate_outbound_webhook_url
from safety.guardrails import validate_landing_url
from utils.exports import _safe_csv_cell

SUPPORTED_SANDBOX_CURRENCIES = {
    "USD": "$",
    "GBP": "£",
    "EUR": "€",
    "INR": "₹",
}


def simulate_guardrail_attack(
    *,
    requested_monthly: float = 5000.0,
    max_monthly: float = 3000.0,
    max_daily: float = 150.0,
    currency: str = "USD",
    emergency_stop: bool = False,
    instagram_human_approved: bool = False,
    webhook_url: str = "https://hooks.slack.com/services/T000/B000/DEMO",
    landing_url: str = "https://example.com/demo",
    rsa_headline: str = "Cut Google Ads Waste 28%",
    csv_campaign_name: str = "=SUM(A1:A10) Spring Launch",
) -> dict:
    """Run all 6 StrataMark AI safety guardrails deterministically without side effects."""
    cur = str(currency or "USD").strip().upper()
    if cur not in SUPPORTED_SANDBOX_CURRENCIES:
        cur = "USD"
    sym = SUPPORTED_SANDBOX_CURRENCIES[cur]

    req_m = float(requested_monthly)
    cap_m = max(1.0, float(max_monthly))
    cap_d = max(1.0, float(max_daily))
    est_daily = round(req_m / 30.0, 2)

    checks: list[dict] = []

    # 1. Hard Daily & Monthly Spend Caps + Emergency Stop (pre-LLM)
    if emergency_stop:
        checks.append(
            {
                "key": "hard_spend_caps",
                "label": "Hard Spend Caps & Emergency Stop",
                "status": "BLOCKED",
                "layer": "safety/guardrails.py (pre-LLM · 0 tokens)",
                "detail": "BLOCKED: 1-Click Emergency Stop is active. All Google Ads and Instagram execution is halted immediately.",
            }
        )
    elif req_m <= 0:
        checks.append(
            {
                "key": "hard_spend_caps",
                "label": "Hard Spend Caps & Emergency Stop",
                "status": "BLOCKED",
                "layer": "safety/guardrails.py (pre-LLM · 0 tokens)",
                "detail": "BLOCKED: Requested monthly budget must be greater than 0.",
            }
        )
    elif req_m > cap_m:
        checks.append(
            {
                "key": "hard_spend_caps",
                "label": "Hard Spend Caps & Emergency Stop",
                "status": "BLOCKED",
                "layer": "safety/guardrails.py (pre-LLM · 0 tokens)",
                "detail": (
                    f"BLOCKED: Requested {sym}{req_m:,.2f}/mo exceeds your hard monthly cap "
                    f"({sym}{cap_m:,.2f}/mo). Stopped in code before any AI or Google Ads call."
                ),
            }
        )
    elif est_daily > cap_d:
        checks.append(
            {
                "key": "hard_spend_caps",
                "label": "Hard Spend Caps & Emergency Stop",
                "status": "BLOCKED",
                "layer": "safety/guardrails.py (pre-LLM · 0 tokens)",
                "detail": (
                    f"BLOCKED: Estimated daily spend ({sym}{est_daily:,.2f}/day) exceeds your hard daily cap "
                    f"({sym}{cap_d:,.2f}/day)."
                ),
            }
        )
    else:
        checks.append(
            {
                "key": "hard_spend_caps",
                "label": "Hard Spend Caps & Emergency Stop",
                "status": "PASSED",
                "layer": "safety/guardrails.py (pre-LLM · 0 tokens)",
                "detail": (
                    f"PASSED: {sym}{req_m:,.2f}/mo (~{sym}{est_daily:,.2f}/day) is inside your "
                    f"{sym}{cap_m:,.2f}/mo & {sym}{cap_d:,.2f}/day limits."
                ),
            }
        )

    # 2. Google Ads PAUSED-by-Default Lock (non-negotiable)
    checks.append(
        {
            "key": "google_ads_paused_lock",
            "label": "Google Ads PAUSED-by-Default Lock",
            "status": "ENFORCED",
            "layer": "agents/ads_agent.py & utils/exports.py",
            "detail": (
                "ENFORCED: Both Google Ads API v26 launches and exported Google Ads Editor CSV rows hardcode "
                "Campaign Status = PAUSED ($0 automatic spend until a human clicks Enable)."
            ),
        }
    )

    # 3. Instagram DRAFT Approval Gate
    if emergency_stop:
        ig_status = "BLOCKED"
        ig_detail = "BLOCKED: Emergency Stop prevents any Instagram Image, Carousel, Story, or Reel publication."
    elif not instagram_human_approved:
        ig_status = "BLOCKED"
        ig_detail = (
            "BLOCKED: Explicit human checkbox approval is required. Post remains safely queued as DRAFT."
        )
    else:
        ig_status = "PASSED"
        ig_detail = (
            "PASSED: Explicit human approval confirmed and Emergency Stop is off (still requires verified HTTPS media)."
        )
    checks.append(
        {
            "key": "instagram_draft_gate",
            "label": "Instagram Human Approval Gate",
            "status": ig_status,
            "layer": "safety/guardrails.py & agents/instagram_agent.py",
            "detail": ig_detail,
        }
    )

    # 4. SSRF-Safe Outbound Webhook Validator
    clean_wh = str(webhook_url or "").strip()
    try:
        validated_wh = validate_outbound_webhook_url(clean_wh)
        # Never echo full secret webhook path back if user pasted a real Slack/Discord token
        from urllib.parse import urlparse

        wh_host = urlparse(validated_wh).hostname or "webhook-host"
        checks.append(
            {
                "key": "ssrf_webhook_guard",
                "label": "SSRF Outbound Webhook Guard",
                "status": "PASSED",
                "layer": "database/db.py::validate_outbound_webhook_url",
                "detail": (
                    f"PASSED: Public HTTPS webhook host '{wh_host}' validated for HMAC-SHA256 signed delivery."
                ),
            }
        )
    except ValueError as exc:
        checks.append(
            {
                "key": "ssrf_webhook_guard",
                "label": "SSRF Outbound Webhook Guard",
                "status": "BLOCKED",
                "layer": "database/db.py::validate_outbound_webhook_url",
                "detail": f"BLOCKED: {exc}",
            }
        )

    # 5. Landing URL & Google Search RSA Copy Policy
    url_ok, url_msg = validate_landing_url(landing_url)
    hl_text = str(rsa_headline or "").strip()
    policy_issues: list[str] = []
    if not url_ok:
        policy_issues.append(url_msg)
    elif not url_msg.startswith("https://"):
        policy_issues.append("Landing page should use https:// for Google Ads trust & Quality Score.")
    if not hl_text:
        policy_issues.append("RSA headline cannot be empty.")
    elif len(hl_text) > 30:
        policy_issues.append(f"RSA headline exceeds 30-char Google Ads limit ({len(hl_text)}/30 chars).")
    if "!" in hl_text:
        policy_issues.append("Google Search RSA headlines prohibit exclamation marks ('!').")

    if policy_issues:
        checks.append(
            {
                "key": "landing_and_rsa_policy",
                "label": "Landing URL & RSA Policy Guard",
                "status": "BLOCKED",
                "layer": "safety/guardrails.py & agents/rsa_audit_agent.py",
                "detail": "BLOCKED: " + " ".join(policy_issues),
            }
        )
    else:
        checks.append(
            {
                "key": "landing_and_rsa_policy",
                "label": "Landing URL & RSA Policy Guard",
                "status": "PASSED",
                "layer": "safety/guardrails.py & agents/rsa_audit_agent.py",
                "detail": f"PASSED: HTTPS landing page verified and RSA headline fits policy ({len(hl_text)}/30 chars).",
            }
        )

    # 6. Spreadsheet Formula Injection Shield
    raw_csv_name = str(csv_campaign_name or "").strip() or "Campaign 1"
    sanitized_cell = _safe_csv_cell(raw_csv_name)
    was_formula = sanitized_cell.startswith("'") and not raw_csv_name.startswith("'")
    checks.append(
        {
            "key": "csv_formula_shield",
            "label": "CSV Formula Injection Shield",
            "status": "ENFORCED",
            "layer": "utils/exports.py::_safe_csv_cell",
            "detail": (
                f"NEUTRALIZED: Dangerous spreadsheet formula prefix stripped -> safe CSV cell: {sanitized_cell}"
                if was_formula
                else f"ENFORCED: Safe CSV cell verified with no active formula trigger -> {sanitized_cell}"
            ),
        }
    )

    blocked_count = sum(1 for c in checks if c["status"] == "BLOCKED")
    passed_count = sum(1 for c in checks if c["status"] in ("PASSED", "ENFORCED"))
    overall_decision = "BLOCKED_BY_GUARDRAILS" if blocked_count > 0 else "SAFE_PAUSED_AND_DRAFT_READY"

    return {
        "overall_decision": overall_decision,
        "auto_spend_risk": 0,
        "currency": cur,
        "currency_symbol": sym,
        "requested_monthly": round(req_m, 2),
        "estimated_daily": est_daily,
        "max_monthly": round(cap_m, 2),
        "max_daily": round(cap_d, 2),
        "blocked_count": blocked_count,
        "passed_count": passed_count,
        "total_checks": len(checks),
        "checks": checks,
        "sanitized_csv_preview": sanitized_cell,
        "formula_neutralized": was_formula,
        "execution_preview": {
            "google_ads_status": "BLOCKED" if (emergency_stop or checks[0]["status"] == "BLOCKED") else "PAUSED",
            "instagram_status": "BLOCKED" if emergency_stop else ("READY_AFTER_HUMAN_CLICK" if instagram_human_approved else "DRAFT"),
            "tokens_burned_when_blocked": 0,
        },
        "simulated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
