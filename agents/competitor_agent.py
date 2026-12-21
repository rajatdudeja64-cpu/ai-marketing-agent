"""Zero-cost Competitor Offer & Ad-Angle Matrix + Printable Positioning Brief Generator."""

from __future__ import annotations

import html
from datetime import datetime, timezone
from safety.guardrails import log_activity

CURRENCY_SYMBOLS = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}


def _esc(val: object) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def _trim_limit(text: str, limit: int) -> str:
    cleaned = " ".join(str(text or "").replace("!", "").split()).strip()
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit].rsplit(" ", 1)[0].strip()
    return cut if len(cut) >= max(8, limit // 2) else cleaned[:limit].strip()


def _fmt_price(amount: float, cur: str) -> str:
    sym = CURRENCY_SYMBOLS.get(cur, "$")
    return f"{sym}{amount:,.0f}" if float(amount).is_integer() else f"{sym}{amount:,.2f}"


def build_positioning_brief_html(report: dict) -> str:
    """Render an XSS-safe printable HTML/Save-as-PDF Competitive Positioning & Ad-Angle Brief."""
    brand = _esc(report.get("brand_name") or "Your Brand")
    offer = _esc(report.get("your_offer") or "")
    usp = _esc(report.get("your_usp") or "")
    cur = str(report.get("currency") or "USD")
    your_price = _fmt_price(float(report.get("your_price_monthly") or 0), cur)
    avg_comp = _fmt_price(float(report.get("avg_competitor_price") or 0), cur)
    sav_mo = _fmt_price(float(report.get("monthly_price_advantage") or 0), cur)
    sav_pct = float(report.get("price_advantage_pct") or 0)
    score = int(report.get("differentiation_score") or 0)
    grade = _esc(report.get("grade") or "B")
    generated = _esc(report.get("generated_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))

    comp_rows = []
    comp_rows.append(
        f"<tr class='you-row'><td><strong>{brand} (You)</strong></td>"
        f"<td><strong>{your_price}/mo</strong></td>"
        f"<td>{usp or offer}</td></tr>"
    )
    for comp in report.get("competitors") or []:
        comp_rows.append(
            f"<tr><td>{_esc(comp.get('name'))}</td>"
            f"<td>{_fmt_price(float(comp.get('price_monthly') or 0), cur)}/mo</td>"
            f"<td>Weakness: {_esc(comp.get('weakness') or 'Not specified')}</td></tr>"
        )
    table_body = "\n".join(comp_rows)

    hl_html = "".join(
        f"<li><code>{len(h)}/30</code> — <strong>{_esc(h)}</strong></li>"
        for h in (report.get("rsa_headline_angles") or [])
    )
    desc_html = "".join(
        f"<li><code>{len(d)}/90</code> — {_esc(d)}</li>"
        for d in (report.get("rsa_description_angles") or [])
    )
    gaps_html = "".join(f"<li>{_esc(g)}</li>" for g in (report.get("positioning_gaps") or []))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{brand} — Competitor Positioning &amp; Ad-Angle Brief</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #f1f5f9; color: #0f172a; line-height: 1.55; }}
    .wrap {{ max-width: 900px; margin: 28px auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 16px; overflow: hidden; box-shadow: 0 12px 32px rgba(15,23,42,0.08); }}
    .hero {{ background: linear-gradient(135deg, #0b1220 0%, #1e1b4b 55%, #064e3b 100%); color: #f8fafc; padding: 28px 34px; }}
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
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
    th, td {{ text-align: left; padding: 10px; border-bottom: 1px solid #e2e8f0; }}
    th {{ background: #f8fafc; color: #475569; font-size: 11px; text-transform: uppercase; }}
    .you-row {{ background: #ecfdf5; }}
    h2 {{ font-size: 17px; margin: 22px 0 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 5px; }}
    code {{ background: #e2e8f0; padding: 2px 6px; border-radius: 5px; font-size: 12px; }}
    .footer {{ background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 14px 34px; display: flex; justify-content: space-between; font-size: 12px; color: #64748b; flex-wrap: wrap; gap: 8px; }}
    @media print {{ body {{ background: #fff; }} .wrap {{ margin: 0; border: none; box-shadow: none; }} .print-btn {{ display: none; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div class="hero-top">
        <span class="pill">StrataMark AI · Competitive Positioning &amp; Google Ads Brief</span>
        <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
      </div>
      <h1>{brand} — Market Differentiation Matrix</h1>
      <p>Offer: {offer} · Generated {generated}</p>
    </header>
    <main class="body">
      <div class="kpis">
        <div class="kpi"><span>Differentiation Score</span><strong>{score} / 100 (Grade {grade})</strong></div>
        <div class="kpi"><span>Your Price</span><strong>{your_price}/mo</strong></div>
        <div class="kpi"><span>Competitor Avg</span><strong>{avg_comp}/mo</strong></div>
        <div class="kpi"><span>Price Advantage</span><strong>{sav_mo}/mo ({sav_pct:.1f}%)</strong></div>
      </div>

      <h2>1. Side-by-Side Offer &amp; Weakness Matrix</h2>
      <table>
        <thead><tr><th>Brand</th><th>Monthly Price</th><th>Core Edge / Known Weakness</th></tr></thead>
        <tbody>{table_body}</tbody>
      </table>

      <h2>2. Policy-Safe Google Search RSA Angles (&lt;=30 / &lt;=90 Chars)</h2>
      <p><strong>Headlines:</strong></p>
      <ul>{hl_html}</ul>
      <p><strong>Descriptions:</strong></p>
      <ul>{desc_html}</ul>

      <h2>3. Winning Differentiation Gaps</h2>
      <ul>{gaps_html}</ul>
    </main>
    <footer class="footer">
      <span>Generated by StrataMark AI · All Google Ads campaigns start PAUSED</span>
      <span>Policy-safe copy · No competitor trademark stuffing</span>
    </footer>
  </div>
</body>
</html>"""


def analyze_competitor_positioning(
    *,
    brand_name: str,
    your_offer: str,
    your_price_monthly: float,
    your_usp: str,
    competitor_1_name: str,
    competitor_1_price: float,
    competitor_1_weakness: str,
    competitor_2_name: str = "",
    competitor_2_price: float = 0.0,
    competitor_2_weakness: str = "",
    currency: str = "USD",
    workspace_id: str | None = None,
) -> dict:
    """Compare your offer against 1-2 competitors and generate policy-safe RSA ad angles + brief HTML."""
    clean_brand = str(brand_name or "").strip()
    clean_offer = str(your_offer or "").strip()
    clean_usp = str(your_usp or "").strip()
    c1_name = str(competitor_1_name or "").strip()
    c1_weak = str(competitor_1_weakness or "").strip()

    if not clean_brand:
        raise ValueError("brand_name must be a non-empty string.")
    if not clean_offer:
        raise ValueError("your_offer must be a non-empty string.")
    if not c1_name:
        raise ValueError("competitor_1_name must be a non-empty string.")

    your_price = float(your_price_monthly)
    c1_price = float(competitor_1_price)
    if your_price < 0 or c1_price < 0:
        raise ValueError("Prices must be 0 or greater.")

    norm_cur = str(currency or "USD").strip().upper()
    if norm_cur not in CURRENCY_SYMBOLS:
        norm_cur = "USD"

    competitors = [{"name": c1_name, "price_monthly": round(c1_price, 2), "weakness": c1_weak or "High lock-in / slow setup"}]
    c2_name = str(competitor_2_name or "").strip()
    c2_price = max(0.0, float(competitor_2_price or 0.0))
    c2_weak = str(competitor_2_weakness or "").strip()
    if c2_name:
        competitors.append({"name": c2_name, "price_monthly": round(c2_price, 2), "weakness": c2_weak or "Generic workflow"})

    comp_prices = [c["price_monthly"] for c in competitors if c["price_monthly"] > 0]
    avg_comp = round(sum(comp_prices) / len(comp_prices), 2) if comp_prices else 0.0
    monthly_adv = round(max(0.0, avg_comp - your_price), 2)
    annual_adv = round(monthly_adv * 12.0, 2)
    adv_pct = round((monthly_adv / avg_comp) * 100.0, 1) if avg_comp > 0 else 0.0

    # Differentiation score (0-100)
    score = 35
    gaps: list[str] = []

    if adv_pct >= 50:
        score += 30
        gaps.append(
            f"PRICE DISRUPTION — {_fmt_price(your_price, norm_cur)}/mo undercuts competitor average "
            f"({_fmt_price(avg_comp, norm_cur)}/mo) by {adv_pct:.1f}% ({_fmt_price(annual_adv, norm_cur)}/yr saved)."
        )
    elif adv_pct >= 20:
        score += 22
        gaps.append(
            f"CLEAR VALUE EDGE — Save buyers {_fmt_price(monthly_adv, norm_cur)}/mo ({adv_pct:.1f}%) versus incumbent options."
        )
    elif your_price <= avg_comp and avg_comp > 0:
        score += 14
        gaps.append("COMPETITIVE PRICING — Lead with speed, safety guardrails, and zero lock-in rather than discounting.")
    else:
        score += 10
        gaps.append("PREMIUM POSITIONING — Anchor on superior ROI, dedicated guardrails, and measurable time saved.")

    if len(clean_usp) >= 18:
        score += 20
        gaps.append(f"OWNABLE USP — Highlight '{clean_usp}' directly inside your landing page H1 and Ad Headline 2.")
    else:
        score += 8
        gaps.append("SHARPEN USP — Add one specific, measurable outcome or guarantee (e.g., 'Hard Spend Caps' or 'Launch in 60s').")

    weaknesses_count = sum(1 for c in competitors if len(c["weakness"]) >= 10)
    score += 15 if weaknesses_count >= 2 else (11 if weaknesses_count == 1 else 5)
    for c in competitors:
        if c["weakness"]:
            gaps.append(f"EXPLOIT GAP VS {c['name'].upper()} — Contrast directly against '{c['weakness']}' without using trademarked names in ad copy.")

    score = max(0, min(100, score))
    grade = "A" if score >= 85 else ("B" if score >= 72 else ("C" if score >= 58 else ("D" if score >= 42 else "F")))

    # Policy-safe Google Search RSA angles (<=30 / <=90 chars, zero competitor trademark stuffing!)
    price_tag = "Start Free" if your_price == 0 else f"From {_fmt_price(your_price, norm_cur)}/mo"
    h1 = _trim_limit(f"{clean_brand} - {price_tag}", 30)
    h2 = _trim_limit(clean_usp if clean_usp else clean_offer, 30)
    h3 = _trim_limit(f"Save {int(round(adv_pct))}% vs Agency Retainers" if adv_pct >= 25 else f"Switch to {clean_brand} Today", 30)

    d1 = _trim_limit(f"{clean_offer}. {clean_usp or 'Built with strict spend guardrails & transparent pricing.'}", 90)
    d2 = _trim_limit(
        f"Cut overhead by {_fmt_price(monthly_adv, norm_cur)}/mo vs legacy tools. Start in 60 seconds with zero lock-in."
        if monthly_adv > 0
        else f"Upgrade from slow legacy tools. Launch {clean_brand} in 60 seconds with transparent pricing.",
        90,
    )

    report = {
        "brand_name": clean_brand,
        "your_offer": clean_offer,
        "your_usp": clean_usp,
        "currency": norm_cur,
        "your_price_monthly": round(your_price, 2),
        "avg_competitor_price": avg_comp,
        "monthly_price_advantage": monthly_adv,
        "annual_price_advantage": annual_adv,
        "price_advantage_pct": adv_pct,
        "differentiation_score": score,
        "grade": grade,
        "competitors": competitors,
        "rsa_headline_angles": [h1, h2, h3],
        "rsa_description_angles": [d1, d2],
        "positioning_gaps": gaps,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
    report["positioning_brief_html"] = build_positioning_brief_html(report)

    log_activity(
        "COMPETITOR_MATRIX_AUDITED",
        {
            "workspace_id": workspace_id or "default",
            "brand_name": clean_brand,
            "differentiation_score": score,
            "price_advantage_pct": adv_pct,
        },
        status="COMPLETED",
    )
    return report
