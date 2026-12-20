"""Zero-cost deterministic Google Ads Keyword Match-Type Wrapper & Duplicate Cleaner.

Cleans messy keyword lists, strips existing brackets/quotes, removes duplicates,
flags 1-word broad terms, optionally splits non-buyer waste triggers into negative
keywords, and builds a formula-safe PAUSED Google Ads Editor CSV.
"""

from __future__ import annotations

import csv
import io
import re

from safety.guardrails import log_activity

NON_BUYER_TRIGGERS = (
    "free",
    "jobs",
    "job",
    "salary",
    "internship",
    "career",
    "tutorial",
    "course",
    "pdf",
    "cheap",
    "diy",
    "reddit",
    "youtube",
    "login",
    "definition",
)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: str) -> str:
    txt = str(value or "").strip()
    if txt and txt[0] in _FORMULA_PREFIXES:
        txt = f"'{txt}"
    return txt


def _normalize_keyword(raw: str) -> str:
    cleaned = str(raw or "").strip().lower()
    # Strip surrounding Google Ads match wrappers ([...], "...", leading -)
    cleaned = cleaned.lstrip("-").strip()
    if (cleaned.startswith("[") and cleaned.endswith("]")) or (cleaned.startswith('"') and cleaned.endswith('"')):
        cleaned = cleaned[1:-1].strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def build_keyword_cleaner_paused_csv(
    campaign_name: str,
    ad_group: str,
    clean_terms: list[str],
    negative_terms: list[str],
    include_exact: bool = True,
    include_phrase: bool = True,
) -> str:
    """Export clean Exact, Phrase, and Campaign Negative keywords in PAUSED state."""
    camp = str(campaign_name or "High-Intent Search Campaign").strip() or "High-Intent Search Campaign"
    ag = str(ad_group or "Core Buyer Terms").strip() or "Core Buyer Terms"

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Campaign", "Campaign Status", "Ad Group", "Keyword", "Criterion Type", "Status"])

    for term in clean_terms:
        if include_exact:
            writer.writerow([_safe_csv_cell(camp), "Paused", _safe_csv_cell(ag), _safe_csv_cell(term), "Exact", "Paused"])
        if include_phrase:
            writer.writerow([_safe_csv_cell(camp), "Paused", _safe_csv_cell(ag), _safe_csv_cell(term), "Phrase", "Paused"])

    for neg in negative_terms:
        writer.writerow([_safe_csv_cell(camp), "Paused", "", _safe_csv_cell(neg), "Campaign Negative Phrase", "Enabled"])

    return buf.getvalue()


def clean_and_wrap_google_keywords(
    raw_keywords: str | list[str],
    campaign_name: str = "High-Intent Search Campaign",
    ad_group: str = "Core Buyer Terms",
    include_exact: bool = True,
    include_phrase: bool = True,
    auto_split_negatives: bool = True,
    workspace_id: str | None = None,
) -> dict:
    """Clean, deduplicate, wrap match types, and isolate non-buyer negative keywords."""
    if isinstance(raw_keywords, str):
        pieces = re.split(r"[\n,]+", raw_keywords)
    else:
        pieces = [str(p) for p in (raw_keywords or [])]

    seen: set[str] = set()
    duplicates_removed = 0
    clean_terms: list[str] = []
    negative_terms: list[str] = []
    broad_warnings: list[str] = []

    for piece in pieces:
        norm = _normalize_keyword(piece)
        if not norm:
            continue
        if norm in seen:
            duplicates_removed += 1
            continue
        seen.add(norm)

        words = norm.split(" ")
        has_non_buyer = any(trig in words or (len(trig) >= 4 and trig in norm) for trig in NON_BUYER_TRIGGERS)
        if auto_split_negatives and has_non_buyer:
            negative_terms.append(norm)
            continue

        clean_terms.append(norm)
        if len(words) == 1:
            broad_warnings.append(norm)

    exact_wrapped = [f"[{t}]" for t in clean_terms] if include_exact else []
    phrase_wrapped = [f'"{t}"' for t in clean_terms] if include_phrase else []
    negative_wrapped = [f'-"{n}"' for n in negative_terms]

    paused_csv = build_keyword_cleaner_paused_csv(
        campaign_name=campaign_name,
        ad_group=ad_group,
        clean_terms=clean_terms,
        negative_terms=negative_terms,
        include_exact=include_exact,
        include_phrase=include_phrase,
    )

    log_activity(
        "KEYWORD_CLEANER_COMPLETED",
        {
            "workspace_id": workspace_id or "default",
            "clean_count": len(clean_terms),
            "duplicates_removed": duplicates_removed,
            "negatives_split": len(negative_terms),
            "broad_warnings": len(broad_warnings),
        },
        status="COMPLETED",
    )

    return {
        "clean_terms": clean_terms,
        "exact_wrapped": exact_wrapped,
        "phrase_wrapped": phrase_wrapped,
        "negative_terms": negative_terms,
        "negative_wrapped": negative_wrapped,
        "broad_warnings": broad_warnings,
        "duplicates_removed": duplicates_removed,
        "clean_count": len(clean_terms),
        "negatives_count": len(negative_terms),
        "paused_editor_csv": paused_csv,
    }
