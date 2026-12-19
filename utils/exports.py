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
