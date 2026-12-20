"""Zero-cost deterministic Google Ads Responsive Search Ad (RSA) Copy & Policy Auditor.

Validates character limits (<=30 char headlines, <=90 char descriptions, <=15 char paths),
HTTPS Final URLs, and common Google Ads disapproval triggers before uploading a PAUSED CSV.
"""

from __future__ import annotations

import csv
import io
from urllib.parse import urlparse

from safety.guardrails import log_activity

RSA_POLICY_RISK_PHRASES = (
    "#1",
    "number 1",
    "best in the world",
    "100% guaranteed",
    "guaranteed results",
    "click here",
    "miracle",
    "get rich quick",
    "free money",
)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_val(val: str) -> str:
    txt = str(val or "").strip()
    if txt and txt[0] in _FORMULA_PREFIXES:
        txt = f"'{txt}"
    return txt


def _extract_domain(url_raw: str) -> str:
    raw = str(url_raw or "").strip()
    if not raw:
        return "yourdomain.com"
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parsed = urlparse(candidate)
        return parsed.netloc or "yourdomain.com"
    except Exception:
        return "yourdomain.com"


def build_rsa_paused_editor_csv(
    final_url: str,
    headlines: list[str],
    descriptions: list[str],
    path1: str = "",
    path2: str = "",
    campaign_name: str = "StrataMark RSA Preview Campaign",
    ad_group: str = "High-Intent Search",
) -> str:
    """Build a formula-safe, always-PAUSED Google Ads Editor CSV for one RSA."""
    hs = [str(h or "").strip()[:30] for h in (headlines or [])[:3]]
    while len(hs) < 3:
        hs.append("")
    ds = [str(d or "").strip()[:90] for d in (descriptions or [])[:2]]
    while len(ds) < 2:
        ds.append("")

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "Campaign",
            "Campaign Status",
            "Ad Group",
            "Ad Type",
            "Ad Status",
            "Final URL",
            "Path 1",
            "Path 2",
            "Headline 1",
            "Headline 2",
            "Headline 3",
            "Description 1",
            "Description 2",
        ]
    )
    writer.writerow(
        [
            _safe_csv_val(campaign_name),
            "Paused",
            _safe_csv_val(ad_group),
            "Responsive search ad",
            "Paused",
            _safe_csv_val(final_url),
            _safe_csv_val(str(path1 or "")[:15]),
            _safe_csv_val(str(path2 or "")[:15]),
            _safe_csv_val(hs[0]),
            _safe_csv_val(hs[1]),
            _safe_csv_val(hs[2]),
            _safe_csv_val(ds[0]),
            _safe_csv_val(ds[1]),
        ]
    )
    return buf.getvalue()


def audit_google_rsa_copy(
    final_url: str,
    headlines: list[str],
    descriptions: list[str],
    path1: str = "",
    path2: str = "",
    workspace_id: str | None = None,
) -> dict:
    """Audit a Google Search RSA for strict character limits & ad policy compliance."""
    url = str(final_url or "").strip()
    p1 = str(path1 or "").strip()
    p2 = str(path2 or "").strip()
    hs = [str(h or "").strip() for h in (headlines or [])][:3]
    while len(hs) < 3:
        hs.append("")
    ds = [str(d or "").strip() for d in (descriptions or [])][:2]
    while len(ds) < 2:
        ds.append("")

    score = 100
    char_errors = 0
    policy_warnings = 0
    checks: list[dict] = []
    fixes: list[str] = []

    if url.lower().startswith("https://"):
        checks.append({"Check": "HTTPS Final URL", "Status": "PASS", "Detail": url})
    else:
        score -= 15
        policy_warnings += 1
        checks.append({"Check": "HTTPS Final URL", "Status": "FAIL", "Detail": "Must begin with https://"})
        fixes.append("URL POLICY — Use a valid https:// Final URL before launching Google Ads.")

    for idx, h in enumerate(hs, start=1):
        label = f"Headline {idx} (<=30)"
        if not h:
            score -= 12
            char_errors += 1
            checks.append({"Check": label, "Status": "FAIL", "Detail": "Missing"})
            fixes.append(f"HEADLINE {idx} MISSING — Provide all 3 headlines for optimal Ad Strength.")
            continue

        row_issues = []
        if len(h) > 30:
            score -= 18
            char_errors += 1
            row_issues.append(f"{len(h)}/30 chars")
            fixes.append(f"HEADLINE {idx} TOO LONG ({len(h)}/30 chars) — Google Ads strictly rejects headlines over 30 chars.")
        if "!" in h:
            score -= 12
            policy_warnings += 1
            row_issues.append("contains '!'")
            fixes.append(f"HEADLINE {idx} POLICY — Remove exclamation marks ('!') from headlines.")
        letters = "".join(ch for ch in h if ch.isalpha())
        if len(letters) >= 6 and letters == letters.upper():
            score -= 10
            policy_warnings += 1
            row_issues.append("ALL CAPS")
            fixes.append(f"HEADLINE {idx} CAPS — Avoid ALL CAPS shouting in Google Search headlines.")

        checks.append(
            {
                "Check": label,
                "Status": "FAIL" if row_issues else "PASS",
                "Detail": ", ".join(row_issues) if row_issues else f"{len(h)}/30 chars OK",
            }
        )

    for idx, d in enumerate(ds, start=1):
        label = f"Description {idx} (<=90)"
        if not d:
            score -= 10
            char_errors += 1
            checks.append({"Check": label, "Status": "FAIL", "Detail": "Missing"})
            fixes.append(f"DESCRIPTION {idx} MISSING — Provide at least 2 descriptions (<=90 chars).")
            continue

        row_issues = []
        if len(d) > 90:
            score -= 18
            char_errors += 1
            row_issues.append(f"{len(d)}/90 chars")
            fixes.append(f"DESCRIPTION {idx} TOO LONG ({len(d)}/90 chars) — Trim to 90 characters or fewer.")
        if "!!" in d:
            score -= 10
            policy_warnings += 1
            row_issues.append("repeated '!!'")
            fixes.append(f"DESCRIPTION {idx} POLICY — Remove repeated exclamation marks ('!!').")

        checks.append(
            {
                "Check": label,
                "Status": "FAIL" if row_issues else "PASS",
                "Detail": ", ".join(row_issues) if row_issues else f"{len(d)}/90 chars OK",
            }
        )

    if len(p1) > 15 or len(p2) > 15:
        score -= 10
        char_errors += 1
        checks.append({"Check": "Display Paths (<=15)", "Status": "FAIL", "Detail": f"{len(p1)}/15, {len(p2)}/15"})
        fixes.append("DISPLAY PATH TOO LONG — Each display URL path must be <= 15 characters.")
    else:
        checks.append({"Check": "Display Paths (<=15)", "Status": "PASS", "Detail": f"{len(p1)}/15, {len(p2)}/15"})

    combined = " ".join(hs + ds).lower()
    hit = next((phrase for phrase in RSA_POLICY_RISK_PHRASES if phrase in combined), None)
    if hit:
        score -= 14
        policy_warnings += 1
        checks.append({"Check": "Policy Risk Phrases", "Status": "WARN", "Detail": f"Flagged '{hit}'"})
        fixes.append(f"POLICY RISK — Phrase '{hit}' often triggers Google Ads disapproval unless substantiated on-page.")
    else:
        checks.append({"Check": "Policy Risk Phrases", "Status": "PASS", "Detail": "0 restricted phrases"})

    score = max(0, min(100, score))
    if score >= 85 and char_errors == 0:
        grade = "LAUNCH_READY"
    elif char_errors > 0:
        grade = "FIX_LIMITS"
    else:
        grade = "REVIEW_POLICY"

    domain = _extract_domain(url)
    display_path = " › ".join(part for part in (domain, p1, p2) if part)
    paused_csv = build_rsa_paused_editor_csv(
        final_url=url,
        headlines=hs,
        descriptions=ds,
        path1=p1,
        path2=p2,
    )

    log_activity(
        "RSA_COPY_AUDIT_COMPLETED",
        {
            "workspace_id": workspace_id or "default",
            "readiness_score": score,
            "grade": grade,
            "char_error_count": char_errors,
            "policy_warning_count": policy_warnings,
        },
        status="COMPLETED",
    )

    return {
        "readiness_score": score,
        "grade": grade,
        "char_error_count": char_errors,
        "policy_warning_count": policy_warnings,
        "display_path": display_path,
        "headline_preview": " | ".join(h for h in hs if h) or "Enter your headlines",
        "description_preview": " ".join(d for d in ds if d) or "Enter your descriptions",
        "checks": checks,
        "fix_checklist": fixes,
        "paused_editor_csv": paused_csv,
    }
