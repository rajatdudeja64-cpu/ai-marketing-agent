"""Google Ads Landing Page Message-Match & Quality Score Auditor (Stage 5.22).

Zero-cost, deterministic post-click readiness check that scores HTTPS trust,
keyword-to-H1 message match, above-the-fold CTA clarity, trust signals, and form friction.
"""

import re

from safety.guardrails import log_activity, validate_landing_url

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into",
    "is", "it", "of", "on", "or", "our", "that", "the", "this", "to", "with", "your", "you",
}

_STRONG_CTA_WORDS = (
    "start", "book", "get", "claim", "try", "schedule", "free", "audit",
    "quote", "demo", "buy", "order", "download", "launch", "calculate", "scan",
)

_WEAK_CTA_PHRASES = (
    "submit", "click here", "learn more", "read more", "send", "ok", "go", "continue",
)

_TRUST_CUES = (
    "%", "guarantee", "guaranteed", "review", "reviews", "rated", "clients", "customers",
    "founders", "certified", "verified", "cancel", "no credit card", "paused", "cap",
    "caps", "encrypted", "refund", "trusted", "100%", "case study", "testimonial",
)


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", str(text or "").lower())
    return {w for w in words if len(w) > 1 and w not in _STOP_WORDS}


def audit_landing_page_readiness(
    landing_url: str,
    target_keyword: str,
    ad_headline: str,
    page_h1: str,
    page_cta: str = "",
    page_copy: str = "",
    form_fields_count: int = 3,
    has_social_proof: bool = True,
    workspace_id: str | None = None,
) -> dict:
    """Audit landing page alignment against a Google Search Ad and return a 0-100 score."""
    ok_url, url_or_err = validate_landing_url(landing_url)
    if not ok_url:
        raise ValueError(url_or_err)

    keyword = str(target_keyword or "").strip()
    headline = str(ad_headline or "").strip()
    h1 = str(page_h1 or "").strip()
    cta = str(page_cta or "").strip()
    copy_text = str(page_copy or "").strip()
    fields_count = int(form_fields_count)

    if not keyword:
        raise ValueError("Target keyword is required for message-match auditing.")
    if not headline:
        raise ValueError("Primary Google Ad headline is required.")
    if not h1:
        raise ValueError("Landing page H1 headline is required.")
    if fields_count < 0 or fields_count > 30:
        raise ValueError("Form fields count must be between 0 and 30.")

    score = 0
    checks: list[dict] = []
    fix_checklist: list[str] = []

    # 1. Protocol & HTTPS Trust (15 pts)
    if url_or_err.lower().startswith("https://"):
        score += 15
        checks.append({"check": "HTTPS Security", "status": "PASS", "points": "15/15", "detail": "Landing URL uses HTTPS."})
    else:
        score += 3
        checks.append({
            "check": "HTTPS Security",
            "status": "FAIL",
            "points": "3/15",
            "detail": "Landing URL uses HTTP instead of HTTPS, hurting Google Ads trust and Quality Score.",
        })
        fix_checklist.append("Switch your landing page URL to HTTPS with a valid SSL certificate before launching ads.")

    # 2. Keyword & Ad-to-H1 Message Match (30 pts)
    kw_tokens = _tokenize(keyword)
    ad_tokens = _tokenize(headline)
    h1_tokens = _tokenize(h1)
    page_all_tokens = h1_tokens | _tokenize(copy_text)

    kw_match_ratio = (len(kw_tokens & page_all_tokens) / len(kw_tokens)) if kw_tokens else 1.0
    h1_overlap_tokens = (kw_tokens | ad_tokens) & h1_tokens
    h1_union_target = kw_tokens | ad_tokens
    h1_match_ratio = (len(h1_overlap_tokens) / len(h1_union_target)) if h1_union_target else 1.0
    missing_kw_terms = sorted(kw_tokens - page_all_tokens)

    msg_pts = int(round(kw_match_ratio * 18 + h1_match_ratio * 12))
    score += msg_pts
    if msg_pts >= 22:
        checks.append({
            "check": "Keyword-to-H1 Message Match",
            "status": "PASS",
            "points": f"{msg_pts}/30",
            "detail": "Strong overlap between your Google Ad keyword/headline and landing page H1.",
        })
    elif msg_pts >= 12:
        checks.append({
            "check": "Keyword-to-H1 Message Match",
            "status": "WARN",
            "points": f"{msg_pts}/30",
            "detail": "Partial match; mirror the exact buyer keyword more directly in your page H1.",
        })
        if missing_kw_terms:
            fix_checklist.append(f"Include missing keyword terms directly in your landing page H1: {', '.join(missing_kw_terms[:5])}.")
        else:
            fix_checklist.append(f"Mirror your Google Ad headline ('{headline}') more closely in the landing page H1.")
    else:
        checks.append({
            "check": "Keyword-to-H1 Message Match",
            "status": "FAIL",
            "points": f"{msg_pts}/30",
            "detail": "Low message match between your ad promise and landing page headline (high bounce risk).",
        })
        fix_checklist.append(
            f"Rewrite your landing page H1 to directly echo '{keyword}' and '{headline}' so visitors know they are in the right place."
        )

    # 3. Above-the-Fold CTA Clarity (20 pts)
    cta_low = cta.lower()
    if not cta:
        cta_pts = 0
        checks.append({"check": "Above-the-Fold CTA", "status": "FAIL", "points": "0/20", "detail": "No primary CTA button text specified."})
        fix_checklist.append("Add a clear, benefit-led primary CTA above the fold (e.g., 'Start Free Workspace' or 'Get Free Audit').")
    elif any(w in cta_low for w in _STRONG_CTA_WORDS) and len(cta) <= 40:
        cta_pts = 20
        checks.append({"check": "Above-the-Fold CTA", "status": "PASS", "points": "20/20", "detail": f"Action-oriented CTA detected ('{cta}')."})
    elif any(weak in cta_low for weak in _WEAK_CTA_PHRASES):
        cta_pts = 8
        checks.append({"check": "Above-the-Fold CTA", "status": "WARN", "points": "8/20", "detail": f"Generic CTA ('{cta}') converts poorly on paid traffic."})
        fix_checklist.append(f"Replace generic CTA '{cta}' with a specific outcome button (e.g., 'Start Free Trial' or 'Book 15-Min Demo').")
    else:
        cta_pts = 14
        checks.append({"check": "Above-the-Fold CTA", "status": "WARN", "points": "14/20", "detail": f"CTA ('{cta}') could start with a stronger action verb."})
        fix_checklist.append("Lead your button text with a direct verb + value (e.g., 'Get', 'Start', 'Book', or 'Claim').")
    score += cta_pts

    # 4. Trust & Social Proof Signals (15 pts)
    combined_lower = f"{h1} {cta} {copy_text}".lower()
    found_trust = [cue for cue in _TRUST_CUES if cue in combined_lower]
    if has_social_proof and found_trust:
        trust_pts = 15
        checks.append({
            "check": "Trust & Social Proof",
            "status": "PASS",
            "points": "15/15",
            "detail": f"Social proof enabled plus concrete trust cues ({', '.join(found_trust[:4])}).",
        })
    elif has_social_proof or found_trust:
        trust_pts = 10
        checks.append({
            "check": "Trust & Social Proof",
            "status": "WARN",
            "points": "10/15",
            "detail": "Add specific numbers, customer testimonials, or a risk-reversal guarantee right below the hero.",
        })
        fix_checklist.append("Add a concrete trust bar (reviews, client count, 'No credit card required', or clear refund policy) above the fold.")
    else:
        trust_pts = 2
        checks.append({
            "check": "Trust & Social Proof",
            "status": "FAIL",
            "points": "2/15",
            "detail": "Missing social proof and trust signals; cold Google Ads clicks will hesitate.",
        })
        fix_checklist.append("Add at least 2 testimonials, a rating badge, or a clear risk-free guarantee near your primary CTA.")
    score += trust_pts

    # 5. Form Friction Check (10 pts)
    if fields_count <= 4:
        form_pts = 10
        checks.append({
            "check": "Form Friction",
            "status": "PASS",
            "points": "10/10",
            "detail": f"Low-friction conversion flow ({fields_count} form fields).",
        })
    elif fields_count <= 7:
        form_pts = 6
        checks.append({
            "check": "Form Friction",
            "status": "WARN",
            "points": "6/10",
            "detail": f"{fields_count} form fields may drop mobile conversion rate.",
        })
        fix_checklist.append(f"Trim your lead form from {fields_count} fields down to 3-4 essentials (Name, Email, Website/Goal).")
    else:
        form_pts = 2
        checks.append({
            "check": "Form Friction",
            "status": "FAIL",
            "points": "2/10",
            "detail": f"{fields_count} form fields creates heavy friction for cold paid-search clicks.",
        })
        fix_checklist.append(f"Cut your form from {fields_count} fields to <=4 fields (or split into a 2-step micro-commitment).")
    score += form_pts

    # 6. Headline Scannability & Supporting Offer Copy (10 pts)
    copy_pts = 0
    if len(h1) <= 85:
        copy_pts += 5
    else:
        fix_checklist.append("Shorten your landing page H1 to <=85 characters so it stays scannable on mobile screens.")
    if len(copy_text) >= 30:
        copy_pts += 5
    else:
        fix_checklist.append("Add a crisp 1-2 sentence subheadline explaining who the offer is for and what happens next.")
    score += copy_pts
    checks.append({
        "check": "Offer Clarity & Scannability",
        "status": "PASS" if copy_pts == 10 else "WARN",
        "points": f"{copy_pts}/10",
        "detail": f"H1 length: {len(h1)} chars · Supporting copy: {len(copy_text)} chars.",
    })

    score = max(0, min(100, int(score)))
    if score >= 80:
        grade = "STRONG"
        qs_band = "8–10 / 10 (High Quality Score Potential)"
    elif score >= 55:
        grade = "NEEDS_WORK"
        qs_band = "5–7 / 10 (Average — Fix Flags to Lower CPC)"
    else:
        grade = "HIGH_FRICTION"
        qs_band = "1–4 / 10 (High CPC Risk — Fix Before Spending)"

    if not fix_checklist:
        fix_checklist.append("Page alignment is strong. Launch campaign PAUSED and A/B test two headline angles after 100 clicks.")

    report = {
        "landing_url": url_or_err,
        "target_keyword": keyword,
        "ad_headline": headline,
        "page_h1": h1,
        "readiness_score": score,
        "grade": grade,
        "estimated_qs_band": qs_band,
        "keyword_match_pct": round(kw_match_ratio * 100.0, 1),
        "missing_keyword_terms": missing_kw_terms,
        "checks": checks,
        "fix_checklist": fix_checklist,
    }

    details = {
        "landing_url": url_or_err,
        "readiness_score": score,
        "grade": grade,
    }
    if workspace_id:
        details["workspace_id"] = workspace_id
    log_activity("LANDING_PAGE_AUDIT", details, status="COMPLETED")
    return report
