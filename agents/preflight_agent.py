"""Zero-cost 12-Point Google Ads & Instagram Pre-Launch Safety Audit + Printable Certificate Generator."""

from __future__ import annotations

import html
from datetime import datetime, timezone
from safety.guardrails import log_activity

PREFLIGHT_CHECK_SPECS = [
    {
        "key": "conversion_tracking_verified",
        "channel": "Google Ads",
        "label": "GA4 & Google Ads conversion tracking verified",
        "weight": 12,
        "critical": True,
        "fix": "CRITICAL — Verify GA4 / Google Ads conversion tag firing before spending on clicks.",
    },
    {
        "key": "hard_spend_caps_locked",
        "channel": "Google Ads",
        "label": "Hard daily & monthly ad spend caps locked",
        "weight": 12,
        "critical": True,
        "fix": "CRITICAL — Lock strict daily and monthly spend caps before enabling campaigns.",
    },
    {
        "key": "campaigns_start_paused",
        "channel": "Google Ads",
        "label": "Campaigns & Google Ads Editor CSV exports start PAUSED",
        "weight": 10,
        "critical": True,
        "fix": "CRITICAL — Ensure every new Google Ads campaign starts PAUSED for final human review.",
    },
    {
        "key": "blocking_negatives_loaded",
        "channel": "Google Ads",
        "label": "Non-buyer blocking negative keywords loaded",
        "weight": 10,
        "critical": True,
        "fix": "CRITICAL — Upload negative blockers (free, jobs, salary, pdf, login, tutorial) to prevent budget leaks.",
    },
    {
        "key": "https_landing_verified",
        "channel": "Google Ads",
        "label": "HTTPS landing page with keyword-matched H1 & clear CTA",
        "weight": 10,
        "critical": True,
        "fix": "CRITICAL — Verify HTTPS landing URL, H1 message match, and above-the-fold action button.",
    },
    {
        "key": "exact_phrase_match_only",
        "channel": "Google Ads",
        "label": "Search ad groups use [Exact] & \"Phrase\" match",
        "weight": 8,
        "critical": False,
        "fix": "ADVISORY — Replace unfiltered broad match with [Exact] and \"Phrase\" buyer-intent keywords.",
    },
    {
        "key": "rsa_limits_policy_checked",
        "channel": "Google Ads",
        "label": "RSA headlines <=30 chars, descriptions <=90 chars, policy-safe",
        "weight": 8,
        "critical": False,
        "fix": "ADVISORY — Validate RSA length limits and remove ALL-CAPS / excessive exclamation marks.",
    },
    {
        "key": "utm_valuetrack_configured",
        "channel": "Analytics",
        "label": "GA4 UTM links & Google Ads ValueTrack configured",
        "weight": 6,
        "critical": False,
        "fix": "ADVISORY — Add lowercase GA4 UTMs and ValueTrack template for clean attribution.",
    },
    {
        "key": "ig_posts_start_draft",
        "channel": "Instagram",
        "label": "Instagram Reels, Carousels & Stories start DRAFT",
        "weight": 8,
        "critical": True,
        "fix": "CRITICAL — Keep every Instagram post in DRAFT status behind explicit human approval.",
    },
    {
        "key": "ig_bio_cta_safe",
        "channel": "Instagram",
        "label": "Account-safe Link-in-Bio CTA (zero DM-keyword triggers)",
        "weight": 6,
        "critical": True,
        "fix": "CRITICAL — Replace 'DM us / comment keyword' triggers with clean Link-in-Bio CTAs.",
    },
    {
        "key": "ig_48h_cadence_planned",
        "channel": "Instagram",
        "label": "48h-spaced calm feed cadence (2 Reels + 1 Carousel/wk)",
        "weight": 5,
        "critical": False,
        "fix": "ADVISORY — Space Feed posts 48h apart and fill rest days with interactive Stories.",
    },
    {
        "key": "weekly_digest_ready",
        "channel": "Agency",
        "label": "Weekly executive KPI & guardrail audit digest ready",
        "weight": 5,
        "critical": False,
        "fix": "ADVISORY — Export a Weekly Client Executive Digest for transparent stakeholder reporting.",
    },
]


def _esc(val: object) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def build_preflight_certificate_html(report: dict) -> str:
    """Render an XSS-safe printable HTML/Save-as-PDF Pre-Launch Readiness Certificate."""
    biz = _esc(report.get("business_name") or "Client Account")
    agency = _esc(report.get("agency_name") or "StrataMark AI")
    cur = _esc(report.get("currency") or "USD")
    cap = float(report.get("monthly_budget_cap") or 0.0)
    score = int(report.get("readiness_score") or 0)
    grade = _esc(report.get("grade") or "C")
    verdict = str(report.get("verdict") or "FIX_BLOCKERS")
    verdict_badge = "LAUNCH READY" if verdict == "LAUNCH_READY" else "FIX CRITICAL BLOCKERS BEFORE LAUNCH"
    verdict_cls = "badge-ok" if verdict == "LAUNCH_READY" else "badge-warn"
    generated = _esc(report.get("generated_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))

    rows_html = []
    for item in report.get("checklist") or []:
        passed = bool(item.get("passed"))
        st_cls = "st-pass" if passed else ("st-crit" if item.get("critical") else "st-warn")
        st_lbl = "PASS" if passed else ("CRITICAL BLOCKER" if item.get("critical") else "ADVISORY")
        rows_html.append(
            f"<tr>"
            f"<td>{_esc(item.get('channel'))}</td>"
            f"<td>{_esc(item.get('label'))}</td>"
            f"<td>+{int(item.get('weight', 0))}</td>"
            f"<td><span class='st {st_cls}'>{st_lbl}</span></td>"
            f"</tr>"
        )
    table_rows = "\n".join(rows_html)

    blockers = list(report.get("critical_blockers") or []) + list(report.get("advisory_items") or [])
    if blockers:
        fixes_html = "<ul>" + "".join(f"<li>{_esc(b)}</li>" for b in blockers) + "</ul>"
    else:
        fixes_html = "<p class='all-clear'>All 12 Google Ads, Instagram, and financial guardrail checks passed. Safe to proceed to human-approved launch.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{biz} — Pre-Launch Safety Audit Certificate ({agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #f1f5f9; color: #0f172a; line-height: 1.55; }}
    .wrap {{ max-width: 900px; margin: 28px auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 16px; overflow: hidden; box-shadow: 0 12px 32px rgba(15,23,42,0.08); }}
    .hero {{ background: linear-gradient(135deg, #0b1220 0%, #162447 55%, #064e3b 100%); color: #f8fafc; padding: 28px 34px; }}
    .hero-top {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
    .pill {{ font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: #6ee7b7; font-weight: 700; }}
    .print-btn {{ background: #10b981; color: #052e16; border: none; border-radius: 8px; padding: 8px 14px; font-weight: 700; cursor: pointer; }}
    .hero h1 {{ margin: 10px 0 4px; font-size: 26px; }}
    .hero p {{ margin: 0; color: #cbd5e1; font-size: 14px; }}
    .body {{ padding: 26px 34px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 18px; }}
    .kpi {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 10px; padding: 12px; }}
    .kpi span {{ display: block; font-size: 11px; color: #475569; text-transform: uppercase; }}
    .kpi strong {{ font-size: 20px; color: #0f172a; }}
    .badge-ok {{ display: inline-block; padding: 5px 12px; border-radius: 999px; background: #dcfce7; color: #166534; font-weight: 700; font-size: 12px; margin-bottom: 14px; }}
    .badge-warn {{ display: inline-block; padding: 5px 12px; border-radius: 999px; background: #fee2e2; color: #991b1b; font-weight: 700; font-size: 12px; margin-bottom: 14px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
    th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid #e2e8f0; }}
    th {{ background: #f8fafc; color: #475569; font-size: 11px; text-transform: uppercase; }}
    .st {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .st-pass {{ background: #dcfce7; color: #166534; }}
    .st-crit {{ background: #fee2e2; color: #991b1b; }}
    .st-warn {{ background: #fef3c7; color: #92400e; }}
    .all-clear {{ background: #ecfdf5; border: 1px solid #6ee7b7; border-radius: 10px; padding: 12px 14px; color: #065f46; font-weight: 600; }}
    h2 {{ font-size: 17px; margin: 22px 0 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 5px; }}
    .footer {{ background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 14px 34px; display: flex; justify-content: space-between; font-size: 12px; color: #64748b; flex-wrap: wrap; gap: 8px; }}
    @media print {{ body {{ background: #fff; }} .wrap {{ margin: 0; border: none; box-shadow: none; }} .print-btn {{ display: none; }} }}
    @media (max-width: 720px) {{ .kpis {{ grid-template-columns: 1fr 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div class="hero-top">
        <span class="pill">{agency} · Guardrail Pre-Flight Audit Certificate</span>
        <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
      </div>
      <h1>Pre-Launch Safety Audit — {biz}</h1>
      <p>Generated {generated} · Protected Monthly Cap: {cur} {cap:,.2f} · Google Ads starts PAUSED · Instagram starts DRAFT</p>
    </header>
    <main class="body">
      <span class="{verdict_cls}">{verdict_badge}</span>
      <div class="kpis">
        <div class="kpi"><span>Readiness Score</span><strong>{score} / 100</strong></div>
        <div class="kpi"><span>Safety Grade</span><strong>Grade {grade}</strong></div>
        <div class="kpi"><span>Checks Passed</span><strong>{int(report.get('passed_count', 0))} / {int(report.get('total_checks', 12))}</strong></div>
        <div class="kpi"><span>Critical Blockers</span><strong>{len(report.get('critical_blockers') or [])}</strong></div>
      </div>

      <h2>12-Point Multi-Channel Guardrail Verification</h2>
      <table>
        <thead><tr><th>Channel</th><th>Safety Check</th><th>Weight</th><th>Status</th></tr></thead>
        <tbody>{table_rows}</tbody>
      </table>

      <h2>Action Checklist Before Launch</h2>
      {fixes_html}
    </main>
    <footer class="footer">
      <span>Prepared by {agency} · StrataMark AI Financial &amp; Publishing Guardrails</span>
      <span>Zero unauthorized ad spend · Human approval required</span>
    </footer>
  </div>
</body>
</html>"""


def audit_campaign_preflight(
    *,
    business_name: str,
    agency_name: str = "StrataMark AI",
    currency: str = "USD",
    monthly_budget_cap: float = 2000.0,
    checks: dict[str, bool] | None = None,
    workspace_id: str | None = None,
) -> dict:
    """Evaluate a 12-point Google Ads + Instagram Pre-Launch Safety Audit and generate a certificate."""
    clean_biz = str(business_name or "").strip()
    if not clean_biz:
        raise ValueError("business_name must be a non-empty string.")
    cap = float(monthly_budget_cap)
    if cap <= 0:
        raise ValueError("monthly_budget_cap must be greater than 0.")
    norm_cur = str(currency or "USD").strip().upper()
    if norm_cur not in ("USD", "GBP", "EUR", "INR"):
        norm_cur = "USD"

    provided = checks if isinstance(checks, dict) else {}
    score = 0
    passed_count = 0
    critical_blockers: list[str] = []
    advisory_items: list[str] = []
    checklist: list[dict] = []

    for spec in PREFLIGHT_CHECK_SPECS:
        passed = bool(provided.get(spec["key"], False))
        if passed:
            score += int(spec["weight"])
            passed_count += 1
        elif spec["critical"]:
            critical_blockers.append(spec["fix"])
        else:
            advisory_items.append(spec["fix"])
        checklist.append(
            {
                "key": spec["key"],
                "channel": spec["channel"],
                "label": spec["label"],
                "weight": spec["weight"],
                "critical": spec["critical"],
                "passed": passed,
            }
        )

    score = max(0, min(100, score))
    if score >= 90 and not critical_blockers:
        grade = "A"
    elif score >= 78 and len(critical_blockers) <= 1:
        grade = "B"
    elif score >= 62:
        grade = "C"
    elif score >= 42:
        grade = "D"
    else:
        grade = "F"

    verdict = "LAUNCH_READY" if (score >= 85 and not critical_blockers) else "FIX_BLOCKERS"
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    report = {
        "business_name": clean_biz,
        "agency_name": str(agency_name or "StrataMark AI").strip() or "StrataMark AI",
        "currency": norm_cur,
        "monthly_budget_cap": round(cap, 2),
        "readiness_score": score,
        "grade": grade,
        "verdict": verdict,
        "passed_count": passed_count,
        "total_checks": len(PREFLIGHT_CHECK_SPECS),
        "critical_blockers": critical_blockers,
        "advisory_items": advisory_items,
        "checklist": checklist,
        "generated_at": generated_at,
    }
    report["certificate_html"] = build_preflight_certificate_html(report)

    log_activity(
        "PREFLIGHT_COMPLIANCE_AUDITED",
        {
            "workspace_id": workspace_id or "default",
            "business_name": clean_biz,
            "readiness_score": score,
            "verdict": verdict,
            "critical_blockers_count": len(critical_blockers),
        },
        status="COMPLETED",
    )
    return report
