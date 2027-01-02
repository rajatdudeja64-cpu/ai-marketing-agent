"""Zero-dependency OpenAPI 3.0.3 spec & Interactive HTML API Explorer for StrataMark AI."""

from __future__ import annotations

API_VERSION = "5.94"


def build_openapi_spec(version: str = API_VERSION) -> dict:
    """Return a clean OpenAPI 3.0.3 specification describing StrataMark AI endpoints."""
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "StrataMark AI REST API",
            "version": version,
            "description": (
                "Multi-tenant B2B Autonomous AI Marketing Manager REST API (Google Ads + Instagram). "
                "Enforces hard daily/monthly spend caps, PAUSED Google Ads launches, DRAFT Instagram approvals, "
                "Fernet-encrypted vaults, and zero-cost deterministic Google Ads diagnostic endpoints."
            ),
            "contact": {
                "name": "StrataMark AI",
                "url": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/",
            },
        },
        "servers": [
            {"url": "https://stratamark-ai-api.onrender.com", "description": "Production API (Render)"},
            {"url": "http://127.0.0.1:8000", "description": "Local Development"},
        ],
        "components": {
            "securitySchemes": {
                "ApiKeyAuth": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-API-Key",
                }
            }
        },
        "paths": {
            "/health": {
                "get": {
                    "tags": ["System"],
                    "summary": "Live health, storage persistence, and Sentry AI telemetry status",
                    "responses": {"200": {"description": "Service operational telemetry JSON"}},
                }
            },
            "/readiness/launch-checklist": {
                "get": {
                    "tags": ["System"],
                    "summary": "Public secret-free guardrail & Product Hunt launch readiness self-check",
                    "responses": {"200": {"description": "100/100 launch readiness checklist JSON"}},
                }
            },
            "/metrics/public-summary": {
                "get": {
                    "tags": ["System"],
                    "summary": "Public secret-free platform capabilities & milestone telemetry (80 OpenAPI routes milestone, 34 SEO pages, 680 CI tests, $0/mo infra)",
                    "responses": {"200": {"description": "Public platform metrics and guardrail summary JSON"}},
                }
            },
            "/sandbox/simulate": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login interactive guardrail attack simulator (spend caps, Emergency Stop, SSRF, RSA & CSV formula shield)",
                    "responses": {"200": {"description": "Deterministic 6-guardrail simulation verdict JSON"}},
                }
            },
            "/tools/negative-packs": {
                "get": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public curated Google Ads negative keyword packs (6 industry packs, 120+ blockers; JSON or formula-safe ?format=csv)",
                    "responses": {"200": {"description": "Curated negative keyword pack catalog JSON or Google Ads Editor CSV"}},
                }
            },
            "/tools/utm-presets": {
                "get": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public multi-channel GA4 UTM & Google Ads ValueTrack preset URL generator (6 acquisition channels)",
                    "responses": {"200": {"description": "Tagged multi-channel UTM preset URLs JSON"}},
                }
            },
            "/tools/launch-rubric": {
                "get": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public 10-point StrataMark Pre-Launch Safety Rubric (100 points total across spend caps, PAUSED/DRAFT, SSRF & tracking)",
                    "responses": {"200": {"description": "Structured 10-point launch safety rubric JSON"}},
                }
            },
            "/tools/audit-readiness": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login deterministic Pre-Launch Campaign Safety & 30.4x Budget Pacing Grader (0-100 score, A+ to F & Markdown sign-off)",
                    "responses": {"200": {"description": "Deterministic launch readiness score, blockers & Markdown sign-off JSON"}},
                }
            },
            "/tools/before-after-scenarios": {
                "get": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public transparent Before vs. After Google Ads Spend-Leak & Retainer benchmark models across Local Clinics, B2B SaaS & D2C (USD/GBP/EUR/INR)",
                    "responses": {"200": {"description": "Multi-currency before/after spend-leak benchmark scenarios JSON"}},
                }
            },
            "/tools/guided-demo": {
                "get": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public 4-step 60-Second Interactive Safety Walkthrough specification (overspend block, PAUSED Ads, DRAFT IG & Emergency Stop)",
                    "responses": {"200": {"description": "Structured 60-second safety walkthrough JSON"}},
                }
            },
            "/tools/anomaly-check": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login deterministic Google Ads Spend Surge, CPC Spike, CTR Fatigue & CVR Crash detector with 7-day loss estimate",
                    "responses": {"200": {"description": "4-signal spend anomaly diagnosis, auto-freeze verdict & Markdown alert JSON"}},
                }
            },
            "/tools/guardrail-status-preview": {
                "get": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Live Guardrail Status Ribbon & embeddable SVG safety badge preview (?format=json|svg|html)",
                    "responses": {"200": {"description": "Live guardrail ribbon JSON, embeddable image/svg+xml badge, or printable text/html card"}},
                }
            },
            "/tools/proposal-deck": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login 10-Second Client Google Ads Proposal Deck generator (JSON, printable ?format=html, or ?format=markdown)",
                    "responses": {"200": {"description": "White-label guardrail-first client proposal deck JSON, text/html, or text/markdown"}},
                }
            },
            "/tools/quality-score-audit": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Quality Score (1-10) & CPC Savings Simulator (extra clicks at same hard cap; JSON, ?format=html, or ?format=markdown)",
                    "responses": {"200": {"description": "Deterministic Quality Score CPC savings report JSON, printable text/html, or text/markdown"}},
                }
            },
            "/tools/qbr-scorecard": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Client Quarterly Business Review (QBR) Executive Scorecard builder (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Boardroom QBR scorecard JSON, printable text/html, formula-safe text/csv, or text/markdown"}},
                }
            },
            "/tools/search-terms-miner": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Search Terms Waste Miner & Negative Keyword Harvester (bleeders, intent-poison & exact winners; ?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Search terms waste audit JSON, printable text/html, formula-safe Google Ads Editor text/csv, or text/markdown"}},
                }
            },
            "/tools/negative-conflicts": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Negative Keyword Conflict Detector (exact BROAD/PHRASE/EXACT blocking rules; ?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Negative keyword conflict audit JSON, printable text/html, conflict-free Google Ads Editor text/csv, or text/markdown"}},
                }
            },
            "/tools/bid-strategy-advisor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Bid Strategy & Conversion Readiness Advisor (Manual CPC / Max Clicks / Max Conv / tCPA / tROAS + 30.4x cap; ?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Bid strategy readiness audit JSON, printable text/html, formula-safe blueprint text/csv, or text/markdown"}},
                }
            },
            "/tools/ad-assets-grader": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Ad Extensions & Asset Coverage Grader (7 pillars, <=25-char limits, CTR lift; ?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Ad asset coverage audit JSON, printable text/html, Google Ads Editor PAUSED text/csv, or text/markdown"}},
                }
            },
            "/tools/ad-groups-grader": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Ad Group Structure & STAG Granularity Grader (catches bloated kitchen-sink groups, mixed intent, duplicates & poison; ?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Ad group STAG audit JSON, printable text/html, Google Ads Editor PAUSED STAG text/csv, or text/markdown"}},
                }
            },
            "/tools/schedule-geo-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Geo-Targeting, Dayparting (Ad Schedule) & Network Leak Auditor (catches Presence-or-Interest, Display/Partners opt-ins & 24/7 burn; ?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Geo & schedule leak audit JSON, printable text/html, PAUSED Editor schedule text/csv, or text/markdown"}},
                }
            },
            "/tools/conversion-health": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Conversion Tracking, Primary-Action Hygiene & Enhanced Conversions Health Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Conversion health audit JSON, printable text/html, PAUSED blueprint text/csv, or text/markdown"}},
                }
            },
            "/tools/pmax-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Performance Max (PMax) Brand Cannibalization & Asset Group Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "PMax brand cannibalization audit JSON, printable text/html, PAUSED guardrail text/csv, or text/markdown"}},
                }
            },
            "/tools/shopping-feed-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Shopping Feed & Merchant Center Disapproval Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Shopping feed & GMC disapproval audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/youtube-placement-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads YouTube & Demand Gen Placement Waste & Brand-Safety Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "YouTube & Demand Gen placement audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/audience-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Remarketing, Customer Match & Audience Hygiene Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Audience & Customer Match audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/offline-crm-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Offline CRM Conversion & Multi-Touch Attribution Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Offline CRM & Attribution audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/broad-match-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Public zero-login Google Ads Broad Match & Close-Variant Waste Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Broad match & close-variant audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/account-health-scorecard": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "99th OpenAPI Route: Public zero-login Google Ads Account-Wide Master Guardrail & Executive Health Scorecard (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Executive account health scorecard JSON, printable boardroom text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/auction-insights-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "101st OpenAPI Route: Public zero-login Google Ads Competitor Auction Insights & Impression Share Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Auction insights & impression share audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/device-speed-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "103rd OpenAPI Route: Public zero-login Google Ads Mobile vs. Desktop Device & Landing-Page Speed CRO Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Device & mobile speed CRO audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/local-call-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "105th OpenAPI Route: Public zero-login Google Ads Call-Only & Local Service Lead Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Local call lead audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/rsa-experiment-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "107th OpenAPI Route: Public zero-login Google Ads RSA Ad Fatigue & A/B Experiment Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "RSA fatigue & A/B experiment audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/seasonality-surge-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "109th OpenAPI Route: Public zero-login Google Ads Seasonality & Peak-Day Budget Surge Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Seasonality & peak-day surge audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/agency-command-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "111th OpenAPI Route: Public zero-login Agency Multi-Account Portfolio & Client Retention Command Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Agency portfolio command audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/instagram-funnel-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "113th OpenAPI Route: Public zero-login Instagram Reels, Hook & Bio-Link Funnel Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Instagram funnel audit JSON, printable text/html, DRAFT review text/csv, or text/markdown"}},
                }
            },
            "/tools/lead-form-cro-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "115th OpenAPI Route: Public zero-login Google Ads Lead-Form CRO & Spam-Lead Shield Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Lead-form CRO audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/brand-defense-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "117th OpenAPI Route: Public zero-login Google Ads Brand-Bidding & Competitor Trademark Defense Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Brand defense audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/display-placement-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "119th OpenAPI Route: Public zero-login Google Ads Display Network & Mobile-App Junk-Click Shield Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Display placement shield audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/ai-tokenomics-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "121st OpenAPI Route: Public zero-login AI Marketing Tokenomics & LLM-vs-Deterministic Spend-Cap ROI Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "AI tokenomics audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/auto-apply-guard-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "123rd OpenAPI Route: Public zero-login Google Ads Auto-Applied Recommendations (AAR) & Search Partners Stealth-Burn Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Auto-apply guard audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/dsa-url-guard-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "125th OpenAPI Route: Public zero-login Google Ads Dynamic Search Ads (DSA) & Auto-Targeting URL Bleed Guardrail Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "DSA URL guard audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/tracking-template-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "127th OpenAPI Route: Public zero-login Google Ads Tracking Template, Final-URL Suffix & GA4 Auto-Tagging (GCLID) Shield Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Tracking template audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/consent-mode-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "129th OpenAPI Route: Public zero-login Google Ads Consent Mode v2 & Enhanced Conversions (EEA/UK Compliance) Shield Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Consent Mode v2 audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/account-structure-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "131st OpenAPI Route: Public zero-login Google Ads Account-Structure Consolidation & Budget-Fragmentation (Hagakure) Shield Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Account-structure consolidation audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/tools/click-fraud-auditor": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "133rd OpenAPI Route: Public zero-login Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Auditor (?format=json|html|csv|markdown)",
                    "responses": {"200": {"description": "Click-fraud & IP-exclusion audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/pricing": {
                "get": {
                    "tags": ["System"],
                    "summary": "Global multi-currency SaaS plans (USD/GBP/EUR/INR) and supported billing webhooks",
                    "responses": {"200": {"description": "SaaS plans and webhook catalog"}},
                }
            },
            "/openapi.json": {
                "get": {
                    "tags": ["System"],
                    "summary": "Machine-readable OpenAPI 3.0.3 schema",
                    "responses": {"200": {"description": "OpenAPI JSON schema"}},
                }
            },
            "/docs": {
                "get": {
                    "tags": ["System"],
                    "summary": "Interactive HTML API Explorer",
                    "responses": {"200": {"description": "HTML documentation page"}},
                }
            },
            "/audit/spend-leak": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Audit Google Ads keywords for non-buyer waste & generate blocking negatives",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Efficiency score, waste estimate, and negative blockers"}},
                }
            },
            "/audit/budget-pacing": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Forecast month-end Google Ads spend, exhaustion days, and safe daily cap",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Budget pacing forecast and guardrail alerts"}},
                }
            },
            "/audit/landing-page": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Audit landing-page HTTPS, keyword-to-H1 match, CTA clarity, and Quality Score band",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Landing page readiness score and fix checklist"}},
                }
            },
            "/audit/rsa-copy": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Validate Google Search RSA <=30/<=90 limits, policy risks, and export PAUSED CSV",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "RSA readiness report and PAUSED Editor CSV"}},
                }
            },
            "/audit/keywords-clean": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Deduplicate keywords, wrap [Exact]/\"Phrase\", split negatives, and export PAUSED CSV",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Cleaned match-type lists and PAUSED Editor CSV"}},
                }
            },
            "/audit/roas-profit": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Calculate break-even ROAS, break-even CPA, max profitable CPC, and safe target CPC",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Break-even ROAS and CPC guardrail report"}},
                }
            },
            "/audit/utm-links": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Generate 6-channel GA4 UTM links, Google Ads ValueTrack template, and tracking sheet CSV",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Multi-channel GA4 UTM kit and ValueTrack template"}},
                }
            },
            "/audit/instagram-health": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Audit Instagram engagement rate, save/share virality, Reel cadence, and Bio-CTA safety",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Instagram Account Health Score and 7-day blueprint"}},
                }
            },
            "/audit/budget-split": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Allocate monthly budget across Google Ads (PAUSED) & Instagram (DRAFT) with hard daily caps",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Cross-channel budget allocation, hard daily caps, and guardrail CSV"}},
                }
            },
            "/audit/preflight": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Run 12-point Google Ads + Instagram Pre-Launch Safety Audit & generate HTML/PDF certificate",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Pre-flight compliance score, critical blockers & certificate HTML (?format=html)"}},
                }
            },
            "/audit/competitor-matrix": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Compare offer vs competitors, generate <=30/<=90 policy-safe RSA angles & printable HTML/PDF brief",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Differentiation score, RSA ad angles & positioning brief HTML (?format=html)"}},
                }
            },
            "/reports/weekly-digest": {
                "post": {
                    "tags": ["Agency Exports"],
                    "summary": "Generate boardroom-ready Weekly Client Executive Digest (HTML / Save-as-PDF)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "HTML weekly executive digest (JSON or attachment via ?format=html)"}},
                }
            },
            "/leads/capture": {
                "post": {
                    "tags": ["Growth & Waitlist"],
                    "summary": "Public early-access email & waitlist lead capture stored in persistent PostgreSQL/SQLite",
                    "responses": {"201": {"description": "Lead captured"}, "200": {"description": "Existing lead updated"}},
                }
            },
            "/leads": {
                "get": {
                    "tags": ["Growth & Waitlist"],
                    "summary": "List captured early-access website leads (admin X-API-Key protected)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Captured leads list"}},
                }
            },
            "/proposals/generate": {
                "post": {
                    "tags": ["Agency Exports"],
                    "summary": "Generate white-label printable HTML/PDF agency growth & guardrail proposal",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "HTML proposal document (JSON or attachment via ?format=html)"}},
                }
            },
            "/workflows/run": {
                "post": {
                    "tags": ["Multi-Agent Orchestrator"],
                    "summary": "Run guardrail-enforced 7-agent strategy, keyword research, and content workflow",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Multi-agent marketing plan or guardrail block details"}},
                }
            },
            "/workspaces": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "List isolated customer workspaces",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace list"}},
                },
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Create or ensure a multi-tenant customer workspace",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"201": {"description": "Created workspace record"}},
                },
            },
            "/workspaces/{workspace_id}/audit-export": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Download formula-safe workspace compliance audit log CSV",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "text/csv compliance export"}},
                }
            },
            "/workspaces/{workspace_id}/clone": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Clone workspace brand template & hard spend caps into a new isolated client workspace (zero credentials copied)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"201": {"description": "Cloned workspace record and isolated settings"}},
                }
            },
            "/workspaces/{workspace_id}/summary": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Unified secret-safe workspace executive snapshot (quota, onboarding %, encrypted channels, caps & health score)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace executive summary JSON"}},
                }
            },
            "/workspaces/{workspace_id}/audit-trail": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Secret-safe workspace compliance & guardrail posture audit trail (JSON or ?format=csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace compliance score, RBAC roles, vault status & audit events"}},
                }
            },
            "/workspaces/{workspace_id}/negatives": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "List workspace negative keyword blocklists or export Google Ads Editor CSV (?format=csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Saved negative keywords, starter packs, or text/csv export"}},
                },
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Save deduplicated negative keywords (PHRASE/EXACT/BROAD) to a workspace library",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"201": {"description": "Added count, skipped duplicates, and total library count"}},
                },
            },
            "/workspaces/{workspace_id}/negatives/{item_id}": {
                "delete": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Delete one negative keyword strictly scoped to its owning workspace",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Deletion confirmation"}},
                }
            },
            "/workspaces/{workspace_id}/alerts": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Get workspace spend-threshold & KPI guardrail alert rules (or safe defaults)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace alert rule thresholds"}},
                },
                "put": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Update workspace spend warning/critical caps, CTR floor, health floor & auto-freeze policy",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Updated alert rules"}},
                },
            },
            "/workspaces/{workspace_id}/alerts/evaluate": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Evaluate live spend & KPIs against workspace alert rules (logs CRITICAL breaches to audit trail)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "OK / WARNING / CRITICAL status, alerts & auto-freeze signal"}},
                }
            },
            "/workspaces/{workspace_id}/webhooks": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Get secret-safe outbound alert webhook config (Slack, Discord, Zapier, or generic HTTPS)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Masked webhook configuration without raw secrets"}},
                },
                "put": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Configure SSRF-validated HTTPS outbound alert webhook & Fernet-encrypted HMAC signing secret",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Persisted secret-safe webhook configuration"}},
                },
                "delete": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Delete outbound alert webhook strictly scoped to the workspace",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Deletion confirmation"}},
                },
            },
            "/workspaces/{workspace_id}/webhooks/test": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Build a dry-run HMAC-SHA256 signed webhook test payload for Slack, Discord, Zapier, or generic JSON",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Signed webhook headers, channel-formatted payload & dry-run status"}},
                }
            },
            "/workspaces/{workspace_id}/webhooks/deliveries": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "List immutable secret-safe outbound webhook delivery & signed preview receipts (JSON or ?format=csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace webhook delivery audit history JSON or text/csv export"}},
                }
            },
            "/workspaces/{workspace_id}/digest-schedule": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Get scheduled weekly client executive digest preferences & next UTC run timestamp",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace digest schedule configuration"}},
                },
                "put": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Configure weekly executive digest day, UTC hour, validated email recipients & guardrail sections",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Updated weekly digest schedule"}},
                },
            },
            "/workspaces/{workspace_id}/digest-schedule/preview": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Generate a secret-safe dry-run preview of a workspace's scheduled weekly executive digest (JSON or ?format=html)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Scheduled digest metadata, guardrail summary & boardroom HTML"}},
                }
            },
            "/workspaces/{workspace_id}/api-keys": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "List masked workspace-scoped API keys (SHA-256 hashed at rest; never returns raw tokens or hashes)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Masked workspace API keys & supported scopes"}},
                },
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Issue a new workspace-scoped API key (READ_ONLY / READ_WRITE / ADMIN); returns raw token once",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"201": {"description": "Newly minted scoped API key (one-time plaintext display)"}},
                },
            },
            "/workspaces/{workspace_id}/api-keys/{key_id}": {
                "delete": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Revoke one workspace-scoped API key strictly isolated to its owning workspace",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Revocation confirmation"}},
                }
            },
            "/workspaces/{workspace_id}/signoffs": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "List immutable human campaign sign-off receipts or download formula-safe CSV (?format=csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace sign-off ledger JSON or text/csv export"}},
                },
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Record RBAC-enforced (OWNER/EDITOR only) human approval for a PAUSED/DRAFT campaign launch",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"201": {"description": "Persisted immutable campaign sign-off receipt"}},
                },
            },
            "/workspaces/{workspace_id}/templates": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "List workspace saved campaign strategy templates (optional ?vertical= filter)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace strategy templates JSON"}},
                },
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Save a reusable campaign strategy preset (channel split %, positioning, offer, negative pack)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"201": {"description": "Created strategy template record"}},
                },
            },
            "/workspaces/{workspace_id}/templates/{template_id}": {
                "delete": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Delete one saved campaign strategy template strictly scoped to its owning workspace",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Deletion confirmation"}},
                }
            },
            "/workspaces/{workspace_id}/cap-history": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Immutable timeline of hard monthly & daily spend-cap changes (JSON or ?format=csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace spend-cap change ledger JSON or text/csv export"}},
                }
            },
            "/workspaces/portfolio/overview": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Secret-safe multi-client agency portfolio rollup across all workspaces (JSON or ?format=csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Agency portfolio totals, channels, sign-offs, caps & workspace rows"}},
                }
            },
            "/workspaces/{workspace_id}/blueprint": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Export a strictly secret-free Workspace Guardrail Blueprint JSON (caps, negatives, alerts, digest prefs, templates; ?format=json|download)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Portable secret-free Guardrail Blueprint JSON"}},
                }
            },
            "/workspaces/import-blueprint": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Create a new isolated client workspace from a secret-free Guardrail Blueprint JSON (zero credentials or recipient emails imported)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"201": {"description": "Newly created workspace & imported guardrail counts"}},
                }
            },
            "/workspaces/{workspace_id}/campaigns/export-bundle": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Export a 1-click secret-free Agency Client Handover Bundle (Blueprint, PAUSED Negatives CSV, DRAFT Calendar, Billing CSV & Compliance Summary)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Complete client handover bundle JSON or ?format=download attachment"}},
                }
            },
            "/workspaces/{workspace_id}/guardrails/verify": {
                "post": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Preflight-verify a proposed campaign against a workspace's stored hard spend caps, plan run quota, saved negative blocklist & RSA/HTTPS policy",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace-specific guardrail verification verdict JSON"}},
                }
            },
            "/workspaces/{workspace_id}/guardrail-score": {
                "get": {
                    "tags": ["Guardrail Diagnostics"],
                    "summary": "Compute live 0-100 Workspace Guardrail Hygiene Score (A+ to D), 7-pillar breakdown, SHA-256 fingerprint & hardening recommendations",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Secret-free workspace guardrail hygiene score JSON"}},
                }
            },
            "/workspaces/{workspace_id}/compliance-certificate": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Generate white-label printable Boardroom Guardrail Compliance Certificate with SHA-256 attestation seal (JSON or ?format=html)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Compliance certificate JSON or printable text/html document"}},
                }
            },
            "/workspaces/{workspace_id}/onboarding-pack": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Generate white-label Client Welcome & 30-Day Safe Kickoff Packet (checklist, score, caps & roadmap; JSON or ?format=html)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Client onboarding pack JSON or printable text/html document"}},
                }
            },
            "/agency/portfolio-summary": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Secret-free multi-workspace Agency Portfolio Rollup & Budget Pacing Command (multi-currency caps, hygiene scores & risk flags; ?format=json|html|csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Executive agency portfolio rollup JSON, printable text/html, or formula-safe text/csv"}},
                }
            },
            "/workspaces/{workspace_id}/before-after-report": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Generate a white-label secret-free Before vs. After Spend-Leak & Retainer Impact Report for one client workspace (JSON or printable ?format=html)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Personalized before/after impact report JSON or printable text/html document"}},
                }
            },
            "/workspaces/{workspace_id}/safety-brief": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Generate a white-label secret-free 1-Page Client Safety & Trust Brief (caps, score, SHA-256 seal & 4 guarantees; ?format=json|html|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "1-Page Client Safety & Trust Brief in JSON, text/html, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/anomaly-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Spend Anomaly & Auto-Freeze drill against one workspace's stored daily/monthly caps (JSON or printable ?format=html)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace spend anomaly audit JSON or printable text/html incident report"}},
                }
            },
            "/workspaces/{workspace_id}/guardrail-status": {
                "get": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Read always-visible live Workspace Guardrail Status Ribbon telemetry (caps, 30.4x ceiling, PAUSED/DRAFT, Emergency Stop & SVG badge; ?format=json|html|svg)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Secret-free live guardrail status JSON, printable text/html card, or image/svg+xml badge"}},
                }
            },
            "/workspaces/{workspace_id}/proposal-deck": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Generate a secret-free white-label 10-Second Client Proposal Deck grounded in one workspace's real caps & hygiene score (?format=json|html|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace client proposal deck JSON, printable text/html, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/quality-score-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Quality Score & CPC Savings audit grounded in one workspace's stored cap, currency & HTTPS URL (?format=json|html|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace Quality Score action plan JSON, printable text/html, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/qbr-scorecard": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Generate a secret-free white-label Boardroom QBR Executive Scorecard grounded in one workspace's real caps, runs & hygiene seal (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace QBR scorecard JSON, printable text/html, formula-safe text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/search-terms-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Search Terms Waste Miner grounded in one workspace's currency & negative keyword library (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace search terms audit JSON, printable text/html, formula-safe Google Ads Editor text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/negative-conflicts": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Negative Keyword Conflict Detector against one workspace's real saved negative library (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace negative conflict audit JSON, printable text/html, conflict-free text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/bid-strategy-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Bid Strategy & Conversion Readiness Audit grounded in one workspace's real stored spend & daily/monthly caps (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace bid strategy audit JSON, printable text/html, blueprint text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/ad-assets-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "80th OpenAPI Milestone: Run a secret-free Google Ads Ad Extensions & Asset Coverage Audit grounded in one workspace's currency & budget (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace ad assets audit JSON, printable text/html, Editor text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/ad-groups-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Ad Group Structure & STAG Granularity Audit grounded in one workspace's real currency & budget (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace ad group STAG audit JSON, printable text/html, PAUSED Editor text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/schedule-geo-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Geo-Targeting, Dayparting & Network Leak Audit grounded in one workspace's real currency & budget (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace geo & schedule audit JSON, printable text/html, PAUSED Editor text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/conversion-health-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Conversion Tracking, Primary-Action Hygiene & Enhanced Conversions Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace conversion health audit JSON, printable text/html, PAUSED blueprint text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/pmax-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "Run a secret-free Google Ads Performance Max (PMax) Brand Cannibalization Audit grounded in one workspace's real budget & saved negative library (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace PMax guardrail audit JSON, printable text/html, PAUSED blueprint text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/shopping-feed-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "90th OpenAPI Route: Run a secret-free Google Ads Shopping Feed & Merchant Center Disapproval Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace Shopping feed audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/youtube-placement-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "92nd OpenAPI Route (800 Tests / 40 Pages Milestone): Run a secret-free YouTube & Demand Gen Placement Waste Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace YouTube placement audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/audience-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "94th OpenAPI Route: Run a secret-free Google Ads Remarketing, Customer Match & Audience Hygiene Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace audience & remarketing audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/offline-crm-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "96th OpenAPI Route: Run a secret-free Google Ads Offline CRM Conversion & Multi-Touch Attribution Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace offline CRM attribution audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/broad-match-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "98th OpenAPI Route: Run a secret-free Google Ads Broad Match & Close-Variant Waste Audit grounded in one workspace's real saved negatives (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace broad match & close-variant audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/account-health-scorecard": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "100th CENTURION OpenAPI Route Milestone: Run a secret-free Account-Wide Executive Health Scorecard grounded in one workspace's live budget, saved negatives & seal (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace executive account health scorecard JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/auction-insights-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "102nd OpenAPI Route (900 CI Tests Milestone): Run a secret-free Google Ads Competitor Auction Insights & Impression Share Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace auction insights & impression share audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/device-speed-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "104th OpenAPI Route (920 CI Tests): Run a secret-free Mobile vs. Desktop Device & Landing-Page Speed CRO Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace device & mobile speed CRO audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/local-call-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "106th OpenAPI Route (940 CI Tests): Run a secret-free Google Ads Call-Only & Local Service Lead Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace local call lead audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/rsa-experiment-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "108th OpenAPI Route (960 CI Tests): Run a secret-free Google Ads RSA Ad Fatigue & A/B Experiment Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace RSA fatigue & A/B experiment audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/seasonality-surge-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "110th OpenAPI Route (980 CI Tests): Run a secret-free Google Ads Seasonality & Peak-Day Budget Surge Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace seasonality surge audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/agency-command-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "112th OpenAPI Route (1,000 CI Tests + 50 SEO Pages DOUBLE MILESTONE): Run a secret-free Agency Multi-Account Portfolio & Client Retention Command Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace agency command audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/instagram-funnel-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "114th OpenAPI Route (1,020 CI Tests): Run a secret-free Instagram Reels, Hook & Bio-Link Funnel Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace Instagram funnel audit JSON, printable text/html, DRAFT review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/lead-form-cro-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "116th OpenAPI Route (1,040 CI Tests): Run a secret-free Google Ads Lead-Form CRO & Spam-Lead Shield Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace lead-form CRO audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/brand-defense-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "118th OpenAPI Route (1,060 CI Tests): Run a secret-free Google Ads Brand-Bidding & Competitor Trademark Defense Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace brand defense audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/display-placement-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "120th OpenAPI Route Milestone (1,080 CI Tests): Run a secret-free Google Ads Display Network & Mobile-App Junk-Click Shield Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace display placement shield audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/ai-tokenomics-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "122nd OpenAPI Route (1,100 CI Tests Milestone): Run a secret-free AI Marketing Tokenomics & Spend-Cap ROI Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace AI tokenomics audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/auto-apply-guard-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "124th OpenAPI Route (1,120 CI Tests): Run a secret-free Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace auto-apply guard audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/dsa-url-guard-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "126th OpenAPI Route (1,140 CI Tests): Run a secret-free Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace DSA URL guard audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/tracking-template-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "128th OpenAPI Route (1,160 CI Tests): Run a secret-free Google Ads Tracking Template, Final-URL Suffix & GA4 Attribution Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace tracking template audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/consent-mode-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "130th OpenAPI Route Milestone (1,180 CI Tests): Run a secret-free Google Ads Consent Mode v2 & Enhanced Conversions (EEA/UK) Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace Consent Mode v2 audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/account-structure-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "132nd OpenAPI Route (TRIPLE HISTORIC MILESTONE: 1,200 CI Tests + 60 SEO Pages): Run a secret-free Google Ads Account-Structure Consolidation & Hagakure Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace account-structure consolidation audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/workspaces/{workspace_id}/click-fraud-audit": {
                "post": {
                    "tags": ["Multi-Tenant Workspaces"],
                    "summary": "134th OpenAPI Route (1,220 CI Tests): Run a secret-free Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit grounded in one workspace (?format=json|html|csv|markdown)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace click-fraud audit JSON, printable text/html, PAUSED review text/csv, or text/markdown"}},
                }
            },
            "/billing/webhook": {
                "post": {
                    "tags": ["Global Billing"],
                    "summary": "Signed Merchant-of-Record webhook receiver (Dodo Payments, Lemon Squeezy, Stripe, Razorpay)",
                    "responses": {"200": {"description": "Idempotent webhook processing receipt"}},
                }
            },
            "/workspaces/{workspace_id}/billing/statement": {
                "get": {
                    "tags": ["Global Billing"],
                    "summary": "Generate white-label printable HTML/PDF subscription & usage statement or formula-safe billing ledger CSV (?format=json|html|csv)",
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "Workspace subscription statement JSON, text/html, or text/csv export"}},
                }
            },
        },
    }


def build_api_docs_html(version: str = API_VERSION) -> str:
    """Render a sleek zero-dependency interactive API Explorer HTML page."""
    spec = build_openapi_spec(version=version)
    rows_html = []
    for path, methods in spec["paths"].items():
        for method, meta in methods.items():
            m_up = method.upper()
            badge_cls = (
                "m-get"
                if m_up == "GET"
                else ("m-del" if m_up == "DELETE" else ("m-put" if m_up == "PUT" else "m-post"))
            )
            tag = (meta.get("tags") or ["API"])[0]
            summary = meta.get("summary", "")
            auth = "X-API-Key" if meta.get("security") else "Public"
            rows_html.append(
                f"""<tr>
                  <td><span class="badge {badge_cls}">{m_up}</span></td>
                  <td><code>{path}</code></td>
                  <td>{tag}</td>
                  <td>{summary}</td>
                  <td><span class="auth-pill">{auth}</span></td>
                </tr>"""
            )
    table_body = "\n".join(rows_html)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>StrataMark AI REST API Docs (v{version})</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #070d19; color: #e2e8f0; line-height: 1.55; }}
    .wrap {{ max-width: 1020px; margin: 0 auto; padding: 32px 20px 64px; }}
    .hero {{ background: linear-gradient(135deg, #0f172a 0%, #132544 60%, #064e3b 100%); border: 1px solid #1e293b; border-radius: 16px; padding: 28px 30px; margin-bottom: 22px; }}
    .pill {{ display: inline-block; font-size: 12px; font-weight: 700; letter-spacing: 0.08em; color: #6ee7b7; text-transform: uppercase; }}
    h1 {{ margin: 8px 0 8px; font-size: 28px; color: #f8fafc; }}
    .sub {{ margin: 0 0 16px; color: #cbd5e1; font-size: 14px; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .btn {{ display: inline-block; padding: 8px 14px; border-radius: 8px; font-weight: 700; font-size: 13px; text-decoration: none; cursor: pointer; border: none; }}
    .btn-primary {{ background: #10b981; color: #052e16; }}
    .btn-outline {{ background: rgba(56,189,248,0.12); color: #7dd3fc; border: 1px solid rgba(56,189,248,0.4); }}
    .card {{ background: #0f172a; border: 1px solid #1e293b; border-radius: 14px; padding: 20px 22px; margin-bottom: 18px; overflow-x: auto; }}
    h2 {{ margin: 0 0 12px; font-size: 18px; color: #38bdf8; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ text-align: left; padding: 10px 10px; border-bottom: 1px solid #1e293b; vertical-align: top; }}
    th {{ color: #94a3b8; font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; }}
    code {{ color: #a7f3d0; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 6px; font-weight: 700; font-size: 11px; }}
    .m-get {{ background: rgba(56,189,248,0.16); color: #7dd3fc; border: 1px solid rgba(56,189,248,0.4); }}
    .m-post {{ background: rgba(16,185,129,0.16); color: #6ee7b7; border: 1px solid rgba(52,211,153,0.45); }}
    .m-put {{ background: rgba(251,191,36,0.16); color: #fde68a; border: 1px solid rgba(251,191,36,0.45); }}
    .m-del {{ background: rgba(244,63,94,0.16); color: #fda4af; border: 1px solid rgba(251,113,133,0.45); }}
    .auth-pill {{ font-size: 11px; color: #cbd5e1; background: #1e293b; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }}
    pre {{ background: #020617; border: 1px solid #1e293b; border-radius: 10px; padding: 12px 14px; overflow-x: auto; font-size: 12px; color: #a7f3d0; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <span class="pill">StrataMark AI · Production OpenAPI 3.0.3 · v{version}</span>
      <h1>REST API Explorer &amp; Guardrail Endpoints</h1>
      <p class="sub">
        Multi-tenant workspaces, 7-agent orchestration, deterministic Google Ads diagnostic audits, signed Merchant-of-Record billing webhooks, and compliance exports.
      </p>
      <div class="actions">
        <a class="btn btn-primary" href="/openapi.json" target="_blank" rel="noopener">View OpenAPI JSON</a>
        <a class="btn btn-outline" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/integrations.html" target="_blank" rel="noopener">Integrations Hub</a>
        <a class="btn btn-outline" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/security.html" target="_blank" rel="noopener">Security Trust Center</a>
        <a class="btn btn-outline" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/status.html" target="_blank" rel="noopener">Live System Status</a>
        <a class="btn btn-outline" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/tools.html" target="_blank" rel="noopener">12 Free Browser Tools</a>
        <button type="button" class="btn btn-outline" id="tryHealthBtn">Try Live GET /health</button>
      </div>
    </header>

    <section class="card" id="liveResultCard" style="display:none;">
      <h2>Live Response: <code>GET /health</code></h2>
      <pre id="liveResultPre">Loading...</pre>
    </section>

    <section class="card">
      <h2>Endpoints ({len(rows_html)} Core Routes)</h2>
      <table>
        <thead><tr><th>Method</th><th>Path</th><th>Category</th><th>Description</th><th>Auth</th></tr></thead>
        <tbody>{table_body}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>Quick Start Example (cURL)</h2>
      <pre>curl -s https://stratamark-ai-api.onrender.com/health

curl -s -X POST https://stratamark-ai-api.onrender.com/audit/keywords-clean \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: YOUR_API_KEY" \\
  -d '{{"raw_keywords": "ai marketing agency\\n[AI Marketing Agency]\\nfree marketing jobs"}}'</pre>
    </section>
  </div>
  <script>
    document.getElementById("tryHealthBtn").addEventListener("click", async () => {{
      const card = document.getElementById("liveResultCard");
      const pre = document.getElementById("liveResultPre");
      card.style.display = "block";
      pre.textContent = "Fetching /health...";
      try {{
        const res = await fetch("/health");
        const data = await res.json();
        pre.textContent = JSON.stringify(data, null, 2);
      }} catch (err) {{
        pre.textContent = "Error: " + err.message;
      }}
    }});
  </script>
</body>
</html>"""
