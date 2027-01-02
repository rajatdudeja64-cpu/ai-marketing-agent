"""1-Click Client Export Pack for StrataMark AI (Stage 5.17).

Generates zero-dependency, client-ready deliverables from any completed
multi-agent workflow run:
1. Google Ads Editor CSV (always Campaign Status = Paused)
2. 7-Day Instagram Content Calendar CSV (always Status = DRAFT)
3. Branded Printable Executive Strategy Report (HTML / Save-as-PDF)
"""

import csv
from datetime import datetime, timezone
import html
import io
import json
import re

from agents.instagram_agent import build_instagram_caption

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_export_slug(name: str) -> str:
    """Turn a business name into a clean filename-safe slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(name or "").strip().lower()).strip("-")
    return cleaned[:48] or "stratamark-client"


def _safe_csv_cell(value) -> str:
    """Prevent spreadsheet formula injection while preserving plain text cleanly."""
    text = str(value if value is not None else "").strip()
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def build_google_ads_editor_csv(
    business: dict,
    result: dict,
    final_url: str = "",
) -> str:
    """Build a PAUSED-by-default Google Ads Editor CSV (campaign, keywords, negatives, RSA)."""
    strategy = result.get("strategy") or {}
    research = result.get("research") or {}
    content = result.get("content") or {}

    biz_name = str(business.get("name") or "Business").strip()
    strat_name = str(strategy.get("strategy_name") or "AI Search").strip()
    campaign_name = f"{biz_name} - {strat_name} - AI Search"
    ad_group_name = f"{campaign_name} - Main Ad Group"

    gads_monthly = float(strategy.get("google_ads_monthly_budget") or 0.0)
    daily_budget = max(1.0, round(gads_monthly / 30.0, 2)) if gads_monthly > 0 else 0.0

    headlines = [str(h).strip()[:30] for h in (content.get("google_ads_headlines") or []) if str(h).strip()]
    descriptions = [str(d).strip()[:90] for d in (content.get("google_ads_descriptions") or []) if str(d).strip()]
    landing = str(final_url or business.get("landing_url") or "").strip()

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Campaign",
            "Campaign Status",
            "Campaign Type",
            "Budget",
            "Ad Group",
            "Keyword",
            "Criterion Type",
            "Headline 1",
            "Headline 2",
            "Headline 3",
            "Description 1",
            "Description 2",
            "Final URL",
        ]
    )

    # 1. Campaign row (ALWAYS Paused — financial guardrail!)
    writer.writerow(
        [
            _safe_csv_cell(campaign_name),
            "Paused",
            "Search",
            f"{daily_budget:.2f}",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ]
    )

    # 2. High-intent positive keywords (Exact / Phrase)
    seen_pos = set()
    for item in research.get("high_intent_keywords") or []:
        kw = str(item.get("keyword", "")).strip()
        raw_match = str(item.get("match_type", "Phrase")).upper()
        criterion = "Exact" if "EXACT" in raw_match else "Phrase"
        key = (kw.lower(), criterion)
        if kw and key not in seen_pos:
            seen_pos.add(key)
            writer.writerow(
                [
                    _safe_csv_cell(campaign_name),
                    "",
                    "",
                    "",
                    _safe_csv_cell(ad_group_name),
                    _safe_csv_cell(kw),
                    criterion,
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
            )

    # 3. Campaign-level negative keywords (block wasted spend)
    seen_neg = set()
    for neg in research.get("negative_keywords") or []:
        kw = str(neg).strip()
        if kw and kw.lower() not in seen_neg:
            seen_neg.add(kw.lower())
            writer.writerow(
                [
                    _safe_csv_cell(campaign_name),
                    "",
                    "",
                    "",
                    "",
                    _safe_csv_cell(kw),
                    "Campaign Negative Phrase",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
            )

    # 4. Responsive Search Ad row
    if headlines or descriptions:
        h1 = headlines[0] if len(headlines) > 0 else ""
        h2 = headlines[1] if len(headlines) > 1 else ""
        h3 = headlines[2] if len(headlines) > 2 else ""
        d1 = descriptions[0] if len(descriptions) > 0 else ""
        d2 = descriptions[1] if len(descriptions) > 1 else ""
        writer.writerow(
            [
                _safe_csv_cell(campaign_name),
                "",
                "",
                "",
                _safe_csv_cell(ad_group_name),
                "",
                "",
                _safe_csv_cell(h1),
                _safe_csv_cell(h2),
                _safe_csv_cell(h3),
                _safe_csv_cell(d1),
                _safe_csv_cell(d2),
                _safe_csv_cell(landing),
            ]
        )

    return "\ufeff" + buf.getvalue()


def build_negative_keywords_csv(
    campaign_name: str,
    negative_keywords: list[str],
) -> str:
    """Build a Google Ads Editor CSV of Campaign Negative Phrase keywords (formula-safe)."""
    camp = str(campaign_name or "StrataMark AI - Negative Blockers").strip()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Campaign", "Keyword", "Criterion Type"])
    seen = set()
    for raw in negative_keywords or []:
        kw = str(raw).strip()
        if kw and kw.lower() not in seen:
            seen.add(kw.lower())
            writer.writerow([_safe_csv_cell(camp), _safe_csv_cell(kw), "Campaign Negative Phrase"])
    return "\ufeff" + buf.getvalue()


def build_workspace_negative_library_csv(
    campaign_name: str,
    items: list[dict],
) -> str:
    """Build a formula-safe Google Ads Editor CSV from saved workspace negative keyword records."""
    camp = str(campaign_name or "StrataMark AI - Negative Library").strip()
    match_map = {
        "EXACT": "Campaign Negative Exact",
        "PHRASE": "Campaign Negative Phrase",
        "BROAD": "Campaign Negative Broad",
    }
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Campaign", "Keyword", "Criterion Type"])
    seen = set()
    for item in items or []:
        kw = str(item.get("keyword") or "").strip()
        m_type = str(item.get("match_type") or "PHRASE").upper().strip()
        crit = match_map.get(m_type, "Campaign Negative Phrase")
        key = (kw.lower(), crit)
        if kw and key not in seen:
            seen.add(key)
            writer.writerow([_safe_csv_cell(camp), _safe_csv_cell(kw), crit])
    return "\ufeff" + buf.getvalue()


def build_instagram_calendar_csv(business: dict, result: dict) -> str:
    """Build a 7-day Instagram content calendar CSV (all rows marked DRAFT for approval)."""
    content = result.get("content") or {}
    biz_name = str(business.get("name") or "Business").strip()
    posts = content.get("instagram_posts") or []

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Day",
            "Business",
            "Platform",
            "Format",
            "Visual Idea",
            "Caption",
            "Hashtags",
            "Full Ready Caption",
            "Status",
        ]
    )
    for idx, post in enumerate(posts, 1):
        caption = str(post.get("caption") or "").strip()
        hashtags = post.get("hashtags") or []
        hashtags_str = " ".join(str(t).strip() for t in hashtags if str(t).strip())
        full_caption = build_instagram_caption(caption, hashtags)
        writer.writerow(
            [
                f"Day {idx}",
                _safe_csv_cell(biz_name),
                "Instagram",
                _safe_csv_cell(post.get("format") or "Post"),
                _safe_csv_cell(post.get("visual_idea") or ""),
                _safe_csv_cell(caption),
                _safe_csv_cell(hashtags_str),
                _safe_csv_cell(full_caption),
                "DRAFT",
            ]
        )

    return "\ufeff" + buf.getvalue()


def build_executive_report_html(
    business: dict,
    result: dict,
    max_monthly: float = 25000.0,
    max_daily: float = 1000.0,
    final_url: str = "",
) -> str:
    """Generate a standalone, XSS-safe, print-to-PDF-ready client strategy report."""
    esc = html.escape
    strategy = result.get("strategy") or {}
    research = result.get("research") or {}
    content = result.get("content") or {}

    biz_name = esc(str(business.get("name") or "Business"))
    product = esc(str(business.get("product") or ""))
    audience = esc(str(business.get("audience") or ""))
    goal = esc(str(business.get("goal") or "Generate Leads"))
    cur = esc(str(business.get("currency") or "USD"))
    monthly_total = float(business.get("monthly_budget") or 0.0)
    gads_budget = float(strategy.get("google_ads_monthly_budget") or 0.0)
    ig_budget = float(strategy.get("instagram_monthly_budget") or 0.0)
    daily_gads = max(1.0, round(gads_budget / 30.0, 2)) if gads_budget > 0 else 0.0
    generated_at = datetime.now(timezone.utc).strftime("%B %d, %Y · %H:%M UTC")
    landing = esc(str(final_url or business.get("landing_url") or "Not set"))

    steps_html = "".join(
        f"<li>{esc(str(step))}</li>" for step in (strategy.get("core_steps") or [])
    ) or "<li>Review keywords, approve drafts, and launch PAUSED campaign.</li>"

    kw_rows = "".join(
        f"<tr><td>{esc(str(item.get('keyword', '')))}</td><td><span class='pill'>{esc(str(item.get('match_type', 'Phrase')))}</span></td></tr>"
        for item in (research.get("high_intent_keywords") or [])
        if str(item.get("keyword", "")).strip()
    ) or "<tr><td colspan='2'>No keywords generated.</td></tr>"

    neg_chips = "".join(
        f"<span class='chip chip-red'>{esc(str(neg))}</span>"
        for neg in (research.get("negative_keywords") or [])
        if str(neg).strip()
    ) or "<span class='muted'>None specified</span>"

    loc_chips = "".join(
        f"<span class='chip'>{esc(str(loc))}</span>"
        for loc in (research.get("target_locations") or [])
        if str(loc).strip()
    ) or "<span class='muted'>Worldwide</span>"

    headlines_html = "".join(
        f"<li><strong>{esc(str(h))}</strong> <span class='muted'>({len(str(h))}/30 chars)</span></li>"
        for h in (content.get("google_ads_headlines") or [])
    )
    descriptions_html = "".join(
        f"<li>{esc(str(d))} <span class='muted'>({len(str(d))}/90 chars)</span></li>"
        for d in (content.get("google_ads_descriptions") or [])
    )

    ig_cards = []
    for idx, post in enumerate(content.get("instagram_posts") or [], 1):
        fmt = esc(str(post.get("format") or "Post"))
        visual = esc(str(post.get("visual_idea") or ""))
        cap = esc(str(post.get("caption") or ""))
        tags = esc(" ".join(str(t) for t in (post.get("hashtags") or [])))
        ig_cards.append(
            f"""
            <div class="ig-card">
              <div class="ig-head"><strong>Day {idx} · {fmt}</strong><span class="pill">DRAFT</span></div>
              <p><strong>Visual Idea:</strong> {visual}</p>
              <p><strong>Caption:</strong> {cap}</p>
              <p class="muted">{tags}</p>
            </div>
            """
        )
    ig_section = "".join(ig_cards) or "<p class='muted'>No Instagram posts generated.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>StrataMark AI — Executive Marketing Plan ({biz_name})</title>
  <style>
    :root {{ --bg:#0f172a; --ink:#0f172a; --muted:#475569; --line:#e2e8f0; --accent:#0284c7; --green:#059669; --red:#dc2626; }}
    * {{ box-sizing:border-box; }}
    body {{ font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; margin:0; padding:32px 20px; background:#f8fafc; color:var(--ink); line-height:1.55; }}
    .wrap {{ max-width:920px; margin:0 auto; background:#fff; border:1px solid var(--line); border-radius:16px; overflow:hidden; box-shadow:0 12px 36px rgba(15,23,42,.06); }}
    .hero {{ background:linear-gradient(135deg,#0a0f1e 0%,#13203b 100%); color:#f8fafc; padding:32px 36px; }}
    .hero-top {{ display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; }}
    .brand {{ font-size:12px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:#38bdf8; }}
    .hero h1 {{ margin:10px 0 6px; font-size:28px; }}
    .hero p {{ margin:0; color:#cbd5e1; font-size:14px; }}
    .guard-bar {{ margin-top:18px; display:inline-block; background:rgba(16,185,129,.16); border:1px solid rgba(52,211,153,.55); color:#a7f3d0; padding:6px 14px; border-radius:999px; font-size:12px; font-weight:600; }}
    .print-btn {{ background:#38bdf8; color:#0a0f1e; border:none; border-radius:999px; padding:9px 18px; font-weight:700; font-size:13px; cursor:pointer; }}
    .body {{ padding:32px 36px; }}
    h2 {{ font-size:18px; margin:28px 0 12px; padding-bottom:8px; border-bottom:2px solid #f1f5f9; color:#0f172a; }}
    h2:first-child {{ margin-top:0; }}
    .metrics {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:14px; margin:16px 0 20px; }}
    .metric {{ background:#f8fafc; border:1px solid var(--line); border-radius:12px; padding:14px 16px; }}
    .metric span {{ display:block; font-size:12px; color:var(--muted); margin-bottom:4px; }}
    .metric strong {{ font-size:20px; color:#0f172a; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:14px; }}
    th, td {{ text-align:left; padding:10px 12px; border-bottom:1px solid var(--line); }}
    th {{ background:#f8fafc; font-size:12px; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); }}
    .pill {{ display:inline-block; background:#e0f2fe; color:#0369a1; border-radius:999px; padding:2px 10px; font-size:12px; font-weight:600; }}
    .chip {{ display:inline-block; background:#f1f5f9; border:1px solid var(--line); border-radius:999px; padding:4px 12px; font-size:13px; margin:4px 6px 4px 0; }}
    .chip-red {{ background:#fef2f2; border-color:#fecaca; color:#b91c1c; }}
    .ig-card {{ border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin-bottom:12px; background:#fcfdff; page-break-inside:avoid; }}
    .ig-head {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }}
    .muted {{ color:var(--muted); font-size:13px; }}
    .footer {{ padding:20px 36px; background:#f8fafc; border-top:1px solid var(--line); font-size:12px; color:var(--muted); display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{
      body {{ background:#fff; padding:0; }}
      .wrap {{ box-shadow:none; border:none; }}
      .print-btn {{ display:none; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div class="hero-top">
        <span class="brand">StrataMark AI · Executive Marketing Strategy Report</span>
        <button class="print-btn" onclick="window.print()">Print / Save as PDF</button>
      </div>
      <h1>{biz_name} — {esc(str(strategy.get("strategy_name") or "Growth Plan"))}</h1>
      <p>Generated {esc(generated_at)} · Primary Goal: {goal} · Landing URL: {landing}</p>
      <div class="guard-bar">Safety Guardrails Verified · PAUSED by Default · Hard Caps: {cur} {max_monthly:,.0f}/mo &amp; {cur} {max_daily:,.0f}/day</div>
    </header>

    <main class="body">
      <h2>1. Positioning &amp; Budget Allocation</h2>
      <p><strong>What You Sell:</strong> {product}</p>
      <p><strong>Positioning:</strong> {esc(str(strategy.get("positioning") or ""))}</p>
      <p><strong>Ideal Buyer:</strong> {esc(str(strategy.get("target_persona") or audience))}</p>
      <p><strong>Core Offer:</strong> {esc(str(strategy.get("offer") or ""))}</p>
      <p><strong>Tone &amp; Primary Channel:</strong> {esc(str(strategy.get("tone") or ""))} · {esc(str(strategy.get("primary_channel") or ""))}</p>

      <div class="metrics">
        <div class="metric"><span>Requested Monthly Budget</span><strong>{cur} {monthly_total:,.0f}</strong></div>
        <div class="metric"><span>Google Ads Monthly / Daily</span><strong>{cur} {gads_budget:,.0f} ({cur} {daily_gads:,.2f}/d)</strong></div>
        <div class="metric"><span>Instagram Monthly Budget</span><strong>{cur} {ig_budget:,.0f}</strong></div>
        <div class="metric"><span>Launch Status</span><strong>PAUSED (Safe)</strong></div>
      </div>

      <h3>Core Action Steps</h3>
      <ol>{steps_html}</ol>

      <h2>2. Google Ads Keywords &amp; Waste Blockers</h2>
      <table>
        <thead><tr><th>High-Intent Keyword</th><th>Match Type</th></tr></thead>
        <tbody>{kw_rows}</tbody>
      </table>
      <h3>Negative Keywords (Blocked Automatically)</h3>
      <div>{neg_chips}</div>
      <h3>Target Locations</h3>
      <div>{loc_chips}</div>

      <h2>3. Approved Google Ads Copy Drafts</h2>
      <h3>Responsive Search Ad Headlines</h3>
      <ul>{headlines_html}</ul>
      <h3>Responsive Search Ad Descriptions</h3>
      <ul>{descriptions_html}</ul>

      <h2>4. 7-Day Instagram Content Plan (DRAFT — Human Approval Required)</h2>
      {ig_section}
    </main>

    <footer class="footer">
      <span>Prepared by StrataMark AI · 7 Autonomous Marketing Agents</span>
      <span>Zero unauthorized ad spend · All campaigns start PAUSED</span>
    </footer>
  </div>
</body>
</html>
"""


def build_audit_log_csv(events: list[dict], workspace_name: str = "") -> str:
    """Build a formula-safe CSV compliance export of workspace guardrail & action events."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Timestamp", "Action", "Status", "Workspace", "Details"])

    default_ws = str(workspace_name or "").strip()
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        ts = _safe_csv_cell(ev.get("timestamp", ""))
        action = _safe_csv_cell(ev.get("action", ""))
        status = _safe_csv_cell(ev.get("status", ""))
        details_raw = ev.get("details", "")
        ws = default_ws
        if isinstance(details_raw, dict):
            if not ws and details_raw.get("workspace_id"):
                ws = str(details_raw.get("workspace_id")).strip()
            details_text = json.dumps(details_raw, ensure_ascii=False, sort_keys=True)
        elif isinstance(details_raw, list):
            details_text = json.dumps(details_raw, ensure_ascii=False)
        else:
            details_text = str(details_raw if details_raw is not None else "")
        writer.writerow([ts, action, status, _safe_csv_cell(ws), _safe_csv_cell(details_text)])
    return buf.getvalue()


_PROPOSAL_PLAN_COST = {
    "USD": {"PRO": 24.0, "AGENCY": 79.0, "symbol": "$"},
    "GBP": {"PRO": 19.0, "AGENCY": 64.0, "symbol": "£"},
    "EUR": {"PRO": 22.0, "AGENCY": 74.0, "symbol": "€"},
    "INR": {"PRO": 1999.0, "AGENCY": 6999.0, "symbol": "INR "},
}


def build_agency_proposal_html(
    prospect_name: str,
    agency_name: str = "StrataMark AI Partner",
    industry: str = "SaaS / B2B",
    currency: str = "USD",
    monthly_ad_spend: float = 2500.0,
    current_retainer: float = 1500.0,
    stratamark_plan: str = "AGENCY",
    spend_leak_report: dict | None = None,
    pacing_report: dict | None = None,
    landing_report: dict | None = None,
    notes: str = "",
) -> str:
    """Build a branded, XSS-safe printable Agency Client Pitch Proposal (HTML / Save-as-PDF)."""
    prospect = str(prospect_name or "").strip()
    if not prospect:
        raise ValueError("Prospect / client business name is required.")
    agency = str(agency_name or "StrataMark AI Partner").strip() or "StrataMark AI Partner"
    ind = str(industry or "General").strip() or "General"
    cur = str(currency or "USD").strip().upper()
    if cur not in _PROPOSAL_PLAN_COST:
        cur = "USD"
    plan_key = "PRO" if str(stratamark_plan or "").strip().upper() == "PRO" else "AGENCY"

    ad_spend = max(0.0, float(monthly_ad_spend))
    retainer = max(0.0, float(current_retainer))
    cfg = _PROPOSAL_PLAN_COST[cur]
    sym = cfg["symbol"]
    platform_cost = cfg[plan_key]
    monthly_savings = max(0.0, round(retainer - platform_cost, 2))
    annual_savings = round(monthly_savings * 12.0, 2)
    savings_pct = round((monthly_savings / retainer) * 100.0, 1) if retainer > 0 else 0.0
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    esc = html.escape

    diagnostics_cards: list[str] = []
    if isinstance(spend_leak_report, dict) and spend_leak_report.get("estimated_monthly_waste") is not None:
        waste_mo = float(spend_leak_report.get("estimated_monthly_waste") or 0)
        waste_yr = float(spend_leak_report.get("estimated_annual_waste") or waste_mo * 12)
        eff_score = spend_leak_report.get("efficiency_score", "N/A")
        negs = ", ".join(
            str(n)
            for n in (
                spend_leak_report.get("recommended_negative_keywords")
                or spend_leak_report.get("recommended_negatives")
                or []
            )[:10]
        )
        diagnostics_cards.append(
            f"""<div class="diag-card">
              <h3>Google Ads Spend-Leak Audit</h3>
              <p><strong>Efficiency Score:</strong> {esc(str(eff_score))} / 100 · <strong>Est. Waste:</strong> {esc(sym)}{waste_mo:,.0f}/mo ({esc(sym)}{waste_yr:,.0f}/yr)</p>
              <p class="muted"><strong>First Blocking Negatives:</strong> {esc(negs or 'Exact/Phrase negative shield included')}</p>
            </div>"""
        )

    if isinstance(pacing_report, dict) and pacing_report.get("status"):
        p_status = str(pacing_report.get("status"))
        p_proj = float(pacing_report.get("projected_month_end_spend") or 0)
        p_cap = float(pacing_report.get("recommended_daily_cap") or 0)
        diagnostics_cards.append(
            f"""<div class="diag-card">
              <h3>Budget Pacing &amp; Overspend Forecast</h3>
              <p><strong>Status:</strong> {esc(p_status)} · <strong>Projected Month-End:</strong> {esc(sym)}{p_proj:,.2f}</p>
              <p class="muted"><strong>Recommended Safe Daily Cap:</strong> {esc(sym)}{p_cap:,.2f}/day</p>
            </div>"""
        )

    if isinstance(landing_report, dict) and landing_report.get("readiness_score") is not None:
        l_score = landing_report.get("readiness_score")
        l_grade = str(landing_report.get("grade") or "")
        l_qs = str(landing_report.get("estimated_qs_band") or "")
        top_fix = (landing_report.get("fix_checklist") or [""])[0]
        diagnostics_cards.append(
            f"""<div class="diag-card">
              <h3>Landing Page Message-Match Audit</h3>
              <p><strong>Readiness Score:</strong> {esc(str(l_score))} / 100 ({esc(l_grade)}) · <strong>Est. QS:</strong> {esc(l_qs)}</p>
              <p class="muted"><strong>Priority Fix:</strong> {esc(str(top_fix))}</p>
            </div>"""
        )

    if not diagnostics_cards:
        est_waste_low = round(ad_spend * 0.22, 0)
        diagnostics_cards.append(
            f"""<div class="diag-card">
              <h3>Baseline Waste-Reduction Opportunity</h3>
              <p>Small business Search accounts typically leak 20–35% of spend on broad terms and non-buyer clicks (~{esc(sym)}{est_waste_low:,.0f}/mo on {esc(sym)}{ad_spend:,.0f} spend).</p>
              <p class="muted">Week 1 deploys a full Negative Keyword Shield and PAUSED Exact/Phrase campaign rebuild before increasing spend.</p>
            </div>"""
        )

    custom_notes_html = (
        f"<div class='notes-box'><strong>Custom Account Notes:</strong><p>{esc(str(notes).strip())}</p></div>"
        if str(notes or "").strip()
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(prospect)} — Growth &amp; Guardrail Proposal ({esc(agency)})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #f1f5f9; color: #0f172a; line-height: 1.55; }}
    .wrap {{ max-width: 900px; margin: 28px auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 16px; overflow: hidden; box-shadow: 0 12px 32px rgba(15,23,42,0.08); }}
    .hero {{ background: linear-gradient(135deg, #0b1220 0%, #162447 55%, #064e3b 100%); color: #f8fafc; padding: 30px 34px; }}
    .hero-top {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
    .pill {{ font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: #6ee7b7; font-weight: 700; }}
    .print-btn {{ background: #10b981; color: #052e16; border: none; border-radius: 8px; padding: 8px 14px; font-weight: 700; cursor: pointer; }}
    .hero h1 {{ margin: 10px 0 4px; font-size: 28px; }}
    .hero p {{ margin: 0; color: #cbd5e1; font-size: 14px; }}
    .body {{ padding: 28px 34px; }}
    h2 {{ font-size: 18px; margin: 24px 0 10px; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; color: #0f172a; }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 14px 0 18px; }}
    .kpi {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 10px; padding: 12px; }}
    .kpi span {{ display: block; font-size: 11px; color: #475569; text-transform: uppercase; }}
    .kpi strong {{ font-size: 19px; color: #0f172a; }}
    .kpi.green strong {{ color: #047857; }}
    .diag-card {{ background: #f8fafc; border-left: 4px solid #0ea5e9; border-radius: 8px; padding: 12px 14px; margin-bottom: 10px; }}
    .diag-card h3 {{ margin: 0 0 6px; font-size: 15px; }}
    .diag-card p {{ margin: 4px 0; font-size: 14px; }}
    .muted {{ color: #475569; font-size: 13px; }}
    .roadmap {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 10px; }}
    .week {{ border: 1px solid #cbd5e1; border-radius: 10px; padding: 14px; background: #ffffff; }}
    .week strong {{ display: block; color: #0369a1; margin-bottom: 4px; }}
    .guard-grid {{ background: #ecfdf5; border: 1px solid #6ee7b7; border-radius: 10px; padding: 14px 16px; margin-top: 14px; font-size: 14px; }}
    .guard-grid ul {{ margin: 6px 0 0 18px; padding: 0; }}
    .notes-box {{ background: #fffbeb; border: 1px solid #fcd34d; border-radius: 10px; padding: 12px 14px; margin-top: 14px; font-size: 14px; }}
    .footer {{ background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 16px 34px; display: flex; justify-content: space-between; font-size: 12px; color: #64748b; flex-wrap: wrap; gap: 8px; }}
    @media print {{ body {{ background: #fff; }} .wrap {{ margin: 0; border: none; box-shadow: none; }} .print-btn {{ display: none; }} }}
    @media (max-width: 720px) {{ .kpis, .roadmap {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div class="hero-top">
        <span class="pill">{esc(agency)} · Powered by StrataMark AI Guardrails</span>
        <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
      </div>
      <h1>30-Day Growth &amp; Ad-Spend Protection Proposal</h1>
      <p>Prepared exclusively for <strong>{esc(prospect)}</strong> ({esc(ind)}) · Generated {esc(generated_at)}</p>
    </header>

    <main class="body">
      <h2>1. Executive ROI &amp; Retainer Savings Summary</h2>
      <div class="kpis">
        <div class="kpi"><span>Monthly Ad Spend Protected</span><strong>{esc(sym)}{ad_spend:,.0f}</strong></div>
        <div class="kpi"><span>Current Monthly Retainer</span><strong>{esc(sym)}{retainer:,.0f}</strong></div>
        <div class="kpi green"><span>Est. Monthly Savings</span><strong>{esc(sym)}{monthly_savings:,.0f} ({savings_pct:.0f}%)</strong></div>
        <div class="kpi green"><span>Est. 12-Month Savings</span><strong>{esc(sym)}{annual_savings:,.0f}</strong></div>
      </div>

      <h2>2. Account Diagnostics &amp; Opportunity Findings</h2>
      {"".join(diagnostics_cards)}
      {custom_notes_html}

      <h2>3. 30-Day Guardrail-First Execution Roadmap</h2>
      <div class="roadmap">
        <div class="week"><strong>Week 1 · Spend-Leak Shield &amp; Audit</strong>Deploy blocking negative keywords, lock hard daily/monthly spend caps, and fix landing-page message match before scaling clicks.</div>
        <div class="week"><strong>Week 2 · PAUSED Search Campaign Build</strong>Launch Exact &amp; Phrase buyer-intent campaigns in PAUSED state with validated <=30/<=90 char ad copy for client review.</div>
        <div class="week"><strong>Week 3 · 7-Day Instagram Content Engine</strong>Generate weekly Reels, Carousels, and Story drafts saved in DRAFT status for 1-click human approval.</div>
        <div class="week"><strong>Week 4 · KPI Health Score &amp; Optimization</strong>Deliver cross-channel Health Score trends, side-by-side run comparisons, and downloadable compliance audit logs.</div>
      </div>

      <div class="guard-grid">
        <strong>Non-Negotiable Client Safety Guarantees (Enforced in Code)</strong>
        <ul>
          <li>Hard daily and monthly budget caps verified before every workflow run or ad action.</li>
          <li>Every Google Ads campaign launch and Google Ads Editor CSV starts <strong>PAUSED</strong> by default.</li>
          <li>Every Instagram post starts as <strong>DRAFT</strong> behind explicit human approval.</li>
          <li>Per-workspace Fernet-encrypted credentials, Viewer/Editor client roles, and 1-click Emergency Stop.</li>
        </ul>
      </div>
    </main>

    <footer class="footer">
      <span>Prepared by {esc(agency)} · Platform Tier: {esc(plan_key)} ({esc(cur)})</span>
      <span>Zero unauthorized ad spend · Powered by StrataMark AI</span>
    </footer>
  </div>
</body>
</html>"""


def build_weekly_executive_digest_html(
    workspace_name: str,
    agency_name: str = "StrataMark AI",
    currency: str = "USD",
    kpi_snapshot: dict | None = None,
    spend_leak_report: dict | None = None,
    pacing_report: dict | None = None,
    ig_health_report: dict | None = None,
    runs_count: int = 0,
    drafts_count: int = 0,
    leads_count: int = 0,
    activity_events: list[dict] | None = None,
) -> str:
    """Build a boardroom-ready, XSS-safe Weekly Client Executive Digest (HTML / Save-as-PDF)."""
    esc = html.escape
    ws = str(workspace_name or "Client Workspace").strip() or "Client Workspace"
    agency = str(agency_name or "StrataMark AI").strip() or "StrataMark AI"
    cur = str(currency or "USD").strip().upper()
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    sections: list[str] = []
    if isinstance(kpi_snapshot, dict) and kpi_snapshot:
        h_score = kpi_snapshot.get("health_score", kpi_snapshot.get("Health Score", "N/A"))
        ctr = kpi_snapshot.get("google_ads_ctr", kpi_snapshot.get("Google Ads CTR (%)", "N/A"))
        ig_fol = kpi_snapshot.get("instagram_followers", kpi_snapshot.get("Instagram Followers", "N/A"))
        sections.append(
            f"<div class='card'><h3>Cross-Channel KPI Snapshot</h3>"
            f"<p>Marketing Health Score: <strong>{esc(str(h_score))}</strong> · "
            f"Google Ads CTR: <strong>{esc(str(ctr))}%</strong> · "
            f"Instagram Followers: <strong>{esc(str(ig_fol))}</strong></p></div>"
        )
    if isinstance(spend_leak_report, dict) and spend_leak_report:
        sections.append(
            f"<div class='card'><h3>Google Ads Spend-Leak Guardrail</h3>"
            f"<p>Efficiency Score: <strong>{esc(str(spend_leak_report.get('efficiency_score', 'N/A')))}/100</strong> · "
            f"Estimated Monthly Waste Caught: <strong>{esc(cur)} {float(spend_leak_report.get('estimated_monthly_waste', 0) or 0):,.2f}</strong></p></div>"
        )
    if isinstance(pacing_report, dict) and pacing_report:
        sections.append(
            f"<div class='card'><h3>Monthly Budget Pacing Lock</h3>"
            f"<p>Status: <strong>{esc(str(pacing_report.get('status', 'ON_TRACK')))}</strong> · "
            f"Safe Daily Cap: <strong>{esc(cur)} {float(pacing_report.get('recommended_daily_cap', 0) or 0):,.2f}/day</strong></p></div>"
        )
    if isinstance(ig_health_report, dict) and ig_health_report:
        sections.append(
            f"<div class='card'><h3>Instagram Account Health Audit</h3>"
            f"<p>Health Score: <strong>{esc(str(ig_health_report.get('health_score', 'N/A')))}/100 (Grade {esc(str(ig_health_report.get('grade', 'B')))})</strong> · "
            f"Engagement Rate: <strong>{esc(str(ig_health_report.get('engagement_rate_pct', 0)))}%</strong> · "
            f"CTA Mode: <strong>{esc(str(ig_health_report.get('cta_mode', 'LINK_IN_BIO')))}</strong></p></div>"
        )
    if not sections:
        sections.append(
            "<div class='card'><h3>Active Guardrail Status</h3>"
            "<p>All financial and publishing guardrails are active. Run a Performance Audit or Guardrail Calculator to populate detailed weekly metrics here.</p></div>"
        )

    event_rows = []
    for ev in (activity_events or [])[:10]:
        event_rows.append(
            f"<tr><td>{esc(str(ev.get('timestamp', '')))}</td>"
            f"<td><code>{esc(str(ev.get('action', '')))}</code></td>"
            f"<td>{esc(str(ev.get('status', '')))}</td></tr>"
        )
    events_table = (
        "<table><thead><tr><th>Timestamp</th><th>Action</th><th>Status</th></tr></thead>"
        f"<tbody>{''.join(event_rows)}</tbody></table>"
        if event_rows
        else "<p class='muted'>No compliance activity events recorded yet this week.</p>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(ws)} — Weekly Executive Digest ({esc(agency)})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #f1f5f9; color: #0f172a; line-height: 1.55; }}
    .wrap {{ max-width: 900px; margin: 28px auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 16px; overflow: hidden; box-shadow: 0 12px 32px rgba(15,23,42,0.08); }}
    .hero {{ background: linear-gradient(135deg, #0b1220 0%, #162447 55%, #064e3b 100%); color: #f8fafc; padding: 28px 34px; }}
    .top {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
    .pill {{ font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: #6ee7b7; font-weight: 700; }}
    .print-btn {{ background: #10b981; color: #052e16; border: none; border-radius: 8px; padding: 8px 14px; font-weight: 700; cursor: pointer; }}
    .body {{ padding: 26px 34px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 14px 0 20px; }}
    .kpi {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 10px; padding: 12px; }}
    .kpi span {{ display: block; font-size: 11px; color: #475569; text-transform: uppercase; }}
    .kpi strong {{ font-size: 20px; }}
    .card {{ background: #f8fafc; border-left: 4px solid #0ea5e9; border-radius: 8px; padding: 12px 16px; margin-bottom: 10px; }}
    .card h3 {{ margin: 0 0 4px; font-size: 15px; }}
    .card p {{ margin: 0; font-size: 14px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; }}
    th {{ background: #f1f5f9; }}
    .guard {{ background: #ecfdf5; border: 1px solid #6ee7b7; border-radius: 10px; padding: 14px 16px; margin-top: 16px; font-size: 14px; }}
    .muted {{ color: #64748b; font-size: 13px; }}
    .footer {{ background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 14px 34px; font-size: 12px; color: #64748b; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }}
    @media print {{ body {{ background: #fff; }} .wrap {{ margin: 0; border: none; box-shadow: none; }} .print-btn {{ display: none; }} }}
    @media (max-width: 720px) {{ .kpis {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div class="top">
        <span class="pill">{esc(agency)} · Weekly Executive Digest</span>
        <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
      </div>
      <h1 style="margin: 10px 0 4px; font-size: 26px;">{esc(ws)} — Weekly Marketing &amp; Guardrail Summary</h1>
      <p style="margin: 0; color: #cbd5e1; font-size: 14px;">Currency: <strong>{esc(cur)}</strong> · Generated {esc(generated_at)}</p>
    </header>
    <main class="body">
      <div class="kpis">
        <div class="kpi"><span>Saved Workflow Runs</span><strong>{int(runs_count)}</strong></div>
        <div class="kpi"><span>Scheduled IG Drafts</span><strong>{int(drafts_count)}</strong></div>
        <div class="kpi"><span>Early-Bird Leads</span><strong>{int(leads_count)}</strong></div>
        <div class="kpi"><span>Guardrail Lock</span><strong style="color:#047857;">ACTIVE</strong></div>
      </div>

      <h2 style="font-size: 17px; margin: 18px 0 10px;">1. Channel Diagnostics &amp; Guardrail Findings</h2>
      {"".join(sections)}

      <h2 style="font-size: 17px; margin: 22px 0 10px;">2. Recent Audited Compliance Activity</h2>
      {events_table}

      <div class="guard">
        <strong>Verified Safety Controls:</strong> Hard daily &amp; monthly spend caps enforced in code · Google Ads campaigns launch <strong>PAUSED</strong> · Instagram posts remain <strong>DRAFT</strong> until human click approval · Channel tokens encrypted with Fernet AES-128-CBC.
      </div>
    </main>
    <footer class="footer">
      <span>Prepared by {esc(agency)} · Workspace: {esc(ws)}</span>
      <span>Powered by StrataMark AI · Zero Unauthorized Ad Spend</span>
    </footer>
  </div>
</body>
</html>"""


def build_compliance_audit_trail_csv(trail: dict) -> str:
    """Build a formula-safe CSV export of a workspace's compliance & guardrail audit trail."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Section", "Control / Timestamp", "Status", "Value / Details"])

    ws_id = trail.get("workspace_id", "")
    biz = trail.get("business_name", "")
    cur = trail.get("currency", "USD")
    posture = trail.get("guardrail_posture") or {}
    vault = trail.get("vault_status") or {}
    rbac = trail.get("access_control") or {}
    activity = trail.get("activity_summary") or {}

    summary_rows = [
        ("Workspace", "Workspace ID & Name", "ACTIVE", f"{ws_id} ({biz}) · Plan {trail.get('plan_tier', 'FREE')}"),
        ("Compliance", "Guardrail Compliance Score", trail.get("compliance_grade", "A"), f"{trail.get('compliance_score', 0)} / 100"),
        ("Guardrail", "Hard Monthly Spend Cap", "ENFORCED" if posture.get("within_monthly_cap") else "EXCEEDED", f"{cur} {posture.get('requested_monthly_budget', 0):,.2f} / {cur} {posture.get('max_monthly_budget', 0):,.2f}"),
        ("Guardrail", "Hard Daily Spend Cap", "ENFORCED" if posture.get("daily_cap_valid") else "REVIEW", f"{cur} {posture.get('max_daily_budget', 0):,.2f}"),
        ("Guardrail", "Google Ads Default Launch", posture.get("google_ads_default_status", "PAUSED"), "Campaigns & Editor CSVs launch PAUSED"),
        ("Guardrail", "Instagram Default Launch", posture.get("instagram_default_status", "DRAFT"), "Posts require explicit human click approval"),
        ("Vault", "OAuth Credential Encryption", "ENCRYPTED", str(vault.get("encryption_cipher", "Fernet AES-128-CBC + HMAC-SHA256"))),
        ("Vault", "Connected Channels", f"{vault.get('connected_channels', 0)}/2", f"Instagram={vault.get('instagram_connected', False)} · GoogleAds={vault.get('google_ads_connected', False)}"),
        ("RBAC", "Workspace Team Members", str(rbac.get("total_members", 0)), json.dumps(rbac.get("role_counts") or {}, ensure_ascii=False)),
    ]
    for sec, ctrl, st_val, det in summary_rows:
        writer.writerow([_safe_csv_cell(sec), _safe_csv_cell(ctrl), _safe_csv_cell(st_val), _safe_csv_cell(det)])

    for m in rbac.get("members") or []:
        writer.writerow(
            [
                "RBAC Member",
                _safe_csv_cell(m.get("email", "")),
                _safe_csv_cell(m.get("role", "")),
                _safe_csv_cell(m.get("full_name", "")),
            ]
        )

    for ev in activity.get("recent_events") or []:
        writer.writerow(
            [
                "Audit Event",
                _safe_csv_cell(ev.get("timestamp", "")),
                _safe_csv_cell(ev.get("status", "")),
                _safe_csv_cell(f"{ev.get('action', '')}: {json.dumps(ev.get('details') or {}, ensure_ascii=False)}"),
            ]
        )
    return buf.getvalue()


def build_campaign_signoffs_csv(workspace_name: str, signoffs: list[dict]) -> str:
    """Build a formula-safe CSV ledger of human campaign launch sign-off receipts."""
    ws = str(workspace_name or "StrataMark AI Workspace").strip()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Workspace",
            "Sign-Off ID",
            "Signed At (UTC)",
            "Campaign Name",
            "Channel",
            "Approver",
            "Role",
            "Monthly Cap",
            "Daily Cap",
            "Pre-Flight Score",
            "Default Launch Status",
            "Notes",
        ]
    )
    for row in signoffs or []:
        writer.writerow(
            [
                _safe_csv_cell(ws),
                row.get("id", ""),
                _safe_csv_cell(row.get("signed_at", "")),
                _safe_csv_cell(row.get("campaign_name", "")),
                _safe_csv_cell(row.get("channel", "")),
                _safe_csv_cell(row.get("approver_name", "")),
                _safe_csv_cell(row.get("approver_role", "")),
                f"{float(row.get('monthly_cap') or 0.0):.2f}",
                f"{float(row.get('daily_cap') or 0.0):.2f}",
                int(row.get("preflight_score") or 0),
                _safe_csv_cell(row.get("launch_status", "PAUSED")),
                _safe_csv_cell(row.get("notes", "")),
            ]
        )
    return "\ufeff" + buf.getvalue()


def build_cap_history_csv(workspace_name: str, history: list[dict]) -> str:
    """Build a formula-safe CSV export of hard monthly/daily spend-cap change events."""
    ws = str(workspace_name or "StrataMark AI Workspace").strip()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Workspace",
            "Change ID",
            "Changed At (UTC)",
            "Direction",
            "Currency",
            "Old Monthly Cap",
            "New Monthly Cap",
            "Monthly Delta",
            "Old Daily Cap",
            "New Daily Cap",
            "Daily Delta",
            "Actor",
            "Reason",
        ]
    )
    for item in history or []:
        writer.writerow(
            [
                _safe_csv_cell(ws),
                item.get("id", ""),
                _safe_csv_cell(item.get("changed_at", "")),
                _safe_csv_cell(item.get("direction", "")),
                _safe_csv_cell(item.get("currency", "USD")),
                f"{float(item.get('old_max_monthly') or 0.0):.2f}",
                f"{float(item.get('new_max_monthly') or 0.0):.2f}",
                f"{float(item.get('monthly_delta') or 0.0):.2f}",
                f"{float(item.get('old_max_daily') or 0.0):.2f}",
                f"{float(item.get('new_max_daily') or 0.0):.2f}",
                f"{float(item.get('daily_delta') or 0.0):.2f}",
                _safe_csv_cell(item.get("actor", "")),
                _safe_csv_cell(item.get("reason", "")),
            ]
        )
    return "\ufeff" + buf.getvalue()


def build_agency_portfolio_csv(overview: dict) -> str:
    """Build a formula-safe CSV rollup of all client workspaces in an agency portfolio."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Workspace ID",
            "Business Name",
            "Plan Tier",
            "Currency",
            "Hard Monthly Cap",
            "Hard Daily Cap",
            "Runs This Month",
            "Monthly Run Limit",
            "Quota Utilization %",
            "Connected Channels",
            "Pending IG Drafts",
            "Human Sign-Offs",
            "Cap Changes",
            "Saved Negatives",
            "Strategy Templates",
            "Latest Health Score",
            "Guardrail Lock",
        ]
    )
    for row in overview.get("workspaces") or []:
        writer.writerow(
            [
                _safe_csv_cell(row.get("workspace_id", "")),
                _safe_csv_cell(row.get("business_name", "")),
                _safe_csv_cell(row.get("plan_tier", "")),
                _safe_csv_cell(row.get("currency", "USD")),
                f"{float(row.get('max_monthly_budget') or 0.0):.2f}",
                f"{float(row.get('max_daily_budget') or 0.0):.2f}",
                int(row.get("runs_this_month") or 0),
                int(row.get("monthly_run_limit") or 0),
                f"{float(row.get('utilization_pct') or 0.0):.1f}",
                int(row.get("connected_channels") or 0),
                int(row.get("pending_drafts") or 0),
                int(row.get("signoffs_count") or 0),
                int(row.get("cap_changes_count") or 0),
                int(row.get("negatives_count") or 0),
                int(row.get("templates_count") or 0),
                row.get("latest_health_score") if row.get("latest_health_score") is not None else "",
                _safe_csv_cell(row.get("guardrail_lock", "PAUSED/DRAFT")),
            ]
        )
    return "\ufeff" + buf.getvalue()


def build_webhook_deliveries_csv(workspace_name: str, deliveries: list[dict]) -> str:
    """Build a formula-safe, secret-free CSV audit log of outbound webhook delivery & preview receipts."""
    ws = str(workspace_name or "StrataMark AI Workspace").strip()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Workspace",
            "Delivery ID",
            "Created At (UTC)",
            "Event Type",
            "Channel",
            "Endpoint Host",
            "Status",
            "Signature Timestamp",
            "HMAC Prefix",
            "Attempts",
            "Dry Run",
            "Payload Bytes",
        ]
    )
    for row in deliveries or []:
        writer.writerow(
            [
                _safe_csv_cell(ws),
                row.get("id", ""),
                _safe_csv_cell(row.get("created_at", "")),
                _safe_csv_cell(row.get("event_type", "")),
                _safe_csv_cell(row.get("channel_type", "")),
                _safe_csv_cell(row.get("endpoint_host", "")),
                _safe_csv_cell(row.get("delivery_status", "")),
                int(row.get("signature_timestamp") or 0),
                _safe_csv_cell(row.get("signature_prefix", "")),
                int(row.get("attempt_count") or 1),
                "YES" if row.get("dry_run", True) else "NO",
                int(row.get("payload_bytes") or 0),
            ]
        )
    return "\ufeff" + buf.getvalue()


def build_billing_ledger_csv(workspace_name: str, events: list[dict]) -> str:
    """Build a formula-safe UTF-8 BOM CSV export of workspace subscription billing receipts."""
    ws = str(workspace_name or "StrataMark AI Workspace").strip()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Workspace",
            "Receipt ID",
            "Event ID",
            "Provider",
            "Plan Tier",
            "Amount",
            "Status",
            "Timestamp (UTC)",
        ]
    )
    for row in events or []:
        writer.writerow(
            [
                _safe_csv_cell(ws),
                row.get("Receipt ID", row.get("id", "")),
                _safe_csv_cell(row.get("Event ID", row.get("event_id", ""))),
                _safe_csv_cell(row.get("Provider", row.get("provider", ""))),
                _safe_csv_cell(row.get("Plan", row.get("plan_tier", ""))),
                _safe_csv_cell(row.get("Amount", "")),
                _safe_csv_cell(row.get("Status", row.get("status", ""))),
                _safe_csv_cell(row.get("Timestamp (UTC)", row.get("created_at", ""))),
            ]
        )
    return "\ufeff" + buf.getvalue()


def build_workspace_billing_statement_html(
    workspace_usage: dict,
    billing_events: list[dict],
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable HTML/PDF subscription & usage statement."""
    usage = workspace_usage or {}
    events = list(billing_events or [])
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_id = html.escape(str(usage.get("workspace_id") or "default").strip())
    ws_name = html.escape(str(usage.get("workspace_name") or usage.get("business_name") or "Workspace").strip())
    plan_tier = html.escape(str(usage.get("plan_tier") or "FREE").strip().upper())
    currency = html.escape(str(usage.get("currency") or "USD").strip().upper())
    runs_used = int(usage.get("runs_this_month") or 0)
    run_limit = int(usage.get("monthly_run_limit") or 10)
    max_monthly = float(usage.get("max_monthly_budget") or 0.0)
    max_daily = float(usage.get("max_daily_budget") or 0.0)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    paid_count = sum(1 for e in events if str(e.get("Status", e.get("status", ""))).upper() == "PAID")
    refunded_count = sum(1 for e in events if str(e.get("Status", e.get("status", ""))).upper() == "REFUNDED")

    if events:
        rows_html = "\n".join(
            f"<tr>"
            f"<td>#{html.escape(str(e.get('Receipt ID', e.get('id', ''))))}</td>"
            f"<td><code>{html.escape(str(e.get('Event ID', e.get('event_id', ''))))}</code></td>"
            f"<td>{html.escape(str(e.get('Provider', e.get('provider', ''))).upper())}</td>"
            f"<td><strong>{html.escape(str(e.get('Plan', e.get('plan_tier', ''))).upper())}</strong></td>"
            f"<td>{html.escape(str(e.get('Amount', '')))}</td>"
            f"<td><span class='pill'>{html.escape(str(e.get('Status', e.get('status', ''))).upper())}</span></td>"
            f"<td>{html.escape(str(e.get('Timestamp (UTC)', e.get('created_at', ''))))}</td>"
            f"</tr>"
            for e in events
        )
        ledger_block = f"""
        <table>
          <thead>
            <tr>
              <th>Receipt</th>
              <th>Event Reference</th>
              <th>Gateway</th>
              <th>Plan</th>
              <th>Amount</th>
              <th>Status</th>
              <th>Timestamp (UTC)</th>
            </tr>
          </thead>
          <tbody>
            {rows_html}
          </tbody>
        </table>
        """
    else:
        ledger_block = (
            "<div class='empty-box'>"
            "<strong>No paid invoices recorded yet ($0.00 Free Beta / Trial State).</strong><br/>"
            "Verified Dodo Payments, Lemon Squeezy, Stripe, or Razorpay subscription receipts appear here automatically."
            "</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Subscription &amp; Usage Statement — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#0b1220; color:#e2e8f0; margin:0; padding:28px; }}
    .sheet {{ max-width:900px; margin:0 auto; background:#111c30; border:1px solid #263856; border-radius:16px; padding:28px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; border-bottom:1px solid #263856; padding-bottom:18px; }}
    .brand {{ font-size:0.82rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.86rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:20px 0; }}
    .kpi {{ background:#0b1220; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.75rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.18rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; margin-top:12px; font-size:0.84rem; }}
    th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; font-size:0.76rem; text-transform:uppercase; }}
    .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; background:#0d3a32; color:#6ee7b7; font-weight:700; font-size:0.74rem; }}
    .empty-box {{ background:#0b1220; border:1px dashed #2e4568; border-radius:12px; padding:16px; color:#cbd5e1; margin-top:12px; font-size:0.88rem; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #263856; font-size:0.78rem; color:#94a3b8; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .sheet {{ background:#fff; border:1px solid #cbd5e1; }} .kpi, .empty-box {{ background:#f8fafc; border-color:#cbd5e1; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="sheet">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Official Subscription &amp; Guardrail Statement</div>
        <h1>{ws_name}</h1>
        <div class="muted">Workspace ID: <code>{ws_id}</code> · Generated: {generated_at}</div>
      </div>
      <div style="text-align:right;">
        <div class="pill">PLAN: {plan_tier}</div>
        <div class="muted" style="margin-top:6px;">Currency: {currency} · Paid: {paid_count} · Refunded: {refunded_count}</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Active Plan Tier</span><strong>{plan_tier}</strong></div>
      <div class="kpi"><span>Monthly AI Run Quota</span><strong>{runs_used} / {run_limit}</strong></div>
      <div class="kpi"><span>Hard Monthly Ad Cap</span><strong>{currency} {max_monthly:,.2f}</strong></div>
      <div class="kpi"><span>Hard Daily Ad Cap</span><strong>{currency} {max_daily:,.2f}</strong></div>
    </div>

    <h2 style="font-size:1.05rem; margin-bottom:6px;">Verified Billing Ledger &amp; Payment Receipts</h2>
    {ledger_block}

    <div class="foot">
      Non-Negotiable Safety Guarantee: Hard daily &amp; monthly spend caps enforced in code · Google Ads campaigns &amp; Editor CSVs start <strong>PAUSED</strong> · Instagram posts start <strong>DRAFT</strong>.
    </div>
  </div>
</body>
</html>"""


def build_workspace_compliance_certificate_html(
    guardrail_score: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable Boardroom Guardrail Compliance Certificate."""
    gs = guardrail_score or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_name = html.escape(str(gs.get("workspace_name") or "Workspace").strip())
    ws_id = html.escape(str(gs.get("workspace_id") or "default").strip())
    cert_id = html.escape(str(gs.get("certificate_id") or "SMK-CERT-00000000"))
    fingerprint = html.escape(str(gs.get("verification_fingerprint_sha256") or "0000000000000000"))
    grade = html.escape(str(gs.get("grade") or "A"))
    score = int(gs.get("score") or 0)
    plan_tier = html.escape(str(gs.get("plan_tier") or "FREE"))
    currency = html.escape(str(gs.get("currency") or "USD"))
    cap_m = float(gs.get("max_monthly_budget") or 0.0)
    cap_d = float(gs.get("max_daily_budget") or 0.0)
    evaluated_at = html.escape(str(gs.get("evaluated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    pillar_rows = "\n".join(
        f"<tr>"
        f"<td><strong>{html.escape(str(p.get('label', '')))}</strong></td>"
        f"<td>{int(p.get('score', 0))} / {int(p.get('max_score', 0))}</td>"
        f"<td><span class='pill'>{html.escape(str(p.get('status', 'PASS')))}</span></td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td>"
        f"</tr>"
        for p in (gs.get("pillars") or [])
    )

    recs = gs.get("recommendations") or []
    if recs:
        rec_items = "".join(f"<li>{html.escape(str(r))}</li>" for r in recs)
        rec_html = f"<h2 style='font-size:1.02rem; margin-top:18px;'>Recommended Hardening Steps</h2><ul>{rec_items}</ul>"
    else:
        rec_html = "<div class='ok-box'><strong>100/100 Guardrail Hygiene Achieved:</strong> Every spend cap, negative blocklist, alert rule, encrypted vault, and governance control passed.</div>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Guardrail Compliance Certificate — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .cert {{ max-width:920px; margin:0 auto; background:#0f192d; border:2px solid #10b981; border-radius:18px; padding:30px; }}
    .hdr {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:18px; }}
    .eyebrow {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.1em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.65rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.85rem; }}
    .grade-box {{ text-align:center; background:#0b2a29; border:1px solid #10b981; border-radius:14px; padding:12px 20px; min-width:130px; }}
    .grade-box .g {{ font-size:2rem; font-weight:800; color:#6ee7b7; line-height:1.1; }}
    .grade-box .s {{ font-size:0.85rem; color:#cbd5e1; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:20px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#38bdf8; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:0.84rem; }}
    th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; font-size:0.75rem; text-transform:uppercase; }}
    .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; background:#0d3a32; color:#6ee7b7; font-weight:700; font-size:0.74rem; }}
    .ok-box {{ margin-top:18px; background:#0b2a29; border:1px solid #10b981; border-radius:12px; padding:14px; color:#d1fae5; font-size:0.88rem; }}
    .seal {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; display:flex; justify-content:space-between; flex-wrap:wrap; gap:10px; font-size:0.78rem; color:#94a3b8; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .cert {{ background:#fff; border-color:#059669; }} .kpi, .grade-box, .ok-box {{ background:#f8fafc; color:#0f172a; }} h1, .grade-box .g, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="cert">
    <div class="hdr">
      <div>
        <div class="eyebrow">{safe_agency} · Official AI Marketing Guardrail Compliance Certificate</div>
        <h1>{ws_name}</h1>
        <div class="muted">Certificate ID: <code>{cert_id}</code> · Workspace: <code>{ws_id}</code> ({plan_tier}) · Issued: {evaluated_at} UTC</div>
      </div>
      <div class="grade-box">
        <div class="g">{grade}</div>
        <div class="s">{score} / 100 Score</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Hard Monthly Cap</span><strong>{currency} {cap_m:,.0f}</strong></div>
      <div class="kpi"><span>Hard Daily Cap</span><strong>{currency} {cap_d:,.0f}</strong></div>
      <div class="kpi"><span>Google Ads Default</span><strong>PAUSED ($0 Auto-Spend)</strong></div>
      <div class="kpi"><span>Instagram Default</span><strong>DRAFT (Human Approval)</strong></div>
    </div>

    <h2 style="font-size:1.05rem; margin-bottom:6px;">7-Pillar Guardrail Verification Ledger</h2>
    <table>
      <thead>
        <tr>
          <th>Safety Pillar</th>
          <th>Score</th>
          <th>Status</th>
          <th>Verified Control</th>
        </tr>
      </thead>
      <tbody>
        {pillar_rows}
      </tbody>
    </table>

    {rec_html}

    <div class="seal">
      <span>SHA-256 Attestation Fingerprint: <code>{fingerprint}</code></span>
      <span>Secret-Free Compliance Document · Zero OAuth Tokens, Keys, or PII Included</span>
    </div>
  </div>
</body>
</html>"""


def build_workspace_onboarding_pack_html(
    pack: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable Client Welcome & 30-Day Safe Kickoff Packet."""
    p = pack or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_name = html.escape(str(p.get("workspace_name") or "Client Workspace").strip())
    ws_id = html.escape(str(p.get("workspace_id") or "default").strip())
    plan_tier = html.escape(str(p.get("plan_tier") or "FREE"))
    currency = html.escape(str(p.get("currency") or "USD"))
    caps = p.get("hard_caps") or {}
    cap_m = float(caps.get("max_monthly_budget") or 0.0)
    cap_d = float(caps.get("max_daily_budget") or 0.0)
    gs = p.get("guardrail_score") or {}
    prog = p.get("onboarding_progress") or {}
    pct = int(prog.get("percent") or 0)
    generated = html.escape(str(p.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    steps_html = "\n".join(
        f"<tr><td><strong>{html.escape(str(s.get('title', '')))}</strong></td>"
        f"<td><span class='pill'>{'COMPLETE' if s.get('done') else 'PENDING'}</span></td></tr>"
        for s in (prog.get("steps") or [])
    )
    roadmap_html = "\n".join(
        f"<tr><td><strong>{html.escape(str(r.get('week', '')))}</strong></td>"
        f"<td><strong>{html.escape(str(r.get('title', '')))}</strong></td>"
        f"<td>{html.escape(str(r.get('deliverable', '')))}</td></tr>"
        for r in (p.get("roadmap_30d") or [])
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Client Onboarding &amp; 30-Day Kickoff Pack — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:900px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:28px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.85rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.1rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:0.85rem; }}
    th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; font-size:0.75rem; text-transform:uppercase; }}
    .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; background:#0d3a32; color:#6ee7b7; font-weight:700; font-size:0.74rem; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi {{ background:#f8fafc; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Client Welcome &amp; 30-Day Safe Kickoff Pack</div>
        <h1>{ws_name}</h1>
        <div class="muted">Workspace: <code>{ws_id}</code> ({plan_tier}) · Generated: {generated} UTC</div>
      </div>
      <div><span class="pill">ONBOARDING: {pct}%</span></div>
    </div>
    <div class="kpis">
      <div class="kpi"><span>Guardrail Score</span><strong>{int(gs.get('score') or 0)}/100 ({html.escape(str(gs.get('grade') or 'A'))})</strong></div>
      <div class="kpi"><span>Hard Monthly Cap</span><strong>{currency} {cap_m:,.0f}</strong></div>
      <div class="kpi"><span>Hard Daily Cap</span><strong>{currency} {cap_d:,.0f}</strong></div>
      <div class="kpi"><span>Launch Locks</span><strong>PAUSED / DRAFT</strong></div>
    </div>
    <h2 style="font-size:1.02rem; margin-bottom:6px;">4-Step Workspace Setup Checklist</h2>
    <table><thead><tr><th>Checklist Step</th><th>Status</th></tr></thead><tbody>{steps_html}</tbody></table>
    <h2 style="font-size:1.02rem; margin:18px 0 6px;">30-Day Guardrail-First Execution Roadmap</h2>
    <table><thead><tr><th>Window</th><th>Milestone</th><th>Deliverable</th></tr></thead><tbody>{roadmap_html}</tbody></table>
    <div class="foot">Zero credentials, OAuth tokens, or private API keys are included in this document. Google Ads starts PAUSED · Instagram starts DRAFT.</div>
  </div>
</body>
</html>"""


def build_agency_portfolio_rollup_csv(rollup: dict) -> str:
    """Build a formula-injection-safe Agency Portfolio Rollup & Budget Pacing CSV."""
    r = rollup or {}
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Workspace ID",
            "Workspace Name",
            "Plan Tier",
            "Currency",
            "Monthly Cap",
            "Daily Cap",
            "Implied 30.4x Monthly Pacing",
            "Guardrail Score",
            "Grade",
            "Risk Flag",
            "Runs Used",
            "Run Limit",
            "Pending IG Drafts",
            "Default Locks",
        ]
    )
    for ws in (r.get("workspaces") or []):
        writer.writerow(
            [
                _safe_csv_cell(ws.get("workspace_id", "")),
                _safe_csv_cell(ws.get("workspace_name", "")),
                _safe_csv_cell(ws.get("plan_tier", "FREE")),
                _safe_csv_cell(ws.get("currency", "USD")),
                f"{float(ws.get('max_monthly_budget') or 0.0):.2f}",
                f"{float(ws.get('max_daily_budget') or 0.0):.2f}",
                f"{float(ws.get('implied_monthly_pacing') or 0.0):.2f}",
                int(ws.get("guardrail_score") or 0),
                _safe_csv_cell(ws.get("guardrail_grade", "B")),
                _safe_csv_cell(ws.get("risk_flag", "HEALTHY")),
                int(ws.get("runs_this_month") or 0),
                int(ws.get("monthly_run_limit") or 10),
                int(ws.get("drafts_pending") or 0),
                _safe_csv_cell(ws.get("default_locks", "PAUSED/DRAFT")),
            ]
        )
    return buf.getvalue()


def build_agency_portfolio_rollup_html(
    rollup: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable Multi-Client Agency Portfolio Pacing & Guardrail Report."""
    r = rollup or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_count = int(r.get("workspace_count") or 0)
    avg_score = float(r.get("avg_guardrail_score") or 0.0)
    p_grade = html.escape(str(r.get("portfolio_grade") or "A"))
    risk = r.get("risk_breakdown") or {}
    healthy = int(risk.get("healthy") or 0)
    watch = int(risk.get("watch") or 0)
    critical = int(risk.get("critical") or 0)
    total_runs = int(r.get("total_runs_this_month") or 0)
    total_drafts = int(r.get("total_drafts_pending") or 0)
    generated = html.escape(str(r.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    cur_rows = "\n".join(
        f"<tr>"
        f"<td><strong>{html.escape(str(c.get('currency', 'USD')))}</strong></td>"
        f"<td>{int(c.get('workspace_count') or 0)}</td>"
        f"<td>{float(c.get('total_monthly_cap') or 0.0):,.2f}</td>"
        f"<td>{float(c.get('total_daily_cap') or 0.0):,.2f}</td>"
        f"<td>{float(c.get('implied_monthly_pacing') or 0.0):,.2f}</td>"
        f"</tr>"
        for c in (r.get("currency_cap_totals") or [])
    ) or "<tr><td colspan='5'>No active client workspaces.</td></tr>"

    ws_rows = "\n".join(
        f"<tr>"
        f"<td><strong>{html.escape(str(w.get('workspace_name', '')))}</strong><br/><span class='muted'><code>{html.escape(str(w.get('workspace_id', '')))}</code> · {html.escape(str(w.get('plan_tier', 'FREE')))}</span></td>"
        f"<td>{html.escape(str(w.get('currency', 'USD')))} {float(w.get('max_monthly_budget') or 0.0):,.0f} / mo<br/><span class='muted'>{float(w.get('max_daily_budget') or 0.0):,.0f}/day</span></td>"
        f"<td><strong>{int(w.get('guardrail_score') or 0)}/100</strong> ({html.escape(str(w.get('guardrail_grade', 'B')))})</td>"
        f"<td><span class='pill pill-{html.escape(str(w.get('risk_flag', 'HEALTHY')).lower())}'>{html.escape(str(w.get('risk_flag', 'HEALTHY')))}</span></td>"
        f"<td>{int(w.get('runs_this_month') or 0)}/{int(w.get('monthly_run_limit') or 10)} runs · {int(w.get('drafts_pending') or 0)} drafts</td>"
        f"</tr>"
        for w in (r.get("workspaces") or [])
    ) or "<tr><td colspan='5'>No client workspaces matched this filter.</td></tr>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agency Portfolio Guardrail &amp; Pacing Report — {safe_agency}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:980px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:28px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.8rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.12rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:0.84rem; }}
    th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid #1e3150; vertical-align:top; }}
    th {{ color:#94a3b8; font-size:0.74rem; text-transform:uppercase; }}
    .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; font-weight:700; font-size:0.73rem; }}
    .pill-healthy {{ background:#0d3a32; color:#6ee7b7; }}
    .pill-watch {{ background:#3b2f0b; color:#fde68a; }}
    .pill-critical {{ background:#450a19; color:#fda4af; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi {{ background:#f8fafc; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Multi-Client Agency Portfolio Guardrail &amp; Pacing Report</div>
        <h1>Executive Portfolio Command ({ws_count} Workspaces)</h1>
        <div class="muted">Generated: {generated} UTC · Risk Summary: {healthy} Healthy · {watch} Watch · {critical} Critical</div>
      </div>
      <div><span class="pill pill-healthy">PORTFOLIO GRADE: {p_grade} ({avg_score:.1f}/100)</span></div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Client Workspaces</span><strong>{ws_count}</strong></div>
      <div class="kpi"><span>Avg Hygiene Score</span><strong>{avg_score:.1f} / 100</strong></div>
      <div class="kpi"><span>AI Runs This Month</span><strong>{total_runs}</strong></div>
      <div class="kpi"><span>Pending IG Drafts</span><strong>{total_drafts} (DRAFT Lock)</strong></div>
    </div>

    <h2 style="font-size:1.02rem; margin-bottom:6px;">Combined Hard Spend Caps by Currency</h2>
    <table>
      <thead><tr><th>Currency</th><th>Workspaces</th><th>Total Monthly Cap</th><th>Total Daily Cap</th><th>Implied 30.4x Pacing</th></tr></thead>
      <tbody>{cur_rows}</tbody>
    </table>

    <h2 style="font-size:1.02rem; margin:18px 0 6px;">Client Workspace Guardrail &amp; Pacing Matrix</h2>
    <table>
      <thead><tr><th>Workspace</th><th>Hard Caps</th><th>Hygiene</th><th>Risk</th><th>Activity</th></tr></thead>
      <tbody>{ws_rows}</tbody>
    </table>

    <div class="foot">Secret-Free Executive Report · Zero OAuth tokens, webhook secrets, API keys, or customer PII included · Google Ads starts PAUSED · Instagram starts DRAFT.</div>
  </div>
</body>
</html>"""


def build_before_after_impact_html(
    report: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable Before vs. After Spend-Leak & Retainer Impact Report."""
    r = report or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_name = html.escape(str(r.get("workspace_name") or "Client Workspace").strip())
    ws_id = html.escape(str(r.get("workspace_id") or "default").strip())
    plan_tier = html.escape(str(r.get("plan_tier") or "PRO"))
    cur = html.escape(str(r.get("currency") or "USD"))
    sym = html.escape(str(r.get("symbol") or "$"))
    gs = r.get("guardrail_score") or {}
    b = r.get("before") or {}
    a = r.get("after") or {}
    generated = html.escape(str(r.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Before vs. After Spend-Leak Impact Report — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:940px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:28px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.2rem; color:#6ee7b7; }}
    .split {{ display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:16px; margin-top:16px; }}
    .pane {{ border-radius:14px; padding:18px; }}
    .pane-before {{ background:rgba(239,68,68,0.08); border:1px solid rgba(248,113,113,0.4); }}
    .pane-after {{ background:rgba(16,185,129,0.08); border:1px solid rgba(52,211,153,0.45); }}
    .pane h2 {{ margin:0 0 10px; font-size:1.05rem; }}
    .pane-before h2 {{ color:#fca5a5; }}
    .pane-after h2 {{ color:#6ee7b7; }}
    ul {{ margin:0; padding-left:18px; font-size:0.88rem; line-height:1.65; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, .pane {{ background:#f8fafc; color:#0f172a; }} h1, .kpi strong, .pane h2 {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Before vs. After Spend-Leak &amp; Retainer Impact Report</div>
        <h1>{ws_name}</h1>
        <div class="muted">Workspace: <code>{ws_id}</code> ({plan_tier}) · Guardrail Score: <strong>{int(gs.get('score') or 0)}/100 ({html.escape(str(gs.get('grade') or 'A'))})</strong> · Generated: {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div class="muted">Currency: <strong>{cur}</strong></div>
        <div class="muted">Seal: <code>{html.escape(str(gs.get('certificate_id') or 'SMK-CERT'))}</code></div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Monthly Ad Waste Blocked</span><strong>{sym}{float(a.get('monthly_waste_blocked') or 0.0):,.0f} / mo</strong></div>
      <div class="kpi"><span>Annual Retainer Saved</span><strong>{sym}{float(a.get('annual_retainer_saved') or 0.0):,.0f} / yr</strong></div>
      <div class="kpi"><span>Total Modeled Annual Impact</span><strong>{sym}{float(a.get('total_annual_impact') or 0.0):,.0f} / yr</strong></div>
    </div>

    <div class="split">
      <div class="pane pane-before">
        <h2>BEFORE StrataMark AI (Unprotected)</h2>
        <ul>
          <li><strong>Monthly Ad Spend:</strong> {sym}{float(b.get('monthly_ad_spend') or 0.0):,.0f} ({cur})</li>
          <li><strong>Non-Buyer Spend Leak ({float(b.get('estimated_waste_pct') or 28.0):.0f}%):</strong> {sym}{float(b.get('monthly_waste_leak') or 0.0):,.0f}/mo ({sym}{float(b.get('annual_waste_leak') or 0.0):,.0f}/yr)</li>
          <li><strong>Unaligned 30.4x Overspend Exposure:</strong> up to {sym}{float(b.get('unaligned_30_4x_exposure') or 0.0):,.0f}/mo</li>
          <li><strong>Traditional Agency Retainer:</strong> {sym}{float(b.get('monthly_agency_retainer') or 0.0):,.0f}/mo</li>
          <li><strong>Launch Behavior:</strong> {html.escape(str(b.get('launch_state') or 'Unprotected LIVE'))}</li>
        </ul>
      </div>
      <div class="pane pane-after">
        <h2>AFTER StrataMark AI (Guardrail-Locked)</h2>
        <ul>
          <li><strong>Hard Monthly Cap:</strong> {sym}{float(a.get('hard_monthly_cap') or 0.0):,.0f} · <strong>Safe Daily Cap:</strong> {sym}{float(a.get('recommended_safe_daily_cap') or 0.0):,.0f}/day</li>
          <li><strong>Recoverable Ad Spend:</strong> {sym}{float(a.get('monthly_waste_blocked') or 0.0):,.0f}/mo ({sym}{float(a.get('annual_waste_blocked') or 0.0):,.0f}/yr)</li>
          <li><strong>Active Negative Blockers:</strong> {int(a.get('active_negative_keywords') or 0)} workspace negatives</li>
          <li><strong>StrataMark Plan Cost ({plan_tier}):</strong> {sym}{float(a.get('stratamark_monthly_cost') or 0.0):,.0f}/mo</li>
          <li><strong>Launch Guarantee:</strong> {html.escape(str(a.get('launch_state') or 'PAUSED / DRAFT'))}</li>
        </ul>
      </div>
    </div>

    <div class="foot">Modeled guardrail audit report · Secret-free (zero OAuth tokens, webhook secrets, API keys, or customer PII) · Google Ads starts PAUSED · Instagram starts DRAFT.</div>
  </div>
</body>
</html>"""


def build_workspace_safety_brief_html(
    brief: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable 1-Page Client Safety & Trust Brief."""
    b = brief or {}
    safe_agency = html.escape(str(agency_name or b.get("agency_name") or "StrataMark AI").strip() or "StrataMark AI")
    ws_name = html.escape(str(b.get("workspace_name") or "Client Workspace").strip())
    ws_id = html.escape(str(b.get("workspace_id") or "default").strip())
    contact = html.escape(str(b.get("client_contact") or "").strip())
    plan_tier = html.escape(str(b.get("plan_tier") or "PRO"))
    cur = html.escape(str(b.get("currency") or "USD"))
    sym = html.escape(str(b.get("symbol") or "$"))
    caps = b.get("hard_caps") or {}
    gs = b.get("guardrail_score") or {}
    negs = int(b.get("active_negative_keywords") or 0)
    generated = html.escape(str(b.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    guarantees_html = "\n".join(
        f"<li><strong>&#10003;</strong> {html.escape(str(item))}</li>"
        for item in (b.get("guarantees") or [])
    )
    contact_line = f" · Prepared for: <strong>{contact}</strong>" if contact else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>1-Page Client Safety &amp; Trust Brief — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:900px; margin:0 auto; background:#0f192d; border:2px solid #10b981; border-radius:16px; padding:28px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.1rem; color:#6ee7b7; }}
    .g-list {{ list-style:none; padding:0; margin:12px 0 0; display:grid; gap:10px; }}
    .g-list li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:12px 14px; font-size:0.88rem; line-height:1.5; }}
    .g-list strong {{ color:#34d399; margin-right:6px; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#059669; }} .kpi, .g-list li {{ background:#f8fafc; color:#0f172a; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · 1-Page Client Safety &amp; Trust Brief</div>
        <h1>{ws_name}</h1>
        <div class="muted">Workspace: <code>{ws_id}</code> ({plan_tier}){contact_line} · Generated: {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.45rem; font-weight:800; color:#6ee7b7;">{int(gs.get('score') or 0)}/100 ({html.escape(str(gs.get('grade') or 'A'))})</div>
        <div class="muted">Seal: <code>{html.escape(str(gs.get('certificate_id') or 'SMK-CERT'))}</code></div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Hard Monthly Cap</span><strong>{sym}{float(caps.get('max_monthly_budget') or 0.0):,.0f} ({cur})</strong></div>
      <div class="kpi"><span>Hard Daily Cap</span><strong>{sym}{float(caps.get('max_daily_budget') or 0.0):,.0f}/day</strong></div>
      <div class="kpi"><span>Active Negatives</span><strong>{negs} Blockers</strong></div>
      <div class="kpi"><span>Default Safety Locks</span><strong>PAUSED / DRAFT</strong></div>
    </div>

    <h2 style="font-size:1.05rem; margin-bottom:4px;">4 Non-Negotiable Financial &amp; Publishing Guarantees</h2>
    <ul class="g-list">{guarantees_html}</ul>

    <div class="foot">
      <span>SHA-256 Fingerprint: <code>{html.escape(str(gs.get('fingerprint') or ''))}</code></span>
      <span>Secret-Free Trust Brief · Zero OAuth Tokens, Webhook Secrets, API Keys, or Customer PII Included</span>
    </div>
  </div>
</body>
</html>"""


def build_workspace_anomaly_audit_html(
    audit: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable Spend Anomaly & Auto-Freeze Incident Report."""
    a = audit or {}
    ev = a.get("evaluation") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_name = html.escape(str(a.get("workspace_name") or "Workspace").strip())
    ws_id = html.escape(str(a.get("workspace_id") or "default").strip())
    camp = html.escape(str(ev.get("campaign_name") or "Primary Campaign"))
    sev = html.escape(str(ev.get("severity") or "NORMAL"))
    cur = html.escape(str(ev.get("currency") or a.get("currency") or "USD"))
    sym = html.escape(str(ev.get("symbol") or "$"))
    prevented = float(ev.get("seven_day_loss_prevented") or 0.0)
    caps = a.get("stored_caps") or {}
    freeze_txt = "AUTO-FREEZE TRIGGERED (PAUSED)" if a.get("would_trigger_auto_freeze") else "MONITORING ACTIVE"
    generated = html.escape(str(a.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    sig_rows = "\n".join(
        f"<tr><td><strong>{html.escape(str(s.get('label', '')))}</strong></td>"
        f"<td><span class='pill pill-{html.escape(str(s.get('severity', 'NORMAL')).lower())}'>{html.escape(str(s.get('severity', 'NORMAL')))}</span></td>"
        f"<td>{html.escape(str(s.get('detail', '')))}</td></tr>"
        for s in (ev.get("signals") or [])
    )
    act_items = "\n".join(f"<li>{html.escape(str(item))}</li>" for item in (ev.get("recommended_actions") or []))
    act_block = (
        f"<h2 style='font-size:1.02rem; margin-top:18px;'>Immediate Containment Actions</h2><ul>{act_items}</ul>"
        if act_items
        else "<p class='muted' style='margin-top:16px;'>All anomaly signals are within normal operating thresholds.</p>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Spend Anomaly &amp; Auto-Freeze Report — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:920px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:28px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:0.85rem; }}
    th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; font-size:0.74rem; text-transform:uppercase; }}
    .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; font-weight:700; font-size:0.73rem; }}
    .pill-normal {{ background:#0d3a32; color:#6ee7b7; }}
    .pill-watch {{ background:#3b2f0b; color:#fde68a; }}
    .pill-critical {{ background:#450a19; color:#fda4af; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi {{ background:#f8fafc; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Ad Spend Anomaly &amp; CPC Spike Guard Report</div>
        <h1>{ws_name} — {camp}</h1>
        <div class="muted">Workspace: <code>{ws_id}</code> ({cur}) · Evaluated: {generated} UTC</div>
      </div>
      <div><span class="pill pill-{sev.lower()}">SEVERITY: {sev}</span></div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Hard Daily Cap</span><strong>{sym}{float(caps.get('max_daily_budget') or 0.0):,.0f}/day</strong></div>
      <div class="kpi"><span>Spend vs. Cap Ratio</span><strong>{float(ev.get('spend_ratio') or 0.0):.2f}x</strong></div>
      <div class="kpi"><span>7-Day Loss Prevented</span><strong>{sym}{prevented:,.2f}</strong></div>
      <div class="kpi"><span>Guardrail Action</span><strong>{freeze_txt}</strong></div>
    </div>

    <h2 style="font-size:1.02rem; margin-bottom:6px;">4-Signal Anomaly Diagnostics</h2>
    <table><thead><tr><th>Signal</th><th>Status</th><th>Measured Delta</th></tr></thead><tbody>{sig_rows}</tbody></table>
    {act_block}

    <div class="foot">Secret-Free Incident Drill Report · Zero OAuth tokens, webhook secrets, API keys, or PII included · Google Ads starts PAUSED · Instagram starts DRAFT.</div>
  </div>
</body>
</html>"""


def build_guardrail_status_badge_svg(status_doc: dict) -> str:
    """Build an XSS-safe, embeddable SVG shield badge summarizing live workspace guardrail status."""
    s = status_doc or {}
    caps = s.get("caps") or {}
    sym = str(s.get("symbol") or "$")
    cap_d = float(caps.get("max_daily_budget") or 0.0)
    estop = bool(s.get("emergency_stop_engaged"))
    grade = str(s.get("grade") or "A+")

    left_text = "StrataMark AI Guardrails"
    if estop:
        right_text = "EMERGENCY STOP · FROZEN"
        right_bg = "#be123c"
    elif s.get("protection_state") == "CAP_PACING_WARNING":
        right_text = f"{grade} · {sym}{cap_d:,.0f}/day · 30.4x WARN"
        right_bg = "#b45309"
    else:
        right_text = f"{grade} · {sym}{cap_d:,.0f}/day · PAUSED/DRAFT"
        right_bg = "#059669"

    safe_left = html.escape(left_text)
    safe_right = html.escape(right_text)
    left_w = 166
    right_w = max(170, len(right_text) * 7 + 26)
    total_w = left_w + right_w
    right_cx = left_w + (right_w // 2)

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="28" role="img" '
        f'aria-label="{safe_left}: {safe_right}">'
        f'<title>{safe_left}: {safe_right}</title>'
        f'<clipPath id="smkBadgeR"><rect width="{total_w}" height="28" rx="6" fill="#fff"/></clipPath>'
        f'<g clip-path="url(#smkBadgeR)">'
        f'<rect width="{left_w}" height="28" fill="#0f172a"/>'
        f'<rect x="{left_w}" width="{right_w}" height="28" fill="{right_bg}"/>'
        f'</g>'
        f'<g fill="#f8fafc" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11" font-weight="700">'
        f'<text x="{left_w // 2}" y="18">{safe_left}</text>'
        f'<text x="{right_cx}" y="18">{safe_right}</text>'
        f'</g></svg>'
    )


def build_workspace_guardrail_status_html(
    status_doc: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable Live Workspace Guardrail Status Card (HTML/PDF)."""
    s = status_doc or {}
    caps = s.get("caps") or {}
    defs = s.get("defaults") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_name = html.escape(str(s.get("workspace_name") or "Workspace").strip())
    ws_id = html.escape(str(s.get("workspace_id") or "preview").strip())
    plan_tier = html.escape(str(s.get("plan_tier") or "FREE").strip())
    cur = html.escape(str(s.get("currency") or "USD").strip())
    sym = html.escape(str(s.get("symbol") or "$"))
    label = html.escape(str(s.get("protection_label") or "ACTIVE PROTECTION"))
    grade = html.escape(str(s.get("grade") or "A+"))
    estop = bool(s.get("emergency_stop_engaged"))
    hygiene = int(s.get("hygiene_score") or 0)
    cert_id = html.escape(str(s.get("certificate_id") or "LIVE-PREVIEW"))
    fp = html.escape(str(s.get("sha256_fingerprint") or "deterministic-preview"))
    evaluated = html.escape(str(s.get("evaluated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    state_color = "#fda4af" if estop else ("#fde68a" if s.get("protection_state") == "CAP_PACING_WARNING" else "#6ee7b7")
    state_bg = "#450a19" if estop else ("#3b2f0b" if s.get("protection_state") == "CAP_PACING_WARNING" else "#0d3a32")

    pill_cards = "\n".join(
        f"<div class='kpi'><span>{html.escape(str(p.get('label', '')))}</span>"
        f"<strong class='st-{html.escape(str(p.get('status', 'SAFE')).lower())}'>{html.escape(str(p.get('value', '')))}</strong></div>"
        for p in (s.get("pills") or [])
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Live Guardrail Status Card — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:920px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:28px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .banner {{ margin:16px 0; padding:12px 16px; border-radius:12px; background:{state_bg}; color:{state_color}; font-weight:700; font-size:0.9rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:12px; margin:16px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.02rem; }}
    .st-safe {{ color:#6ee7b7; }}
    .st-warn {{ color:#fde68a; }}
    .st-critical {{ color:#fda4af; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi {{ background:#f8fafc; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Always-Visible Workspace Guardrail Status Card</div>
        <h1>{ws_name}</h1>
        <div class="muted">Workspace: <code>{ws_id}</code> ({plan_tier} · {cur}) · Checked: {evaluated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.4rem; font-weight:800; color:{state_color};">Grade: {grade}</div>
        <div class="muted">Hygiene: {hygiene}/100 · Seal: <code>{cert_id}</code></div>
      </div>
    </div>

    <div class="banner">{label}</div>

    <div class="kpis">{pill_cards}</div>

    <div class="muted">
      Safe Daily Recommended Ceiling: <strong>{sym}{float(caps.get('safe_daily_recommended') or 0.0):,.2f}/day</strong> ·
      Auto-Freeze on Critical Anomaly: <strong>{'ENABLED' if defs.get('auto_freeze_on_critical') else 'DISABLED'}</strong> ·
      Encrypted Channels: <strong>{int(defs.get('connected_channels_count') or 0)}/2 ({html.escape(str(defs.get('vault_encryption') or 'Fernet AES-128'))})</strong> ·
      Active Negatives: <strong>{int(defs.get('negative_keywords_count') or 0)}</strong>
    </div>

    <div class="foot">
      <span>Fingerprint: <code>{fp}</code></span>
      <span>Secret-Free Live Guardrail Status · Zero OAuth tokens, webhook secrets, API keys, or PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_client_proposal_deck_html(deck: dict) -> str:
    """Build an XSS-safe, white-label printable 10-Second Client Google Ads Proposal Deck (HTML/PDF)."""
    d = deck or {}
    bp = d.get("budget_plan") or {}
    roi = d.get("roi_projection") or {}
    safe_agency = html.escape(str(d.get("agency_name") or "StrataMark AI").strip() or "StrataMark AI")
    safe_client = html.escape(str(d.get("client_name") or "Client").strip() or "Client")
    safe_vert = html.escape(str(d.get("vertical_label") or "Growth Campaign"))
    safe_kpi = html.escape(str(d.get("target_kpi") or "Qualified Leads"))
    cur = html.escape(str(d.get("currency") or "USD"))
    sym = html.escape(str(d.get("symbol") or "$"))
    ws_id = html.escape(str(d.get("workspace_id") or "public-preview"))
    cert_id = html.escape(str(d.get("certificate_id") or "SMK-PROPOSAL"))
    generated = html.escape(str(d.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    roadmap_rows = "\n".join(
        f"<tr><td><strong>{html.escape(str(r.get('week', '')))}</strong></td>"
        f"<td><strong>{html.escape(str(r.get('title', '')))}</strong></td>"
        f"<td>{html.escape(str(r.get('deliverable', '')))}</td></tr>"
        for r in (d.get("four_week_rollout") or [])
    )
    guarantees_li = "\n".join(
        f"<li>✓ {html.escape(str(item))}</li>" for item in (d.get("safety_guarantees") or [])
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Google Ads Proposal Deck — {safe_client} (Prepared by {safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:940px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.6rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.12rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:0.86rem; }}
    th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid #1e3150; vertical-align:top; }}
    th {{ color:#94a3b8; font-size:0.74rem; text-transform:uppercase; }}
    ul.g-list {{ list-style:none; padding:0; margin:10px 0 0; display:grid; gap:8px; }}
    ul.g-list li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.86rem; color:#d1fae5; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, ul.g-list li {{ background:#f8fafc; color:#0f172a; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · 10-Second Guardrail-First Google Ads Proposal</div>
        <h1>Growth Proposal for {safe_client}</h1>
        <div class="muted">{safe_vert} · Target KPI: <strong>{safe_kpi}</strong> · Workspace: <code>{ws_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.45rem; font-weight:800; color:#6ee7b7;">{sym}{float(roi.get('annual_waste_reclaimed') or 0.0):,.0f}/yr</div>
        <div class="muted">Modeled Ad Waste Reclaimed · Seal: <code>{cert_id}</code></div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Managed Ad Spend</span><strong>{sym}{float(bp.get('monthly_ad_spend') or 0.0):,.0f}/mo ({cur})</strong></div>
      <div class="kpi"><span>Safe Daily Cap (30.4x)</span><strong>{sym}{float(bp.get('safe_daily_cap') or 0.0):,.2f}/day</strong></div>
      <div class="kpi"><span>Proposed Retainer</span><strong>{sym}{float(roi.get('proposed_retainer') or 0.0):,.0f}/mo</strong></div>
      <div class="kpi"><span>Waste-Recovery Multiple</span><strong>{float(roi.get('waste_recovery_multiple') or 0.0):.2f}x ({int(roi.get('estimated_payback_days') or 1)}d payback)</strong></div>
    </div>

    <h2 style="font-size:1.05rem; margin-bottom:6px;">30-Day Guardrail-Protected Rollout Plan</h2>
    <table><thead><tr><th>Phase</th><th>Milestone</th><th>Protected Deliverable</th></tr></thead><tbody>{roadmap_rows}</tbody></table>

    <h2 style="font-size:1.05rem; margin-top:18px; margin-bottom:4px;">4 Non-Negotiable Financial &amp; Publishing Guarantees</h2>
    <ul class="g-list">{guarantees_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · Powered by StrataMark AI Guardrails</span>
      <span>Secret-Free Client Proposal · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_quality_score_action_plan_html(
    audit: dict,
    agency_name: str = "StrataMark AI",
) -> str:
    """Build an XSS-safe, white-label printable Google Ads Quality Score & CPC Savings Action Plan (HTML/PDF)."""
    a = audit or {}
    ec = a.get("economics") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    ws_name = html.escape(str(a.get("workspace_name") or a.get("campaign_name") or "Workspace").strip())
    camp = html.escape(str(a.get("campaign_name") or "Primary Search Campaign").strip())
    cur = html.escape(str(a.get("currency") or "USD"))
    sym = html.escape(str(a.get("symbol") or "$"))
    cur_qs = int(a.get("current_quality_score") or 5)
    tgt_qs = int(a.get("target_quality_score") or 8)
    band = html.escape(str(a.get("efficiency_band") or "OPTIMIZATION_OPPORTUNITY"))
    generated = html.escape(str(a.get("evaluated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    fix_rows = "\n".join(
        f"<tr><td><strong>{html.escape(str(f.get('component', '')))}</strong></td>"
        f"<td>{html.escape(str(f.get('current_rating', '')))}</td>"
        f"<td><strong>{html.escape(str(f.get('priority', '')))}</strong></td>"
        f"<td>{html.escape(str(f.get('action', '')))}</td></tr>"
        for f in (a.get("priority_fixes") or [])
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Quality Score &amp; CPC Savings Action Plan — {ws_name} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:940px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.1rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:0.86rem; }}
    th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid #1e3150; vertical-align:top; }}
    th {{ color:#94a3b8; font-size:0.74rem; text-transform:uppercase; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi {{ background:#f8fafc; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Quality Score &amp; CPC Savings Action Plan</div>
        <h1>{ws_name} — {camp}</h1>
        <div class="muted">Band: <code>{band}</code> · Currency: {cur} · Evaluated: {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.45rem; font-weight:800; color:#6ee7b7;">QS {cur_qs}/10 → {tgt_qs}/10</div>
        <div class="muted">-{float(ec.get('cpc_reduction_pct') or 0.0):.1f}% Projected CPC Drop</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>CPC Projection</span><strong>{sym}{float(ec.get('current_cpc') or 0.0):.2f} → {sym}{float(ec.get('projected_cpc') or 0.0):.2f}</strong></div>
      <div class="kpi"><span>Annual CPC Savings</span><strong>{sym}{float(ec.get('annual_cpc_savings') or 0.0):,.0f}/yr</strong></div>
      <div class="kpi"><span>Extra Clicks (Same Cap)</span><strong>+{int(ec.get('extra_monthly_clicks_same_cap') or 0):,}/mo</strong></div>
      <div class="kpi"><span>Extra Leads (Same Cap)</span><strong>+{float(ec.get('extra_monthly_conversions_same_cap') or 0.0):.1f}/mo</strong></div>
    </div>

    <h2 style="font-size:1.05rem; margin-bottom:6px;">3-Pillar Quality Score Fix Playbook</h2>
    <table><thead><tr><th>Pillar</th><th>Current</th><th>Priority</th><th>Recommended Action (PAUSED Launch Safe)</th></tr></thead><tbody>{fix_rows}</tbody></table>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails</span>
      <span>Secret-Free Action Plan · Zero OAuth tokens, API keys, or secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_qbr_scorecard_csv(qbr: dict) -> str:
    """Build a formula-injection-safe CSV summary for a Quarterly Business Review (QBR) Scorecard."""
    q = qbr or {}
    fin = q.get("financials") or {}
    ga = q.get("guardrail_activity") or {}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Quarter",
            "Agency",
            "Client",
            "Currency",
            "Grade",
            "Quarterly Cap",
            "Actual Spend",
            "Cap Adherence %",
            "Under Cap Compliant",
            "Attributed Revenue",
            "Blended ROAS",
            "Conversions",
            "Blended CPA",
            "Waste Blocked",
            "PAUSED Launches",
            "DRAFT IG Approvals",
        ]
    )
    writer.writerow(
        [
            _safe_csv_cell(q.get("quarter_label", "Q4 2026")),
            _safe_csv_cell(q.get("agency_name", "StrataMark AI")),
            _safe_csv_cell(q.get("client_name", "Client")),
            _safe_csv_cell(q.get("currency", "USD")),
            _safe_csv_cell(q.get("qbr_grade", "A")),
            f"{float(fin.get('quarterly_budget_cap') or 0.0):.2f}",
            f"{float(fin.get('quarterly_actual_spend') or 0.0):.2f}",
            f"{float(fin.get('cap_adherence_pct') or 0.0):.1f}",
            "YES" if fin.get("under_cap_compliant") else "NO",
            f"{float(fin.get('quarterly_revenue') or 0.0):.2f}",
            f"{float(fin.get('blended_roas') or 0.0):.2f}",
            str(int(fin.get("quarterly_conversions") or 0)),
            f"{float(fin.get('blended_cpa') or 0.0):.2f}",
            f"{float(fin.get('waste_blocked_amount') or 0.0):.2f}",
            str(int(ga.get("campaigns_launched_paused") or 0)),
            str(int(ga.get("ig_posts_approved_draft") or 0)),
        ]
    )
    return buf.getvalue()


def build_qbr_scorecard_html(qbr: dict) -> str:
    """Build an XSS-safe, white-label printable Boardroom Quarterly Business Review (QBR) Scorecard (HTML/PDF)."""
    q = qbr or {}
    fin = q.get("financials") or {}
    ga = q.get("guardrail_activity") or {}
    safe_agency = html.escape(str(q.get("agency_name") or "StrataMark AI").strip() or "StrataMark AI")
    safe_client = html.escape(str(q.get("client_name") or "Client").strip() or "Client")
    safe_q = html.escape(str(q.get("quarter_label") or "Q4 2026"))
    safe_grade = html.escape(str(q.get("qbr_grade") or "A+"))
    safe_status = html.escape(str(q.get("status_label") or "GUARDRAIL-PROTECTED QUARTER"))
    cur = html.escape(str(q.get("currency") or "USD"))
    sym = html.escape(str(q.get("symbol") or "$"))
    cert_id = html.escape(str(q.get("certificate_id") or "SMK-QBR"))
    generated = html.escape(str(q.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    pri_li = "\n".join(f"<li>✓ {html.escape(str(item))}</li>" for item in (q.get("next_quarter_priorities") or []))
    grade_col = "#fda4af" if not fin.get("under_cap_compliant") else "#6ee7b7"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_q} Executive QBR Scorecard — {safe_client} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:940px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.6rem; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.12rem; color:#6ee7b7; }}
    ul.p-list {{ list-style:none; padding:0; margin:10px 0 0; display:grid; gap:8px; }}
    ul.p-list li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:11px 14px; font-size:0.86rem; color:#d1fae5; }}
    .foot {{ margin-top:20px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, ul.p-list li {{ background:#f8fafc; color:#0f172a; }} h1, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · {safe_q} Executive Quarterly Business Review (QBR)</div>
        <h1>{safe_client}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">QBR Grade: {safe_grade}</div>
        <div class="muted">Cap Utilization: {float(fin.get('cap_adherence_pct') or 0.0):.1f}%</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Spend vs. Hard Cap</span><strong>{sym}{float(fin.get('quarterly_actual_spend') or 0.0):,.0f} / {sym}{float(fin.get('quarterly_budget_cap') or 0.0):,.0f}</strong></div>
      <div class="kpi"><span>Attributed Revenue</span><strong>{sym}{float(fin.get('quarterly_revenue') or 0.0):,.0f} ({float(fin.get('blended_roas') or 0.0):.2f}x ROAS)</strong></div>
      <div class="kpi"><span>Waste Blocked</span><strong>{sym}{float(fin.get('waste_blocked_amount') or 0.0):,.0f}</strong></div>
      <div class="kpi"><span>Guardrail Compliance</span><strong>{int(ga.get('campaigns_launched_paused') or 0)} PAUSED · {int(ga.get('ig_posts_approved_draft') or 0)} DRAFT</strong></div>
    </div>

    <h2 style="font-size:1.05rem; margin-top:16px; margin-bottom:4px;">Next-Quarter Growth &amp; Guardrail Priorities</h2>
    <ul class="p-list">{pri_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails</span>
      <span>Secret-Free Boardroom QBR · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_search_terms_negatives_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Editor Negative Keywords CSV from a Search Terms Miner report."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Search Core Campaign")
    sym = str(rep.get("symbol") or "$")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Campaign",
            "Ad Group",
            "Keyword",
            "Criterion Type",
            "Status",
            "Category",
            "Est Spend Saved",
            "Reason",
        ]
    )
    for item in (rep.get("suggested_negatives") or []):
        mtype = str(item.get("match_type") or "EXACT").upper()
        crit = "Campaign Negative Phrase" if mtype == "PHRASE" else "Campaign Negative Exact"
        writer.writerow(
            [
                _safe_csv_cell(camp),
                "",
                _safe_csv_cell(item.get("keyword", "")),
                crit,
                "Paused",
                _safe_csv_cell(item.get("category", "Search Terms Miner")),
                f"{sym}{float(item.get('est_spend_saved') or 0.0):.2f}",
                _safe_csv_cell(item.get("reason", "")),
            ]
        )
    return buf.getvalue()


def build_search_terms_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Search Terms Waste Audit Report (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Search Core Campaign"))
    safe_grade = html.escape(str(rep.get("waste_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "SEARCH TERMS AUDIT"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-STM"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")

    bleeder_rows = ""
    for item in (rep.get("flagged_bleeders") or [])[:40]:
        bleeder_rows += (
            f"<tr>"
            f"<td><code>{html.escape(str(item.get('term', '')))}</code></td>"
            f"<td>{html.escape(str(item.get('classification', '')))}</td>"
            f"<td>{int(item.get('clicks') or 0)}</td>"
            f"<td>{sym}{float(item.get('cost') or 0.0):,.2f}</td>"
            f"<td>{float(item.get('conversions') or 0.0):g}</td>"
            f"<td style='color:#fda4af;font-weight:700;'>{sym}{float(item.get('wasted_spend') or 0.0):,.2f}</td>"
            f"<td>{html.escape(str(item.get('recommended_action', '')))}</td>"
            f"</tr>"
        )
    if not bleeder_rows:
        bleeder_rows = "<tr><td colspan='7' style='color:#6ee7b7;'>Zero high-waste search terms flagged in this report.</td></tr>"

    gem_rows = ""
    for g in (rep.get("winning_exact_gems") or [])[:25]:
        cpa_txt = f"{sym}{float(g.get('cpa') or 0.0):,.2f}" if g.get("cpa") is not None else "—"
        gem_rows += (
            f"<tr>"
            f"<td><code>[{html.escape(str(g.get('term', '')).lower())}]</code></td>"
            f"<td>{int(g.get('clicks') or 0)}</td>"
            f"<td>{sym}{float(g.get('cost') or 0.0):,.2f}</td>"
            f"<td style='color:#6ee7b7;font-weight:700;'>{float(g.get('conversions') or 0.0):g}</td>"
            f"<td>{cpa_txt}</td>"
            f"<td>{html.escape(str(g.get('recommended_action', '')))}</td>"
            f"</tr>"
        )
    if not gem_rows:
        gem_rows = "<tr><td colspan='6' style='color:#94a3b8;'>No sub-target CPA exact-match winners detected yet.</td></tr>"

    neg_pills = " ".join(
        f"<span class='pill'>{html.escape(str(n.get('match_type', 'EXACT')))}: {html.escape(str(n.get('keyword', '')))}</span>"
        for n in (rep.get("suggested_negatives") or [])[:40]
    ) or "<span class='muted'>No new negatives required.</span>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Search Terms Waste Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:980px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.12rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.82rem; margin-top:6px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    .pill {{ display:inline-block; background:#091120; border:1px solid #233654; border-radius:999px; padding:4px 10px; margin:3px; font-size:0.76rem; color:#fcd34d; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, .pill {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Search Terms Waste Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Target CPA: {sym}{float(rep.get('target_cpa') or 50.0):,.2f} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Waste Grade: {safe_grade}</div>
        <div class="muted">{float(s.get('waste_pct') or 0.0):.1f}% Recoverable Click Waste</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Spend Analyzed</span><strong>{sym}{float(s.get('total_spend') or 0.0):,.2f} ({int(s.get('terms_analyzed') or 0)} terms)</strong></div>
      <div class="kpi"><span>Wasted Spend Found</span><strong style="color:#fda4af;">{sym}{float(s.get('total_wasted_spend') or 0.0):,.2f} ({float(s.get('waste_pct') or 0.0):.1f}%)</strong></div>
      <div class="kpi"><span>Annualized Savings</span><strong>{sym}{float(s.get('annualized_savings') or 0.0):,.0f}/yr</strong></div>
      <div class="kpi"><span>Harvested Negatives</span><strong>{int(s.get('suggested_negatives_count') or 0)} Ready · {int(s.get('winning_gems_count') or 0)} Winners</strong></div>
    </div>

    <h2>Flagged High-Waste &amp; Intent-Poison Search Terms</h2>
    <table><thead><tr><th>Search Term</th><th>Flag</th><th>Clicks</th><th>Spend</th><th>Conv</th><th>Wasted</th><th>Recommended Action</th></tr></thead><tbody>{bleeder_rows}</tbody></table>

    <h2>Winning Exact-Match Gems to Scale (Launch PAUSED)</h2>
    <table><thead><tr><th>Exact Keyword</th><th>Clicks</th><th>Spend</th><th>Conv</th><th>CPA</th><th>Recommended Action</th></tr></thead><tbody>{gem_rows}</tbody></table>

    <h2>Harvested Negative Keywords (Google Ads Editor Ready)</h2>
    <div style="margin-top:8px;">{neg_pills}</div>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Launch Default)</span>
      <span>Secret-Free Audit Report · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_clean_negatives_conflict_free_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Editor CSV containing ONLY conflict-free negatives."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Search Core Campaign")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Ad Group", "Keyword", "Criterion Type", "Status", "Conflict Check"])
    for item in (rep.get("clean_negatives") or []):
        mtype = str(item.get("match_type") or "PHRASE").upper()
        if mtype == "EXACT":
            crit = "Campaign Negative Exact"
        elif mtype == "BROAD":
            crit = "Campaign Negative Broad"
        else:
            crit = "Campaign Negative Phrase"
        writer.writerow(
            [
                _safe_csv_cell(camp),
                "",
                _safe_csv_cell(item.get("keyword", "")),
                crit,
                "Paused",
                "VERIFIED_CONFLICT_FREE",
            ]
        )
    return buf.getvalue()


def build_negative_conflicts_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Negative Keyword Conflict Report (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Search Core Campaign"))
    safe_grade = html.escape(str(rep.get("conflict_grade") or "A+"))
    safe_status = html.escape(str(rep.get("status_label") or "CONFLICT AUDIT"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-NCF"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade == "A+" else ("#fcd34d" if safe_grade == "B" else "#fda4af")

    c_rows = ""
    for c in (rep.get("conflicts") or [])[:50]:
        c_rows += (
            f"<tr>"
            f"<td><code>{html.escape(str(c.get('negative_keyword', '')))}</code> ({html.escape(str(c.get('negative_match_type', '')))})</td>"
            f"<td><code>{html.escape(str(c.get('blocked_positive', '')))}</code> ({html.escape(str(c.get('positive_match_type', '')))})</td>"
            f"<td style='color:#fda4af;font-weight:700;'>{html.escape(str(c.get('severity', 'HIGH')))}</td>"
            f"<td>{html.escape(str(c.get('recommended_fix', '')))}</td>"
            f"</tr>"
        )
    if not c_rows:
        c_rows = "<tr><td colspan='4' style='color:#6ee7b7;'>Zero silent negative keyword conflicts detected — all active keywords can serve cleanly!</td></tr>"

    clean_pills = " ".join(
        f"<span class='pill'>{html.escape(str(n.get('match_type', 'PHRASE')))}: {html.escape(str(n.get('keyword', '')))}</span>"
        for n in (rep.get("clean_negatives") or [])[:50]
    ) or "<span class='muted'>No conflict-free negatives left after removing blockers.</span>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Negative Keyword Conflict Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:980px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.12rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.82rem; margin-top:6px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    .pill {{ display:inline-block; background:#091120; border:1px solid #233654; border-radius:999px; padding:4px 10px; margin:3px; font-size:0.76rem; color:#6ee7b7; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, .pill {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Negative Keyword Conflict Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade}</div>
        <div class="muted">{int(s.get('total_conflicts_count') or 0)} Silent Conflict(s) Found</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Active Keywords Blocked</span><strong style="color:#fda4af;">{int(s.get('blocked_positives_count') or 0)} / {int(s.get('positives_analyzed') or 0)} ({float(s.get('blocked_positives_pct') or 0.0):.1f}%)</strong></div>
      <div class="kpi"><span>Delivery at Risk</span><strong style="color:#fcd34d;">{sym}{float(s.get('est_monthly_traffic_at_risk') or 0.0):,.2f}/mo</strong></div>
      <div class="kpi"><span>Conflict Breakdown</span><strong>{int(s.get('broad_conflicts_count') or 0)}B · {int(s.get('phrase_conflicts_count') or 0)}P · {int(s.get('exact_conflicts_count') or 0)}E</strong></div>
      <div class="kpi"><span>Safe Negatives Ready</span><strong>{int(s.get('clean_negatives_count') or 0)} / {int(s.get('negatives_analyzed') or 0)}</strong></div>
    </div>

    <h2>Silent Traffic Blockers (Negative vs. Active Keyword)</h2>
    <table><thead><tr><th>Conflicting Negative</th><th>Blocked Active Keyword</th><th>Severity</th><th>Recommended Safe Fix</th></tr></thead><tbody>{c_rows}</tbody></table>

    <h2>Verified Conflict-Free Negatives (Safe for Google Ads Editor)</h2>
    <div style="margin-top:8px;">{clean_pills}</div>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Launch Default)</span>
      <span>Secret-Free Conflict Report · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_bid_strategy_blueprint_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Bid Strategy & Safe Daily Cap Blueprint CSV."""
    rep = report or {}
    m = rep.get("metrics") or {}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Campaign",
            "Status",
            "Currency",
            "Business Model",
            "Current Bid Strategy",
            "Recommended Bid Strategy",
            "Safe Daily Budget (30.4x Cap)",
            "Safe Max CPC Limit",
            "Recommended Initial tCPA",
            "Recommended Initial tROAS",
            "30d Conversions",
            "Readiness Grade",
            "Readiness Score",
        ]
    )
    writer.writerow(
        [
            _safe_csv_cell(rep.get("campaign_name", "Search Core Campaign")),
            "Paused",
            _safe_csv_cell(rep.get("currency", "USD")),
            _safe_csv_cell(rep.get("business_model", "local_service")),
            _safe_csv_cell(rep.get("current_strategy_label", "")),
            _safe_csv_cell(rep.get("recommended_strategy_label", "")),
            f"{float(m.get('safe_daily_cap_30_4x') or 0.0):.2f}",
            f"{float(m.get('safe_max_cpc_cap') or 0.0):.2f}",
            f"{float(m['recommended_initial_tcpa']):.2f}" if m.get("recommended_initial_tcpa") is not None else "",
            f"{float(m['recommended_initial_troas']):.2f}x" if m.get("recommended_initial_troas") is not None else "",
            str(int(m.get("monthly_conversions") or 0)),
            _safe_csv_cell(rep.get("readiness_grade", "B")),
            str(int(rep.get("readiness_score") or 0)),
        ]
    )
    return buf.getvalue()


def build_bid_strategy_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Bid Strategy & Conversion Readiness Audit (HTML/PDF)."""
    rep = report or {}
    m = rep.get("metrics") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Search Core Campaign"))
    safe_grade = html.escape(str(rep.get("readiness_grade") or "B"))
    safe_stage = html.escape(str(rep.get("stage_label") or "BID STRATEGY READINESS"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-BID"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade in ("B", "C") else "#fda4af")
    warn_li = "\n".join(f"<li class='warn-item'>⚠ {html.escape(str(w))}</li>" for w in (rep.get("warnings") or []))
    if not warn_li:
        warn_li = "<li class='ok-item'>✓ Zero Smart Bidding risk flags — conversion signal &amp; daily budget velocity are aligned!</li>"
    step_li = "\n".join(f"<li>✓ {html.escape(str(p))}</li>" for p in (rep.get("migration_playbook") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Google Ads Bid Strategy Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    ul.plist li.warn-item {{ border-color:#f59e0b; color:#fde68a; }}
    ul.plist li.ok-item {{ border-color:#10b981; color:#a7f3d0; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Bid Strategy &amp; Conversion Readiness Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_stage} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('readiness_score') or 0)}/100)</div>
        <div class="muted">Recommended: {html.escape(str(rep.get('recommended_strategy_label', '')))}</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Current vs. Recommended</span><strong>{html.escape(str(rep.get('recommended_strategy_label', '')))}</strong></div>
      <div class="kpi"><span>Safe Daily Cap (30.4x)</span><strong>{sym}{float(m.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
      <div class="kpi"><span>Safe Max CPC Ceiling</span><strong>{sym}{float(m.get('safe_max_cpc_cap') or 0.0):,.2f}</strong></div>
      <div class="kpi"><span>30-Day Conversion Signal</span><strong>{int(m.get('monthly_conversions') or 0)} conv ({float(m.get('est_daily_clicks') or 0.0):.1f} clicks/d)</strong></div>
    </div>

    <h2>Smart Bidding Guardrail Flags</h2>
    <ul class="plist">{warn_li}</ul>

    <h2>PAUSED-Safe Migration Playbook</h2>
    <ul class="plist">{step_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Experiment Default)</span>
      <span>Secret-Free Bid Strategy Audit · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_ad_assets_editor_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Editor Sitelinks, Callouts & Snippets CSV (Status = Paused)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Search Core Campaign")
    hdr = str(rep.get("snippet_header") or "Services")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Asset Type", "Header / Slot", "Asset Text", "Char Length", "Status"])
    for idx, sl in enumerate(rep.get("valid_sitelinks") or [], 1):
        writer.writerow([_safe_csv_cell(camp), "Sitelink", f"Sitelink #{idx}", _safe_csv_cell(sl), str(len(sl)), "Paused"])
    for idx, co in enumerate(rep.get("valid_callouts") or [], 1):
        writer.writerow([_safe_csv_cell(camp), "Callout", f"Callout #{idx}", _safe_csv_cell(co), str(len(co)), "Paused"])
    for idx, sn in enumerate(rep.get("valid_snippets") or [], 1):
        writer.writerow([_safe_csv_cell(camp), "Structured Snippet", _safe_csv_cell(hdr), _safe_csv_cell(sn), str(len(sn)), "Paused"])
    return buf.getvalue()


def build_ad_assets_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Ad Asset Coverage Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Search Core Campaign"))
    safe_grade = html.escape(str(rep.get("coverage_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "AD ASSET COVERAGE"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-AST"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td><td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else '#fda4af'};font-weight:700;'>{html.escape(str(p.get('status', 'GAP')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    v_li = "\n".join(
        f"<li class='warn-item'>⚠ [{html.escape(str(v.get('asset_type', '')))}] <code>{html.escape(str(v.get('text', '')))}</code> — {html.escape(str(v.get('issue', '')))}</li>"
        for v in (rep.get("violations") or [])
    ) or "<li class='ok-item'>✓ Zero Google Ads character-limit or duplicate asset violations!</li>"
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Google Ads Ad Assets Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.1rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    ul.plist li.warn-item {{ border-color:#f59e0b; color:#fde68a; }}
    ul.plist li.ok-item {{ border-color:#10b981; color:#a7f3d0; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Ad Assets &amp; Extensions Coverage Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('coverage_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 7)} Pillars Passing</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Modeled CTR Lift</span><strong>+{float(s.get('est_ctr_lift_pct') or 0.0):.1f}%</strong></div>
      <div class="kpi"><span>Extra Clicks (Same Cap)</span><strong>+{int(s.get('extra_monthly_clicks_same_cap') or 0)}/mo</strong></div>
      <div class="kpi"><span>Valid Text Assets</span><strong>{int(s.get('valid_sitelinks_count') or 0)} SL · {int(s.get('valid_callouts_count') or 0)} CO · {int(s.get('valid_snippets_count') or 0)} SN</strong></div>
      <div class="kpi"><span>Char / Dup Violations</span><strong style="color:{'#6ee7b7' if int(s.get('violations_count') or 0) == 0 else '#fda4af'};">{int(s.get('violations_count') or 0)}</strong></div>
    </div>

    <h2>7-Pillar Search Asset Breakdown</h2>
    <table><thead><tr><th>Asset Pillar</th><th>Score</th><th>Status</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Character-Limit &amp; Duplicate Checks</h2>
    <ul class="plist">{v_li}</ul>

    <h2>Priority PAUSED-Safe Asset Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Launch Default)</span>
      <span>Secret-Free Asset Audit · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_ad_groups_stag_editor_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Editor STAG Keyword Restructure CSV (Status = Paused)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Search Core Campaign")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Ad Group", "Keyword", "Criterion Type", "Status"])
    for row in rep.get("recommended_stag_blueprint") or []:
        mt = str(row.get("match_type") or "EXACT").strip().upper()
        crit = {"EXACT": "Exact", "PHRASE": "Phrase", "BROAD": "Broad"}.get(mt, "Exact")
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("stag_ad_group") or "STAG - Core"),
            _safe_csv_cell(row.get("keyword") or ""),
            crit,
            "Paused",
        ])
    return buf.getvalue()


def build_ad_groups_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Ad Group STAG Structure Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Search Core Campaign"))
    safe_grade = html.escape(str(rep.get("structure_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "AD GROUP STRUCTURE"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-STAG"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    g_rows = "".join(
        f"<tr><td>{html.escape(str(g.get('ad_group', '')))}</td>"
        f"<td>{int(g.get('keyword_count') or 0)}</td>"
        f"<td>{int(g.get('cohesion_pct') or 0)}%</td>"
        f"<td>{int(g.get('rsa_count') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if g.get('status') == 'HEALTHY' else ('#fcd34d' if g.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(g.get('status', 'WARN')))}</td></tr>"
        for g in (rep.get("ad_group_diagnostics") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))
    d_li = "\n".join(
        f"<li class='warn-item'>⚠ Duplicate keyword <code>{html.escape(str(d.get('keyword', '')))}</code> competing in {html.escape(', '.join(d.get('ad_groups') or []))}</li>"
        for d in (rep.get("cross_group_duplicates") or [])
    ) or "<li class='ok-item'>✓ Zero cross-ad-group duplicate keyword bidding wars detected!</li>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Google Ads Ad Group STAG Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.1rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    ul.plist li.warn-item {{ border-color:#f59e0b; color:#fde68a; }}
    ul.plist li.ok-item {{ border-color:#10b981; color:#a7f3d0; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Ad Group Structure &amp; STAG Granularity Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('structure_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('ad_groups_count') or 0)} Ad Groups · {int(s.get('total_keywords') or 0)} Keywords</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Modeled CPC Savings</span><strong>-{float(s.get('est_cpc_reduction_pct') or 0.0):.1f}% ({sym}{float(s.get('est_monthly_savings') or 0.0):,.0f}/mo)</strong></div>
      <div class="kpi"><span>Extra Clicks (Same Cap)</span><strong>+{int(s.get('est_extra_clicks_same_cap') or 0)}/mo</strong></div>
      <div class="kpi"><span>Bloated / Mixed Groups</span><strong style="color:{'#6ee7b7' if (int(s.get('bloated_groups_count') or 0) + int(s.get('mixed_theme_groups_count') or 0)) == 0 else '#fda4af'};">{int(s.get('bloated_groups_count') or 0)} Bloated · {int(s.get('mixed_theme_groups_count') or 0)} Mixed</strong></div>
      <div class="kpi"><span>Cross-Group Dups / Poison</span><strong style="color:{'#6ee7b7' if (int(s.get('duplicate_cross_group_count') or 0) + int(s.get('poison_keywords_count') or 0)) == 0 else '#fda4af'};">{int(s.get('duplicate_cross_group_count') or 0)} Dup · {int(s.get('poison_keywords_count') or 0)} Poison</strong></div>
    </div>

    <h2>Ad Group Granularity Diagnostics</h2>
    <table><thead><tr><th>Ad Group</th><th>Keywords</th><th>Theme Cohesion</th><th>RSAs</th><th>Status</th></tr></thead><tbody>{g_rows}</tbody></table>

    <h2>Cross-Ad-Group Cannibalization Check</h2>
    <ul class="plist">{d_li}</ul>

    <h2>Priority PAUSED-Safe STAG Restructure Actions</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED STAG Blueprint Default)</span>
      <span>Secret-Free Structure Audit · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_schedule_geo_editor_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Editor Ad Schedule & Geo/Network Lock CSV (Status = Paused)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Search Core Campaign")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Day / Setting", "Start Time", "End Time", "Value / Bid Mod", "Status"])
    for row in rep.get("recommended_schedule_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Ad Schedule"),
            _safe_csv_cell(row.get("setting") or ""),
            _safe_csv_cell(row.get("start_time") or ""),
            _safe_csv_cell(row.get("end_time") or ""),
            _safe_csv_cell(row.get("value") or ""),
            "Paused",
        ])
    return buf.getvalue()


def build_schedule_geo_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Geo, Dayparting & Network Leak Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Search Core Campaign"))
    safe_grade = html.escape(str(rep.get("targeting_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "GEO & SCHEDULE AUDIT"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-GEO"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Google Ads Geo &amp; Dayparting Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Geo-Targeting, Dayparting &amp; Network Leak Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('targeting_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Silent Monthly Leak</span><strong style="color:{'#6ee7b7' if float(s.get('monthly_leak_amount') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('monthly_leak_amount') or 0.0):,.0f}/mo ({float(s.get('estimated_waste_pct') or 0.0):.1f}%)</strong></div>
      <div class="kpi"><span>Annual Recoverable Spend</span><strong>{sym}{float(s.get('annual_leak_amount') or 0.0):,.0f}/yr</strong></div>
      <div class="kpi"><span>Recoverable Clicks</span><strong>+{int(s.get('recoverable_monthly_clicks') or 0)}/mo</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Delivery &amp; Targeting Breakdown</h2>
    <table><thead><tr><th>Guardrail Pillar</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Targeting Locks</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Schedule &amp; Geo Lock Default)</span>
      <span>Secret-Free Delivery Audit · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_conversion_health_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Conversion Action Hygiene Blueprint CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Search Core Campaign")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Conversion Action", "Optimization Tier", "Count Setting", "Attribution Model", "Click Window", "Status"])
    for row in rep.get("conversion_action_blueprint") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("action_name") or ""),
            _safe_csv_cell(row.get("optimization_tier") or "Primary"),
            _safe_csv_cell(row.get("count_setting") or "One"),
            _safe_csv_cell(row.get("attribution_model") or "Data-Driven"),
            _safe_csv_cell(row.get("click_window") or "30 days"),
            "Paused Review",
        ])
    return buf.getvalue()


def build_conversion_health_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Conversion Tracking & Attribution Health Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Search Core Campaign"))
    safe_grade = html.escape(str(rep.get("tracking_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "CONVERSION TRACKING HEALTH"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-CONV"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    sb_safe = bool(s.get("smart_bidding_safe_to_enable"))
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Conversion Tracking Health Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Conversion Tracking &amp; Attribution Health Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('tracking_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Signal Guardrails Passing</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Smart Bidding Gate</span><strong style="color:{'#6ee7b7' if sb_safe else '#fda4af'};">{'SAFE TO ENABLE' if sb_safe else 'HOLD / FIX FIRST'}</strong></div>
      <div class="kpi"><span>Signal Exposure Risk</span><strong style="color:{'#6ee7b7' if float(s.get('est_monthly_bad_signal_exposure') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('est_monthly_bad_signal_exposure') or 0.0):,.0f}/mo ({float(s.get('bad_signal_waste_pct') or 0.0):.1f}%)</strong></div>
      <div class="kpi"><span>Reported vs. Est. True</span><strong>{int(s.get('reported_monthly_conversions') or 0)} -> {int(s.get('estimated_true_conversions') or 0)}/mo</strong></div>
      <div class="kpi"><span>Micro-Conv Leaks</span><strong style="color:{'#6ee7b7' if int(s.get('micro_conversion_leaks_count') or 0) == 0 else '#fda4af'};">{int(s.get('micro_conversion_leaks_count') or 0)}</strong></div>
    </div>

    <h2>6-Pillar Conversion Signal Breakdown</h2>
    <table><thead><tr><th>Signal Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Tracking Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Attribution Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_pmax_guardrails_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads PMax Guardrails & Exclusions Blueprint CSV (Status = Paused)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Performance Max Core")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Target / Exclusion", "Scope", "Recommended Value", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "PMax Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Campaign"),
            _safe_csv_cell(row.get("value") or ""),
            "Paused",
        ])
    return buf.getvalue()


def build_pmax_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads PMax Brand Cannibalization Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Performance Max Core"))
    safe_grade = html.escape(str(rep.get("pmax_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "PMAX GUARDRAIL AUDIT"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-PMAX"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PMax Brand Cannibalization Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Performance Max (PMax) Brand Cannibalization Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('pmax_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} PMax Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Reported vs. True Non-Brand ROAS</span><strong>{float(s.get('reported_roas') or 0.0):.2f}x -> {float(s.get('estimated_true_nonbrand_roas') or 0.0):.2f}x</strong></div>
      <div class="kpi"><span>Brand Cannibalized Spend</span><strong style="color:{'#6ee7b7' if float(s.get('brand_cannibalized_monthly_spend') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('brand_cannibalized_monthly_spend') or 0.0):,.0f}/mo</strong></div>
      <div class="kpi"><span>Reclaimable Spend</span><strong>{sym}{float(s.get('total_monthly_reclaimable_spend') or 0.0):,.0f}/mo ({sym}{float(s.get('annual_reclaimable_spend') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar PMax Guardrail Breakdown</h2>
    <table><thead><tr><th>PMax Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe PMax Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED PMax Lock Default)</span>
      <span>Secret-Free PMax Audit · Zero OAuth tokens, API keys, or internal secrets included</span>
    </div>
  </div>
</body>
</html>"""


def build_shopping_feed_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Merchant Center & Shopping Feed Guardrails CSV (Status = Paused Review)."""
    rep = report or {}
    store = str(rep.get("store_name") or "Core Merchant Feed")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Merchant Store", "Rule Type", "Feed Attribute", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(store),
            _safe_csv_cell(row.get("rule_type") or "Feed Guardrail"),
            _safe_csv_cell(row.get("attribute") or ""),
            _safe_csv_cell(row.get("scope") or "Feed"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_shopping_feed_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Shopping Feed & Merchant Center Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_store = html.escape(str(rep.get("store_name") or "Core Merchant Feed"))
    safe_grade = html.escape(str(rep.get("feed_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "SHOPPING FEED AUDIT"))
    safe_risk = html.escape(str(rep.get("suspension_risk_level") or "Low"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-GMC"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    risk_col = "#6ee7b7" if safe_risk == "Low" else ("#fcd34d" if safe_risk == "Elevated" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Shopping Feed &amp; Merchant Center Audit — {safe_store} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Shopping Feed &amp; Merchant Center Disapproval Audit</div>
        <h1>{safe_store}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('feed_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Merchant Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>GMC Suspension Risk</span><strong style="color:{risk_col};">{safe_risk}</strong></div>
      <div class="kpi"><span>Eligible vs. Disapproved SKUs</span><strong>{int(s.get('active_eligible_skus') or 0):,} / {int(s.get('total_skus') or 0):,} ({float(s.get('disapproval_rate_pct') or 0.0):.1f}% off)</strong></div>
      <div class="kpi"><span>Reclaimable Feed Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Shopping Feed &amp; GMC Breakdown</h2>
    <table><thead><tr><th>Merchant Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Feed Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Merchant Center Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_youtube_guard_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads YouTube & Demand Gen Placement Exclusions CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "YouTube & Demand Gen Core")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Placement / Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "YouTube Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_youtube_guard_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads YouTube & Demand Gen Placement Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "YouTube & Demand Gen Core"))
    safe_grade = html.escape(str(rep.get("youtube_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "YOUTUBE GUARDRAIL AUDIT"))
    safe_tier = html.escape(str(rep.get("brand_safety_tier") or "Strict Lock"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-YT"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if safe_tier == "Strict Lock" else ("#fcd34d" if safe_tier == "Moderate Shield" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>YouTube &amp; Demand Gen Placement Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads YouTube &amp; Demand Gen Placement Waste Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('youtube_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Video Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Brand Safety Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Kids + TV Bleed Exposure</span><strong style="color:{'#6ee7b7' if (float(s.get('kids_placement_spend_pct') or 0) + float(s.get('tv_spend_pct') or 0)) <= 3 else '#fda4af'};">{float(s.get('kids_placement_spend_pct') or 0.0):.1f}% Kids · {float(s.get('tv_spend_pct') or 0.0):.1f}% TV</strong></div>
      <div class="kpi"><span>Reclaimable Video Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar YouTube &amp; Demand Gen Breakdown</h2>
    <table><thead><tr><th>Video Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Placement Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Video Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_audience_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Remarketing & Audience Hygiene Blueprint CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Core Search & Remarketing")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Audience / Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Audience Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_audience_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Remarketing, Customer Match & Audience Hygiene Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Core Search & Remarketing"))
    safe_grade = html.escape(str(rep.get("audience_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "AUDIENCE HYGIENE AUDIT"))
    safe_tier = html.escape(str(rep.get("audience_hygiene_tier") or "First-Party Locked"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-AUD"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if safe_tier == "First-Party Locked" else ("#fcd34d" if safe_tier == "Partial Segmentation" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Remarketing &amp; Audience Hygiene Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Remarketing, Customer Match &amp; Audience Hygiene Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('audience_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Audience Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Audience Hygiene Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Search Mode &amp; Window</span><strong>{html.escape(str(s.get('search_audience_mode') or 'observation')).upper()} · {int(s.get('remarketing_window_days') or 30)}d</strong></div>
      <div class="kpi"><span>Reclaimable Audience Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Audience &amp; Customer Match Breakdown</h2>
    <table><thead><tr><th>Audience Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Audience Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Audience Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_offline_crm_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Offline CRM Conversion & Attribution Blueprint CSV (Status = Paused Review)."""
    rep = report or {}
    pipe = str(rep.get("pipeline_name") or "B2B Lead-to-Revenue Pipeline")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Pipeline", "Rule Type", "Attribution Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(pipe),
            _safe_csv_cell(row.get("rule_type") or "Attribution Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "CRM -> Google Ads"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_offline_crm_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Offline CRM Conversion & Attribution Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_pipe = html.escape(str(rep.get("pipeline_name") or "B2B Lead-to-Revenue Pipeline"))
    safe_grade = html.escape(str(rep.get("attribution_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "ATTRIBUTION HEALTH AUDIT"))
    safe_tier = html.escape(str(rep.get("attribution_tier") or "Revenue-Locked Loop"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-CRM"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if safe_tier == "Revenue-Locked Loop" else ("#fcd34d" if safe_tier == "Partial CRM Feedback" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Offline CRM &amp; Attribution Audit — {safe_pipe} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Offline CRM Conversion &amp; Attribution Audit</div>
        <h1>{safe_pipe}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('attribution_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Attribution Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Attribution Loop Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>GCLID Capture &amp; Sync</span><strong>{float(s.get('gclid_capture_rate_pct') or 0.0):.1f}% · {int(s.get('upload_latency_days') or 0)}d lag</strong></div>
      <div class="kpi"><span>Reclaimable Ad Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Offline CRM &amp; Attribution Breakdown</h2>
    <table><thead><tr><th>Attribution Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Attribution Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Attribution Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_broad_match_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Broad Match & Close-Variant Guardrails CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Core Search Match Types")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Match / Query Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Match Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_broad_match_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Broad Match & Close-Variant Waste Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Core Search Match Types"))
    safe_grade = html.escape(str(rep.get("match_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "MATCH TYPE AUDIT"))
    safe_tier = html.escape(str(rep.get("match_control_tier") or "Tight Exact/Phrase Shield"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-BM"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if safe_tier == "Tight Exact/Phrase Shield" else ("#fcd34d" if safe_tier == "Controlled Variant Drift" else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Broad Match &amp; Close-Variant Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Broad Match &amp; Close-Variant Waste Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('match_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Match Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Query Control Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Broad Spend &amp; Drift</span><strong>{float(s.get('broad_match_spend_pct') or 0.0):.1f}% Broad · {float(s.get('close_variant_bleed_pct') or 0.0):.1f}% Drift</strong></div>
      <div class="kpi"><span>Reclaimable Ad Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Broad Match &amp; Close-Variant Breakdown</h2>
    <table><thead><tr><th>Match Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Match Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Match-Type Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_account_health_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Executive Account Health Guardrails CSV (Status = Paused Review)."""
    rep = report or {}
    acct = str(rep.get("account_name") or "Enterprise Google Ads Account")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Account", "Rule Type", "Executive Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(acct),
            _safe_csv_cell(row.get("rule_type") or "Executive Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Account"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_account_health_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe boardroom-ready white-label Google Ads Account-Wide Master Guardrail Scorecard (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_acct = html.escape(str(rep.get("account_name") or "Enterprise Google Ads Account"))
    safe_grade = html.escape(str(rep.get("account_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "EXECUTIVE GUARDRAIL SCORECARD"))
    safe_tier = html.escape(str(rep.get("executive_risk_tier") or "Boardroom Certified (Low Risk)"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-EXEC-100"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Certified" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Executive Account Health Scorecard — {safe_acct} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Master Account-Wide Executive Health Scorecard</div>
        <h1>{safe_acct}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('account_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Executive Guardrails Certified</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Executive Risk Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>30.4x Budget Ceiling</span><strong>{sym}{float(s.get('projected_30_4x_ceiling') or 0.0):,.0f}/mo</strong></div>
      <div class="kpi"><span>Reclaimable Account Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Executive Account Health Breakdown</h2>
    <table><thead><tr><th>Executive Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Executive Action Plan</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Executive Scorecard · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_auction_insights_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Competitor Auction Insights & Impression Share CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Core Non-Brand Search")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Auction Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Auction Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_auction_insights_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Competitor Auction Insights & Impression Share Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Core Non-Brand Search"))
    safe_grade = html.escape(str(rep.get("auction_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "AUCTION INSIGHTS AUDIT"))
    safe_tier = html.escape(str(rep.get("auction_posture_tier") or "Profit-First Auction Control"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-AUC"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Profit-First" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Auction Insights &amp; Impression Share Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Competitor Auction Insights &amp; Impression Share Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('auction_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Auction Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Auction Posture</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>IS Lost (Budget / Rank)</span><strong>{float(s.get('lost_is_budget_pct') or 0.0):.1f}% / {float(s.get('lost_is_rank_pct') or 0.0):.1f}%</strong></div>
      <div class="kpi"><span>Reclaimable Auction Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Auction Insights &amp; Impression Share Breakdown</h2>
    <table><thead><tr><th>Auction Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Auction Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Auction Insights Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_device_speed_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Mobile vs. Desktop Device & Speed CRO CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Core Mobile & Desktop Search")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Device / CRO Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Device CRO Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Landing Pages"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_device_speed_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Mobile vs. Desktop Device & Speed CRO Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Core Mobile & Desktop Search"))
    safe_grade = html.escape(str(rep.get("device_cro_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "MOBILE CRO AUDIT"))
    safe_tier = html.escape(str(rep.get("device_cro_tier") or "Fast & Parity-Locked"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-CRO"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Fast" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Device &amp; Mobile Speed CRO Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Mobile vs. Desktop Device &amp; Speed CRO Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('device_cro_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Mobile CRO Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Mobile CRO Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Mobile LCP &amp; PSI</span><strong>{float(s.get('mobile_lcp_seconds') or 0.0):.1f}s · {int(s.get('mobile_page_speed_score') or 0)}/100</strong></div>
      <div class="kpi"><span>Reclaimable CRO Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Mobile vs. Desktop Device &amp; Speed Breakdown</h2>
    <table><thead><tr><th>CRO Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Mobile CRO Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Device &amp; Speed CRO Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_local_call_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Call-Only & Local Service Lead Guardrails CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Local Service Call Campaign")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Local Call Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Local Call Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_local_call_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Call-Only & Local Service Lead Guardrail Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Local Service Call Campaign"))
    safe_grade = html.escape(str(rep.get("local_call_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "LOCAL CALL AUDIT"))
    safe_tier = html.escape(str(rep.get("local_call_tier") or "Qualified Local Call Engine"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-LOC"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Qualified" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Local &amp; Call-Only Lead Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Call-Only &amp; Local Service Lead Guardrail Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('local_call_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Local Call Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Local Call Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Off-Hours / Out-of-Area</span><strong>{float(s.get('after_hours_missed_call_pct') or 0.0):.1f}% / {float(s.get('out_of_area_call_pct') or 0.0):.1f}%</strong></div>
      <div class="kpi"><span>Reclaimable Call Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Call-Only &amp; Local Service Breakdown</h2>
    <table><thead><tr><th>Local Call Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Local Call Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Local Call Lead Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_rsa_experiment_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads RSA Ad Fatigue & A/B Experiment CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Core Search RSAs")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "RSA Creative Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "RSA Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Ad Groups"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_rsa_experiment_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads RSA Ad Fatigue & A/B Experiment Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Core Search RSAs"))
    safe_grade = html.escape(str(rep.get("rsa_test_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "RSA CREATIVE AUDIT"))
    safe_tier = html.escape(str(rep.get("rsa_testing_tier") or "High-Velocity Creative Lab"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-RSA"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "High-Velocity" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>RSA Ad Fatigue &amp; A/B Experiment Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads RSA Ad Fatigue &amp; A/B Experiment Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('rsa_test_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Creative Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Creative Lab Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Strength &amp; Refresh Age</span><strong>{html.escape(str(s.get('rsa_ad_strength') or 'poor')).upper()} · {int(s.get('days_since_copy_refresh') or 0)}d</strong></div>
      <div class="kpi"><span>Reclaimable Ad Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar RSA Fatigue &amp; A/B Experiment Breakdown</h2>
    <table><thead><tr><th>Creative Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Creative Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free RSA Creative Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_seasonality_surge_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Seasonality & Peak-Day Budget Surge CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Peak Seasonality Campaign")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Seasonality Guardrail Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Seasonality Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_seasonality_surge_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Seasonality & Peak-Day Budget Surge Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Peak Seasonality Campaign"))
    safe_grade = html.escape(str(rep.get("seasonality_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "PEAK SURGE AUDIT"))
    safe_tier = html.escape(str(rep.get("surge_readiness_tier") or "Peak-Ready Surge Shield"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-SURGE"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Peak-Ready" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Seasonality &amp; Peak-Day Surge Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Seasonality &amp; Peak-Day Surge Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('seasonality_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Surge Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Surge Readiness Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>2x Overdelivery Ceiling</span><strong>{sym}{float(s.get('worst_case_2x_day_spend') or 0.0):,.0f}/day</strong></div>
      <div class="kpi"><span>Reclaimable Ad Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Baseline 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Seasonality &amp; Peak-Day Surge Breakdown</h2>
    <table><thead><tr><th>Surge Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Surge Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Seasonality Surge Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_agency_command_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Agency Portfolio & Client Retention Command CSV (Status = Paused Review)."""
    rep = report or {}
    pname = str(rep.get("agency_portfolio_name") or "Agency MCC Portfolio")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Portfolio", "Rule Type", "Agency Command Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(pname),
            _safe_csv_cell(row.get("rule_type") or "Agency Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "MCC Portfolio"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_agency_command_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Agency Multi-Account Portfolio & Retention Command Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_port = html.escape(str(rep.get("agency_portfolio_name") or "Agency MCC Portfolio"))
    safe_grade = html.escape(str(rep.get("agency_command_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "AGENCY COMMAND AUDIT"))
    safe_tier = html.escape(str(rep.get("agency_command_tier") or "Elite High-Retention MCC"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-MCC"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Elite" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agency Portfolio Command Audit — {safe_port} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Agency Multi-Account Portfolio &amp; Retention Command Audit</div>
        <h1>{safe_port}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('agency_command_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Agency Command Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>MCC Operating Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Agency MRR &amp; AM Load</span><strong>{sym}{float(s.get('monthly_agency_mrr') or 0.0):,.0f}/mo · {float(s.get('accounts_per_manager') or 0.0):.1f}/AM</strong></div>
      <div class="kpi"><span>Reclaimable Client Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Portfolio 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Agency Portfolio &amp; Retention Breakdown</h2>
    <table><thead><tr><th>Agency Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Agency Command Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Agency Portfolio Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_instagram_funnel_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Instagram Reels, Hook & Bio-Link Funnel CSV (Status = Draft Review)."""
    rep = report or {}
    handle = str(rep.get("account_handle") or "@brand.account")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Instagram Handle", "Rule Type", "IG Funnel Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(handle),
            _safe_csv_cell(row.get("rule_type") or "IG Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Instagram Account"),
            _safe_csv_cell(row.get("action") or ""),
            "Draft Review",
        ])
    return buf.getvalue()


def build_instagram_funnel_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Instagram Reels, Hook & Bio-Link Funnel Guardrail Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_handle = html.escape(str(rep.get("account_handle") or "@brand.account"))
    safe_grade = html.escape(str(rep.get("ig_funnel_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "INSTAGRAM FUNNEL AUDIT"))
    safe_tier = html.escape(str(rep.get("ig_funnel_tier") or "High-Converting Calm Engine"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-IG"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "High-Converting" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Instagram Funnel &amp; Reels Audit — {safe_handle} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Instagram Reels, Hook &amp; Bio-Link Funnel Audit</div>
        <h1>{safe_handle}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('ig_funnel_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} IG Funnel Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>IG Funnel Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Cadence &amp; 3s Hook Hold</span><strong>{int(s.get('min_hours_between_posts') or 0)}h gap · {float(s.get('reel_3s_hook_retention_pct') or 0.0):.0f}%</strong></div>
      <div class="kpi"><span>Reclaimable Boost Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Boost Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Instagram Funnel &amp; Guardrail Breakdown</h2>
    <table><thead><tr><th>IG Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority DRAFT-Safe Instagram Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (DRAFT Review Default)</span>
      <span>Secret-Free Instagram Funnel Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_lead_form_cro_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Lead-Form CRO & Spam-Lead Shield CSV (Status = Paused Review)."""
    rep = report or {}
    lp = str(rep.get("landing_page_name") or "Lead-Gen Landing Page")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Landing Page", "Rule Type", "Lead CRO Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(lp),
            _safe_csv_cell(row.get("rule_type") or "CRO Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Landing Page"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_lead_form_cro_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Lead-Form CRO & Spam-Lead Shield Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_lp = html.escape(str(rep.get("landing_page_name") or "Lead-Gen Landing Page"))
    safe_grade = html.escape(str(rep.get("lead_cro_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "LEAD CRO AUDIT"))
    safe_tier = html.escape(str(rep.get("lead_cro_tier") or "High-CVR Verified Lead Engine"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-CRO"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "High-CVR" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Lead-Form CRO &amp; Spam-Lead Shield Audit — {safe_lp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Lead-Form CRO &amp; Spam-Lead Shield Audit</div>
        <h1>{safe_lp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('lead_cro_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Lead CRO Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>CRO Funnel Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Junk Rate &amp; SLA</span><strong>{float(s.get('junk_spam_lead_rate_pct') or 0.0):.1f}% · {float(s.get('speed_to_lead_minutes') or 0.0):.0f}m</strong></div>
      <div class="kpi"><span>Reclaimable Ad Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Daily Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Lead-Form CRO &amp; Spam-Shield Breakdown</h2>
    <table><thead><tr><th>CRO Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Lead-Form CRO Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Lead CRO Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_brand_defense_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Brand-Bidding & Trademark Defense CSV (Status = Paused Review)."""
    rep = report or {}
    brand = str(rep.get("brand_name") or "Core Brand Terms")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Brand", "Rule Type", "Brand Defense Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(brand),
            _safe_csv_cell(row.get("rule_type") or "Brand Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Brand Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_brand_defense_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Brand-Bidding & Trademark Defense Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_brand = html.escape(str(rep.get("brand_name") or "Core Brand Terms"))
    safe_grade = html.escape(str(rep.get("brand_defense_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "BRAND DEFENSE AUDIT"))
    safe_tier = html.escape(str(rep.get("brand_defense_tier") or "Low-CPC Brand Fortress"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-BRAND"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Fortress" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Brand-Bidding &amp; Trademark Defense Audit — {safe_brand} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Brand-Bidding &amp; Trademark Defense Audit</div>
        <h1>{safe_brand}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('brand_defense_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Brand Defense Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Defense Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Brand IS &amp; CPC Ratio</span><strong>{float(s.get('brand_impression_share_pct') or 0.0):.0f}% IS · {float(s.get('brand_cpc_to_nonbrand_ratio_pct') or 0.0):.0f}%</strong></div>
      <div class="kpi"><span>Reclaimable Brand Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Brand Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Brand Defense &amp; Trademark Breakdown</h2>
    <table><thead><tr><th>Brand Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Brand Defense Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Brand Defense Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_display_placement_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Display & Mobile-App Placement Exclusion CSV (Status = Paused Review)."""
    rep = report or {}
    camp = str(rep.get("campaign_name") or "Core Display & Search Expansion")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Campaign", "Rule Type", "Placement Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(camp),
            _safe_csv_cell(row.get("rule_type") or "Display Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Account Exclusions"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_display_placement_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Display Network & Mobile-App Junk-Click Shield Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_camp = html.escape(str(rep.get("campaign_name") or "Core Display & Search Expansion"))
    safe_grade = html.escape(str(rep.get("display_shield_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "DISPLAY PLACEMENT AUDIT"))
    safe_tier = html.escape(str(rep.get("display_shield_tier") or "Clean Brand-Safe Inventory"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-DISPLAY"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Clean" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Display Placement &amp; Mobile-App Shield Audit — {safe_camp} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Display &amp; Mobile-App Junk-Click Shield Audit</div>
        <h1>{safe_camp}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('display_shield_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Display Shield Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Shield Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>App Share &amp; Viewable CTR</span><strong>{float(s.get('mobile_app_spend_share_pct') or 0.0):.1f}% · {float(s.get('viewable_ctr_anomaly_pct') or 0.0):.2f}%</strong></div>
      <div class="kpi"><span>Reclaimable Display Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Display Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Display Placement &amp; Junk-Click Shield Breakdown</h2>
    <table><thead><tr><th>Display Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Placement Exclusion Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Display Placement Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_ai_tokenomics_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe AI Marketing Tokenomics & Spend-Cap FinOps CSV (Status = Paused Review)."""
    rep = report or {}
    stack = str(rep.get("stack_name") or "AI Marketing Stack")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Stack", "Rule Type", "Tokenomics Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(stack),
            _safe_csv_cell(row.get("rule_type") or "Tokenomics Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "AI Architecture"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_ai_tokenomics_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable AI Marketing Tokenomics & Spend-Cap ROI Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_stack = html.escape(str(rep.get("stack_name") or "AI Marketing Stack"))
    safe_grade = html.escape(str(rep.get("tokenomics_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "AI TOKENOMICS AUDIT"))
    safe_tier = html.escape(str(rep.get("tokenomics_tier") or "Lean Zero-Waste Tokenomics"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-TOKEN"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Lean" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AI Marketing Tokenomics &amp; Spend-Cap ROI Audit — {safe_stack} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · AI Marketing Tokenomics &amp; Spend-Cap ROI Audit</div>
        <h1>{safe_stack}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('tokenomics_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Tokenomics Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Efficiency Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>0-Token Share &amp; Prompt</span><strong>{float(s.get('deterministic_precheck_share_pct') or 0.0):.0f}% · {int(s.get('avg_prompt_context_tokens') or 0):,} tok</strong></div>
      <div class="kpi"><span>Reclaimable LLM Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_llm_savings') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_llm_savings') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_llm_savings') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Ad Cap</span><strong>{sym}{float(s.get('safe_daily_ad_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar AI Tokenomics &amp; Margin Guardrail Breakdown</h2>
    <table><thead><tr><th>Tokenomics Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Tokenomics &amp; FinOps Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free AI Tokenomics Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_auto_apply_guard_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Auto-Apply (AAR) & Search Partners Lock CSV (Status = Paused Review)."""
    rep = report or {}
    acct = str(rep.get("account_name") or "Google Ads Account")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Account", "Rule Type", "Governance Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(acct),
            _safe_csv_cell(row.get("rule_type") or "Governance Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Account Settings"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_auto_apply_guard_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_acct = html.escape(str(rep.get("account_name") or "Google Ads Account"))
    safe_grade = html.escape(str(rep.get("auto_apply_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "AUTO-APPLY GUARD AUDIT"))
    safe_tier = html.escape(str(rep.get("auto_apply_tier") or "Manual Human-Control Fortress"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-AAR"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Fortress" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Auto-Apply (AAR) &amp; Search Partners Guard Audit — {safe_acct} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Auto-Apply (AAR) &amp; Search Partners Guard Audit</div>
        <h1>{safe_acct}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('auto_apply_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Governance Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Governance Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>AAR Rules &amp; Partners</span><strong>{int(s.get('active_aar_rules_count') or 0)} rules · {float(s.get('search_partners_spend_share_pct') or 0.0):.1f}%</strong></div>
      <div class="kpi"><span>Reclaimable Stealth Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Search Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Auto-Apply &amp; Search Partners Guardrail Breakdown</h2>
    <table><thead><tr><th>Governance Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Governance Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Auto-Apply Guard Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_dsa_url_guard_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads DSA & URL-Exclusion Guard CSV (Status = Paused Review)."""
    rep = report or {}
    dom = str(rep.get("domain_name") or "DSA Domain")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Domain", "Rule Type", "DSA URL Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(dom),
            _safe_csv_cell(row.get("rule_type") or "DSA Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "DSA Campaign"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_dsa_url_guard_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_dom = html.escape(str(rep.get("domain_name") or "DSA Domain"))
    safe_grade = html.escape(str(rep.get("dsa_guard_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "DSA URL GUARD AUDIT"))
    safe_tier = html.escape(str(rep.get("dsa_guard_tier") or "Curated High-Intent Page Feed"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-DSA"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Curated" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>DSA &amp; URL-Bleed Guard Audit — {safe_dom} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Dynamic Search Ads (DSA) &amp; URL-Bleed Guard Audit</div>
        <h1>{safe_dom}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('dsa_guard_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} DSA URL Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Guard Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Junk URLs &amp; Cadence</span><strong>{float(s.get('non_converting_url_spend_pct') or 0.0):.1f}% · {int(s.get('dsa_search_term_harvest_cadence_days') or 7)}d</strong></div>
      <div class="kpi"><span>Reclaimable DSA Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x DSA Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar DSA &amp; URL-Bleed Guardrail Breakdown</h2>
    <table><thead><tr><th>DSA Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe DSA Exclusion Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free DSA URL Guard Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_tracking_template_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Tracking Template & Final-URL Suffix CSV (Status = Paused Review)."""
    rep = report or {}
    prop = str(rep.get("property_name") or "GA4 Property")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Property", "Rule Type", "Tracking Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(prop),
            _safe_csv_cell(row.get("rule_type") or "Tracking Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Account"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_tracking_template_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Tracking Template, Final-URL Suffix & GA4 Attribution Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_prop = html.escape(str(rep.get("property_name") or "GA4 Property"))
    safe_grade = html.escape(str(rep.get("tracking_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "TRACKING ATTRIBUTION AUDIT"))
    safe_tier = html.escape(str(rep.get("tracking_tier") or "Lossless Parallel ValueTrack"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-TRK"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Lossless" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Tracking Template &amp; GA4 Attribution Audit — {safe_prop} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Tracking Template &amp; GA4 Attribution Audit</div>
        <h1>{safe_prop}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('tracking_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Attribution Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Attribution Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>GA4 Unattributed Share</span><strong>{float(s.get('ga4_unattributed_direct_share_pct') or 0.0):.1f}%</strong></div>
      <div class="kpi"><span>Blind/Misattributed Spend</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_blind_spend') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_blind_spend') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_blind_spend') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Tracked Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Tracking Template &amp; GA4 Attribution Breakdown</h2>
    <table><thead><tr><th>Tracking Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Tracking &amp; Suffix Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Tracking Template Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_consent_mode_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Consent Mode v2 & Enhanced Conversions CSV (Status = Paused Review)."""
    rep = report or {}
    prop = str(rep.get("property_name") or "Consent Property")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Property", "Rule Type", "Consent Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(prop),
            _safe_csv_cell(row.get("rule_type") or "Consent Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "GTM / Account"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_consent_mode_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Consent Mode v2 & Enhanced Conversions Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_prop = html.escape(str(rep.get("property_name") or "Consent Property"))
    safe_grade = html.escape(str(rep.get("consent_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "CONSENT MODE V2 AUDIT"))
    safe_tier = html.escape(str(rep.get("consent_tier") or "Advanced Consent v2 + Enhanced Conversions"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-CM2"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Advanced" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Consent Mode v2 &amp; Enhanced Conversions Audit — {safe_prop} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Consent Mode v2 &amp; Enhanced Conversions Audit</div>
        <h1>{safe_prop}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('consent_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Consent Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Consent Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>EEA/UK Traffic Share</span><strong>{float(s.get('eea_uk_traffic_share_pct') or 0.0):.1f}%</strong></div>
      <div class="kpi"><span>Signal-Loss Exposure</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_unmodeled_spend') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_unmodeled_spend') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_unmodeled_spend') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Consent Mode v2 &amp; Enhanced Conversions Breakdown</h2>
    <table><thead><tr><th>Consent Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Consent &amp; Tag Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Consent Mode v2 Audit · Zero OAuth tokens, API keys, or raw customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_account_structure_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Account-Structure Consolidation & Hagakure CSV (Status = Paused Review)."""
    rep = report or {}
    acct = str(rep.get("account_name") or "Google Ads Account")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Account", "Rule Type", "Structure Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(acct),
            _safe_csv_cell(row.get("rule_type") or "Structure Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Account Structure"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_account_structure_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Account-Structure Consolidation & Hagakure Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_acct = html.escape(str(rep.get("account_name") or "Google Ads Account"))
    safe_grade = html.escape(str(rep.get("structure_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "ACCOUNT STRUCTURE AUDIT"))
    safe_tier = html.escape(str(rep.get("structure_tier") or "Consolidated Hagakure Powerhouse"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-STR"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Consolidated" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Account-Structure Consolidation &amp; Hagakure Audit — {safe_acct} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Account-Structure Consolidation &amp; Hagakure Audit</div>
        <h1>{safe_acct}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('structure_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Consolidation Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Structure Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Conv / Campaign / Mo</span><strong>{float(s.get('avg_monthly_conversions_per_campaign') or 0.0):.1f}/mo ({int(s.get('active_campaigns_count') or 0)} camps)</strong></div>
      <div class="kpi"><span>Fragmentation Waste</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_fragmentation_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_fragmentation_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_fragmentation_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Account-Structure &amp; Hagakure Breakdown</h2>
    <table><thead><tr><th>Structure Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Consolidation Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Account-Structure Audit · Zero OAuth tokens, API keys, or customer PII included</span>
    </div>
  </div>
</body>
</html>"""


def build_click_fraud_audit_csv(report: dict) -> str:
    """Build a formula-injection-safe Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion CSV (Status = Paused Review)."""
    rep = report or {}
    acct = str(rep.get("account_name") or "Google Ads Account")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Account", "Rule Type", "Fraud Target", "Scope", "Recommended Remediation", "Status"])
    for row in rep.get("recommended_guardrail_rows") or []:
        writer.writerow([
            _safe_csv_cell(acct),
            _safe_csv_cell(row.get("rule_type") or "Click-Fraud Guardrail"),
            _safe_csv_cell(row.get("target") or ""),
            _safe_csv_cell(row.get("scope") or "Account Settings"),
            _safe_csv_cell(row.get("action") or ""),
            "Paused Review",
        ])
    return buf.getvalue()


def build_click_fraud_audit_html(report: dict, agency_name: str = "StrataMark AI") -> str:
    """Build an XSS-safe white-label printable Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit (HTML/PDF)."""
    rep = report or {}
    s = rep.get("summary") or {}
    safe_agency = html.escape(str(agency_name or "StrataMark AI").strip() or "StrataMark AI")
    safe_acct = html.escape(str(rep.get("account_name") or "Google Ads Account"))
    safe_grade = html.escape(str(rep.get("click_fraud_grade") or "B"))
    safe_status = html.escape(str(rep.get("status_label") or "CLICK-FRAUD SHIELD AUDIT"))
    safe_tier = html.escape(str(rep.get("click_fraud_tier") or "Hardened IP & Bot-Click Shield"))
    cur = html.escape(str(rep.get("currency") or "USD"))
    sym = html.escape(str(rep.get("symbol") or "$"))
    cert_id = html.escape(str(rep.get("certificate_id") or "SMK-CFD"))
    generated = html.escape(str(rep.get("generated_at_utc") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " "))

    grade_col = "#6ee7b7" if safe_grade in ("A+", "A") else ("#fcd34d" if safe_grade == "B" else "#fda4af")
    tier_col = "#6ee7b7" if "Hardened" in safe_tier else ("#fcd34d" if "Watch" in safe_tier else "#fda4af")
    p_rows = "".join(
        f"<tr><td>{html.escape(str(p.get('pillar', '')))}</td>"
        f"<td>{int(p.get('score') or 0)} / {int(p.get('max_score') or 0)}</td>"
        f"<td style='color:{'#6ee7b7' if p.get('status') == 'PASS' else ('#fcd34d' if p.get('status') == 'WARN' else '#fda4af')};font-weight:700;'>{html.escape(str(p.get('status', 'WARN')))}</td>"
        f"<td>{html.escape(str(p.get('detail', '')))}</td></tr>"
        for p in (rep.get("pillars") or [])
    )
    f_li = "\n".join(f"<li>✓ {html.escape(str(fx))}</li>" for fx in (rep.get("recommended_fixes") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Click-Fraud &amp; IP-Exclusion Shield Audit — {safe_acct} ({safe_agency})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#070d19; color:#e2e8f0; margin:0; padding:28px; }}
    .doc {{ max-width:960px; margin:0 auto; background:#0f192d; border:1px solid #233654; border-radius:16px; padding:30px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:14px; border-bottom:1px solid #233654; padding-bottom:16px; }}
    .brand {{ font-size:0.8rem; text-transform:uppercase; letter-spacing:0.08em; color:#6ee7b7; font-weight:700; }}
    h1 {{ margin:6px 0 4px; font-size:1.55rem; color:#f8fafc; }}
    h2 {{ font-size:1.05rem; margin:20px 0 8px; color:#f8fafc; }}
    .muted {{ color:#94a3b8; font-size:0.84rem; }}
    .kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:18px 0; }}
    .kpi {{ background:#091120; border:1px solid #1e3150; border-radius:12px; padding:14px; }}
    .kpi span {{ display:block; font-size:0.74rem; color:#94a3b8; margin-bottom:4px; }}
    .kpi strong {{ font-size:1.08rem; color:#6ee7b7; }}
    table {{ width:100%; border-collapse:collapse; font-size:0.83rem; margin-top:8px; }}
    th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #1e3150; }}
    th {{ color:#94a3b8; background:#091120; }}
    ul.plist {{ list-style:none; padding:0; margin:8px 0 0; display:grid; gap:8px; }}
    ul.plist li {{ background:#091120; border:1px solid #1e3150; border-radius:10px; padding:10px 14px; font-size:0.85rem; color:#d1fae5; }}
    .foot {{ margin-top:22px; padding-top:14px; border-top:1px solid #233654; font-size:0.78rem; color:#94a3b8; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
    @media print {{ body {{ background:#fff; color:#0f172a; padding:0; }} .doc {{ background:#fff; border-color:#cbd5e1; }} .kpi, th, ul.plist li {{ background:#f8fafc; color:#0f172a; }} h1, h2, .kpi strong {{ color:#0f172a; }} }}
  </style>
</head>
<body>
  <div class="doc">
    <div class="top">
      <div>
        <div class="brand">{safe_agency} · Google Ads Click-Fraud, Bot-Traffic &amp; IP-Exclusion Audit</div>
        <h1>{safe_acct}</h1>
        <div class="muted">{safe_status} · Currency: {cur} · Seal: <code>{cert_id}</code> · {generated} UTC</div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:1.55rem; font-weight:800; color:{grade_col};">Grade: {safe_grade} ({int(rep.get('click_fraud_score') or 0)}/100)</div>
        <div class="muted">{int(s.get('pillars_passed') or 0)} / {int(s.get('pillars_total') or 6)} Click-Shield Guardrails Locked</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><span>Shield Tier</span><strong style="color:{tier_col};">{safe_tier}</strong></div>
      <div class="kpi"><span>Invalid / Bot Clicks</span><strong>{float(s.get('invalid_and_bot_click_share_pct') or 0.0):.1f}%</strong></div>
      <div class="kpi"><span>Fraud Waste Exposure</span><strong style="color:{'#6ee7b7' if float(s.get('estimated_monthly_fraud_waste') or 0) == 0 else '#fda4af'};">{sym}{float(s.get('estimated_monthly_fraud_waste') or 0.0):,.0f}/mo ({sym}{float(s.get('estimated_annual_fraud_waste') or 0.0):,.0f}/yr)</strong></div>
      <div class="kpi"><span>Safe 30.4x Cap</span><strong>{sym}{float(s.get('safe_daily_cap_30_4x') or 0.0):,.2f}/day</strong></div>
    </div>

    <h2>6-Pillar Click-Fraud &amp; IP-Exclusion Breakdown</h2>
    <table><thead><tr><th>Click-Integrity Guardrail</th><th>Score</th><th>Status</th><th>Audit Detail</th></tr></thead><tbody>{p_rows}</tbody></table>

    <h2>Priority PAUSED-Safe Click-Fraud &amp; IP Fixes</h2>
    <ul class="plist">{f_li}</ul>

    <div class="foot">
      <span>Prepared by {safe_agency} · StrataMark AI Guardrails (PAUSED Review Default)</span>
      <span>Secret-Free Click-Fraud Audit · Zero OAuth tokens, API keys, or visitor PII included</span>
    </div>
  </div>
</body>
</html>"""
