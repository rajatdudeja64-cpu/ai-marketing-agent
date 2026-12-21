"""Zero-cost deterministic GA4 UTM Campaign Link Builder & Google Ads ValueTrack Generator.

Generates clean, GA4-compliant UTM URLs across Google Ads, Instagram, LinkedIn,
Dev.to, and Email while preserving existing query parameters and #anchors, plus
Google Ads ValueTrack tracking templates and formula-safe CSV exports.
"""

from __future__ import annotations

import csv
import io
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from safety.guardrails import log_activity

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: object) -> str:
    txt = str(value if value is not None else "").strip()
    if txt and txt[0] in _FORMULA_PREFIXES:
        txt = f"'{txt}"
    return txt


def sanitize_utm_slug(value: str, fallback: str = "campaign") -> str:
    """Normalize a UTM parameter value to clean lowercase GA4 snake_case."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return (cleaned or fallback)[:64]


def build_utm_url(
    base_url: str,
    source: str,
    medium: str,
    campaign: str,
    content: str = "",
    term: str = "",
) -> str:
    """Append clean GA4 UTM params to base_url while preserving existing query args & #fragment."""
    raw = str(base_url or "").strip()
    if not raw or not (raw.lower().startswith("https://") or raw.lower().startswith("http://")):
        raise ValueError("Base landing URL must begin with https:// or http://.")

    parts = urlsplit(raw)
    if not parts.netloc:
        raise ValueError("Base landing URL must include a valid domain.")

    existing = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    utm_pairs = [
        ("utm_source", sanitize_utm_slug(source, "direct")),
        ("utm_medium", sanitize_utm_slug(medium, "referral")),
        ("utm_campaign", sanitize_utm_slug(campaign, "launch")),
    ]
    if str(content or "").strip():
        utm_pairs.append(("utm_content", sanitize_utm_slug(content, "v1")))
    if str(term or "").strip():
        utm_pairs.append(("utm_term", sanitize_utm_slug(term, "kw")))

    merged_query = urlencode(existing + utm_pairs)
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", merged_query, parts.fragment))


def build_utm_tracking_csv(channel_links: list[dict], campaign_slug: str) -> str:
    """Export multi-channel GA4 UTM links as a formula-safe tracking spreadsheet CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Channel", "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "Tagged URL"])
    for row in channel_links or []:
        writer.writerow(
            [
                _safe_csv_cell(row.get("channel", "")),
                _safe_csv_cell(row.get("utm_source", "")),
                _safe_csv_cell(row.get("utm_medium", "")),
                _safe_csv_cell(campaign_slug),
                _safe_csv_cell(row.get("utm_content", "")),
                _safe_csv_cell(row.get("utm_term", "")),
                _safe_csv_cell(row.get("url", "")),
            ]
        )
    return buf.getvalue()


def build_multi_channel_utm_kit(
    base_url: str,
    campaign_name: str = "q1_launch",
    content_label: str = "",
    keyword_term: str = "",
    workspace_id: str | None = None,
) -> dict:
    """Generate a full 6-channel GA4 UTM kit + Google Ads ValueTrack template + CSV."""
    raw = str(base_url or "").strip()
    if not raw or not (raw.lower().startswith("https://") or raw.lower().startswith("http://")):
        raise ValueError("Base landing URL must begin with https:// or http://.")

    camp_slug = sanitize_utm_slug(campaign_name, "launch_campaign")
    content_slug = sanitize_utm_slug(content_label, "") if str(content_label or "").strip() else ""
    term_slug = sanitize_utm_slug(keyword_term, "") if str(keyword_term or "").strip() else ""
    https_ok = raw.lower().startswith("https://")

    channel_specs = [
        ("Google Search Ads", "google", "cpc", content_slug or "rsa_v1", term_slug),
        ("Instagram Bio Link", "instagram", "social_bio", content_slug or "profile_bio", ""),
        ("Instagram Reel / Story", "instagram", "social_reel", content_slug or "reel_cta", ""),
        ("LinkedIn PDF Carousel", "linkedin", "social_organic", content_slug or "pdf_carousel", ""),
        ("Dev.to / Community Post", "devto", "referral", content_slug or "article_link", ""),
        ("Email / Early-Bird Waitlist", "newsletter", "email", content_slug or "launch_email", ""),
    ]

    channel_links = []
    for label, src, med, cont, trm in channel_specs:
        tagged = build_utm_url(
            base_url=raw,
            source=src,
            medium=med,
            campaign=camp_slug,
            content=cont,
            term=trm,
        )
        channel_links.append(
            {
                "channel": label,
                "utm_source": src,
                "utm_medium": med,
                "utm_campaign": camp_slug,
                "utm_content": cont,
                "utm_term": trm,
                "url": tagged,
            }
        )

    final_url_suffix = f"utm_source=google&utm_medium=cpc&utm_campaign={camp_slug}&utm_term={{keyword}}&utm_content={{creative}}"
    valuetrack_template = f"{{lpurl}}?{final_url_suffix}"
    tracking_csv = build_utm_tracking_csv(channel_links, camp_slug)

    warnings: list[str] = []
    if not https_ok:
        warnings.append("URL WARNING — Switch your landing page URL to https:// before pasting into Google Ads or Instagram.")

    log_activity(
        "UTM_KIT_GENERATED",
        {
            "workspace_id": workspace_id or "default",
            "campaign_slug": camp_slug,
            "channel_count": len(channel_links),
            "https_ok": https_ok,
        },
        status="COMPLETED",
    )

    return {
        "base_url": raw,
        "campaign_slug": camp_slug,
        "https_ok": https_ok,
        "warnings": warnings,
        "google_ads_valuetrack_template": valuetrack_template,
        "google_ads_final_url_suffix": final_url_suffix,
        "channel_links": channel_links,
        "tracking_csv": tracking_csv,
    }
