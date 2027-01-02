"""StrataMark AI — SaaS REST API Backend (Stage 5.2).

Built with Starlette + Pydantic + Uvicorn (zero extra dependencies).
Exposes multi-tenant workspace management, plan quota usage, content calendar
reads, and guardrail-protected workflow planning behind optional X-API-Key auth.

Run locally with:
    ./venv/bin/uvicorn api.server:app --reload --port 8000
"""

import hmac
import json
import os
from pydantic import BaseModel, Field, ValidationError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from api.openapi_docs import API_VERSION, build_api_docs_html, build_openapi_spec

from agents.audit_agent import audit_google_ads_spend
from agents.budget_split_agent import allocate_cross_channel_budget
from agents.competitor_agent import analyze_competitor_positioning
from agents.ig_audit_agent import audit_instagram_account_health
from agents.keyword_cleaner_agent import clean_and_wrap_google_keywords
from agents.landing_audit_agent import audit_landing_page_readiness
from agents.orchestrator import run_marketing_workflow
from agents.pacing_agent import forecast_budget_pacing
from agents.preflight_agent import audit_campaign_preflight
from agents.roas_agent import calculate_roas_and_max_cpc
from agents.rsa_audit_agent import audit_google_rsa_copy
from agents.sandbox_agent import simulate_guardrail_attack
from agents.utm_agent import build_multi_channel_utm_kit
from agents.strategy_presets import MARKETING_STRATEGIES
from database.auth import (
    authenticate_user,
    invite_workspace_member,
    list_workspace_members,
    register_user,
    remove_workspace_member,
    update_workspace_member_role,
)
from database.backend import get_storage_status
from database.billing import (
    SAAS_PLANS,
    list_billing_events,
    parse_provider_webhook,
    process_payment_webhook,
    verify_request_webhook_signature,
)
from database.db import (
    DEFAULT_WORKSPACE_ID,
    NEGATIVE_KEYWORD_PACKS,
    SUPPORTED_API_KEY_SCOPES,
    SUPPORTED_DIGEST_DAYS,
    SUPPORTED_WEBHOOK_CHANNELS,
    SUPPORTED_WEBHOOK_EVENTS,
    add_workspace_negative_keywords,
    analyze_search_terms_report,
    build_agency_portfolio_rollup,
    build_public_client_proposal_deck,
    build_public_guardrail_status_preview,
    build_public_qbr_scorecard,
    build_signed_webhook_preview,
    build_workspace_before_after_report,
    build_workspace_digest_schedule_preview,
    build_workspace_guardrail_status,
    build_workspace_handover_bundle,
    build_workspace_onboarding_pack,
    build_workspace_proposal_deck,
    build_workspace_qbr_scorecard,
    build_workspace_safety_brief,
    clone_workspace_template,
    compare_workflow_runs,
    compute_workspace_guardrail_score,
    create_workspace_api_key,
    delete_workspace_negative_keyword,
    delete_workspace_strategy_template,
    delete_workspace_webhook_config,
    detect_negative_keyword_conflicts,
    ensure_workspace,
    evaluate_ad_spend_anomaly,
    evaluate_ai_marketing_tokenomics_audit,
    evaluate_google_ads_account_health,
    evaluate_google_ads_ad_groups,
    evaluate_google_ads_assets,
    evaluate_google_ads_auction_insights,
    evaluate_google_ads_audience_audit,
    evaluate_google_ads_auto_apply_guard_audit,
    evaluate_google_ads_agency_command_audit,
    evaluate_google_ads_bid_strategy,
    evaluate_google_ads_brand_defense_audit,
    evaluate_google_ads_broad_match_audit,
    evaluate_google_ads_conversion_health,
    evaluate_google_ads_device_speed_audit,
    evaluate_google_ads_display_placement_audit,
    evaluate_google_ads_dsa_url_guard_audit,
    evaluate_google_ads_lead_form_cro_audit,
    evaluate_google_ads_local_call_audit,
    evaluate_google_ads_offline_crm_audit,
    evaluate_google_ads_pmax_audit,
    evaluate_google_ads_quality_score,
    evaluate_google_ads_rsa_experiment_audit,
    evaluate_google_ads_schedule_geo,
    evaluate_google_ads_seasonality_surge_audit,
    evaluate_google_ads_shopping_feed,
    evaluate_google_ads_tracking_template_audit,
    evaluate_google_ads_consent_mode_audit,
    evaluate_google_ads_account_structure_audit,
    evaluate_google_ads_click_fraud_audit,
    evaluate_google_ads_youtube_guard,
    evaluate_instagram_funnel_guardrail_audit,
    evaluate_public_launch_readiness,
    evaluate_workspace_alert_rules,
    export_workspace_guardrail_blueprint,
    get_agency_portfolio_overview,
    get_kpi_trend_series,
    get_launch_readiness_checklist,
    get_workspace_alert_rules,
    get_workspace_compliance_audit_trail,
    get_workspace_digest_schedule,
    get_workspace_executive_summary,
    get_workspace_onboarding_progress,
    get_workspace_settings,
    get_workspace_usage,
    get_workspace_webhook_config,
    import_workspace_guardrail_blueprint,
    list_activity_events,
    list_campaign_signoffs,
    list_content_calendar,
    list_performance_snapshots,
    list_public_before_after_scenarios,
    list_public_guided_demo_steps,
    list_public_launch_rubric,
    list_public_negative_packs,
    list_public_utm_presets,
    list_workflow_runs,
    list_workspace_api_keys,
    list_workspace_cap_history,
    list_workspace_negative_keywords,
    list_workspace_strategy_templates,
    list_workspace_webhook_deliveries,
    list_workspaces,
    record_campaign_signoff,
    revoke_workspace_api_key,
    run_workspace_account_health_scorecard,
    run_workspace_ai_tokenomics_audit,
    run_workspace_ad_groups_audit,
    run_workspace_agency_command_audit,
    run_workspace_anomaly_audit,
    run_workspace_assets_audit,
    run_workspace_auction_insights_audit,
    run_workspace_audience_audit,
    run_workspace_auto_apply_guard_audit,
    run_workspace_bid_strategy_audit,
    run_workspace_brand_defense_audit,
    run_workspace_broad_match_audit,
    run_workspace_conversion_health_audit,
    run_workspace_device_speed_audit,
    run_workspace_display_placement_audit,
    run_workspace_dsa_url_guard_audit,
    run_workspace_instagram_funnel_audit,
    run_workspace_lead_form_cro_audit,
    run_workspace_local_call_audit,
    run_workspace_negative_conflict_audit,
    run_workspace_offline_crm_audit,
    run_workspace_pmax_audit,
    run_workspace_quality_score_audit,
    run_workspace_rsa_experiment_audit,
    run_workspace_schedule_geo_audit,
    run_workspace_search_terms_audit,
    run_workspace_seasonality_surge_audit,
    run_workspace_shopping_feed_audit,
    run_workspace_tracking_template_audit,
    run_workspace_consent_mode_audit,
    run_workspace_account_structure_audit,
    run_workspace_click_fraud_audit,
    run_workspace_youtube_guard_audit,
    save_workspace_strategy_template,
    update_workspace_alert_rules,
    update_workspace_digest_schedule,
    update_workspace_plan,
    update_workspace_settings,
    update_workspace_webhook_config,
    verify_workspace_campaign_guardrails,
)
from database.vault import (
    get_workspace_integrations_status,
    save_workspace_integrations,
)
from database.leads import capture_lead, list_leads
from safety.guardrails import get_default_db_path, log_activity
from utils.exports import (
    build_ad_assets_audit_html,
    build_ad_assets_editor_csv,
    build_ad_groups_audit_html,
    build_ad_groups_stag_editor_csv,
    build_agency_portfolio_csv,
    build_agency_portfolio_rollup_csv,
    build_agency_portfolio_rollup_html,
    build_agency_proposal_html,
    build_audit_log_csv,
    build_before_after_impact_html,
    build_bid_strategy_audit_html,
    build_bid_strategy_blueprint_csv,
    build_billing_ledger_csv,
    build_campaign_signoffs_csv,
    build_cap_history_csv,
    build_clean_negatives_conflict_free_csv,
    build_client_proposal_deck_html,
    build_compliance_audit_trail_csv,
    build_conversion_health_audit_html,
    build_conversion_health_csv,
    build_guardrail_status_badge_svg,
    build_negative_conflicts_audit_html,
    build_pmax_audit_html,
    build_pmax_guardrails_csv,
    build_qbr_scorecard_csv,
    build_qbr_scorecard_html,
    build_quality_score_action_plan_html,
    build_schedule_geo_audit_html,
    build_schedule_geo_editor_csv,
    build_search_terms_audit_html,
    build_search_terms_negatives_csv,
    build_shopping_feed_csv,
    build_shopping_feed_html,
    build_webhook_deliveries_csv,
    build_weekly_executive_digest_html,
    build_workspace_anomaly_audit_html,
    build_workspace_billing_statement_html,
    build_workspace_compliance_certificate_html,
    build_workspace_guardrail_status_html,
    build_workspace_negative_library_csv,
    build_workspace_onboarding_pack_html,
    build_workspace_safety_brief_html,
    build_youtube_guard_csv,
    build_youtube_guard_html,
    build_audience_audit_csv,
    build_audience_audit_html,
    build_offline_crm_audit_csv,
    build_offline_crm_audit_html,
    build_broad_match_audit_csv,
    build_broad_match_audit_html,
    build_account_health_csv,
    build_account_health_html,
    build_auction_insights_csv,
    build_auction_insights_html,
    build_device_speed_audit_csv,
    build_device_speed_audit_html,
    build_local_call_audit_csv,
    build_local_call_audit_html,
    build_rsa_experiment_audit_csv,
    build_rsa_experiment_audit_html,
    build_seasonality_surge_audit_csv,
    build_seasonality_surge_audit_html,
    build_agency_command_audit_csv,
    build_agency_command_audit_html,
    build_instagram_funnel_audit_csv,
    build_instagram_funnel_audit_html,
    build_lead_form_cro_audit_csv,
    build_lead_form_cro_audit_html,
    build_brand_defense_audit_csv,
    build_brand_defense_audit_html,
    build_display_placement_audit_csv,
    build_display_placement_audit_html,
    build_ai_tokenomics_audit_csv,
    build_ai_tokenomics_audit_html,
    build_auto_apply_guard_csv,
    build_auto_apply_guard_html,
    build_dsa_url_guard_csv,
    build_dsa_url_guard_html,
    build_tracking_template_audit_csv,
    build_tracking_template_audit_html,
    build_consent_mode_audit_csv,
    build_consent_mode_audit_html,
    build_account_structure_audit_csv,
    build_account_structure_audit_html,
    build_click_fraud_audit_csv,
    build_click_fraud_audit_html,
    safe_export_slug,
)
from utils.telemetry import get_telemetry_status, init_sentry_telemetry

init_sentry_telemetry(release=f"stratamark-ai@{API_VERSION}")


class RegisterUserRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=80)
    business_name: str = Field(..., min_length=1, max_length=80)


class GuardrailSandboxRequest(BaseModel):
    requested_monthly: float = Field(default=5000.0, ge=-1000000.0, le=100000000.0)
    max_monthly: float = Field(default=3000.0, gt=0.0, le=100000000.0)
    max_daily: float = Field(default=150.0, gt=0.0, le=10000000.0)
    currency: str = Field(default="USD", max_length=10)
    emergency_stop: bool = Field(default=False)
    instagram_human_approved: bool = Field(default=False)
    webhook_url: str = Field(default="https://hooks.slack.com/services/T000/B000/DEMO", max_length=500)
    landing_url: str = Field(default="https://example.com/demo", max_length=500)
    rsa_headline: str = Field(default="Cut Google Ads Waste 28%", max_length=160)
    csv_campaign_name: str = Field(default="=SUM(A1:A10) Spring Launch", max_length=160)


class PublicLaunchReadinessRequest(BaseModel):
    monthly_budget: float = Field(default=3000.0, ge=0.0, le=100000000.0)
    daily_budget: float = Field(default=95.0, ge=0.0, le=10000000.0)
    currency: str = Field(default="USD", max_length=10)
    landing_url: str = Field(default="https://example.com/", max_length=500)
    starts_paused: bool = Field(default=True)
    ig_starts_draft: bool = Field(default=True)
    has_negative_keywords: bool = Field(default=True)
    has_utm_tracking: bool = Field(default=True)
    has_conversion_tracking: bool = Field(default=True)
    rsa_limits_verified: bool = Field(default=True)
    human_approval_gate: bool = Field(default=True)
    emergency_stop_tested: bool = Field(default=True)
    campaign_name: str = Field(default="Launch Campaign", max_length=120)


class WorkspaceBeforeAfterReportRequest(BaseModel):
    monthly_ad_spend: float | None = Field(default=None, gt=0.0, le=100000000.0)
    waste_pct: float = Field(default=28.0, ge=5.0, le=60.0)
    agency_retainer: float = Field(default=2000.0, ge=0.0, le=1000000.0)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceSafetyBriefRequest(BaseModel):
    client_contact: str = Field(default="", max_length=100)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAnomalyCheckRequest(BaseModel):
    daily_budget_cap: float = Field(default=100.0, gt=0.0, le=10000000.0)
    today_spend: float = Field(default=92.0, ge=0.0, le=10000000.0)
    baseline_cpc: float = Field(default=2.50, gt=0.0, le=100000.0)
    current_cpc: float = Field(default=2.65, ge=0.0, le=100000.0)
    baseline_ctr_pct: float = Field(default=4.5, gt=0.0, le=100.0)
    current_ctr_pct: float = Field(default=4.3, ge=0.0, le=100.0)
    baseline_cvr_pct: float = Field(default=5.0, gt=0.0, le=100.0)
    current_cvr_pct: float = Field(default=4.8, ge=0.0, le=100.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)


class WorkspaceAnomalyAuditRequest(BaseModel):
    today_spend: float | None = Field(default=None, ge=0.0, le=10000000.0)
    baseline_cpc: float = Field(default=2.50, gt=0.0, le=100000.0)
    current_cpc: float = Field(default=4.50, ge=0.0, le=100000.0)
    baseline_ctr_pct: float = Field(default=4.5, gt=0.0, le=100.0)
    current_ctr_pct: float = Field(default=3.1, ge=0.0, le=100.0)
    baseline_cvr_pct: float = Field(default=5.0, gt=0.0, le=100.0)
    current_cvr_pct: float = Field(default=2.4, ge=0.0, le=100.0)
    campaign_name: str = Field(default="Primary Search Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicProposalDeckRequest(BaseModel):
    agency_name: str = Field(default="StrataMark Growth Partners", max_length=100)
    client_name: str = Field(default="BrightSmile Dental Clinic", max_length=100)
    vertical: str = Field(default="local_clinic", max_length=40)
    currency: str = Field(default="USD", max_length=10)
    monthly_ad_spend: float = Field(default=3000.0, gt=0.0, le=50000000.0)
    current_waste_pct: float | None = Field(default=None, ge=5.0, le=60.0)
    proposed_retainer: float = Field(default=1200.0, ge=0.0, le=5000000.0)
    google_ads_share_pct: int | None = Field(default=None, ge=20, le=90)
    negative_keywords_planned: int | None = Field(default=None, ge=10, le=5000)


class WorkspaceProposalDeckRequest(BaseModel):
    agency_name: str = Field(default="StrataMark AI", max_length=100)
    vertical: str = Field(default="local_clinic", max_length=40)
    proposed_retainer: float = Field(default=1200.0, ge=0.0, le=5000000.0)
    current_waste_pct: float | None = Field(default=None, ge=5.0, le=60.0)
    google_ads_share_pct: int | None = Field(default=None, ge=20, le=90)


class PublicQualityScoreRequest(BaseModel):
    campaign_name: str = Field(default="Core High-Intent Search", max_length=100)
    currency: str = Field(default="USD", max_length=10)
    monthly_ad_spend: float = Field(default=3000.0, gt=0.0, le=50000000.0)
    current_cpc: float = Field(default=4.20, gt=0.0, le=100000.0)
    conversion_rate_pct: float = Field(default=4.5, gt=0.0, le=50.0)
    expected_ctr: str = Field(default="below_average", max_length=30)
    ad_relevance: str = Field(default="average", max_length=30)
    landing_page_experience: str = Field(default="below_average", max_length=30)
    target_quality_score: int = Field(default=8, ge=1, le=10)
    current_quality_score_override: int | None = Field(default=None, ge=1, le=10)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceQualityScoreRequest(BaseModel):
    campaign_name: str = Field(default="Primary Search Campaign", max_length=100)
    current_cpc: float = Field(default=4.20, gt=0.0, le=100000.0)
    conversion_rate_pct: float = Field(default=4.5, gt=0.0, le=50.0)
    expected_ctr: str = Field(default="below_average", max_length=30)
    ad_relevance: str = Field(default="average", max_length=30)
    landing_page_experience: str | None = Field(default=None, max_length=30)
    target_quality_score: int = Field(default=8, ge=1, le=10)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicQbrScorecardRequest(BaseModel):
    agency_name: str = Field(default="StrataMark Growth Partners", max_length=100)
    client_name: str = Field(default="BrightSmile Dental Clinic", max_length=100)
    quarter_label: str = Field(default="Q4 2026", max_length=30)
    currency: str = Field(default="USD", max_length=10)
    quarterly_budget_cap: float = Field(default=9000.0, gt=0.0, le=100000000.0)
    quarterly_actual_spend: float = Field(default=8450.0, ge=0.0, le=100000000.0)
    quarterly_revenue: float = Field(default=42250.0, ge=0.0, le=500000000.0)
    quarterly_conversions: int = Field(default=165, ge=0, le=10000000)
    waste_blocked_amount: float = Field(default=2520.0, ge=0.0, le=100000000.0)
    campaigns_launched_paused: int = Field(default=6, ge=0, le=10000)
    ig_posts_approved_draft: int = Field(default=24, ge=0, le=10000)
    emergency_stops_triggered: int = Field(default=0, ge=0, le=1000)


class WorkspaceQbrScorecardRequest(BaseModel):
    quarter_label: str = Field(default="Q4 2026", max_length=30)
    agency_name: str = Field(default="StrataMark AI", max_length=100)
    quarterly_actual_spend: float | None = Field(default=None, ge=0.0, le=100000000.0)
    quarterly_revenue: float | None = Field(default=None, ge=0.0, le=500000000.0)
    quarterly_conversions: int = Field(default=165, ge=0, le=10000000)
    waste_blocked_amount: float | None = Field(default=None, ge=0.0, le=100000000.0)


class PublicSearchTermsMinerRequest(BaseModel):
    search_terms: str | list[dict] = Field(
        default=(
            "Search term,Clicks,Cost,Conversions\n"
            "emergency dentist near me,45,180,6\n"
            "free dental checkup clinic,36,144,0\n"
            "dental assistant jobs salary,28,98,0\n"
            "diy teeth whitening reddit,24,84,0\n"
            "dental implants cost consultation,32,128,4\n"
            "broad cheap dentistry info,20,76,0"
        )
    )
    currency: str = Field(default="USD", max_length=10)
    target_cpa: float = Field(default=50.0, gt=0.0, le=1000000.0)
    min_zero_conv_spend: float | None = Field(default=None, gt=0.0, le=1000000.0)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceSearchTermsAuditRequest(BaseModel):
    search_terms: str | list[dict] | None = None
    target_cpa: float | None = Field(default=None, gt=0.0, le=1000000.0)
    min_zero_conv_spend: float | None = Field(default=None, gt=0.0, le=1000000.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)
    auto_save_negatives: bool = Field(default=False)


class PublicNegativeConflictsRequest(BaseModel):
    positive_keywords: str | list[str | dict] = Field(
        default=(
            "[emergency dentist near me]\n"
            '"free dental consultation"\n'
            '"dental implants cost"\n'
            "[teeth whitening clinic]"
        )
    )
    negative_keywords: str | list[str | dict] = Field(
        default="free\n\"jobs\"\n[teeth whitening clinic]\nsalary\nreddit"
    )
    currency: str = Field(default="USD", max_length=10)
    monthly_ad_spend: float = Field(default=3000.0, ge=0.0, le=100000000.0)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceNegativeConflictsRequest(BaseModel):
    positive_keywords: str | list[str | dict] | None = None
    negative_keywords: str | list[str | dict] | None = None
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicBidStrategyAdvisorRequest(BaseModel):
    monthly_ad_spend: float = Field(default=3000.0, gt=0.0, le=100000000.0)
    monthly_conversions: int = Field(default=10, ge=0, le=1000000)
    avg_cpc: float = Field(default=4.0, gt=0.0, le=10000.0)
    avg_order_value: float = Field(default=250.0, gt=0.0, le=10000000.0)
    business_model: str = Field(default="local_service", max_length=40)
    current_strategy: str = Field(default="target_cpa", max_length=40)
    conversion_tracking_verified: bool = Field(default=True)
    has_enhanced_conversions: bool = Field(default=False)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceBidStrategyAuditRequest(BaseModel):
    monthly_conversions: int = Field(default=18, ge=0, le=1000000)
    avg_cpc: float = Field(default=3.80, gt=0.0, le=10000.0)
    avg_order_value: float = Field(default=280.0, gt=0.0, le=10000000.0)
    business_model: str = Field(default="local_service", max_length=40)
    current_strategy: str = Field(default="target_cpa", max_length=40)
    conversion_tracking_verified: bool = Field(default=True)
    has_enhanced_conversions: bool = Field(default=False)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAdAssetsGraderRequest(BaseModel):
    sitelinks: str | list[str] = Field(
        default=[
            "Transparent Pricing",
            "Free 60-Sec Audit",
            "Customer Case Studies",
            "Book Consultation",
        ]
    )
    callouts: str | list[str] = Field(
        default=[
            "Hard Spend Caps",
            "PAUSED Launch Safe",
            "Zero Setup Retainer",
        ]
    )
    structured_snippets: str | list[str] = Field(
        default=["Search Audits", "Negative Packs", "Budget Guardrails"]
    )
    snippet_header: str = Field(default="Services", max_length=32)
    has_call_asset: bool = Field(default=False)
    has_image_asset: bool = Field(default=False)
    has_business_logo: bool = Field(default=False)
    has_price_or_lead_form: bool = Field(default=False)
    monthly_ad_spend: float = Field(default=3000.0, gt=0.0, le=100000000.0)
    avg_cpc: float = Field(default=4.0, gt=0.0, le=10000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAdAssetsAuditRequest(BaseModel):
    sitelinks: str | list[str] | None = None
    callouts: str | list[str] | None = None
    structured_snippets: str | list[str] | None = None
    snippet_header: str = Field(default="Services", max_length=32)
    has_call_asset: bool = Field(default=False)
    has_image_asset: bool = Field(default=True)
    has_business_logo: bool = Field(default=True)
    has_price_or_lead_form: bool = Field(default=False)
    avg_cpc: float = Field(default=3.80, gt=0.0, le=10000.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAdGroupsGraderRequest(BaseModel):
    ad_groups: str | list[dict] = Field(
        default=(
            "STAG - Core | [google ads guardrail software] | EXACT | 2\n"
            "STAG - Core | \"google ads budget caps\" | PHRASE | 2\n"
            "STAG - Core | [google ads spend cap tool] | EXACT | 2"
        )
    )
    monthly_ad_spend: float = Field(default=3000.0, gt=0.0, le=100000000.0)
    avg_cpc: float = Field(default=4.0, gt=0.0, le=10000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAdGroupsAuditRequest(BaseModel):
    ad_groups: str | list[dict] | None = None
    avg_cpc: float = Field(default=3.80, gt=0.0, le=10000.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicScheduleGeoAuditorRequest(BaseModel):
    location_option: str = Field(default="presence_or_interest", max_length=32)
    display_network_enabled: bool = Field(default=True)
    search_partners_enabled: bool = Field(default=True)
    ad_schedule_mode: str = Field(default="24_7", max_length=32)
    business_hours_only: bool = Field(default=True)
    off_hours_spend_pct: float = Field(default=22.0, ge=0.0, le=60.0)
    excluded_locations_count: int = Field(default=0, ge=0, le=500)
    tablet_spend_pct: float = Field(default=10.0, ge=0.0, le=50.0)
    mobile_cvr_gap_pct: float = Field(default=0.0, ge=0.0, le=80.0)
    account_timezone_verified: bool = Field(default=True)
    monthly_ad_spend: float = Field(default=3000.0, gt=0.0, le=100000000.0)
    avg_cpc: float = Field(default=4.0, gt=0.0, le=10000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceScheduleGeoAuditRequest(BaseModel):
    location_option: str = Field(default="presence_only", max_length=32)
    display_network_enabled: bool = Field(default=False)
    search_partners_enabled: bool = Field(default=False)
    ad_schedule_mode: str = Field(default="business_hours", max_length=32)
    business_hours_only: bool = Field(default=True)
    off_hours_spend_pct: float = Field(default=8.0, ge=0.0, le=60.0)
    excluded_locations_count: int = Field(default=2, ge=0, le=500)
    tablet_spend_pct: float = Field(default=4.0, ge=0.0, le=50.0)
    mobile_cvr_gap_pct: float = Field(default=10.0, ge=0.0, le=80.0)
    account_timezone_verified: bool = Field(default=True)
    avg_cpc: float = Field(default=3.80, gt=0.0, le=10000.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicConversionHealthRequest(BaseModel):
    primary_actions: str | list[str] = Field(default="Lead Form Submit\nPage View\nButton Click")
    business_model: str = Field(default="local_service", max_length=32)
    count_setting: str = Field(default="every", max_length=16)
    has_dynamic_values: bool = Field(default=False)
    enhanced_conversions_enabled: bool = Field(default=False)
    auto_tagging_enabled: bool = Field(default=True)
    redirect_preserves_gclid: bool = Field(default=True)
    consent_mode_v2_enabled: bool = Field(default=False)
    data_driven_attribution: bool = Field(default=True)
    click_window_days: int = Field(default=30, ge=1, le=90)
    reported_monthly_conversions: int = Field(default=45, ge=0, le=1000000)
    monthly_ad_spend: float = Field(default=3000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Search Core Campaign", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceConversionHealthAuditRequest(BaseModel):
    primary_actions: str | list[str] | None = None
    business_model: str = Field(default="local_service", max_length=32)
    count_setting: str = Field(default="one", max_length=16)
    has_dynamic_values: bool = Field(default=False)
    enhanced_conversions_enabled: bool = Field(default=True)
    auto_tagging_enabled: bool = Field(default=True)
    redirect_preserves_gclid: bool = Field(default=True)
    consent_mode_v2_enabled: bool = Field(default=True)
    data_driven_attribution: bool = Field(default=True)
    click_window_days: int = Field(default=30, ge=1, le=90)
    reported_monthly_conversions: int = Field(default=34, ge=0, le=1000000)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicPmaxAuditorRequest(BaseModel):
    brand_exclusions_applied: bool = Field(default=False)
    estimated_brand_spend_pct: float = Field(default=35.0, ge=0.0, le=80.0)
    url_expansion_enabled: bool = Field(default=True)
    url_exclusions_configured: bool = Field(default=False)
    custom_video_count: int = Field(default=0, ge=0, le=50)
    has_audience_signals: bool = Field(default=False)
    has_customer_match_list: bool = Field(default=False)
    account_negatives_count: int = Field(default=0, ge=0, le=10000)
    mobile_app_placements_excluded: bool = Field(default=False)
    asset_groups_count: int = Field(default=1, ge=1, le=200)
    separate_brand_search_campaign: bool = Field(default=False)
    reported_roas: float = Field(default=5.5, gt=0.0, le=50.0)
    monthly_ad_spend: float = Field(default=5000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Performance Max Core", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspacePmaxAuditRequest(BaseModel):
    brand_exclusions_applied: bool = Field(default=True)
    estimated_brand_spend_pct: float = Field(default=15.0, ge=0.0, le=80.0)
    url_expansion_enabled: bool = Field(default=False)
    url_exclusions_configured: bool = Field(default=True)
    custom_video_count: int = Field(default=2, ge=0, le=50)
    has_audience_signals: bool = Field(default=True)
    has_customer_match_list: bool = Field(default=True)
    mobile_app_placements_excluded: bool = Field(default=True)
    asset_groups_count: int = Field(default=2, ge=1, le=200)
    separate_brand_search_campaign: bool = Field(default=True)
    reported_roas: float = Field(default=4.8, gt=0.0, le=50.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicShoppingFeedRequest(BaseModel):
    total_skus: int = Field(default=250, ge=1, le=500000)
    disapproved_skus: int = Field(default=35, ge=0, le=500000)
    missing_gtin_pct: float = Field(default=28.0, ge=0.0, le=100.0)
    unoptimized_titles_pct: float = Field(default=45.0, ge=0.0, le=100.0)
    zero_click_zombie_skus_pct: float = Field(default=38.0, ge=0.0, le=100.0)
    price_mismatch_warnings: int = Field(default=12, ge=0, le=10000)
    custom_labels_configured: bool = Field(default=False)
    shipping_tax_configured: bool = Field(default=False)
    out_of_stock_clicks_pct: float = Field(default=14.0, ge=0.0, le=100.0)
    negative_keywords_active: bool = Field(default=False)
    account_negatives_count: int = Field(default=0, ge=0, le=50000)
    feed_sync_frequency: str = Field(default="manual", max_length=24)
    monthly_ad_spend: float = Field(default=6000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    store_name: str = Field(default="Core Merchant Feed", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceShoppingFeedAuditRequest(BaseModel):
    total_skus: int = Field(default=250, ge=1, le=500000)
    disapproved_skus: int = Field(default=10, ge=0, le=500000)
    missing_gtin_pct: float = Field(default=8.0, ge=0.0, le=100.0)
    unoptimized_titles_pct: float = Field(default=20.0, ge=0.0, le=100.0)
    zero_click_zombie_skus_pct: float = Field(default=22.0, ge=0.0, le=100.0)
    price_mismatch_warnings: int = Field(default=1, ge=0, le=10000)
    custom_labels_configured: bool = Field(default=True)
    shipping_tax_configured: bool = Field(default=True)
    out_of_stock_clicks_pct: float = Field(default=3.0, ge=0.0, le=100.0)
    negative_keywords_active: bool = Field(default=True)
    feed_sync_frequency: str = Field(default="daily", max_length=24)
    store_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicYoutubeGuardRequest(BaseModel):
    kids_channels_excluded: bool = Field(default=False)
    kids_placement_spend_pct: float = Field(default=24.0, ge=0.0, le=80.0)
    tv_screens_excluded: bool = Field(default=False)
    tv_spend_pct: float = Field(default=18.0, ge=0.0, le=80.0)
    mobile_apps_excluded: bool = Field(default=False)
    video_partners_disabled: bool = Field(default=False)
    inventory_type: str = Field(default="expanded", max_length=24)
    frequency_cap_per_week: int = Field(default=0, ge=0, le=50)
    skippable_hook_under_5s: bool = Field(default=False)
    has_vertical_9_16_shorts: bool = Field(default=False)
    has_landscape_16_9_video: bool = Field(default=True)
    cta_overlay_configured: bool = Field(default=False)
    existing_customers_excluded: bool = Field(default=False)
    excluded_placements_count: int = Field(default=0, ge=0, le=100000)
    monthly_ad_spend: float = Field(default=5000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="YouTube & Demand Gen Core", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceYoutubeGuardAuditRequest(BaseModel):
    kids_channels_excluded: bool = Field(default=True)
    kids_placement_spend_pct: float = Field(default=2.0, ge=0.0, le=80.0)
    tv_screens_excluded: bool = Field(default=True)
    tv_spend_pct: float = Field(default=2.0, ge=0.0, le=80.0)
    mobile_apps_excluded: bool = Field(default=True)
    video_partners_disabled: bool = Field(default=True)
    inventory_type: str = Field(default="standard", max_length=24)
    frequency_cap_per_week: int = Field(default=3, ge=0, le=50)
    skippable_hook_under_5s: bool = Field(default=True)
    has_vertical_9_16_shorts: bool = Field(default=True)
    has_landscape_16_9_video: bool = Field(default=True)
    cta_overlay_configured: bool = Field(default=True)
    existing_customers_excluded: bool = Field(default=True)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAudienceAuditRequest(BaseModel):
    search_audience_mode: str = Field(default="targeting", max_length=24)
    existing_customers_excluded: bool = Field(default=False)
    converter_overlap_spend_pct: float = Field(default=18.0, ge=0.0, le=80.0)
    customer_match_uploaded: bool = Field(default=False)
    customer_match_list_size: int = Field(default=0, ge=0, le=5000000)
    customer_match_days_stale: int = Field(default=120, ge=0, le=1000)
    optimized_targeting_disabled_on_retargeting: bool = Field(default=False)
    remarketing_window_days: int = Field(default=540, ge=1, le=540)
    ga4_audiences_linked: bool = Field(default=False)
    segmented_funnel_lists_count: int = Field(default=1, ge=0, le=200)
    remarketing_freq_cap_per_day: int = Field(default=0, ge=0, le=50)
    consent_signals_verified: bool = Field(default=False)
    monthly_ad_spend: float = Field(default=5000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Core Search & Remarketing", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAudienceAuditRequest(BaseModel):
    search_audience_mode: str = Field(default="observation", max_length=24)
    existing_customers_excluded: bool = Field(default=True)
    converter_overlap_spend_pct: float = Field(default=2.0, ge=0.0, le=80.0)
    customer_match_uploaded: bool = Field(default=True)
    customer_match_list_size: int = Field(default=1200, ge=0, le=5000000)
    customer_match_days_stale: int = Field(default=14, ge=0, le=1000)
    optimized_targeting_disabled_on_retargeting: bool = Field(default=True)
    remarketing_window_days: int = Field(default=30, ge=1, le=540)
    ga4_audiences_linked: bool = Field(default=True)
    segmented_funnel_lists_count: int = Field(default=4, ge=0, le=200)
    remarketing_freq_cap_per_day: int = Field(default=4, ge=0, le=50)
    consent_signals_verified: bool = Field(default=True)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicOfflineCrmAuditRequest(BaseModel):
    gclid_capture_rate_pct: float = Field(default=42.0, ge=0.0, le=100.0)
    wbraid_gbraid_captured: bool = Field(default=False)
    upload_mode: str = Field(default="manual_csv", max_length=24)
    upload_latency_days: int = Field(default=21, ge=0, le=180)
    closed_won_revenue_values: bool = Field(default=False)
    sales_cycle_days: int = Field(default=45, ge=1, le=365)
    attribution_window_days: int = Field(default=30, ge=1, le=90)
    order_id_dedupe_enabled: bool = Field(default=False)
    optimizing_on_qualified_stage: bool = Field(default=False)
    spam_junk_lead_pct: float = Field(default=34.0, ge=0.0, le=90.0)
    enhanced_conversions_for_leads: bool = Field(default=False)
    consent_mode_v2_verified: bool = Field(default=False)
    monthly_ad_spend: float = Field(default=5000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    pipeline_name: str = Field(default="B2B Lead-to-Revenue Pipeline", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceOfflineCrmAuditRequest(BaseModel):
    gclid_capture_rate_pct: float = Field(default=92.0, ge=0.0, le=100.0)
    wbraid_gbraid_captured: bool = Field(default=True)
    upload_mode: str = Field(default="automated_api", max_length=24)
    upload_latency_days: int = Field(default=1, ge=0, le=180)
    closed_won_revenue_values: bool = Field(default=True)
    sales_cycle_days: int = Field(default=45, ge=1, le=365)
    attribution_window_days: int = Field(default=60, ge=1, le=90)
    order_id_dedupe_enabled: bool = Field(default=True)
    optimizing_on_qualified_stage: bool = Field(default=True)
    spam_junk_lead_pct: float = Field(default=6.0, ge=0.0, le=90.0)
    enhanced_conversions_for_leads: bool = Field(default=True)
    consent_mode_v2_verified: bool = Field(default=True)
    pipeline_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicBroadMatchAuditRequest(BaseModel):
    broad_match_spend_pct: float = Field(default=65.0, ge=0.0, le=100.0)
    bid_strategy: str = Field(default="manual_cpc", max_length=24)
    close_variant_bleed_pct: float = Field(default=28.0, ge=0.0, le=80.0)
    account_negatives_count: int = Field(default=8, ge=0, le=50000)
    search_terms_review_days: int = Field(default=30, ge=0, le=365)
    brand_exclusions_applied: bool = Field(default=False)
    monthly_conversions: int = Field(default=12, ge=0, le=1000000)
    competitor_terms_leaking: bool = Field(default=True)
    exact_phrase_core_isolated: bool = Field(default=False)
    monthly_ad_spend: float = Field(default=5000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Core Search Match Types", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceBroadMatchAuditRequest(BaseModel):
    broad_match_spend_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    bid_strategy: str = Field(default="value_based_troas", max_length=24)
    close_variant_bleed_pct: float = Field(default=3.0, ge=0.0, le=80.0)
    search_terms_review_days: int = Field(default=5, ge=0, le=365)
    brand_exclusions_applied: bool = Field(default=True)
    monthly_conversions: int = Field(default=42, ge=0, le=1000000)
    competitor_terms_leaking: bool = Field(default=False)
    exact_phrase_core_isolated: bool = Field(default=True)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAccountHealthRequest(BaseModel):
    hard_caps_enforced: bool = Field(default=False)
    paused_default_launches: bool = Field(default=False)
    monthly_ad_spend: float = Field(default=10000.0, gt=0.0, le=100000000.0)
    daily_budget_total: float = Field(default=550.0, gt=0.0, le=10000000.0)
    conversion_tracking_verified: bool = Field(default=False)
    enhanced_conversions_active: bool = Field(default=False)
    offline_crm_connected: bool = Field(default=False)
    account_negatives_count: int = Field(default=12, ge=0, le=100000)
    weekly_search_terms_audit: bool = Field(default=False)
    broad_match_guarded: bool = Field(default=False)
    pmax_brand_excluded: bool = Field(default=False)
    youtube_kids_tv_blocked: bool = Field(default=False)
    gmc_disapproval_rate_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    avg_quality_score: float = Field(default=4.5, ge=1.0, le=10.0)
    landing_page_speed_ok: bool = Field(default=False)
    ad_assets_complete: bool = Field(default=False)
    existing_customers_excluded: bool = Field(default=False)
    consent_mode_v2_verified: bool = Field(default=False)
    emergency_stop_ready: bool = Field(default=False)
    currency: str = Field(default="USD", max_length=10)
    account_name: str = Field(default="Enterprise Google Ads Account", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAccountHealthRequest(BaseModel):
    hard_caps_enforced: bool = Field(default=True)
    paused_default_launches: bool = Field(default=True)
    daily_budget_total: float | None = Field(default=None, gt=0.0, le=10000000.0)
    conversion_tracking_verified: bool = Field(default=True)
    enhanced_conversions_active: bool = Field(default=True)
    offline_crm_connected: bool = Field(default=True)
    weekly_search_terms_audit: bool = Field(default=True)
    broad_match_guarded: bool = Field(default=True)
    pmax_brand_excluded: bool = Field(default=True)
    youtube_kids_tv_blocked: bool = Field(default=True)
    gmc_disapproval_rate_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    avg_quality_score: float = Field(default=7.8, ge=1.0, le=10.0)
    landing_page_speed_ok: bool = Field(default=True)
    ad_assets_complete: bool = Field(default=True)
    existing_customers_excluded: bool = Field(default=True)
    consent_mode_v2_verified: bool = Field(default=True)
    emergency_stop_ready: bool = Field(default=True)
    account_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAuctionInsightsRequest(BaseModel):
    search_impression_share_pct: float = Field(default=34.0, ge=0.0, le=100.0)
    lost_is_budget_pct: float = Field(default=36.0, ge=0.0, le=100.0)
    lost_is_rank_pct: float = Field(default=30.0, ge=0.0, le=100.0)
    abs_top_is_pct: float = Field(default=68.0, ge=0.0, le=100.0)
    competitor_overlap_pct: float = Field(default=72.0, ge=0.0, le=100.0)
    chasing_abs_top_is_ego: bool = Field(default=True)
    brand_campaign_isolated: bool = Field(default=False)
    competitor_conquest_spend_pct: float = Field(default=32.0, ge=0.0, le=100.0)
    cpc_inflation_90d_pct: float = Field(default=34.0, ge=-50.0, le=300.0)
    max_cpc_cap_set: bool = Field(default=False)
    avg_quality_score: float = Field(default=5.0, ge=1.0, le=10.0)
    weekly_auction_insights_review: bool = Field(default=False)
    exact_match_high_intent_share_pct: float = Field(default=28.0, ge=0.0, le=100.0)
    monthly_ad_spend: float = Field(default=6000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Core Non-Brand Search", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAuctionInsightsRequest(BaseModel):
    search_impression_share_pct: float = Field(default=72.0, ge=0.0, le=100.0)
    lost_is_budget_pct: float = Field(default=8.0, ge=0.0, le=100.0)
    lost_is_rank_pct: float = Field(default=16.0, ge=0.0, le=100.0)
    abs_top_is_pct: float = Field(default=38.0, ge=0.0, le=100.0)
    competitor_overlap_pct: float = Field(default=34.0, ge=0.0, le=100.0)
    chasing_abs_top_is_ego: bool = Field(default=False)
    brand_campaign_isolated: bool = Field(default=True)
    competitor_conquest_spend_pct: float = Field(default=8.0, ge=0.0, le=100.0)
    cpc_inflation_90d_pct: float = Field(default=6.0, ge=-50.0, le=300.0)
    max_cpc_cap_set: bool = Field(default=True)
    avg_quality_score: float = Field(default=7.8, ge=1.0, le=10.0)
    weekly_auction_insights_review: bool = Field(default=True)
    exact_match_high_intent_share_pct: float = Field(default=68.0, ge=0.0, le=100.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicDeviceSpeedAuditRequest(BaseModel):
    mobile_lcp_seconds: float = Field(default=5.4, ge=0.3, le=30.0)
    mobile_page_speed_score: int = Field(default=38, ge=0, le=100)
    mobile_cvr_pct: float = Field(default=1.4, ge=0.0, le=100.0)
    desktop_cvr_pct: float = Field(default=4.8, ge=0.1, le=100.0)
    tablet_spend_pct: float = Field(default=18.0, ge=0.0, le=100.0)
    tablet_bid_capped: bool = Field(default=False)
    device_bid_adjustments_set: bool = Field(default=False)
    cta_visible_mobile_fold: bool = Field(default=False)
    form_fields_count: int = Field(default=9, ge=1, le=40)
    sticky_call_or_cta_enabled: bool = Field(default=False)
    click_to_call_tracked: bool = Field(default=False)
    mobile_friendly_tap_targets: bool = Field(default=False)
    ga4_device_funnel_tracked: bool = Field(default=False)
    monthly_cwv_check_active: bool = Field(default=False)
    monthly_ad_spend: float = Field(default=7000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="ApexDental Mobile Search", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceDeviceSpeedAuditRequest(BaseModel):
    mobile_lcp_seconds: float = Field(default=1.9, ge=0.3, le=30.0)
    mobile_page_speed_score: int = Field(default=90, ge=0, le=100)
    mobile_cvr_pct: float = Field(default=4.2, ge=0.0, le=100.0)
    desktop_cvr_pct: float = Field(default=5.0, ge=0.1, le=100.0)
    tablet_spend_pct: float = Field(default=2.0, ge=0.0, le=100.0)
    tablet_bid_capped: bool = Field(default=True)
    device_bid_adjustments_set: bool = Field(default=True)
    cta_visible_mobile_fold: bool = Field(default=True)
    form_fields_count: int = Field(default=3, ge=1, le=40)
    sticky_call_or_cta_enabled: bool = Field(default=True)
    click_to_call_tracked: bool = Field(default=True)
    mobile_friendly_tap_targets: bool = Field(default=True)
    ga4_device_funnel_tracked: bool = Field(default=True)
    monthly_cwv_check_active: bool = Field(default=True)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicLocalCallAuditRequest(BaseModel):
    call_ads_business_hours_only: bool = Field(default=False)
    after_hours_missed_call_pct: float = Field(default=32.0, ge=0.0, le=100.0)
    call_duration_threshold_sec: int = Field(default=10, ge=0, le=600)
    call_recording_or_tracking_active: bool = Field(default=False)
    presence_only_geo_locked: bool = Field(default=False)
    service_radius_miles: float = Field(default=60.0, ge=1.0, le=500.0)
    out_of_area_call_pct: float = Field(default=28.0, ge=0.0, le=100.0)
    gbp_linked_verified: bool = Field(default=False)
    review_rating_stars: float = Field(default=3.8, ge=1.0, le=5.0)
    location_assets_active: bool = Field(default=False)
    local_negatives_count: int = Field(default=8, ge=0, le=50000)
    competitor_and_job_terms_blocked: bool = Field(default=False)
    missed_call_sms_back_active: bool = Field(default=False)
    front_desk_answer_rate_pct: float = Field(default=52.0, ge=0.0, le=100.0)
    monthly_ad_spend: float = Field(default=4500.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="AustinDental Call Ads", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceLocalCallAuditRequest(BaseModel):
    call_ads_business_hours_only: bool = Field(default=True)
    after_hours_missed_call_pct: float = Field(default=2.0, ge=0.0, le=100.0)
    call_duration_threshold_sec: int = Field(default=90, ge=0, le=600)
    call_recording_or_tracking_active: bool = Field(default=True)
    presence_only_geo_locked: bool = Field(default=True)
    service_radius_miles: float = Field(default=15.0, ge=1.0, le=500.0)
    out_of_area_call_pct: float = Field(default=2.0, ge=0.0, le=100.0)
    gbp_linked_verified: bool = Field(default=True)
    review_rating_stars: float = Field(default=4.8, ge=1.0, le=5.0)
    location_assets_active: bool = Field(default=True)
    competitor_and_job_terms_blocked: bool = Field(default=True)
    missed_call_sms_back_active: bool = Field(default=True)
    front_desk_answer_rate_pct: float = Field(default=92.0, ge=0.0, le=100.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicRsaExperimentAuditRequest(BaseModel):
    rsa_ad_strength: str = Field(default="poor", max_length=20)
    unique_headlines_count: int = Field(default=4, ge=1, le=15)
    unique_descriptions_count: int = Field(default=2, ge=1, le=4)
    days_since_copy_refresh: int = Field(default=180, ge=0, le=1000)
    ctr_drop_90d_pct: float = Field(default=28.0, ge=0.0, le=90.0)
    pinned_positions_count: int = Field(default=7, ge=0, le=15)
    ad_rotation_optimized: bool = Field(default=False)
    ab_experiment_running: bool = Field(default=False)
    test_clicks_per_variant: int = Field(default=40, ge=0, le=1000000)
    disapproved_ads_count: int = Field(default=3, ge=0, le=500)
    excessive_caps_or_policy_risk: bool = Field(default=True)
    low_rated_assets_replaced_monthly: bool = Field(default=False)
    active_rsas_per_ad_group: int = Field(default=4, ge=0, le=20)
    monthly_ad_spend: float = Field(default=5500.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="SaaSLead Stale RSAs", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceRsaExperimentAuditRequest(BaseModel):
    rsa_ad_strength: str = Field(default="excellent", max_length=20)
    unique_headlines_count: int = Field(default=14, ge=1, le=15)
    unique_descriptions_count: int = Field(default=4, ge=1, le=4)
    days_since_copy_refresh: int = Field(default=20, ge=0, le=1000)
    ctr_drop_90d_pct: float = Field(default=0.0, ge=0.0, le=90.0)
    pinned_positions_count: int = Field(default=1, ge=0, le=15)
    ad_rotation_optimized: bool = Field(default=True)
    ab_experiment_running: bool = Field(default=True)
    test_clicks_per_variant: int = Field(default=420, ge=0, le=1000000)
    disapproved_ads_count: int = Field(default=0, ge=0, le=500)
    excessive_caps_or_policy_risk: bool = Field(default=False)
    low_rated_assets_replaced_monthly: bool = Field(default=True)
    active_rsas_per_ad_group: int = Field(default=2, ge=0, le=20)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicSeasonalitySurgeAuditRequest(BaseModel):
    promo_window_type: str = Field(default="short_1_to_7d", max_length=24)
    seasonality_adjustment_configured: bool = Field(default=False)
    expected_cvr_lift_pct: float = Field(default=45.0, ge=0.0, le=200.0)
    daily_budget_hike_pct: float = Field(default=120.0, ge=0.0, le=500.0)
    gradual_ramp_days_before: int = Field(default=0, ge=0, le=60)
    hard_max_cpc_or_roas_floor: bool = Field(default=False)
    post_event_rollback_scheduled: bool = Field(default=False)
    promo_extensions_and_countdowns_ready: bool = Field(default=False)
    inventory_and_lp_promo_verified: bool = Field(default=False)
    inventory_buffer_days: int = Field(default=2, ge=0, le=365)
    anomaly_hourly_spend_alert_enabled: bool = Field(default=False)
    emergency_stop_tested: bool = Field(default=False)
    peak_daily_budget: float = Field(default=650.0, gt=0.0, le=10000000.0)
    monthly_ad_spend: float = Field(default=6000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="BFCM Uncapped Surge", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceSeasonalitySurgeAuditRequest(BaseModel):
    promo_window_type: str = Field(default="short_1_to_7d", max_length=24)
    seasonality_adjustment_configured: bool = Field(default=True)
    expected_cvr_lift_pct: float = Field(default=35.0, ge=0.0, le=200.0)
    daily_budget_hike_pct: float = Field(default=20.0, ge=0.0, le=500.0)
    gradual_ramp_days_before: int = Field(default=10, ge=0, le=60)
    hard_max_cpc_or_roas_floor: bool = Field(default=True)
    post_event_rollback_scheduled: bool = Field(default=True)
    promo_extensions_and_countdowns_ready: bool = Field(default=True)
    inventory_and_lp_promo_verified: bool = Field(default=True)
    inventory_buffer_days: int = Field(default=28, ge=0, le=365)
    anomaly_hourly_spend_alert_enabled: bool = Field(default=True)
    emergency_stop_tested: bool = Field(default=True)
    peak_daily_budget: float | None = Field(default=None, gt=0.0, le=10000000.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAgencyCommandAuditRequest(BaseModel):
    active_client_accounts: int = Field(default=18, ge=1, le=500)
    account_managers_count: int = Field(default=1, ge=1, le=100)
    accounts_with_hard_spend_caps_pct: float = Field(default=40.0, ge=0.0, le=100.0)
    paused_default_launch_enforced: bool = Field(default=False)
    qbr_reporting_cadence: str = Field(default="none", max_length=20)
    white_label_automated_reports: bool = Field(default=False)
    avg_client_tenure_months: float = Field(default=4.0, ge=1.0, le=120.0)
    monthly_client_churn_pct: float = Field(default=11.0, ge=0.0, le=100.0)
    rbac_and_client_signoff_trail: bool = Field(default=False)
    onboarding_checklist_standardized: bool = Field(default=False)
    cross_account_anomaly_alerts: bool = Field(default=False)
    blueprint_cloning_enabled: bool = Field(default=False)
    avg_monthly_retainer: float = Field(default=1800.0, gt=0.0, le=10000000.0)
    total_managed_ad_spend: float = Field(default=45000.0, gt=0.0, le=500000000.0)
    currency: str = Field(default="USD", max_length=10)
    agency_portfolio_name: str = Field(default="Overloaded PPC Agency MCC", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAgencyCommandAuditRequest(BaseModel):
    active_client_accounts: int | None = Field(default=None, ge=1, le=500)
    account_managers_count: int = Field(default=2, ge=1, le=100)
    accounts_with_hard_spend_caps_pct: float = Field(default=100.0, ge=0.0, le=100.0)
    paused_default_launch_enforced: bool = Field(default=True)
    qbr_reporting_cadence: str = Field(default="monthly", max_length=20)
    white_label_automated_reports: bool = Field(default=True)
    avg_client_tenure_months: float = Field(default=18.0, ge=1.0, le=120.0)
    monthly_client_churn_pct: float = Field(default=2.0, ge=0.0, le=100.0)
    rbac_and_client_signoff_trail: bool = Field(default=True)
    onboarding_checklist_standardized: bool = Field(default=True)
    cross_account_anomaly_alerts: bool = Field(default=True)
    blueprint_cloning_enabled: bool = Field(default=True)
    avg_monthly_retainer: float = Field(default=2000.0, gt=0.0, le=10000000.0)
    agency_portfolio_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicInstagramFunnelAuditRequest(BaseModel):
    posts_per_week: int = Field(default=12, ge=0, le=42)
    min_hours_between_posts: int = Field(default=6, ge=0, le=168)
    reel_3s_hook_retention_pct: float = Field(default=34.0, ge=0.0, le=100.0)
    draft_approval_gate_enforced: bool = Field(default=False)
    cta_funnel_mode: str = Field(default="none", max_length=24)
    story_link_stickers_weekly: int = Field(default=0, ge=0, le=50)
    carousel_save_rate_pct: float = Field(default=0.8, ge=0.0, le=50.0)
    native_upload_no_watermarks: bool = Field(default=False)
    utm_bio_tracking_enabled: bool = Field(default=False)
    boosted_post_hard_cap_locked: bool = Field(default=False)
    retargeting_audience_synced: bool = Field(default=False)
    monthly_ig_boost_spend: float = Field(default=1500.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    account_handle: str = Field(default="@unstructured.brand", max_length=80)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceInstagramFunnelAuditRequest(BaseModel):
    posts_per_week: int = Field(default=3, ge=0, le=42)
    min_hours_between_posts: int = Field(default=48, ge=0, le=168)
    reel_3s_hook_retention_pct: float = Field(default=72.0, ge=0.0, le=100.0)
    draft_approval_gate_enforced: bool = Field(default=True)
    cta_funnel_mode: str = Field(default="bio_link_sticker", max_length=24)
    story_link_stickers_weekly: int = Field(default=4, ge=0, le=50)
    carousel_save_rate_pct: float = Field(default=4.2, ge=0.0, le=50.0)
    native_upload_no_watermarks: bool = Field(default=True)
    utm_bio_tracking_enabled: bool = Field(default=True)
    boosted_post_hard_cap_locked: bool = Field(default=True)
    retargeting_audience_synced: bool = Field(default=True)
    account_handle: str | None = Field(default=None, max_length=80)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicLeadFormCroAuditRequest(BaseModel):
    form_fields_count: int = Field(default=11, ge=1, le=30)
    spam_protection_mode: str = Field(default="none", max_length=24)
    junk_spam_lead_rate_pct: float = Field(default=38.0, ge=0.0, le=100.0)
    speed_to_lead_minutes: float = Field(default=180.0, ge=0.5, le=10080.0)
    above_fold_cta_and_trust_proof: bool = Field(default=False)
    work_email_or_phone_validation: bool = Field(default=False)
    dedicated_thank_you_conversion_tag: bool = Field(default=False)
    mobile_autofill_and_thumb_cta: bool = Field(default=False)
    multi_step_micro_commitment: bool = Field(default=False)
    crm_instant_autoresponder_sms: bool = Field(default=False)
    qualified_lead_crm_sync: bool = Field(default=False)
    privacy_consent_banner_clean: bool = Field(default=False)
    monthly_ad_spend: float = Field(default=5000.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    landing_page_name: str = Field(default="High-Friction B2B Lead Form", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceLeadFormCroAuditRequest(BaseModel):
    form_fields_count: int = Field(default=4, ge=1, le=30)
    spam_protection_mode: str = Field(default="honeypot_turnstile", max_length=24)
    junk_spam_lead_rate_pct: float = Field(default=2.0, ge=0.0, le=100.0)
    speed_to_lead_minutes: float = Field(default=2.0, ge=0.5, le=10080.0)
    above_fold_cta_and_trust_proof: bool = Field(default=True)
    work_email_or_phone_validation: bool = Field(default=True)
    dedicated_thank_you_conversion_tag: bool = Field(default=True)
    mobile_autofill_and_thumb_cta: bool = Field(default=True)
    multi_step_micro_commitment: bool = Field(default=True)
    crm_instant_autoresponder_sms: bool = Field(default=True)
    qualified_lead_crm_sync: bool = Field(default=True)
    privacy_consent_banner_clean: bool = Field(default=True)
    landing_page_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicBrandDefenseAuditRequest(BaseModel):
    competitors_bidding_on_brand_count: int = Field(default=4, ge=0, le=25)
    organic_rank_one_with_sitelinks: bool = Field(default=False)
    brand_match_isolation_mode: str = Field(default="broad_mixed", max_length=24)
    brand_excluded_from_nonbrand_and_pmax: bool = Field(default=False)
    brand_impression_share_pct: float = Field(default=54.0, ge=0.0, le=100.0)
    brand_cpc_to_nonbrand_ratio_pct: float = Field(default=48.0, ge=1.0, le=150.0)
    manual_cpc_or_target_is_cap_locked: bool = Field(default=False)
    trademark_registered_and_monitoring: bool = Field(default=False)
    brand_support_login_negatives_added: bool = Field(default=False)
    incrementality_holdout_tested: bool = Field(default=False)
    monthly_brand_ad_spend: float = Field(default=2400.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    brand_name: str = Field(default="AcmeCloud SaaS", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceBrandDefenseAuditRequest(BaseModel):
    competitors_bidding_on_brand_count: int = Field(default=2, ge=0, le=25)
    organic_rank_one_with_sitelinks: bool = Field(default=True)
    brand_match_isolation_mode: str = Field(default="exact_only", max_length=24)
    brand_excluded_from_nonbrand_and_pmax: bool = Field(default=True)
    brand_impression_share_pct: float = Field(default=96.0, ge=0.0, le=100.0)
    brand_cpc_to_nonbrand_ratio_pct: float = Field(default=8.0, ge=1.0, le=150.0)
    manual_cpc_or_target_is_cap_locked: bool = Field(default=True)
    trademark_registered_and_monitoring: bool = Field(default=True)
    brand_support_login_negatives_added: bool = Field(default=True)
    incrementality_holdout_tested: bool = Field(default=True)
    brand_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicDisplayPlacementAuditRequest(BaseModel):
    display_inventory_mode: str = Field(default="search_expansion_on", max_length=32)
    mobile_app_spend_share_pct: float = Field(default=44.0, ge=0.0, le=100.0)
    search_display_expansion_disabled: bool = Field(default=False)
    all_141_mobile_app_categories_excluded: bool = Field(default=False)
    parked_domains_and_made_for_ads_blocked: bool = Field(default=False)
    sensitive_content_and_kids_exclusions_active: bool = Field(default=False)
    frequency_cap_impressions_per_day: int = Field(default=0, ge=0, le=50)
    placement_audit_cadence_days: int = Field(default=45, ge=1, le=90)
    viewable_ctr_anomaly_pct: float = Field(default=4.6, ge=0.05, le=25.0)
    monthly_display_ad_spend: float = Field(default=3600.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    campaign_name: str = Field(default="Core Display & Search Expansion", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceDisplayPlacementAuditRequest(BaseModel):
    display_inventory_mode: str = Field(default="limited_strict", max_length=32)
    mobile_app_spend_share_pct: float = Field(default=1.5, ge=0.0, le=100.0)
    search_display_expansion_disabled: bool = Field(default=True)
    all_141_mobile_app_categories_excluded: bool = Field(default=True)
    parked_domains_and_made_for_ads_blocked: bool = Field(default=True)
    sensitive_content_and_kids_exclusions_active: bool = Field(default=True)
    frequency_cap_impressions_per_day: int = Field(default=3, ge=0, le=50)
    placement_audit_cadence_days: int = Field(default=7, ge=1, le=90)
    viewable_ctr_anomaly_pct: float = Field(default=0.55, ge=0.05, le=25.0)
    campaign_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAiTokenomicsAuditRequest(BaseModel):
    model_routing_mode: str = Field(default="unbounded_agent_loops", max_length=32)
    deterministic_precheck_share_pct: float = Field(default=10.0, ge=0.0, le=100.0)
    avg_prompt_context_tokens: int = Field(default=18000, ge=200, le=128000)
    agent_retry_loop_cap_enabled: bool = Field(default=False)
    per_workspace_monthly_token_cap_locked: bool = Field(default=False)
    pre_llm_spend_cap_gate_active: bool = Field(default=False)
    pilot_and_production_budgets_separated: bool = Field(default=False)
    roi_per_task_dashboard_tracked: bool = Field(default=False)
    monthly_llm_api_spend: float = Field(default=1800.0, gt=0.0, le=10000000.0)
    monthly_ad_spend_governed: float = Field(default=15200.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    stack_name: str = Field(default="Unbounded Multi-Agent Marketing Stack", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAiTokenomicsAuditRequest(BaseModel):
    model_routing_mode: str = Field(default="deterministic_plus_tiered", max_length=32)
    deterministic_precheck_share_pct: float = Field(default=85.0, ge=0.0, le=100.0)
    avg_prompt_context_tokens: int = Field(default=1400, ge=200, le=128000)
    agent_retry_loop_cap_enabled: bool = Field(default=True)
    per_workspace_monthly_token_cap_locked: bool = Field(default=True)
    pre_llm_spend_cap_gate_active: bool = Field(default=True)
    pilot_and_production_budgets_separated: bool = Field(default=True)
    roi_per_task_dashboard_tracked: bool = Field(default=True)
    monthly_llm_api_spend: float = Field(default=24.0, gt=0.0, le=10000000.0)
    stack_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAutoApplyGuardAuditRequest(BaseModel):
    aar_autonomy_mode: str = Field(default="full_auto_apply_open", max_length=32)
    active_aar_rules_count: int = Field(default=11, ge=0, le=25)
    search_partners_network_disabled: bool = Field(default=False)
    broad_match_auto_upgrade_disabled: bool = Field(default=False)
    auto_bid_and_budget_raise_disabled: bool = Field(default=False)
    auto_created_assets_and_final_url_expansion_disabled: bool = Field(default=False)
    change_history_google_rep_audit_cadence_days: int = Field(default=45, ge=1, le=90)
    search_partners_spend_share_pct: float = Field(default=24.0, ge=0.0, le=100.0)
    monthly_search_ad_spend: float = Field(default=4560.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    account_name: str = Field(default="Unprotected Auto-Apply Account", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAutoApplyGuardAuditRequest(BaseModel):
    aar_autonomy_mode: str = Field(default="all_off_manual_lock", max_length=32)
    active_aar_rules_count: int = Field(default=0, ge=0, le=25)
    search_partners_network_disabled: bool = Field(default=True)
    broad_match_auto_upgrade_disabled: bool = Field(default=True)
    auto_bid_and_budget_raise_disabled: bool = Field(default=True)
    auto_created_assets_and_final_url_expansion_disabled: bool = Field(default=True)
    change_history_google_rep_audit_cadence_days: int = Field(default=7, ge=1, le=90)
    search_partners_spend_share_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    account_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicDsaUrlGuardAuditRequest(BaseModel):
    dsa_targeting_mode: str = Field(default="entire_domain_open", max_length=32)
    non_converting_url_spend_pct: float = Field(default=34.0, ge=0.0, le=100.0)
    blog_careers_login_legal_excluded: bool = Field(default=False)
    out_of_stock_and_404_urls_blocked: bool = Field(default=False)
    exact_search_keywords_negated_in_dsa: bool = Field(default=False)
    brand_terms_excluded_from_dsa: bool = Field(default=False)
    dsa_search_term_harvest_cadence_days: int = Field(default=35, ge=1, le=90)
    monthly_dsa_ad_spend: float = Field(default=3040.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    domain_name: str = Field(default="acmecloud.io — Entire Domain DSA", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceDsaUrlGuardAuditRequest(BaseModel):
    dsa_targeting_mode: str = Field(default="curated_page_feed_only", max_length=32)
    non_converting_url_spend_pct: float = Field(default=1.0, ge=0.0, le=100.0)
    blog_careers_login_legal_excluded: bool = Field(default=True)
    out_of_stock_and_404_urls_blocked: bool = Field(default=True)
    exact_search_keywords_negated_in_dsa: bool = Field(default=True)
    brand_terms_excluded_from_dsa: bool = Field(default=True)
    dsa_search_term_harvest_cadence_days: int = Field(default=7, ge=1, le=90)
    domain_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicTrackingTemplateAuditRequest(BaseModel):
    tracking_architecture_mode: str = Field(default="redirect_template_legacy", max_length=32)
    ga4_unattributed_direct_share_pct: float = Field(default=36.0, ge=0.0, le=100.0)
    auto_tagging_gclid_enabled: bool = Field(default=False)
    final_url_suffix_valuetrack_standardized: bool = Field(default=False)
    parallel_tracking_redirect_clean: bool = Field(default=False)
    cross_domain_linker_and_checkout_preserved: bool = Field(default=False)
    manual_utm_override_disabled_in_ga4: bool = Field(default=False)
    monthly_tracked_ad_spend: float = Field(default=4560.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    property_name: str = Field(default="Apex SaaS — GA4 & Tracking Template", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceTrackingTemplateAuditRequest(BaseModel):
    tracking_architecture_mode: str = Field(default="auto_tag_plus_suffix", max_length=32)
    ga4_unattributed_direct_share_pct: float = Field(default=3.5, ge=0.0, le=100.0)
    auto_tagging_gclid_enabled: bool = Field(default=True)
    final_url_suffix_valuetrack_standardized: bool = Field(default=True)
    parallel_tracking_redirect_clean: bool = Field(default=True)
    cross_domain_linker_and_checkout_preserved: bool = Field(default=True)
    manual_utm_override_disabled_in_ga4: bool = Field(default=True)
    property_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicConsentModeAuditRequest(BaseModel):
    consent_mode_architecture: str = Field(default="no_consent_mode", max_length=32)
    eea_uk_traffic_share_pct: float = Field(default=48.0, ge=0.0, le=100.0)
    ad_user_data_and_personalization_signals_sent: bool = Field(default=False)
    google_certified_cmp_tcf_v2_active: bool = Field(default=False)
    enhanced_conversions_sha256_hashed_enabled: bool = Field(default=False)
    conversion_modeling_and_url_passthrough_enabled: bool = Field(default=False)
    default_denied_before_tags_fire_verified: bool = Field(default=False)
    monthly_google_ads_spend: float = Field(default=4560.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="GBP", max_length=10)
    property_name: str = Field(default="EuroShop Ltd — EEA/UK Consent & Tagging", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceConsentModeAuditRequest(BaseModel):
    consent_mode_architecture: str = Field(default="advanced_v2_cmp", max_length=32)
    eea_uk_traffic_share_pct: float = Field(default=18.0, ge=0.0, le=100.0)
    ad_user_data_and_personalization_signals_sent: bool = Field(default=True)
    google_certified_cmp_tcf_v2_active: bool = Field(default=True)
    enhanced_conversions_sha256_hashed_enabled: bool = Field(default=True)
    conversion_modeling_and_url_passthrough_enabled: bool = Field(default=True)
    default_denied_before_tags_fire_verified: bool = Field(default=True)
    property_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicAccountStructureAuditRequest(BaseModel):
    structure_architecture_mode: str = Field(default="fragmented_skag", max_length=32)
    active_campaigns_count: int = Field(default=16, ge=1, le=200)
    avg_monthly_conversions_per_campaign: float = Field(default=6.0, ge=0.0, le=10000.0)
    limited_by_budget_campaigns_pct: float = Field(default=55.0, ge=0.0, le=100.0)
    brand_and_nonbrand_campaigns_separated: bool = Field(default=False)
    internal_keyword_overlap_eliminated: bool = Field(default=False)
    shared_budget_waste_guard_locked: bool = Field(default=False)
    monthly_account_ad_spend: float = Field(default=4560.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    account_name: str = Field(default="NorthStar Retail — Fragmented SKAG Sprawl", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceAccountStructureAuditRequest(BaseModel):
    structure_architecture_mode: str = Field(default="consolidated_hagakure", max_length=32)
    active_campaigns_count: int = Field(default=3, ge=1, le=200)
    avg_monthly_conversions_per_campaign: float = Field(default=48.0, ge=0.0, le=10000.0)
    limited_by_budget_campaigns_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    brand_and_nonbrand_campaigns_separated: bool = Field(default=True)
    internal_keyword_overlap_eliminated: bool = Field(default=True)
    shared_budget_waste_guard_locked: bool = Field(default=True)
    account_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class PublicClickFraudAuditRequest(BaseModel):
    click_shield_mode: str = Field(default="unprotected_open_clicks", max_length=32)
    invalid_and_bot_click_share_pct: float = Field(default=24.0, ge=0.0, le=100.0)
    ip_exclusions_and_competitor_ips_blocked: bool = Field(default=False)
    datacenter_vpn_and_bot_farms_filtered: bool = Field(default=False)
    geo_presence_only_blocking_foreign_farms: bool = Field(default=False)
    zero_scroll_bounce_velocity_alerts_active: bool = Field(default=False)
    monthly_invalid_click_refund_audit_active: bool = Field(default=False)
    monthly_google_ads_spend: float = Field(default=4560.0, gt=0.0, le=100000000.0)
    currency: str = Field(default="USD", max_length=10)
    account_name: str = Field(default="Metro Locksmiths — High-CPC Unprotected Search", max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class WorkspaceClickFraudAuditRequest(BaseModel):
    click_shield_mode: str = Field(default="locked_ip_and_geo_shield", max_length=32)
    invalid_and_bot_click_share_pct: float = Field(default=2.0, ge=0.0, le=100.0)
    ip_exclusions_and_competitor_ips_blocked: bool = Field(default=True)
    datacenter_vpn_and_bot_farms_filtered: bool = Field(default=True)
    geo_presence_only_blocking_foreign_farms: bool = Field(default=True)
    zero_scroll_bounce_velocity_alerts_active: bool = Field(default=True)
    monthly_invalid_click_refund_audit_active: bool = Field(default=True)
    account_name: str | None = Field(default=None, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=100)


class LoginUserRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    workspace_id: str | None = Field(default=None, max_length=48)
    plan_tier: str = Field(default="FREE")
    max_monthly_budget: float = Field(default=25000.0, gt=0)
    max_daily_budget: float = Field(default=1000.0, gt=0)


class WorkspaceCloneRequest(BaseModel):
    new_name: str = Field(..., min_length=1, max_length=80)
    new_workspace_id: str | None = Field(default=None, max_length=48)
    plan_tier: str | None = Field(default=None, max_length=20)
    copy_budget_caps: bool = Field(default=True)
    copy_brand_profile: bool = Field(default=True)


class WorkspaceBlueprintImportRequest(BaseModel):
    blueprint: dict
    new_name: str = Field(..., min_length=1, max_length=80)
    new_workspace_id: str | None = Field(default=None, max_length=48)
    plan_tier: str = Field(default="FREE", max_length=20)
    apply_brand_defaults: bool = Field(default=True)


class WorkspaceGuardrailVerifyRequest(BaseModel):
    requested_monthly: float = Field(..., ge=-1000000.0, le=100000000.0)
    landing_url: str = Field(default="", max_length=500)
    rsa_headline: str = Field(default="Guardrail-First Ads SaaS", max_length=160)
    target_keywords: list[str] = Field(default_factory=list, max_length=100)
    emergency_stop: bool = Field(default=False)
    instagram_human_approved: bool = Field(default=False)


class WorkspaceSettingsUpdateRequest(BaseModel):
    business_name: str | None = Field(default=None, min_length=1, max_length=80)
    product: str | None = Field(default=None, max_length=1000)
    audience: str | None = Field(default=None, max_length=400)
    goal: str | None = Field(default=None, max_length=80)
    monthly_budget: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=10)
    landing_url: str | None = Field(default=None, max_length=300)
    max_monthly_budget: float | None = Field(default=None, ge=1000)
    max_daily_budget: float | None = Field(default=None, ge=100)


class WorkspacePlanUpdateRequest(BaseModel):
    plan_tier: str = Field(..., min_length=3, max_length=20)


class WorkspaceIntegrationsUpdateRequest(BaseModel):
    instagram_account_id: str | None = Field(default=None, max_length=64)
    instagram_access_token: str | None = Field(default=None, max_length=512)
    google_ads_customer_id: str | None = Field(default=None, max_length=32)
    google_ads_login_customer_id: str | None = Field(default=None, max_length=32)
    google_ads_refresh_token: str | None = Field(default=None, max_length=1024)


class BillingWebhookRequest(BaseModel):
    event_id: str = Field(..., min_length=2, max_length=120)
    workspace_id: str = Field(..., min_length=1, max_length=64)
    plan_tier: str = Field(..., min_length=3, max_length=20)
    status: str = Field(default="PAID", max_length=20)
    provider: str = Field(default="razorpay", max_length=32)
    amount_minor: int = Field(default=0, ge=0)
    currency: str = Field(default="INR", max_length=10)


class BusinessInput(BaseModel):
    name: str = Field(..., min_length=1)
    product: str = Field(..., min_length=1)
    audience: str = Field(default="")
    goal: str = Field(default="Generate Leads")
    monthly_budget: float = Field(..., ge=0)
    currency: str = Field(default="USD")


class WorkflowRunRequest(BaseModel):
    workspace_id: str = Field(default=DEFAULT_WORKSPACE_ID)
    business: BusinessInput
    max_monthly: float = Field(default=25000.0, gt=0)
    max_daily: float = Field(default=1000.0, gt=0)
    strategy_name: str = Field(default=MARKETING_STRATEGIES[0]["name"])
    google_ads_share: int = Field(default=45, ge=10, le=90)
    agent_notes: str = Field(default="")
    emergency_stop: bool = Field(default=False)
    conversation_id: str | None = Field(default=None, max_length=64)
    optimize_context: bool = Field(default=True)


class SpendLeakAuditRequest(BaseModel):
    monthly_spend: float = Field(..., gt=0)
    avg_cpc: float = Field(..., gt=0)
    ctr_percent: float = Field(default=1.8, ge=0, le=100)
    conversion_rate_percent: float = Field(default=2.0, ge=0, le=100)
    keywords: str | list[str] = Field(default="")
    currency: str = Field(default="USD", max_length=10)
    industry: str = Field(default="SaaS / B2B", max_length=64)
    workspace_id: str | None = Field(default=None, max_length=64)


class BudgetPacingRequest(BaseModel):
    monthly_budget_cap: float = Field(..., gt=0)
    spend_to_date: float = Field(..., ge=0)
    current_day: int = Field(..., ge=1, le=31)
    days_in_month: int = Field(default=30, ge=28, le=31)
    conversions_to_date: int = Field(default=0, ge=0)
    currency: str = Field(default="USD", max_length=10)
    workspace_id: str | None = Field(default=None, max_length=64)


class LandingPageAuditRequest(BaseModel):
    landing_url: str = Field(..., min_length=4, max_length=500)
    target_keyword: str = Field(..., min_length=1, max_length=200)
    ad_headline: str = Field(..., min_length=1, max_length=120)
    page_h1: str = Field(..., min_length=1, max_length=250)
    page_cta: str = Field(default="", max_length=120)
    page_copy: str = Field(default="", max_length=2000)
    form_fields_count: int = Field(default=3, ge=0, le=30)
    has_social_proof: bool = Field(default=True)
    workspace_id: str | None = Field(default=None, max_length=64)


class AgencyProposalRequest(BaseModel):
    prospect_name: str = Field(..., min_length=1, max_length=120)
    agency_name: str = Field(default="StrataMark AI Partner", max_length=120)
    industry: str = Field(default="SaaS / B2B", max_length=64)
    currency: str = Field(default="USD", max_length=10)
    monthly_ad_spend: float = Field(default=2500.0, ge=0)
    current_retainer: float = Field(default=1500.0, ge=0)
    stratamark_plan: str = Field(default="AGENCY", max_length=20)
    spend_leak_report: dict | None = Field(default=None)
    pacing_report: dict | None = Field(default=None)
    landing_report: dict | None = Field(default=None)
    notes: str = Field(default="", max_length=1000)


class RsaCopyAuditRequest(BaseModel):
    final_url: str = Field(..., min_length=4, max_length=500)
    headlines: list[str] = Field(..., min_length=1, max_length=15)
    descriptions: list[str] = Field(..., min_length=1, max_length=4)
    path1: str = Field(default="", max_length=30)
    path2: str = Field(default="", max_length=30)
    workspace_id: str | None = Field(default=None, max_length=64)


class KeywordCleanerRequest(BaseModel):
    raw_keywords: str | list[str] = Field(...)
    campaign_name: str = Field(default="High-Intent Search Campaign", max_length=120)
    ad_group: str = Field(default="Core Buyer Terms", max_length=120)
    include_exact: bool = Field(default=True)
    include_phrase: bool = Field(default=True)
    auto_split_negatives: bool = Field(default=True)
    workspace_id: str | None = Field(default=None, max_length=64)


class RoasProfitRequest(BaseModel):
    avg_order_value: float = Field(..., gt=0)
    gross_margin_pct: float = Field(..., gt=0, le=100)
    conversion_rate_pct: float = Field(..., gt=0, le=100)
    monthly_ad_spend: float = Field(default=2000.0, ge=0)
    current_cpc: float = Field(default=2.5, gt=0)
    currency: str = Field(default="USD", max_length=10)
    workspace_id: str | None = Field(default=None, max_length=64)


class UtmLinksRequest(BaseModel):
    base_url: str = Field(..., min_length=8, max_length=500)
    campaign_name: str = Field(default="q1_launch", max_length=100)
    content_label: str = Field(default="", max_length=100)
    keyword_term: str = Field(default="", max_length=100)
    workspace_id: str | None = Field(default=None, max_length=64)


class InstagramHealthAuditRequest(BaseModel):
    followers: int = Field(..., gt=0, le=500_000_000)
    avg_likes: float = Field(..., ge=0)
    avg_comments: float = Field(default=0.0, ge=0)
    avg_saves_shares: float = Field(default=0.0, ge=0)
    weekly_reels: int = Field(default=2, ge=0, le=21)
    weekly_carousels: int = Field(default=1, ge=0, le=21)
    cta_mode: str = Field(default="LINK_IN_BIO", max_length=32)
    workspace_id: str | None = Field(default=None, max_length=64)


class BudgetSplitRequest(BaseModel):
    monthly_budget: float = Field(..., ge=50, le=10_000_000)
    goal: str = Field(default="LEADS", max_length=32)
    business_type: str = Field(default="LOCAL_SERVICE", max_length=32)
    currency: str = Field(default="USD", max_length=10)
    avg_cpc: float = Field(default=2.5, gt=0, le=1000)
    has_video_assets: bool = Field(default=True)
    hard_daily_cap_override: float | None = Field(default=None, gt=0, le=500_000)
    workspace_id: str | None = Field(default=None, max_length=64)


class PreflightAuditRequest(BaseModel):
    business_name: str = Field(..., min_length=1, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=120)
    currency: str = Field(default="USD", max_length=10)
    monthly_budget_cap: float = Field(default=2000.0, gt=0, le=10_000_000)
    checks: dict[str, bool] = Field(default_factory=dict)
    workspace_id: str | None = Field(default=None, max_length=64)


class CompetitorMatrixRequest(BaseModel):
    brand_name: str = Field(..., min_length=1, max_length=100)
    your_offer: str = Field(..., min_length=1, max_length=200)
    your_price_monthly: float = Field(..., ge=0, le=1_000_000)
    your_usp: str = Field(default="", max_length=200)
    competitor_1_name: str = Field(..., min_length=1, max_length=100)
    competitor_1_price: float = Field(..., ge=0, le=1_000_000)
    competitor_1_weakness: str = Field(default="", max_length=200)
    competitor_2_name: str = Field(default="", max_length=100)
    competitor_2_price: float = Field(default=0.0, ge=0, le=1_000_000)
    competitor_2_weakness: str = Field(default="", max_length=200)
    currency: str = Field(default="USD", max_length=10)
    workspace_id: str | None = Field(default=None, max_length=64)


class WeeklyDigestRequest(BaseModel):
    workspace_name: str = Field(..., min_length=1, max_length=120)
    agency_name: str = Field(default="StrataMark AI", max_length=120)
    currency: str = Field(default="USD", max_length=10)
    kpi_snapshot: dict | None = Field(default=None)
    spend_leak_report: dict | None = Field(default=None)
    pacing_report: dict | None = Field(default=None)
    ig_health_report: dict | None = Field(default=None)
    runs_count: int = Field(default=0, ge=0)
    drafts_count: int = Field(default=0, ge=0)
    leads_count: int = Field(default=0, ge=0)
    activity_events: list[dict] | None = Field(default=None)


class LeadCaptureRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    name: str = Field(default="", max_length=100)
    source: str = Field(default="public_site", max_length=64)
    currency: str = Field(default="USD", max_length=10)
    monthly_ad_spend: float = Field(default=0.0, ge=0)
    notes: str = Field(default="", max_length=400)


class WorkspaceMemberInviteRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    full_name: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="EDITOR", max_length=20)


class WorkspaceMemberRoleRequest(BaseModel):
    role: str = Field(..., min_length=4, max_length=20)


class NegativeKeywordsAddRequest(BaseModel):
    keywords: str | list[str] = Field(...)
    match_type: str = Field(default="PHRASE", max_length=16)
    category: str = Field(default="General", max_length=64)


class WorkspaceAlertRulesUpdateRequest(BaseModel):
    budget_warn_pct: float | None = Field(default=None, ge=10.0, le=99.0)
    budget_critical_pct: float | None = Field(default=None, ge=11.0, le=100.0)
    min_ctr_pct: float | None = Field(default=None, ge=0.0, le=50.0)
    min_health_score: int | None = Field(default=None, ge=0, le=100)
    max_cpa: float | None = Field(default=None, ge=0.0, le=1_000_000.0)
    auto_freeze_on_critical: bool | None = Field(default=None)


class WorkspaceAlertEvaluateRequest(BaseModel):
    current_spend: float = Field(default=0.0, ge=0.0)
    ctr_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    health_score: int | None = Field(default=None, ge=0, le=100)
    current_cpa: float | None = Field(default=None, ge=0.0)
    monthly_budget_cap: float | None = Field(default=None, gt=0.0)


class CampaignSignoffCreateRequest(BaseModel):
    campaign_name: str = Field(..., min_length=1, max_length=140)
    approver_name: str = Field(..., min_length=1, max_length=100)
    channel: str = Field(default="Google Ads", max_length=32)
    approver_role: str = Field(default="OWNER", max_length=16)
    monthly_cap: float | None = Field(default=None, gt=0.0)
    daily_cap: float | None = Field(default=None, gt=0.0)
    preflight_score: int = Field(default=100, ge=0, le=100)
    notes: str = Field(default="", max_length=400)


class StrategyTemplateCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    vertical: str = Field(default="General", max_length=64)
    goal: str = Field(default="Generate Leads", max_length=80)
    google_ads_share: int = Field(default=60, ge=10, le=90)
    positioning: str = Field(default="", max_length=300)
    offer: str = Field(default="", max_length=240)
    default_negative_pack: str = Field(default="Free & Bargain Hunters", max_length=80)
    notes: str = Field(default="", max_length=400)


class WorkspaceWebhookUpdateRequest(BaseModel):
    endpoint_url: str = Field(..., min_length=8, max_length=512)
    channel_type: str = Field(default="generic", max_length=32)
    events: list[str] | None = Field(default=None)
    signing_secret: str | None = Field(default=None, max_length=256)
    enabled: bool = Field(default=True)


class WorkspaceWebhookTestRequest(BaseModel):
    event_type: str = Field(default="ALERT_CRITICAL_TRIGGERED", max_length=64)
    sample_payload: dict | None = Field(default=None)


class WorkspaceDigestScheduleUpdateRequest(BaseModel):
    enabled: bool = Field(default=True)
    day_of_week: str = Field(default="MONDAY", max_length=16)
    send_hour_utc: int = Field(default=9, ge=0, le=23)
    recipients: list[str] | str = Field(default_factory=list)
    include_spend_leaks: bool = Field(default=True)
    include_cap_history: bool = Field(default=True)
    include_signoffs: bool = Field(default=True)
    include_webhook_status: bool = Field(default=True)


class WorkspaceDigestPreviewRequest(BaseModel):
    agency_name: str = Field(default="StrataMark AI", max_length=120)


class WorkspaceApiKeyCreateRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=80)
    scope: str = Field(default="READ_ONLY", max_length=20)


def _check_api_key(request: Request) -> JSONResponse | None:
    expected = (os.getenv("STRATAMARK_API_KEY") or "").strip()
    if not expected:
        return None
    provided = (request.headers.get("X-API-Key") or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        return JSONResponse(
            {"error": "Unauthorized: valid X-API-Key header required."},
            status_code=401,
        )
    return None


async def _parse_json_body(request: Request) -> tuple[dict | None, JSONResponse | None]:
    try:
        data = await request.json()
    except (json.JSONDecodeError, ValueError):
        return None, JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
    if not isinstance(data, dict):
        return None, JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    return data, None


async def health(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "StrataMark AI API",
            "version": API_VERSION,
            "storage": get_storage_status(get_default_db_path()),
            "telemetry": get_telemetry_status(),
        }
    )


async def readiness_launch_checklist(request: Request) -> JSONResponse:
    """Public secret-free guardrail & launch readiness endpoint for status.html and audits."""
    db_path = get_default_db_path()
    checklist = get_launch_readiness_checklist(db_path=db_path)
    spec_paths = build_openapi_spec(version=API_VERSION).get("paths", {})
    payload = {
        **checklist,
        "service": "StrataMark AI API",
        "version": API_VERSION,
        "openapi_endpoints_count": len(spec_paths),
        "storage": get_storage_status(db_path),
        "telemetry": get_telemetry_status(),
    }
    return JSONResponse(payload, status_code=200)


async def metrics_public_summary_get(request: Request) -> JSONResponse:
    """Public secret-free milestone & platform telemetry endpoint (50th OpenAPI route)."""
    db_path = get_default_db_path()
    readiness = get_launch_readiness_checklist(db_path=db_path)
    spec = build_openapi_spec(version=API_VERSION)
    paths_count = len(spec.get("paths", {}))
    return JSONResponse(
        {
            "service": "StrataMark AI",
            "version": API_VERSION,
            "milestones": {
                "openapi_endpoints": paths_count,
                "seo_indexed_pages": readiness["counts"]["seo_pages_count"],
                "automated_ci_tests": readiness["counts"]["automated_ci_tests_count"],
                "free_browser_tools": readiness["counts"]["free_tools_count"],
                "specialized_ai_agents": readiness["counts"]["ai_agents_count"],
                "monthly_cloud_infra_usd": 0,
            },
            "guardrails_locked": {
                "hard_spend_caps": True,
                "google_ads_default_status": "PAUSED",
                "instagram_default_status": "DRAFT",
                "fernet_vault_encrypted": True,
                "ssrf_webhook_guard": True,
                "scoped_api_keys_sha256": True,
            },
            "supported_currencies": ["USD", "GBP", "EUR", "INR"],
            "launch_status": readiness["launch_status"],
            "readiness_score": readiness["readiness_score"],
            "links": {
                "website": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/",
                "benchmarks": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/benchmarks.html",
                "negative_packs": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/negatives.html",
                "templates": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/templates.html",
                "checklist": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/checklist.html",
                "roi_proof": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/roi-proof.html",
                "guided_demo": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/demo.html",
                "anomaly_guard": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/anomaly.html",
                "guardrails_ribbon": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/guardrails.html",
                "proposal_builder": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/proposal.html",
                "quality_score_simulator": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/quality-score.html",
                "qbr_scorecard": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/qbr.html",
                "search_terms_miner": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/search-terms.html",
                "negative_conflicts": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/conflicts.html",
                "bid_strategy_advisor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/bidding.html",
                "ad_assets_grader": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ad-assets.html",
                "ad_groups_grader": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ad-groups.html",
                "schedule_geo_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/schedule-geo.html",
                "conversion_health_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/conversion-health.html",
                "pmax_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/pmax-audit.html",
                "shopping_feed_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/shopping-audit.html",
                "youtube_placement_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/youtube-guard.html",
                "audience_hygiene_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/audience-audit.html",
                "offline_crm_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/offline-crm-audit.html",
                "broad_match_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/broad-match-audit.html",
                "account_health_scorecard": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/account-health.html",
                "auction_insights_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/auction-insights.html",
                "device_speed_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/device-speed-audit.html",
                "local_call_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/local-call-audit.html",
                "rsa_experiment_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/rsa-experiment-audit.html",
                "seasonality_surge_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/seasonality-guard.html",
                "agency_command_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/agency-command.html",
                "instagram_funnel_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/instagram-funnel-audit.html",
                "lead_form_cro_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/lead-form-cro-audit.html",
                "brand_defense_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/brand-defense-audit.html",
                "display_placement_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/display-placement-audit.html",
                "ai_tokenomics_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/ai-tokenomics-audit.html",
                "auto_apply_guard_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/auto-apply-guard.html",
                "dsa_url_guard_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/dsa-url-guard.html",
                "tracking_template_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/utm-tracking-audit.html",
                "consent_mode_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/consent-mode-audit.html",
                "account_structure_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/account-structure-audit.html",
                "click_fraud_auditor": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/click-fraud-audit.html",
                "sandbox": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/sandbox.html",
                "embed_widget": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/embed.html",
                "status": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/status.html",
                "product_hunt": "https://www.producthunt.com/products/stratamark-ai",
            },
        },
        status_code=200,
    )


async def public_negative_packs_get(request: Request) -> Response:
    """Public CORS-enabled catalog of curated Google Ads negative keyword packs (JSON or ?format=csv)."""
    vertical = request.query_params.get("vertical")
    catalog = list_public_negative_packs(vertical=vertical)
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "csv":
        campaign_name = str(request.query_params.get("campaign_name") or "StrataMark AI - Negative Packs").strip()[:100]
        match_type = str(request.query_params.get("match_type") or "PHRASE").strip().upper()
        if match_type not in ("EXACT", "PHRASE", "BROAD"):
            match_type = "PHRASE"
        seen: set[str] = set()
        items: list[dict] = []
        for pack in catalog["packs"]:
            for kw in pack["keywords"]:
                low = kw.lower()
                if low not in seen:
                    seen.add(low)
                    items.append({"keyword": low, "match_type": match_type})
        csv_doc = build_workspace_negative_library_csv(campaign_name, items)
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="stratamark-negative-packs.csv"'},
        )
    return JSONResponse({"version": API_VERSION, **catalog}, status_code=200)


async def public_utm_presets_get(request: Request) -> JSONResponse:
    """Public CORS-enabled GA4 multi-channel UTM & Google Ads ValueTrack preset URL generator."""
    base_url = str(request.query_params.get("url") or "https://example.com/").strip()
    campaign = str(request.query_params.get("campaign") or "launch-2026").strip()
    channel = request.query_params.get("channel")
    data = list_public_utm_presets(base_url=base_url, campaign=campaign, channel=channel)
    return JSONResponse({"version": API_VERSION, **data}, status_code=200)


async def public_launch_rubric_get(request: Request) -> JSONResponse:
    """Public CORS-enabled 10-point StrataMark Pre-Launch Safety Rubric."""
    return JSONResponse({"version": API_VERSION, **list_public_launch_rubric()}, status_code=200)


async def public_before_after_scenarios_get(request: Request) -> JSONResponse:
    """Public CORS-enabled multi-currency Before vs. After Spend-Leak benchmark models."""
    currency = str(request.query_params.get("currency") or "USD").strip().upper()
    vertical = request.query_params.get("vertical")
    data = list_public_before_after_scenarios(currency=currency, vertical=vertical)
    return JSONResponse({"version": API_VERSION, **data}, status_code=200)


async def public_guided_demo_get(request: Request) -> JSONResponse:
    """Public CORS-enabled 4-step 60-Second Interactive Safety Walkthrough specification."""
    currency = str(request.query_params.get("currency") or "USD").strip().upper()
    data = list_public_guided_demo_steps(currency=currency)
    return JSONResponse({"version": API_VERSION, **data}, status_code=200)


async def public_anomaly_check_post(request: Request) -> JSONResponse:
    """Public CORS-enabled zero-login Google Ads Spend Surge, CPC Spike & CVR Crash detector."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAnomalyCheckRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    report = evaluate_ad_spend_anomaly(
        daily_budget_cap=req.daily_budget_cap,
        today_spend=req.today_spend,
        baseline_cpc=req.baseline_cpc,
        current_cpc=req.current_cpc,
        baseline_ctr_pct=req.baseline_ctr_pct,
        current_ctr_pct=req.current_ctr_pct,
        baseline_cvr_pct=req.baseline_cvr_pct,
        current_cvr_pct=req.current_cvr_pct,
        currency=req.currency,
        campaign_name=req.campaign_name,
    )
    return JSONResponse({"version": API_VERSION, "anomaly": report}, status_code=200)


def _parse_bool_query(raw_val: str | None, default: bool = False) -> bool:
    if raw_val is None:
        return default
    low = str(raw_val).strip().lower()
    if low in ("1", "true", "yes", "on"):
        return True
    if low in ("0", "false", "no", "off"):
        return False
    return default


async def public_guardrail_status_preview_get(request: Request) -> Response:
    """Public CORS-enabled Live Guardrail Status Ribbon & embeddable SVG badge preview (?format=json|svg|html)."""
    qp = request.query_params
    try:
        max_monthly = float(qp.get("max_monthly_budget") or 3000.0)
        max_daily = float(qp.get("max_daily_budget") or 100.0)
        conn_ch = int(qp.get("connected_channels") or 2)
        neg_cnt = int(qp.get("negative_keywords_count") or 42)
    except ValueError:
        return JSONResponse({"error": "Numeric budget/count query parameters must be valid numbers."}, status_code=422)

    status_doc = build_public_guardrail_status_preview(
        workspace_name=str(qp.get("workspace_name") or "StrataMark Demo Workspace"),
        currency=str(qp.get("currency") or "USD"),
        max_monthly_budget=max_monthly,
        max_daily_budget=max_daily,
        emergency_stop=_parse_bool_query(qp.get("emergency_stop"), False),
        connected_channels=conn_ch,
        negative_keywords_count=neg_cnt,
        auto_freeze_on_critical=_parse_bool_query(qp.get("auto_freeze_on_critical"), True),
    )
    svg_doc = build_guardrail_status_badge_svg(status_doc)
    fmt = str(qp.get("format", "json")).strip().lower()
    if fmt == "svg":
        return Response(content=svg_doc, media_type="image/svg+xml; charset=utf-8")
    if fmt == "html":
        html_doc = build_workspace_guardrail_status_html(status_doc, agency_name="StrataMark AI")
        return Response(content=html_doc, media_type="text/html; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "guardrail_status": status_doc, "badge_svg": svg_doc},
        status_code=200,
    )


async def workspace_guardrail_status_get(request: Request) -> Response:
    """Read live always-visible Workspace Guardrail Status Ribbon telemetry (?format=json|html|svg)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    qp = request.query_params
    estop = _parse_bool_query(qp.get("emergency_stop"), False)
    try:
        status_doc = build_workspace_guardrail_status(
            workspace_id=wid,
            emergency_stop=estop,
            db_path=get_default_db_path(),
        )
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    agency_name = str(qp.get("agency_name") or "StrataMark AI").strip()[:100] or "StrataMark AI"
    svg_doc = build_guardrail_status_badge_svg(status_doc)
    html_doc = build_workspace_guardrail_status_html(status_doc, agency_name=agency_name)
    slug = safe_export_slug(status_doc.get("workspace_name") or wid)
    filename = f"{slug}-guardrail-status-card.html"
    fmt = str(qp.get("format", "json")).strip().lower()
    if fmt == "svg":
        return Response(content=svg_doc, media_type="image/svg+xml; charset=utf-8")
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "agency_name": agency_name,
            "filename": filename,
            "guardrail_status": status_doc,
            "badge_svg": svg_doc,
            "html": html_doc,
        },
        status_code=200,
    )


async def public_proposal_deck_post(request: Request) -> Response:
    """Public CORS-enabled zero-login 10-Second Client Google Ads Proposal Deck generator (?format=json|html|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicProposalDeckRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)

    deck = build_public_client_proposal_deck(
        agency_name=req.agency_name,
        client_name=req.client_name,
        vertical=req.vertical,
        currency=req.currency,
        monthly_ad_spend=req.monthly_ad_spend,
        current_waste_pct=req.current_waste_pct,
        proposed_retainer=req.proposed_retainer,
        google_ads_share_pct=req.google_ads_share_pct,
        negative_keywords_planned=req.negative_keywords_planned,
    )
    html_doc = build_client_proposal_deck_html(deck)
    slug = safe_export_slug(deck.get("client_name") or "client")
    filename = f"{slug}-google-ads-proposal-deck.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=deck["markdown_proposal"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "proposal_deck": deck, "html": html_doc},
        status_code=200,
    )


async def workspace_proposal_deck_post(request: Request) -> Response:
    """Generate a secret-free white-label 10-Second Client Proposal Deck for one workspace (?format=json|html|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceProposalDeckRequest(**body)
        deck = build_workspace_proposal_deck(
            workspace_id=wid,
            agency_name=req.agency_name,
            vertical=req.vertical,
            proposed_retainer=req.proposed_retainer,
            current_waste_pct=req.current_waste_pct,
            google_ads_share_pct=req.google_ads_share_pct,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_client_proposal_deck_html(deck)
    slug = safe_export_slug(deck.get("client_name") or wid)
    filename = f"{slug}-google-ads-proposal-deck.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=deck["markdown_proposal"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "proposal_deck": deck,
            "html": html_doc,
        },
        status_code=200,
    )


async def public_quality_score_audit_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Quality Score & CPC Savings simulator (?format=json|html|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicQualityScoreRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)

    audit = evaluate_google_ads_quality_score(
        campaign_name=req.campaign_name,
        currency=req.currency,
        monthly_ad_spend=req.monthly_ad_spend,
        current_cpc=req.current_cpc,
        conversion_rate_pct=req.conversion_rate_pct,
        expected_ctr=req.expected_ctr,
        ad_relevance=req.ad_relevance,
        landing_page_experience=req.landing_page_experience,
        target_quality_score=req.target_quality_score,
        current_quality_score_override=req.current_quality_score_override,
    )
    agency_name = str(req.agency_name or "StrataMark AI").strip()[:100] or "StrataMark AI"
    html_doc = build_quality_score_action_plan_html(audit, agency_name=agency_name)
    slug = safe_export_slug(audit.get("campaign_name") or "campaign")
    filename = f"{slug}-quality-score-action-plan.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=audit["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "quality_score_audit": audit, "html": html_doc},
        status_code=200,
    )


async def workspace_quality_score_audit_post(request: Request) -> Response:
    """Run a secret-free Quality Score & CPC Savings audit for one workspace (?format=json|html|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceQualityScoreRequest(**body)
        audit = run_workspace_quality_score_audit(
            workspace_id=wid,
            current_cpc=req.current_cpc,
            conversion_rate_pct=req.conversion_rate_pct,
            expected_ctr=req.expected_ctr,
            ad_relevance=req.ad_relevance,
            landing_page_experience=req.landing_page_experience,
            target_quality_score=req.target_quality_score,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    agency_name = str(req.agency_name or "StrataMark AI").strip()[:100] or "StrataMark AI"
    html_doc = build_quality_score_action_plan_html(audit, agency_name=agency_name)
    slug = safe_export_slug(audit.get("workspace_name") or wid)
    filename = f"{slug}-quality-score-action-plan.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=audit["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "agency_name": agency_name,
            "filename": filename,
            "quality_score_audit": audit,
            "html": html_doc,
        },
        status_code=200,
    )


async def public_qbr_scorecard_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Quarterly Business Review (QBR) Executive Scorecard (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicQbrScorecardRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)

    qbr = build_public_qbr_scorecard(
        agency_name=req.agency_name,
        client_name=req.client_name,
        quarter_label=req.quarter_label,
        currency=req.currency,
        quarterly_budget_cap=req.quarterly_budget_cap,
        quarterly_actual_spend=req.quarterly_actual_spend,
        quarterly_revenue=req.quarterly_revenue,
        quarterly_conversions=req.quarterly_conversions,
        waste_blocked_amount=req.waste_blocked_amount,
        campaigns_launched_paused=req.campaigns_launched_paused,
        ig_posts_approved_draft=req.ig_posts_approved_draft,
        emergency_stops_triggered=req.emergency_stops_triggered,
    )
    html_doc = build_qbr_scorecard_html(qbr)
    csv_doc = build_qbr_scorecard_csv(qbr)
    slug = safe_export_slug(qbr.get("client_name") or "client")
    filename = f"{slug}-qbr-executive-scorecard.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-qbr-scorecard.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=qbr["markdown_qbr"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "qbr_scorecard": qbr, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_qbr_scorecard_post(request: Request) -> Response:
    """Generate a secret-free white-label Boardroom QBR Scorecard for one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceQbrScorecardRequest(**body)
        qbr = build_workspace_qbr_scorecard(
            workspace_id=wid,
            quarter_label=req.quarter_label,
            agency_name=req.agency_name,
            quarterly_actual_spend=req.quarterly_actual_spend,
            quarterly_revenue=req.quarterly_revenue,
            quarterly_conversions=req.quarterly_conversions,
            waste_blocked_amount=req.waste_blocked_amount,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_qbr_scorecard_html(qbr)
    csv_doc = build_qbr_scorecard_csv(qbr)
    slug = safe_export_slug(qbr.get("client_name") or wid)
    filename = f"{slug}-qbr-executive-scorecard.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-qbr-scorecard.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=qbr["markdown_qbr"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "qbr_scorecard": qbr,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_search_terms_miner_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Search Terms Waste Miner (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicSearchTermsMinerRequest(**body)
        report = analyze_search_terms_report(
            search_terms=req.search_terms,
            currency=req.currency,
            target_cpa=req.target_cpa,
            min_zero_conv_spend=req.min_zero_conv_spend,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_search_terms_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_search_terms_negatives_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "search-terms")
    filename = f"{slug}-search-terms-waste-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-negative-keywords.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "search_terms_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_search_terms_audit_post(request: Request) -> Response:
    """Run a secret-free Google Ads Search Terms Waste Miner for one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceSearchTermsAuditRequest(**body)
        report = run_workspace_search_terms_audit(
            workspace_id=wid,
            search_terms=req.search_terms,
            target_cpa=req.target_cpa,
            min_zero_conv_spend=req.min_zero_conv_spend,
            campaign_name=req.campaign_name,
            auto_save_negatives=req.auto_save_negatives,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_search_terms_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_search_terms_negatives_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-search-terms-waste-audit.html"
    log_activity(
        "WORKSPACE_SEARCH_TERMS_AUDIT",
        {
            "workspace_id": wid,
            "terms_analyzed": report["summary"]["terms_analyzed"],
            "waste_pct": report["summary"]["waste_pct"],
            "persisted_negatives_count": report["persisted_negatives_count"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-negative-keywords.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "search_terms_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_negative_conflicts_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Negative Keyword Conflict Detector (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicNegativeConflictsRequest(**body)
        report = detect_negative_keyword_conflicts(
            positive_keywords=req.positive_keywords,
            negative_keywords=req.negative_keywords,
            currency=req.currency,
            monthly_ad_spend=req.monthly_ad_spend,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_negative_conflicts_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_clean_negatives_conflict_free_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "negative-conflicts")
    filename = f"{slug}-negative-conflict-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-conflict-free-negatives.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "conflict_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_negative_conflicts_post(request: Request) -> Response:
    """Run a secret-free Negative Keyword Conflict Detector against one workspace's saved negative library (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceNegativeConflictsRequest(**body)
        report = run_workspace_negative_conflict_audit(
            workspace_id=wid,
            positive_keywords=req.positive_keywords,
            negative_keywords=req.negative_keywords,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_negative_conflicts_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_clean_negatives_conflict_free_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-negative-conflict-audit.html"
    log_activity(
        "WORKSPACE_NEGATIVE_CONFLICTS_AUDIT",
        {
            "workspace_id": wid,
            "positives_analyzed": report["summary"]["positives_analyzed"],
            "total_conflicts_count": report["summary"]["total_conflicts_count"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-conflict-free-negatives.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "conflict_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_bid_strategy_advisor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Bid Strategy & Conversion Readiness Advisor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicBidStrategyAdvisorRequest(**body)
        report = evaluate_google_ads_bid_strategy(
            monthly_ad_spend=req.monthly_ad_spend,
            monthly_conversions=req.monthly_conversions,
            avg_cpc=req.avg_cpc,
            avg_order_value=req.avg_order_value,
            business_model=req.business_model,
            current_strategy=req.current_strategy,
            conversion_tracking_verified=req.conversion_tracking_verified,
            has_enhanced_conversions=req.has_enhanced_conversions,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_bid_strategy_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_bid_strategy_blueprint_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "bid-strategy")
    filename = f"{slug}-bid-strategy-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-bid-strategy-blueprint.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "bid_strategy_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_bid_strategy_audit_post(request: Request) -> Response:
    """Run a secret-free Google Ads Bid Strategy Readiness Audit grounded in one workspace's real spend & caps (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceBidStrategyAuditRequest(**body)
        report = run_workspace_bid_strategy_audit(
            workspace_id=wid,
            monthly_conversions=req.monthly_conversions,
            avg_cpc=req.avg_cpc,
            avg_order_value=req.avg_order_value,
            business_model=req.business_model,
            current_strategy=req.current_strategy,
            conversion_tracking_verified=req.conversion_tracking_verified,
            has_enhanced_conversions=req.has_enhanced_conversions,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_bid_strategy_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_bid_strategy_blueprint_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-bid-strategy-audit.html"
    log_activity(
        "WORKSPACE_BID_STRATEGY_AUDIT",
        {
            "workspace_id": wid,
            "recommended_strategy": report["recommended_strategy"],
            "readiness_score": report["readiness_score"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-bid-strategy-blueprint.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "bid_strategy_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_ad_assets_grader_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Ad Extensions & Asset Coverage Grader (79th OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAdAssetsGraderRequest(**body)
        report = evaluate_google_ads_assets(
            sitelinks=req.sitelinks,
            callouts=req.callouts,
            structured_snippets=req.structured_snippets,
            snippet_header=req.snippet_header,
            has_call_asset=req.has_call_asset,
            has_image_asset=req.has_image_asset,
            has_business_logo=req.has_business_logo,
            has_price_or_lead_form=req.has_price_or_lead_form,
            monthly_ad_spend=req.monthly_ad_spend,
            avg_cpc=req.avg_cpc,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_ad_assets_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_ad_assets_editor_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "ad-assets")
    filename = f"{slug}-ad-assets-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-ad-assets-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "ad_assets_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_ad_assets_audit_post(request: Request) -> Response:
    """80th OpenAPI Route Milestone: secret-free Google Ads Ad Asset Coverage Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAdAssetsAuditRequest(**body)
        report = run_workspace_assets_audit(
            workspace_id=wid,
            sitelinks=req.sitelinks,
            callouts=req.callouts,
            structured_snippets=req.structured_snippets,
            snippet_header=req.snippet_header,
            has_call_asset=req.has_call_asset,
            has_image_asset=req.has_image_asset,
            has_business_logo=req.has_business_logo,
            has_price_or_lead_form=req.has_price_or_lead_form,
            avg_cpc=req.avg_cpc,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_ad_assets_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_ad_assets_editor_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-ad-assets-audit.html"
    log_activity(
        "WORKSPACE_AD_ASSETS_AUDIT",
        {
            "workspace_id": wid,
            "coverage_score": report["coverage_score"],
            "coverage_grade": report["coverage_grade"],
            "violations_count": report["summary"]["violations_count"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-ad-assets-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "ad_assets_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_ad_groups_grader_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Ad Group Structure & STAG Grader (81st OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAdGroupsGraderRequest(**body)
        report = evaluate_google_ads_ad_groups(
            ad_groups=req.ad_groups,
            monthly_ad_spend=req.monthly_ad_spend,
            avg_cpc=req.avg_cpc,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_ad_groups_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_ad_groups_stag_editor_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "ad-groups")
    filename = f"{slug}-ad-groups-stag-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-stag-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "ad_groups_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_ad_groups_audit_post(request: Request) -> Response:
    """82nd OpenAPI Route: secret-free Google Ads Ad Group STAG Structure Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAdGroupsAuditRequest(**body)
        report = run_workspace_ad_groups_audit(
            workspace_id=wid,
            ad_groups=req.ad_groups,
            avg_cpc=req.avg_cpc,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_ad_groups_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_ad_groups_stag_editor_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-ad-groups-stag-audit.html"
    log_activity(
        "WORKSPACE_AD_GROUPS_AUDIT",
        {
            "workspace_id": wid,
            "structure_score": report["structure_score"],
            "structure_grade": report["structure_grade"],
            "bloated_groups_count": report["summary"]["bloated_groups_count"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-stag-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "ad_groups_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_schedule_geo_auditor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Geo, Dayparting & Network Leak Auditor (83rd OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicScheduleGeoAuditorRequest(**body)
        report = evaluate_google_ads_schedule_geo(
            location_option=req.location_option,
            display_network_enabled=req.display_network_enabled,
            search_partners_enabled=req.search_partners_enabled,
            ad_schedule_mode=req.ad_schedule_mode,
            business_hours_only=req.business_hours_only,
            off_hours_spend_pct=req.off_hours_spend_pct,
            excluded_locations_count=req.excluded_locations_count,
            tablet_spend_pct=req.tablet_spend_pct,
            mobile_cvr_gap_pct=req.mobile_cvr_gap_pct,
            account_timezone_verified=req.account_timezone_verified,
            monthly_ad_spend=req.monthly_ad_spend,
            avg_cpc=req.avg_cpc,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_schedule_geo_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_schedule_geo_editor_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "schedule-geo")
    filename = f"{slug}-schedule-geo-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-schedule-geo-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "schedule_geo_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_schedule_geo_audit_post(request: Request) -> Response:
    """84th OpenAPI Route: secret-free Google Ads Geo, Dayparting & Network Leak Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceScheduleGeoAuditRequest(**body)
        report = run_workspace_schedule_geo_audit(
            workspace_id=wid,
            location_option=req.location_option,
            display_network_enabled=req.display_network_enabled,
            search_partners_enabled=req.search_partners_enabled,
            ad_schedule_mode=req.ad_schedule_mode,
            business_hours_only=req.business_hours_only,
            off_hours_spend_pct=req.off_hours_spend_pct,
            excluded_locations_count=req.excluded_locations_count,
            tablet_spend_pct=req.tablet_spend_pct,
            mobile_cvr_gap_pct=req.mobile_cvr_gap_pct,
            account_timezone_verified=req.account_timezone_verified,
            avg_cpc=req.avg_cpc,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_schedule_geo_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_schedule_geo_editor_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-schedule-geo-audit.html"
    log_activity(
        "WORKSPACE_SCHEDULE_GEO_AUDIT",
        {
            "workspace_id": wid,
            "targeting_score": report["targeting_score"],
            "targeting_grade": report["targeting_grade"],
            "estimated_waste_pct": report["summary"]["estimated_waste_pct"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-schedule-geo-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "schedule_geo_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_conversion_health_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Conversion Tracking & Enhanced Conversions Auditor (85th OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicConversionHealthRequest(**body)
        report = evaluate_google_ads_conversion_health(
            primary_actions=req.primary_actions,
            business_model=req.business_model,
            count_setting=req.count_setting,
            has_dynamic_values=req.has_dynamic_values,
            enhanced_conversions_enabled=req.enhanced_conversions_enabled,
            auto_tagging_enabled=req.auto_tagging_enabled,
            redirect_preserves_gclid=req.redirect_preserves_gclid,
            consent_mode_v2_enabled=req.consent_mode_v2_enabled,
            data_driven_attribution=req.data_driven_attribution,
            click_window_days=req.click_window_days,
            reported_monthly_conversions=req.reported_monthly_conversions,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_conversion_health_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_conversion_health_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "conversion-health")
    filename = f"{slug}-conversion-health-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-conversion-health-blueprint.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "conversion_health_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_conversion_health_audit_post(request: Request) -> Response:
    """86th OpenAPI Route: secret-free Google Ads Conversion Tracking Health Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceConversionHealthAuditRequest(**body)
        report = run_workspace_conversion_health_audit(
            workspace_id=wid,
            primary_actions=req.primary_actions,
            business_model=req.business_model,
            count_setting=req.count_setting,
            has_dynamic_values=req.has_dynamic_values,
            enhanced_conversions_enabled=req.enhanced_conversions_enabled,
            auto_tagging_enabled=req.auto_tagging_enabled,
            redirect_preserves_gclid=req.redirect_preserves_gclid,
            consent_mode_v2_enabled=req.consent_mode_v2_enabled,
            data_driven_attribution=req.data_driven_attribution,
            click_window_days=req.click_window_days,
            reported_monthly_conversions=req.reported_monthly_conversions,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_conversion_health_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_conversion_health_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-conversion-health-audit.html"
    log_activity(
        "WORKSPACE_CONVERSION_HEALTH_AUDIT",
        {
            "workspace_id": wid,
            "tracking_score": report["tracking_score"],
            "tracking_grade": report["tracking_grade"],
            "smart_bidding_safe": report["summary"]["smart_bidding_safe_to_enable"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-conversion-health-blueprint.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "conversion_health_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_pmax_auditor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads PMax Brand Cannibalization & Asset Group Auditor (87th OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicPmaxAuditorRequest(**body)
        report = evaluate_google_ads_pmax_audit(
            brand_exclusions_applied=req.brand_exclusions_applied,
            estimated_brand_spend_pct=req.estimated_brand_spend_pct,
            url_expansion_enabled=req.url_expansion_enabled,
            url_exclusions_configured=req.url_exclusions_configured,
            custom_video_count=req.custom_video_count,
            has_audience_signals=req.has_audience_signals,
            has_customer_match_list=req.has_customer_match_list,
            account_negatives_count=req.account_negatives_count,
            mobile_app_placements_excluded=req.mobile_app_placements_excluded,
            asset_groups_count=req.asset_groups_count,
            separate_brand_search_campaign=req.separate_brand_search_campaign,
            reported_roas=req.reported_roas,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_pmax_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_pmax_guardrails_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "pmax-audit")
    filename = f"{slug}-pmax-brand-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-pmax-guardrails-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "pmax_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_pmax_audit_post(request: Request) -> Response:
    """88th OpenAPI Route: secret-free Google Ads Performance Max Guardrail Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspacePmaxAuditRequest(**body)
        report = run_workspace_pmax_audit(
            workspace_id=wid,
            brand_exclusions_applied=req.brand_exclusions_applied,
            estimated_brand_spend_pct=req.estimated_brand_spend_pct,
            url_expansion_enabled=req.url_expansion_enabled,
            url_exclusions_configured=req.url_exclusions_configured,
            custom_video_count=req.custom_video_count,
            has_audience_signals=req.has_audience_signals,
            has_customer_match_list=req.has_customer_match_list,
            mobile_app_placements_excluded=req.mobile_app_placements_excluded,
            asset_groups_count=req.asset_groups_count,
            separate_brand_search_campaign=req.separate_brand_search_campaign,
            reported_roas=req.reported_roas,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_pmax_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_pmax_guardrails_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-pmax-brand-audit.html"
    log_activity(
        "WORKSPACE_PMAX_AUDIT",
        {
            "workspace_id": wid,
            "pmax_score": report["pmax_score"],
            "pmax_grade": report["pmax_grade"],
            "true_nonbrand_roas": report["summary"]["estimated_true_nonbrand_roas"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-pmax-guardrails-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "pmax_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_shopping_feed_auditor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Shopping Feed & Merchant Center Disapproval Auditor (89th OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicShoppingFeedRequest(**body)
        report = evaluate_google_ads_shopping_feed(
            total_skus=req.total_skus,
            disapproved_skus=req.disapproved_skus,
            missing_gtin_pct=req.missing_gtin_pct,
            unoptimized_titles_pct=req.unoptimized_titles_pct,
            zero_click_zombie_skus_pct=req.zero_click_zombie_skus_pct,
            price_mismatch_warnings=req.price_mismatch_warnings,
            custom_labels_configured=req.custom_labels_configured,
            shipping_tax_configured=req.shipping_tax_configured,
            out_of_stock_clicks_pct=req.out_of_stock_clicks_pct,
            negative_keywords_active=req.negative_keywords_active,
            account_negatives_count=req.account_negatives_count,
            feed_sync_frequency=req.feed_sync_frequency,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            store_name=req.store_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_shopping_feed_html(report, agency_name=req.agency_name)
    csv_doc = build_shopping_feed_csv(report)
    slug = safe_export_slug(report.get("store_name") or "shopping-feed-audit")
    filename = f"{slug}-shopping-feed-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-shopping-feed-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "shopping_feed_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_shopping_feed_audit_post(request: Request) -> Response:
    """90th OpenAPI Route Milestone: secret-free Google Ads Shopping Feed & Merchant Center Disapproval Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceShoppingFeedAuditRequest(**body)
        report = run_workspace_shopping_feed_audit(
            workspace_id=wid,
            total_skus=req.total_skus,
            disapproved_skus=req.disapproved_skus,
            missing_gtin_pct=req.missing_gtin_pct,
            unoptimized_titles_pct=req.unoptimized_titles_pct,
            zero_click_zombie_skus_pct=req.zero_click_zombie_skus_pct,
            price_mismatch_warnings=req.price_mismatch_warnings,
            custom_labels_configured=req.custom_labels_configured,
            shipping_tax_configured=req.shipping_tax_configured,
            out_of_stock_clicks_pct=req.out_of_stock_clicks_pct,
            negative_keywords_active=req.negative_keywords_active,
            feed_sync_frequency=req.feed_sync_frequency,
            store_name=req.store_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_shopping_feed_html(report, agency_name=req.agency_name)
    csv_doc = build_shopping_feed_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-shopping-feed-audit.html"
    log_activity(
        "WORKSPACE_SHOPPING_FEED_AUDIT",
        {
            "workspace_id": wid,
            "feed_score": report["feed_score"],
            "feed_grade": report["feed_grade"],
            "suspension_risk": report["suspension_risk_level"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-shopping-feed-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "shopping_feed_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_youtube_placement_auditor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads YouTube & Demand Gen Placement Waste Auditor (91st OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicYoutubeGuardRequest(**body)
        report = evaluate_google_ads_youtube_guard(
            kids_channels_excluded=req.kids_channels_excluded,
            kids_placement_spend_pct=req.kids_placement_spend_pct,
            tv_screens_excluded=req.tv_screens_excluded,
            tv_spend_pct=req.tv_spend_pct,
            mobile_apps_excluded=req.mobile_apps_excluded,
            video_partners_disabled=req.video_partners_disabled,
            inventory_type=req.inventory_type,
            frequency_cap_per_week=req.frequency_cap_per_week,
            skippable_hook_under_5s=req.skippable_hook_under_5s,
            has_vertical_9_16_shorts=req.has_vertical_9_16_shorts,
            has_landscape_16_9_video=req.has_landscape_16_9_video,
            cta_overlay_configured=req.cta_overlay_configured,
            existing_customers_excluded=req.existing_customers_excluded,
            excluded_placements_count=req.excluded_placements_count,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_youtube_guard_html(report, agency_name=req.agency_name)
    csv_doc = build_youtube_guard_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "youtube-guard-audit")
    filename = f"{slug}-youtube-placement-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-youtube-exclusions-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "youtube_guard_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_youtube_placement_audit_post(request: Request) -> Response:
    """92nd OpenAPI Route (800 Tests & 40 SEO Pages Double Milestone): secret-free YouTube & Demand Gen Placement Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceYoutubeGuardAuditRequest(**body)
        report = run_workspace_youtube_guard_audit(
            workspace_id=wid,
            kids_channels_excluded=req.kids_channels_excluded,
            kids_placement_spend_pct=req.kids_placement_spend_pct,
            tv_screens_excluded=req.tv_screens_excluded,
            tv_spend_pct=req.tv_spend_pct,
            mobile_apps_excluded=req.mobile_apps_excluded,
            video_partners_disabled=req.video_partners_disabled,
            inventory_type=req.inventory_type,
            frequency_cap_per_week=req.frequency_cap_per_week,
            skippable_hook_under_5s=req.skippable_hook_under_5s,
            has_vertical_9_16_shorts=req.has_vertical_9_16_shorts,
            has_landscape_16_9_video=req.has_landscape_16_9_video,
            cta_overlay_configured=req.cta_overlay_configured,
            existing_customers_excluded=req.existing_customers_excluded,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_youtube_guard_html(report, agency_name=req.agency_name)
    csv_doc = build_youtube_guard_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-youtube-placement-audit.html"
    log_activity(
        "WORKSPACE_YOUTUBE_GUARD_AUDIT",
        {
            "workspace_id": wid,
            "youtube_score": report["youtube_score"],
            "youtube_grade": report["youtube_grade"],
            "brand_safety_tier": report["brand_safety_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-youtube-exclusions-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "youtube_guard_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_audience_auditor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Remarketing, Customer Match & Audience Hygiene Auditor (93rd OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAudienceAuditRequest(**body)
        report = evaluate_google_ads_audience_audit(
            search_audience_mode=req.search_audience_mode,
            existing_customers_excluded=req.existing_customers_excluded,
            converter_overlap_spend_pct=req.converter_overlap_spend_pct,
            customer_match_uploaded=req.customer_match_uploaded,
            customer_match_list_size=req.customer_match_list_size,
            customer_match_days_stale=req.customer_match_days_stale,
            optimized_targeting_disabled_on_retargeting=req.optimized_targeting_disabled_on_retargeting,
            remarketing_window_days=req.remarketing_window_days,
            ga4_audiences_linked=req.ga4_audiences_linked,
            segmented_funnel_lists_count=req.segmented_funnel_lists_count,
            remarketing_freq_cap_per_day=req.remarketing_freq_cap_per_day,
            consent_signals_verified=req.consent_signals_verified,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_audience_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_audience_audit_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "audience-hygiene-audit")
    filename = f"{slug}-audience-hygiene-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-audience-guardrails-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "audience_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_audience_audit_post(request: Request) -> Response:
    """94th OpenAPI Route: secret-free Google Ads Remarketing, Customer Match & Audience Hygiene Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAudienceAuditRequest(**body)
        report = run_workspace_audience_audit(
            workspace_id=wid,
            search_audience_mode=req.search_audience_mode,
            existing_customers_excluded=req.existing_customers_excluded,
            converter_overlap_spend_pct=req.converter_overlap_spend_pct,
            customer_match_uploaded=req.customer_match_uploaded,
            customer_match_list_size=req.customer_match_list_size,
            customer_match_days_stale=req.customer_match_days_stale,
            optimized_targeting_disabled_on_retargeting=req.optimized_targeting_disabled_on_retargeting,
            remarketing_window_days=req.remarketing_window_days,
            ga4_audiences_linked=req.ga4_audiences_linked,
            segmented_funnel_lists_count=req.segmented_funnel_lists_count,
            remarketing_freq_cap_per_day=req.remarketing_freq_cap_per_day,
            consent_signals_verified=req.consent_signals_verified,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_audience_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_audience_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-audience-hygiene-audit.html"
    log_activity(
        "WORKSPACE_AUDIENCE_AUDIT",
        {
            "workspace_id": wid,
            "audience_score": report["audience_score"],
            "audience_grade": report["audience_grade"],
            "audience_hygiene_tier": report["audience_hygiene_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-audience-guardrails-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "audience_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_offline_crm_auditor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Offline CRM Conversion & Multi-Touch Attribution Auditor (95th OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicOfflineCrmAuditRequest(**body)
        report = evaluate_google_ads_offline_crm_audit(
            gclid_capture_rate_pct=req.gclid_capture_rate_pct,
            wbraid_gbraid_captured=req.wbraid_gbraid_captured,
            upload_mode=req.upload_mode,
            upload_latency_days=req.upload_latency_days,
            closed_won_revenue_values=req.closed_won_revenue_values,
            sales_cycle_days=req.sales_cycle_days,
            attribution_window_days=req.attribution_window_days,
            order_id_dedupe_enabled=req.order_id_dedupe_enabled,
            optimizing_on_qualified_stage=req.optimizing_on_qualified_stage,
            spam_junk_lead_pct=req.spam_junk_lead_pct,
            enhanced_conversions_for_leads=req.enhanced_conversions_for_leads,
            consent_mode_v2_verified=req.consent_mode_v2_verified,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            pipeline_name=req.pipeline_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_offline_crm_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_offline_crm_audit_csv(report)
    slug = safe_export_slug(report.get("pipeline_name") or "offline-crm-audit")
    filename = f"{slug}-offline-crm-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-offline-crm-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "offline_crm_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_offline_crm_audit_post(request: Request) -> Response:
    """96th OpenAPI Route: secret-free Google Ads Offline CRM Conversion & Multi-Touch Attribution Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceOfflineCrmAuditRequest(**body)
        report = run_workspace_offline_crm_audit(
            workspace_id=wid,
            gclid_capture_rate_pct=req.gclid_capture_rate_pct,
            wbraid_gbraid_captured=req.wbraid_gbraid_captured,
            upload_mode=req.upload_mode,
            upload_latency_days=req.upload_latency_days,
            closed_won_revenue_values=req.closed_won_revenue_values,
            sales_cycle_days=req.sales_cycle_days,
            attribution_window_days=req.attribution_window_days,
            order_id_dedupe_enabled=req.order_id_dedupe_enabled,
            optimizing_on_qualified_stage=req.optimizing_on_qualified_stage,
            spam_junk_lead_pct=req.spam_junk_lead_pct,
            enhanced_conversions_for_leads=req.enhanced_conversions_for_leads,
            consent_mode_v2_verified=req.consent_mode_v2_verified,
            pipeline_name=req.pipeline_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_offline_crm_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_offline_crm_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-offline-crm-audit.html"
    log_activity(
        "WORKSPACE_OFFLINE_CRM_AUDIT",
        {
            "workspace_id": wid,
            "attribution_score": report["attribution_score"],
            "attribution_grade": report["attribution_grade"],
            "attribution_tier": report["attribution_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-offline-crm-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "offline_crm_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_broad_match_auditor_post(request: Request) -> Response:
    """Public CORS-enabled zero-login Google Ads Broad Match & Close-Variant Waste Auditor (97th OpenAPI route, ?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicBroadMatchAuditRequest(**body)
        report = evaluate_google_ads_broad_match_audit(
            broad_match_spend_pct=req.broad_match_spend_pct,
            bid_strategy=req.bid_strategy,
            close_variant_bleed_pct=req.close_variant_bleed_pct,
            account_negatives_count=req.account_negatives_count,
            search_terms_review_days=req.search_terms_review_days,
            brand_exclusions_applied=req.brand_exclusions_applied,
            monthly_conversions=req.monthly_conversions,
            competitor_terms_leaking=req.competitor_terms_leaking,
            exact_phrase_core_isolated=req.exact_phrase_core_isolated,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_broad_match_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_broad_match_audit_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "broad-match-audit")
    filename = f"{slug}-broad-match-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-broad-match-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "broad_match_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_broad_match_audit_post(request: Request) -> Response:
    """98th OpenAPI Route: secret-free Google Ads Broad Match & Close-Variant Waste Audit grounded in one workspace's real saved negatives (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceBroadMatchAuditRequest(**body)
        report = run_workspace_broad_match_audit(
            workspace_id=wid,
            broad_match_spend_pct=req.broad_match_spend_pct,
            bid_strategy=req.bid_strategy,
            close_variant_bleed_pct=req.close_variant_bleed_pct,
            search_terms_review_days=req.search_terms_review_days,
            brand_exclusions_applied=req.brand_exclusions_applied,
            monthly_conversions=req.monthly_conversions,
            competitor_terms_leaking=req.competitor_terms_leaking,
            exact_phrase_core_isolated=req.exact_phrase_core_isolated,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_broad_match_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_broad_match_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-broad-match-audit.html"
    log_activity(
        "WORKSPACE_BROAD_MATCH_AUDIT",
        {
            "workspace_id": wid,
            "match_score": report["match_score"],
            "match_grade": report["match_grade"],
            "match_control_tier": report["match_control_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-broad-match-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "broad_match_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_account_health_scorecard_post(request: Request) -> Response:
    """99th OpenAPI Route: Public CORS-enabled zero-login Google Ads Account-Wide Master Guardrail & Executive Health Scorecard (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAccountHealthRequest(**body)
        report = evaluate_google_ads_account_health(
            hard_caps_enforced=req.hard_caps_enforced,
            paused_default_launches=req.paused_default_launches,
            monthly_ad_spend=req.monthly_ad_spend,
            daily_budget_total=req.daily_budget_total,
            conversion_tracking_verified=req.conversion_tracking_verified,
            enhanced_conversions_active=req.enhanced_conversions_active,
            offline_crm_connected=req.offline_crm_connected,
            account_negatives_count=req.account_negatives_count,
            weekly_search_terms_audit=req.weekly_search_terms_audit,
            broad_match_guarded=req.broad_match_guarded,
            pmax_brand_excluded=req.pmax_brand_excluded,
            youtube_kids_tv_blocked=req.youtube_kids_tv_blocked,
            gmc_disapproval_rate_pct=req.gmc_disapproval_rate_pct,
            avg_quality_score=req.avg_quality_score,
            landing_page_speed_ok=req.landing_page_speed_ok,
            ad_assets_complete=req.ad_assets_complete,
            existing_customers_excluded=req.existing_customers_excluded,
            consent_mode_v2_verified=req.consent_mode_v2_verified,
            emergency_stop_ready=req.emergency_stop_ready,
            currency=req.currency,
            account_name=req.account_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_account_health_html(report, agency_name=req.agency_name)
    csv_doc = build_account_health_csv(report)
    slug = safe_export_slug(report.get("account_name") or "account-health")
    filename = f"{slug}-executive-health-scorecard.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-executive-guardrails-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "account_health_scorecard": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_account_health_scorecard_post(request: Request) -> Response:
    """100th CENTURION OpenAPI Route Milestone: secret-free Account-Wide Executive Guardrail Scorecard grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAccountHealthRequest(**body)
        report = run_workspace_account_health_scorecard(
            workspace_id=wid,
            hard_caps_enforced=req.hard_caps_enforced,
            paused_default_launches=req.paused_default_launches,
            daily_budget_total=req.daily_budget_total,
            conversion_tracking_verified=req.conversion_tracking_verified,
            enhanced_conversions_active=req.enhanced_conversions_active,
            offline_crm_connected=req.offline_crm_connected,
            weekly_search_terms_audit=req.weekly_search_terms_audit,
            broad_match_guarded=req.broad_match_guarded,
            pmax_brand_excluded=req.pmax_brand_excluded,
            youtube_kids_tv_blocked=req.youtube_kids_tv_blocked,
            gmc_disapproval_rate_pct=req.gmc_disapproval_rate_pct,
            avg_quality_score=req.avg_quality_score,
            landing_page_speed_ok=req.landing_page_speed_ok,
            ad_assets_complete=req.ad_assets_complete,
            existing_customers_excluded=req.existing_customers_excluded,
            consent_mode_v2_verified=req.consent_mode_v2_verified,
            emergency_stop_ready=req.emergency_stop_ready,
            account_name=req.account_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_account_health_html(report, agency_name=req.agency_name)
    csv_doc = build_account_health_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-executive-health-scorecard.html"
    log_activity(
        "WORKSPACE_ACCOUNT_HEALTH_SCORECARD",
        {
            "workspace_id": wid,
            "account_score": report["account_score"],
            "account_grade": report["account_grade"],
            "executive_risk_tier": report["executive_risk_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-executive-guardrails-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "account_health_scorecard": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_auction_insights_auditor_post(request: Request) -> Response:
    """101st OpenAPI Route: Public CORS-enabled zero-login Google Ads Competitor Auction Insights & Impression Share Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAuctionInsightsRequest(**body)
        report = evaluate_google_ads_auction_insights(
            search_impression_share_pct=req.search_impression_share_pct,
            lost_is_budget_pct=req.lost_is_budget_pct,
            lost_is_rank_pct=req.lost_is_rank_pct,
            abs_top_is_pct=req.abs_top_is_pct,
            competitor_overlap_pct=req.competitor_overlap_pct,
            chasing_abs_top_is_ego=req.chasing_abs_top_is_ego,
            brand_campaign_isolated=req.brand_campaign_isolated,
            competitor_conquest_spend_pct=req.competitor_conquest_spend_pct,
            cpc_inflation_90d_pct=req.cpc_inflation_90d_pct,
            max_cpc_cap_set=req.max_cpc_cap_set,
            avg_quality_score=req.avg_quality_score,
            weekly_auction_insights_review=req.weekly_auction_insights_review,
            exact_match_high_intent_share_pct=req.exact_match_high_intent_share_pct,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_auction_insights_html(report, agency_name=req.agency_name)
    csv_doc = build_auction_insights_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "auction-insights")
    filename = f"{slug}-auction-insights-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-auction-insights-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "auction_insights_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_auction_insights_audit_post(request: Request) -> Response:
    """102nd OpenAPI Route (900 CI Tests Milestone): secret-free Competitor Auction Insights & Impression Share Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAuctionInsightsRequest(**body)
        report = run_workspace_auction_insights_audit(
            workspace_id=wid,
            search_impression_share_pct=req.search_impression_share_pct,
            lost_is_budget_pct=req.lost_is_budget_pct,
            lost_is_rank_pct=req.lost_is_rank_pct,
            abs_top_is_pct=req.abs_top_is_pct,
            competitor_overlap_pct=req.competitor_overlap_pct,
            chasing_abs_top_is_ego=req.chasing_abs_top_is_ego,
            brand_campaign_isolated=req.brand_campaign_isolated,
            competitor_conquest_spend_pct=req.competitor_conquest_spend_pct,
            cpc_inflation_90d_pct=req.cpc_inflation_90d_pct,
            max_cpc_cap_set=req.max_cpc_cap_set,
            avg_quality_score=req.avg_quality_score,
            weekly_auction_insights_review=req.weekly_auction_insights_review,
            exact_match_high_intent_share_pct=req.exact_match_high_intent_share_pct,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_auction_insights_html(report, agency_name=req.agency_name)
    csv_doc = build_auction_insights_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-auction-insights-audit.html"
    log_activity(
        "WORKSPACE_AUCTION_INSIGHTS_AUDIT",
        {
            "workspace_id": wid,
            "auction_score": report["auction_score"],
            "auction_grade": report["auction_grade"],
            "auction_posture_tier": report["auction_posture_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-auction-insights-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "auction_insights_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_device_speed_auditor_post(request: Request) -> Response:
    """103rd OpenAPI Route: Public CORS-enabled zero-login Google Ads Mobile vs. Desktop Device & Speed CRO Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicDeviceSpeedAuditRequest(**body)
        report = evaluate_google_ads_device_speed_audit(
            mobile_lcp_seconds=req.mobile_lcp_seconds,
            mobile_page_speed_score=req.mobile_page_speed_score,
            mobile_cvr_pct=req.mobile_cvr_pct,
            desktop_cvr_pct=req.desktop_cvr_pct,
            tablet_spend_pct=req.tablet_spend_pct,
            tablet_bid_capped=req.tablet_bid_capped,
            device_bid_adjustments_set=req.device_bid_adjustments_set,
            cta_visible_mobile_fold=req.cta_visible_mobile_fold,
            form_fields_count=req.form_fields_count,
            sticky_call_or_cta_enabled=req.sticky_call_or_cta_enabled,
            click_to_call_tracked=req.click_to_call_tracked,
            mobile_friendly_tap_targets=req.mobile_friendly_tap_targets,
            ga4_device_funnel_tracked=req.ga4_device_funnel_tracked,
            monthly_cwv_check_active=req.monthly_cwv_check_active,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_device_speed_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_device_speed_audit_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "device-speed-cro")
    filename = f"{slug}-device-speed-cro-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-device-speed-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "device_speed_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_device_speed_audit_post(request: Request) -> Response:
    """104th OpenAPI Route (920 CI Tests): secret-free Mobile vs. Desktop Device & Landing-Page Speed CRO Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceDeviceSpeedAuditRequest(**body)
        report = run_workspace_device_speed_audit(
            workspace_id=wid,
            mobile_lcp_seconds=req.mobile_lcp_seconds,
            mobile_page_speed_score=req.mobile_page_speed_score,
            mobile_cvr_pct=req.mobile_cvr_pct,
            desktop_cvr_pct=req.desktop_cvr_pct,
            tablet_spend_pct=req.tablet_spend_pct,
            tablet_bid_capped=req.tablet_bid_capped,
            device_bid_adjustments_set=req.device_bid_adjustments_set,
            cta_visible_mobile_fold=req.cta_visible_mobile_fold,
            form_fields_count=req.form_fields_count,
            sticky_call_or_cta_enabled=req.sticky_call_or_cta_enabled,
            click_to_call_tracked=req.click_to_call_tracked,
            mobile_friendly_tap_targets=req.mobile_friendly_tap_targets,
            ga4_device_funnel_tracked=req.ga4_device_funnel_tracked,
            monthly_cwv_check_active=req.monthly_cwv_check_active,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_device_speed_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_device_speed_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-device-speed-cro-audit.html"
    log_activity(
        "WORKSPACE_DEVICE_SPEED_AUDIT",
        {
            "workspace_id": wid,
            "device_cro_score": report["device_cro_score"],
            "device_cro_grade": report["device_cro_grade"],
            "device_cro_tier": report["device_cro_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-device-speed-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "device_speed_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_local_call_auditor_post(request: Request) -> Response:
    """105th OpenAPI Route: Public CORS-enabled zero-login Google Ads Call-Only & Local Service Lead Guardrail Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicLocalCallAuditRequest(**body)
        report = evaluate_google_ads_local_call_audit(
            call_ads_business_hours_only=req.call_ads_business_hours_only,
            after_hours_missed_call_pct=req.after_hours_missed_call_pct,
            call_duration_threshold_sec=req.call_duration_threshold_sec,
            call_recording_or_tracking_active=req.call_recording_or_tracking_active,
            presence_only_geo_locked=req.presence_only_geo_locked,
            service_radius_miles=req.service_radius_miles,
            out_of_area_call_pct=req.out_of_area_call_pct,
            gbp_linked_verified=req.gbp_linked_verified,
            review_rating_stars=req.review_rating_stars,
            location_assets_active=req.location_assets_active,
            local_negatives_count=req.local_negatives_count,
            competitor_and_job_terms_blocked=req.competitor_and_job_terms_blocked,
            missed_call_sms_back_active=req.missed_call_sms_back_active,
            front_desk_answer_rate_pct=req.front_desk_answer_rate_pct,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_local_call_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_local_call_audit_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "local-call-leads")
    filename = f"{slug}-local-call-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-local-call-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "local_call_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_local_call_audit_post(request: Request) -> Response:
    """106th OpenAPI Route (940 CI Tests): secret-free Call-Only & Local Service Lead Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceLocalCallAuditRequest(**body)
        report = run_workspace_local_call_audit(
            workspace_id=wid,
            call_ads_business_hours_only=req.call_ads_business_hours_only,
            after_hours_missed_call_pct=req.after_hours_missed_call_pct,
            call_duration_threshold_sec=req.call_duration_threshold_sec,
            call_recording_or_tracking_active=req.call_recording_or_tracking_active,
            presence_only_geo_locked=req.presence_only_geo_locked,
            service_radius_miles=req.service_radius_miles,
            out_of_area_call_pct=req.out_of_area_call_pct,
            gbp_linked_verified=req.gbp_linked_verified,
            review_rating_stars=req.review_rating_stars,
            location_assets_active=req.location_assets_active,
            competitor_and_job_terms_blocked=req.competitor_and_job_terms_blocked,
            missed_call_sms_back_active=req.missed_call_sms_back_active,
            front_desk_answer_rate_pct=req.front_desk_answer_rate_pct,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_local_call_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_local_call_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-local-call-audit.html"
    log_activity(
        "WORKSPACE_LOCAL_CALL_AUDIT",
        {
            "workspace_id": wid,
            "local_call_score": report["local_call_score"],
            "local_call_grade": report["local_call_grade"],
            "local_call_tier": report["local_call_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-local-call-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "local_call_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_rsa_experiment_auditor_post(request: Request) -> Response:
    """107th OpenAPI Route: Public CORS-enabled zero-login Google Ads RSA Ad Fatigue & A/B Experiment Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicRsaExperimentAuditRequest(**body)
        report = evaluate_google_ads_rsa_experiment_audit(
            rsa_ad_strength=req.rsa_ad_strength,
            unique_headlines_count=req.unique_headlines_count,
            unique_descriptions_count=req.unique_descriptions_count,
            days_since_copy_refresh=req.days_since_copy_refresh,
            ctr_drop_90d_pct=req.ctr_drop_90d_pct,
            pinned_positions_count=req.pinned_positions_count,
            ad_rotation_optimized=req.ad_rotation_optimized,
            ab_experiment_running=req.ab_experiment_running,
            test_clicks_per_variant=req.test_clicks_per_variant,
            disapproved_ads_count=req.disapproved_ads_count,
            excessive_caps_or_policy_risk=req.excessive_caps_or_policy_risk,
            low_rated_assets_replaced_monthly=req.low_rated_assets_replaced_monthly,
            active_rsas_per_ad_group=req.active_rsas_per_ad_group,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_rsa_experiment_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_rsa_experiment_audit_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "rsa-experiment")
    filename = f"{slug}-rsa-experiment-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-rsa-experiment-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "rsa_experiment_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_rsa_experiment_audit_post(request: Request) -> Response:
    """108th OpenAPI Route (960 CI Tests): secret-free Google Ads RSA Ad Fatigue & A/B Experiment Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceRsaExperimentAuditRequest(**body)
        report = run_workspace_rsa_experiment_audit(
            workspace_id=wid,
            rsa_ad_strength=req.rsa_ad_strength,
            unique_headlines_count=req.unique_headlines_count,
            unique_descriptions_count=req.unique_descriptions_count,
            days_since_copy_refresh=req.days_since_copy_refresh,
            ctr_drop_90d_pct=req.ctr_drop_90d_pct,
            pinned_positions_count=req.pinned_positions_count,
            ad_rotation_optimized=req.ad_rotation_optimized,
            ab_experiment_running=req.ab_experiment_running,
            test_clicks_per_variant=req.test_clicks_per_variant,
            disapproved_ads_count=req.disapproved_ads_count,
            excessive_caps_or_policy_risk=req.excessive_caps_or_policy_risk,
            low_rated_assets_replaced_monthly=req.low_rated_assets_replaced_monthly,
            active_rsas_per_ad_group=req.active_rsas_per_ad_group,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_rsa_experiment_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_rsa_experiment_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-rsa-experiment-audit.html"
    log_activity(
        "WORKSPACE_RSA_EXPERIMENT_AUDIT",
        {
            "workspace_id": wid,
            "rsa_test_score": report["rsa_test_score"],
            "rsa_test_grade": report["rsa_test_grade"],
            "rsa_testing_tier": report["rsa_testing_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-rsa-experiment-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "rsa_experiment_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_seasonality_surge_auditor_post(request: Request) -> Response:
    """109th OpenAPI Route: Public CORS-enabled zero-login Google Ads Seasonality & Peak-Day Budget Surge Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicSeasonalitySurgeAuditRequest(**body)
        report = evaluate_google_ads_seasonality_surge_audit(
            promo_window_type=req.promo_window_type,
            seasonality_adjustment_configured=req.seasonality_adjustment_configured,
            expected_cvr_lift_pct=req.expected_cvr_lift_pct,
            daily_budget_hike_pct=req.daily_budget_hike_pct,
            gradual_ramp_days_before=req.gradual_ramp_days_before,
            hard_max_cpc_or_roas_floor=req.hard_max_cpc_or_roas_floor,
            post_event_rollback_scheduled=req.post_event_rollback_scheduled,
            promo_extensions_and_countdowns_ready=req.promo_extensions_and_countdowns_ready,
            inventory_and_lp_promo_verified=req.inventory_and_lp_promo_verified,
            inventory_buffer_days=req.inventory_buffer_days,
            anomaly_hourly_spend_alert_enabled=req.anomaly_hourly_spend_alert_enabled,
            emergency_stop_tested=req.emergency_stop_tested,
            peak_daily_budget=req.peak_daily_budget,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_seasonality_surge_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_seasonality_surge_audit_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "seasonality-surge")
    filename = f"{slug}-seasonality-surge-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-seasonality-surge-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "seasonality_surge_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_seasonality_surge_audit_post(request: Request) -> Response:
    """110th OpenAPI Route (980 CI Tests): secret-free Google Ads Seasonality & Peak-Day Budget Surge Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceSeasonalitySurgeAuditRequest(**body)
        report = run_workspace_seasonality_surge_audit(
            workspace_id=wid,
            promo_window_type=req.promo_window_type,
            seasonality_adjustment_configured=req.seasonality_adjustment_configured,
            expected_cvr_lift_pct=req.expected_cvr_lift_pct,
            daily_budget_hike_pct=req.daily_budget_hike_pct,
            gradual_ramp_days_before=req.gradual_ramp_days_before,
            hard_max_cpc_or_roas_floor=req.hard_max_cpc_or_roas_floor,
            post_event_rollback_scheduled=req.post_event_rollback_scheduled,
            promo_extensions_and_countdowns_ready=req.promo_extensions_and_countdowns_ready,
            inventory_and_lp_promo_verified=req.inventory_and_lp_promo_verified,
            inventory_buffer_days=req.inventory_buffer_days,
            anomaly_hourly_spend_alert_enabled=req.anomaly_hourly_spend_alert_enabled,
            emergency_stop_tested=req.emergency_stop_tested,
            peak_daily_budget=req.peak_daily_budget,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_seasonality_surge_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_seasonality_surge_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-seasonality-surge-audit.html"
    log_activity(
        "WORKSPACE_SEASONALITY_SURGE_AUDIT",
        {
            "workspace_id": wid,
            "seasonality_score": report["seasonality_score"],
            "seasonality_grade": report["seasonality_grade"],
            "surge_readiness_tier": report["surge_readiness_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-seasonality-surge-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "seasonality_surge_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_agency_command_auditor_post(request: Request) -> Response:
    """111th OpenAPI Route: Public CORS-enabled zero-login Agency Multi-Account Portfolio & Client Retention Command Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAgencyCommandAuditRequest(**body)
        report = evaluate_google_ads_agency_command_audit(
            active_client_accounts=req.active_client_accounts,
            account_managers_count=req.account_managers_count,
            accounts_with_hard_spend_caps_pct=req.accounts_with_hard_spend_caps_pct,
            paused_default_launch_enforced=req.paused_default_launch_enforced,
            qbr_reporting_cadence=req.qbr_reporting_cadence,
            white_label_automated_reports=req.white_label_automated_reports,
            avg_client_tenure_months=req.avg_client_tenure_months,
            monthly_client_churn_pct=req.monthly_client_churn_pct,
            rbac_and_client_signoff_trail=req.rbac_and_client_signoff_trail,
            onboarding_checklist_standardized=req.onboarding_checklist_standardized,
            cross_account_anomaly_alerts=req.cross_account_anomaly_alerts,
            blueprint_cloning_enabled=req.blueprint_cloning_enabled,
            avg_monthly_retainer=req.avg_monthly_retainer,
            total_managed_ad_spend=req.total_managed_ad_spend,
            currency=req.currency,
            agency_portfolio_name=req.agency_portfolio_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_agency_command_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_agency_command_audit_csv(report)
    slug = safe_export_slug(report.get("agency_portfolio_name") or "agency-command")
    filename = f"{slug}-agency-command-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-agency-command-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "agency_command_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_agency_command_audit_post(request: Request) -> Response:
    """112th OpenAPI Route (1,000 CI Tests + 50 SEO Pages DOUBLE MILESTONE): secret-free Agency Command Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAgencyCommandAuditRequest(**body)
        report = run_workspace_agency_command_audit(
            workspace_id=wid,
            active_client_accounts=req.active_client_accounts,
            account_managers_count=req.account_managers_count,
            accounts_with_hard_spend_caps_pct=req.accounts_with_hard_spend_caps_pct,
            paused_default_launch_enforced=req.paused_default_launch_enforced,
            qbr_reporting_cadence=req.qbr_reporting_cadence,
            white_label_automated_reports=req.white_label_automated_reports,
            avg_client_tenure_months=req.avg_client_tenure_months,
            monthly_client_churn_pct=req.monthly_client_churn_pct,
            rbac_and_client_signoff_trail=req.rbac_and_client_signoff_trail,
            onboarding_checklist_standardized=req.onboarding_checklist_standardized,
            cross_account_anomaly_alerts=req.cross_account_anomaly_alerts,
            blueprint_cloning_enabled=req.blueprint_cloning_enabled,
            avg_monthly_retainer=req.avg_monthly_retainer,
            agency_portfolio_name=req.agency_portfolio_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_agency_command_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_agency_command_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-agency-command-audit.html"
    log_activity(
        "WORKSPACE_AGENCY_COMMAND_AUDIT",
        {
            "workspace_id": wid,
            "agency_command_score": report["agency_command_score"],
            "agency_command_grade": report["agency_command_grade"],
            "agency_command_tier": report["agency_command_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-agency-command-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "agency_command_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_instagram_funnel_auditor_post(request: Request) -> Response:
    """113th OpenAPI Route: Public CORS-enabled zero-login Instagram Reels, Hook & Bio-Link Funnel Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicInstagramFunnelAuditRequest(**body)
        report = evaluate_instagram_funnel_guardrail_audit(
            posts_per_week=req.posts_per_week,
            min_hours_between_posts=req.min_hours_between_posts,
            reel_3s_hook_retention_pct=req.reel_3s_hook_retention_pct,
            draft_approval_gate_enforced=req.draft_approval_gate_enforced,
            cta_funnel_mode=req.cta_funnel_mode,
            story_link_stickers_weekly=req.story_link_stickers_weekly,
            carousel_save_rate_pct=req.carousel_save_rate_pct,
            native_upload_no_watermarks=req.native_upload_no_watermarks,
            utm_bio_tracking_enabled=req.utm_bio_tracking_enabled,
            boosted_post_hard_cap_locked=req.boosted_post_hard_cap_locked,
            retargeting_audience_synced=req.retargeting_audience_synced,
            monthly_ig_boost_spend=req.monthly_ig_boost_spend,
            currency=req.currency,
            account_handle=req.account_handle,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_instagram_funnel_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_instagram_funnel_audit_csv(report)
    slug = safe_export_slug(report.get("account_handle") or "instagram-funnel")
    filename = f"{slug}-instagram-funnel-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-instagram-funnel-draft.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "instagram_funnel_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_instagram_funnel_audit_post(request: Request) -> Response:
    """114th OpenAPI Route (1,020 CI Tests): secret-free Instagram Reels, Hook & Bio-Link Funnel Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceInstagramFunnelAuditRequest(**body)
        report = run_workspace_instagram_funnel_audit(
            workspace_id=wid,
            posts_per_week=req.posts_per_week,
            min_hours_between_posts=req.min_hours_between_posts,
            reel_3s_hook_retention_pct=req.reel_3s_hook_retention_pct,
            draft_approval_gate_enforced=req.draft_approval_gate_enforced,
            cta_funnel_mode=req.cta_funnel_mode,
            story_link_stickers_weekly=req.story_link_stickers_weekly,
            carousel_save_rate_pct=req.carousel_save_rate_pct,
            native_upload_no_watermarks=req.native_upload_no_watermarks,
            utm_bio_tracking_enabled=req.utm_bio_tracking_enabled,
            boosted_post_hard_cap_locked=req.boosted_post_hard_cap_locked,
            retargeting_audience_synced=req.retargeting_audience_synced,
            account_handle=req.account_handle,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_instagram_funnel_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_instagram_funnel_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-instagram-funnel-audit.html"
    log_activity(
        "WORKSPACE_INSTAGRAM_FUNNEL_AUDIT",
        {
            "workspace_id": wid,
            "ig_funnel_score": report["ig_funnel_score"],
            "ig_funnel_grade": report["ig_funnel_grade"],
            "ig_funnel_tier": report["ig_funnel_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-instagram-funnel-draft.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "instagram_funnel_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_lead_form_cro_auditor_post(request: Request) -> Response:
    """115th OpenAPI Route: Public CORS-enabled zero-login Google Ads Lead-Form CRO & Spam-Lead Shield Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicLeadFormCroAuditRequest(**body)
        report = evaluate_google_ads_lead_form_cro_audit(
            form_fields_count=req.form_fields_count,
            spam_protection_mode=req.spam_protection_mode,
            junk_spam_lead_rate_pct=req.junk_spam_lead_rate_pct,
            speed_to_lead_minutes=req.speed_to_lead_minutes,
            above_fold_cta_and_trust_proof=req.above_fold_cta_and_trust_proof,
            work_email_or_phone_validation=req.work_email_or_phone_validation,
            dedicated_thank_you_conversion_tag=req.dedicated_thank_you_conversion_tag,
            mobile_autofill_and_thumb_cta=req.mobile_autofill_and_thumb_cta,
            multi_step_micro_commitment=req.multi_step_micro_commitment,
            crm_instant_autoresponder_sms=req.crm_instant_autoresponder_sms,
            qualified_lead_crm_sync=req.qualified_lead_crm_sync,
            privacy_consent_banner_clean=req.privacy_consent_banner_clean,
            monthly_ad_spend=req.monthly_ad_spend,
            currency=req.currency,
            landing_page_name=req.landing_page_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_lead_form_cro_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_lead_form_cro_audit_csv(report)
    slug = safe_export_slug(report.get("landing_page_name") or "lead-form-cro")
    filename = f"{slug}-lead-form-cro-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-lead-form-cro-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "lead_form_cro_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_lead_form_cro_audit_post(request: Request) -> Response:
    """116th OpenAPI Route (1,040 CI Tests): secret-free Google Ads Lead-Form CRO & Spam-Lead Shield Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceLeadFormCroAuditRequest(**body)
        report = run_workspace_lead_form_cro_audit(
            workspace_id=wid,
            form_fields_count=req.form_fields_count,
            spam_protection_mode=req.spam_protection_mode,
            junk_spam_lead_rate_pct=req.junk_spam_lead_rate_pct,
            speed_to_lead_minutes=req.speed_to_lead_minutes,
            above_fold_cta_and_trust_proof=req.above_fold_cta_and_trust_proof,
            work_email_or_phone_validation=req.work_email_or_phone_validation,
            dedicated_thank_you_conversion_tag=req.dedicated_thank_you_conversion_tag,
            mobile_autofill_and_thumb_cta=req.mobile_autofill_and_thumb_cta,
            multi_step_micro_commitment=req.multi_step_micro_commitment,
            crm_instant_autoresponder_sms=req.crm_instant_autoresponder_sms,
            qualified_lead_crm_sync=req.qualified_lead_crm_sync,
            privacy_consent_banner_clean=req.privacy_consent_banner_clean,
            landing_page_name=req.landing_page_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_lead_form_cro_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_lead_form_cro_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-lead-form-cro-audit.html"
    log_activity(
        "WORKSPACE_LEAD_FORM_CRO_AUDIT",
        {
            "workspace_id": wid,
            "lead_cro_score": report["lead_cro_score"],
            "lead_cro_grade": report["lead_cro_grade"],
            "lead_cro_tier": report["lead_cro_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-lead-form-cro-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "lead_form_cro_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_brand_defense_auditor_post(request: Request) -> Response:
    """117th OpenAPI Route: Public CORS-enabled zero-login Google Ads Brand-Bidding & Competitor Trademark Defense Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicBrandDefenseAuditRequest(**body)
        report = evaluate_google_ads_brand_defense_audit(
            competitors_bidding_on_brand_count=req.competitors_bidding_on_brand_count,
            organic_rank_one_with_sitelinks=req.organic_rank_one_with_sitelinks,
            brand_match_isolation_mode=req.brand_match_isolation_mode,
            brand_excluded_from_nonbrand_and_pmax=req.brand_excluded_from_nonbrand_and_pmax,
            brand_impression_share_pct=req.brand_impression_share_pct,
            brand_cpc_to_nonbrand_ratio_pct=req.brand_cpc_to_nonbrand_ratio_pct,
            manual_cpc_or_target_is_cap_locked=req.manual_cpc_or_target_is_cap_locked,
            trademark_registered_and_monitoring=req.trademark_registered_and_monitoring,
            brand_support_login_negatives_added=req.brand_support_login_negatives_added,
            incrementality_holdout_tested=req.incrementality_holdout_tested,
            monthly_brand_ad_spend=req.monthly_brand_ad_spend,
            currency=req.currency,
            brand_name=req.brand_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_brand_defense_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_brand_defense_audit_csv(report)
    slug = safe_export_slug(report.get("brand_name") or "brand-defense")
    filename = f"{slug}-brand-defense-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-brand-defense-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "brand_defense_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_brand_defense_audit_post(request: Request) -> Response:
    """118th OpenAPI Route (1,060 CI Tests): secret-free Google Ads Brand-Bidding & Competitor Trademark Defense Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceBrandDefenseAuditRequest(**body)
        report = run_workspace_brand_defense_audit(
            workspace_id=wid,
            competitors_bidding_on_brand_count=req.competitors_bidding_on_brand_count,
            organic_rank_one_with_sitelinks=req.organic_rank_one_with_sitelinks,
            brand_match_isolation_mode=req.brand_match_isolation_mode,
            brand_excluded_from_nonbrand_and_pmax=req.brand_excluded_from_nonbrand_and_pmax,
            brand_impression_share_pct=req.brand_impression_share_pct,
            brand_cpc_to_nonbrand_ratio_pct=req.brand_cpc_to_nonbrand_ratio_pct,
            manual_cpc_or_target_is_cap_locked=req.manual_cpc_or_target_is_cap_locked,
            trademark_registered_and_monitoring=req.trademark_registered_and_monitoring,
            brand_support_login_negatives_added=req.brand_support_login_negatives_added,
            incrementality_holdout_tested=req.incrementality_holdout_tested,
            brand_name=req.brand_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_brand_defense_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_brand_defense_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-brand-defense-audit.html"
    log_activity(
        "WORKSPACE_BRAND_DEFENSE_AUDIT",
        {
            "workspace_id": wid,
            "brand_defense_score": report["brand_defense_score"],
            "brand_defense_grade": report["brand_defense_grade"],
            "brand_defense_tier": report["brand_defense_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-brand-defense-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "brand_defense_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_display_placement_auditor_post(request: Request) -> Response:
    """119th OpenAPI Route: Public CORS-enabled zero-login Google Ads Display Network & Mobile-App Junk-Click Shield Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicDisplayPlacementAuditRequest(**body)
        report = evaluate_google_ads_display_placement_audit(
            display_inventory_mode=req.display_inventory_mode,
            mobile_app_spend_share_pct=req.mobile_app_spend_share_pct,
            search_display_expansion_disabled=req.search_display_expansion_disabled,
            all_141_mobile_app_categories_excluded=req.all_141_mobile_app_categories_excluded,
            parked_domains_and_made_for_ads_blocked=req.parked_domains_and_made_for_ads_blocked,
            sensitive_content_and_kids_exclusions_active=req.sensitive_content_and_kids_exclusions_active,
            frequency_cap_impressions_per_day=req.frequency_cap_impressions_per_day,
            placement_audit_cadence_days=req.placement_audit_cadence_days,
            viewable_ctr_anomaly_pct=req.viewable_ctr_anomaly_pct,
            monthly_display_ad_spend=req.monthly_display_ad_spend,
            currency=req.currency,
            campaign_name=req.campaign_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_display_placement_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_display_placement_audit_csv(report)
    slug = safe_export_slug(report.get("campaign_name") or "display-placement")
    filename = f"{slug}-display-placement-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-display-placement-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "display_placement_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_display_placement_audit_post(request: Request) -> Response:
    """120th OpenAPI Route Milestone (1,080 CI Tests): secret-free Google Ads Display Network & Mobile-App Junk-Click Shield Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceDisplayPlacementAuditRequest(**body)
        report = run_workspace_display_placement_audit(
            workspace_id=wid,
            display_inventory_mode=req.display_inventory_mode,
            mobile_app_spend_share_pct=req.mobile_app_spend_share_pct,
            search_display_expansion_disabled=req.search_display_expansion_disabled,
            all_141_mobile_app_categories_excluded=req.all_141_mobile_app_categories_excluded,
            parked_domains_and_made_for_ads_blocked=req.parked_domains_and_made_for_ads_blocked,
            sensitive_content_and_kids_exclusions_active=req.sensitive_content_and_kids_exclusions_active,
            frequency_cap_impressions_per_day=req.frequency_cap_impressions_per_day,
            placement_audit_cadence_days=req.placement_audit_cadence_days,
            viewable_ctr_anomaly_pct=req.viewable_ctr_anomaly_pct,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_display_placement_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_display_placement_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-display-placement-audit.html"
    log_activity(
        "WORKSPACE_DISPLAY_PLACEMENT_AUDIT",
        {
            "workspace_id": wid,
            "display_shield_score": report["display_shield_score"],
            "display_shield_grade": report["display_shield_grade"],
            "display_shield_tier": report["display_shield_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-display-placement-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "display_placement_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_ai_tokenomics_auditor_post(request: Request) -> Response:
    """121st OpenAPI Route: Public CORS-enabled zero-login AI Marketing Tokenomics & Spend-Cap ROI Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAiTokenomicsAuditRequest(**body)
        report = evaluate_ai_marketing_tokenomics_audit(
            model_routing_mode=req.model_routing_mode,
            deterministic_precheck_share_pct=req.deterministic_precheck_share_pct,
            avg_prompt_context_tokens=req.avg_prompt_context_tokens,
            agent_retry_loop_cap_enabled=req.agent_retry_loop_cap_enabled,
            per_workspace_monthly_token_cap_locked=req.per_workspace_monthly_token_cap_locked,
            pre_llm_spend_cap_gate_active=req.pre_llm_spend_cap_gate_active,
            pilot_and_production_budgets_separated=req.pilot_and_production_budgets_separated,
            roi_per_task_dashboard_tracked=req.roi_per_task_dashboard_tracked,
            monthly_llm_api_spend=req.monthly_llm_api_spend,
            monthly_ad_spend_governed=req.monthly_ad_spend_governed,
            currency=req.currency,
            stack_name=req.stack_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_ai_tokenomics_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_ai_tokenomics_audit_csv(report)
    slug = safe_export_slug(report.get("stack_name") or "ai-tokenomics")
    filename = f"{slug}-ai-tokenomics-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-ai-tokenomics-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "ai_tokenomics_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_ai_tokenomics_audit_post(request: Request) -> Response:
    """122nd OpenAPI Route (1,100 CI Tests Milestone): secret-free AI Marketing Tokenomics & Spend-Cap ROI Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAiTokenomicsAuditRequest(**body)
        report = run_workspace_ai_tokenomics_audit(
            workspace_id=wid,
            model_routing_mode=req.model_routing_mode,
            deterministic_precheck_share_pct=req.deterministic_precheck_share_pct,
            avg_prompt_context_tokens=req.avg_prompt_context_tokens,
            agent_retry_loop_cap_enabled=req.agent_retry_loop_cap_enabled,
            per_workspace_monthly_token_cap_locked=req.per_workspace_monthly_token_cap_locked,
            pre_llm_spend_cap_gate_active=req.pre_llm_spend_cap_gate_active,
            pilot_and_production_budgets_separated=req.pilot_and_production_budgets_separated,
            roi_per_task_dashboard_tracked=req.roi_per_task_dashboard_tracked,
            monthly_llm_api_spend=req.monthly_llm_api_spend,
            stack_name=req.stack_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_ai_tokenomics_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_ai_tokenomics_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-ai-tokenomics-audit.html"
    log_activity(
        "WORKSPACE_AI_TOKENOMICS_AUDIT",
        {
            "workspace_id": wid,
            "tokenomics_score": report["tokenomics_score"],
            "tokenomics_grade": report["tokenomics_grade"],
            "tokenomics_tier": report["tokenomics_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-ai-tokenomics-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "ai_tokenomics_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_auto_apply_guard_auditor_post(request: Request) -> Response:
    """123rd OpenAPI Route: Public CORS-enabled zero-login Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Guardrail Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAutoApplyGuardAuditRequest(**body)
        report = evaluate_google_ads_auto_apply_guard_audit(
            aar_autonomy_mode=req.aar_autonomy_mode,
            active_aar_rules_count=req.active_aar_rules_count,
            search_partners_network_disabled=req.search_partners_network_disabled,
            broad_match_auto_upgrade_disabled=req.broad_match_auto_upgrade_disabled,
            auto_bid_and_budget_raise_disabled=req.auto_bid_and_budget_raise_disabled,
            auto_created_assets_and_final_url_expansion_disabled=req.auto_created_assets_and_final_url_expansion_disabled,
            change_history_google_rep_audit_cadence_days=req.change_history_google_rep_audit_cadence_days,
            search_partners_spend_share_pct=req.search_partners_spend_share_pct,
            monthly_search_ad_spend=req.monthly_search_ad_spend,
            currency=req.currency,
            account_name=req.account_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_auto_apply_guard_html(report, agency_name=req.agency_name)
    csv_doc = build_auto_apply_guard_csv(report)
    slug = safe_export_slug(report.get("account_name") or "auto-apply-guard")
    filename = f"{slug}-auto-apply-guard-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-auto-apply-guard-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "auto_apply_guard_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_auto_apply_guard_audit_post(request: Request) -> Response:
    """124th OpenAPI Route (1,120 CI Tests): secret-free Google Ads Auto-Apply (AAR) & Search Partners Stealth-Burn Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAutoApplyGuardAuditRequest(**body)
        report = run_workspace_auto_apply_guard_audit(
            workspace_id=wid,
            aar_autonomy_mode=req.aar_autonomy_mode,
            active_aar_rules_count=req.active_aar_rules_count,
            search_partners_network_disabled=req.search_partners_network_disabled,
            broad_match_auto_upgrade_disabled=req.broad_match_auto_upgrade_disabled,
            auto_bid_and_budget_raise_disabled=req.auto_bid_and_budget_raise_disabled,
            auto_created_assets_and_final_url_expansion_disabled=req.auto_created_assets_and_final_url_expansion_disabled,
            change_history_google_rep_audit_cadence_days=req.change_history_google_rep_audit_cadence_days,
            search_partners_spend_share_pct=req.search_partners_spend_share_pct,
            account_name=req.account_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_auto_apply_guard_html(report, agency_name=req.agency_name)
    csv_doc = build_auto_apply_guard_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-auto-apply-guard-audit.html"
    log_activity(
        "WORKSPACE_AUTO_APPLY_GUARD_AUDIT",
        {
            "workspace_id": wid,
            "auto_apply_score": report["auto_apply_score"],
            "auto_apply_grade": report["auto_apply_grade"],
            "auto_apply_tier": report["auto_apply_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-auto-apply-guard-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "auto_apply_guard_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_dsa_url_guard_auditor_post(request: Request) -> Response:
    """125th OpenAPI Route: Public CORS-enabled zero-login Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guardrail Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicDsaUrlGuardAuditRequest(**body)
        report = evaluate_google_ads_dsa_url_guard_audit(
            dsa_targeting_mode=req.dsa_targeting_mode,
            non_converting_url_spend_pct=req.non_converting_url_spend_pct,
            blog_careers_login_legal_excluded=req.blog_careers_login_legal_excluded,
            out_of_stock_and_404_urls_blocked=req.out_of_stock_and_404_urls_blocked,
            exact_search_keywords_negated_in_dsa=req.exact_search_keywords_negated_in_dsa,
            brand_terms_excluded_from_dsa=req.brand_terms_excluded_from_dsa,
            dsa_search_term_harvest_cadence_days=req.dsa_search_term_harvest_cadence_days,
            monthly_dsa_ad_spend=req.monthly_dsa_ad_spend,
            currency=req.currency,
            domain_name=req.domain_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_dsa_url_guard_html(report, agency_name=req.agency_name)
    csv_doc = build_dsa_url_guard_csv(report)
    slug = safe_export_slug(report.get("domain_name") or "dsa-url-guard")
    filename = f"{slug}-dsa-url-guard-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-dsa-url-guard-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "dsa_url_guard_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_dsa_url_guard_audit_post(request: Request) -> Response:
    """126th OpenAPI Route (1,140 CI Tests): secret-free Google Ads Dynamic Search Ads (DSA) & URL-Bleed Guard Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceDsaUrlGuardAuditRequest(**body)
        report = run_workspace_dsa_url_guard_audit(
            workspace_id=wid,
            dsa_targeting_mode=req.dsa_targeting_mode,
            non_converting_url_spend_pct=req.non_converting_url_spend_pct,
            blog_careers_login_legal_excluded=req.blog_careers_login_legal_excluded,
            out_of_stock_and_404_urls_blocked=req.out_of_stock_and_404_urls_blocked,
            exact_search_keywords_negated_in_dsa=req.exact_search_keywords_negated_in_dsa,
            brand_terms_excluded_from_dsa=req.brand_terms_excluded_from_dsa,
            dsa_search_term_harvest_cadence_days=req.dsa_search_term_harvest_cadence_days,
            domain_name=req.domain_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_dsa_url_guard_html(report, agency_name=req.agency_name)
    csv_doc = build_dsa_url_guard_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-dsa-url-guard-audit.html"
    log_activity(
        "WORKSPACE_DSA_URL_GUARD_AUDIT",
        {
            "workspace_id": wid,
            "dsa_guard_score": report["dsa_guard_score"],
            "dsa_guard_grade": report["dsa_guard_grade"],
            "dsa_guard_tier": report["dsa_guard_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-dsa-url-guard-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "dsa_url_guard_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_tracking_template_auditor_post(request: Request) -> Response:
    """127th OpenAPI Route: Public CORS-enabled zero-login Google Ads Tracking Template, Final-URL Suffix & GA4 Auto-Tagging (GCLID) Shield Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicTrackingTemplateAuditRequest(**body)
        report = evaluate_google_ads_tracking_template_audit(
            tracking_architecture_mode=req.tracking_architecture_mode,
            ga4_unattributed_direct_share_pct=req.ga4_unattributed_direct_share_pct,
            auto_tagging_gclid_enabled=req.auto_tagging_gclid_enabled,
            final_url_suffix_valuetrack_standardized=req.final_url_suffix_valuetrack_standardized,
            parallel_tracking_redirect_clean=req.parallel_tracking_redirect_clean,
            cross_domain_linker_and_checkout_preserved=req.cross_domain_linker_and_checkout_preserved,
            manual_utm_override_disabled_in_ga4=req.manual_utm_override_disabled_in_ga4,
            monthly_tracked_ad_spend=req.monthly_tracked_ad_spend,
            currency=req.currency,
            property_name=req.property_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_tracking_template_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_tracking_template_audit_csv(report)
    slug = safe_export_slug(report.get("property_name") or "tracking-template")
    filename = f"{slug}-tracking-template-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-tracking-template-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "tracking_template_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_tracking_template_audit_post(request: Request) -> Response:
    """128th OpenAPI Route (1,160 CI Tests): secret-free Google Ads Tracking Template & GA4 Attribution Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceTrackingTemplateAuditRequest(**body)
        report = run_workspace_tracking_template_audit(
            workspace_id=wid,
            tracking_architecture_mode=req.tracking_architecture_mode,
            ga4_unattributed_direct_share_pct=req.ga4_unattributed_direct_share_pct,
            auto_tagging_gclid_enabled=req.auto_tagging_gclid_enabled,
            final_url_suffix_valuetrack_standardized=req.final_url_suffix_valuetrack_standardized,
            parallel_tracking_redirect_clean=req.parallel_tracking_redirect_clean,
            cross_domain_linker_and_checkout_preserved=req.cross_domain_linker_and_checkout_preserved,
            manual_utm_override_disabled_in_ga4=req.manual_utm_override_disabled_in_ga4,
            property_name=req.property_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_tracking_template_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_tracking_template_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-tracking-template-audit.html"
    log_activity(
        "WORKSPACE_TRACKING_TEMPLATE_AUDIT",
        {
            "workspace_id": wid,
            "tracking_score": report["tracking_score"],
            "tracking_grade": report["tracking_grade"],
            "tracking_tier": report["tracking_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-tracking-template-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "tracking_template_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_consent_mode_auditor_post(request: Request) -> Response:
    """129th OpenAPI Route: Public CORS-enabled zero-login Google Ads Consent Mode v2 & Enhanced Conversions (EEA/UK Compliance) Shield Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicConsentModeAuditRequest(**body)
        report = evaluate_google_ads_consent_mode_audit(
            consent_mode_architecture=req.consent_mode_architecture,
            eea_uk_traffic_share_pct=req.eea_uk_traffic_share_pct,
            ad_user_data_and_personalization_signals_sent=req.ad_user_data_and_personalization_signals_sent,
            google_certified_cmp_tcf_v2_active=req.google_certified_cmp_tcf_v2_active,
            enhanced_conversions_sha256_hashed_enabled=req.enhanced_conversions_sha256_hashed_enabled,
            conversion_modeling_and_url_passthrough_enabled=req.conversion_modeling_and_url_passthrough_enabled,
            default_denied_before_tags_fire_verified=req.default_denied_before_tags_fire_verified,
            monthly_google_ads_spend=req.monthly_google_ads_spend,
            currency=req.currency,
            property_name=req.property_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_consent_mode_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_consent_mode_audit_csv(report)
    slug = safe_export_slug(report.get("property_name") or "consent-mode")
    filename = f"{slug}-consent-mode-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-consent-mode-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "consent_mode_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_consent_mode_audit_post(request: Request) -> Response:
    """130th OpenAPI Route Milestone (1,180 CI Tests): secret-free Google Ads Consent Mode v2 & Enhanced Conversions Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceConsentModeAuditRequest(**body)
        report = run_workspace_consent_mode_audit(
            workspace_id=wid,
            consent_mode_architecture=req.consent_mode_architecture,
            eea_uk_traffic_share_pct=req.eea_uk_traffic_share_pct,
            ad_user_data_and_personalization_signals_sent=req.ad_user_data_and_personalization_signals_sent,
            google_certified_cmp_tcf_v2_active=req.google_certified_cmp_tcf_v2_active,
            enhanced_conversions_sha256_hashed_enabled=req.enhanced_conversions_sha256_hashed_enabled,
            conversion_modeling_and_url_passthrough_enabled=req.conversion_modeling_and_url_passthrough_enabled,
            default_denied_before_tags_fire_verified=req.default_denied_before_tags_fire_verified,
            property_name=req.property_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_consent_mode_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_consent_mode_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-consent-mode-audit.html"
    log_activity(
        "WORKSPACE_CONSENT_MODE_AUDIT",
        {
            "workspace_id": wid,
            "consent_score": report["consent_score"],
            "consent_grade": report["consent_grade"],
            "consent_tier": report["consent_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-consent-mode-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "consent_mode_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_account_structure_auditor_post(request: Request) -> Response:
    """131st OpenAPI Route: Public CORS-enabled zero-login Google Ads Account-Structure Consolidation & Budget-Fragmentation (Hagakure) Shield Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicAccountStructureAuditRequest(**body)
        report = evaluate_google_ads_account_structure_audit(
            structure_architecture_mode=req.structure_architecture_mode,
            active_campaigns_count=req.active_campaigns_count,
            avg_monthly_conversions_per_campaign=req.avg_monthly_conversions_per_campaign,
            limited_by_budget_campaigns_pct=req.limited_by_budget_campaigns_pct,
            brand_and_nonbrand_campaigns_separated=req.brand_and_nonbrand_campaigns_separated,
            internal_keyword_overlap_eliminated=req.internal_keyword_overlap_eliminated,
            shared_budget_waste_guard_locked=req.shared_budget_waste_guard_locked,
            monthly_account_ad_spend=req.monthly_account_ad_spend,
            currency=req.currency,
            account_name=req.account_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_account_structure_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_account_structure_audit_csv(report)
    slug = safe_export_slug(report.get("account_name") or "account-structure")
    filename = f"{slug}-account-structure-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-account-structure-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "account_structure_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_account_structure_audit_post(request: Request) -> Response:
    """132nd OpenAPI Route (TRIPLE HISTORIC MILESTONE: 1,200 CI Tests + 60 SEO Pages): secret-free Google Ads Account-Structure Consolidation Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAccountStructureAuditRequest(**body)
        report = run_workspace_account_structure_audit(
            workspace_id=wid,
            structure_architecture_mode=req.structure_architecture_mode,
            active_campaigns_count=req.active_campaigns_count,
            avg_monthly_conversions_per_campaign=req.avg_monthly_conversions_per_campaign,
            limited_by_budget_campaigns_pct=req.limited_by_budget_campaigns_pct,
            brand_and_nonbrand_campaigns_separated=req.brand_and_nonbrand_campaigns_separated,
            internal_keyword_overlap_eliminated=req.internal_keyword_overlap_eliminated,
            shared_budget_waste_guard_locked=req.shared_budget_waste_guard_locked,
            account_name=req.account_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_account_structure_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_account_structure_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-account-structure-audit.html"
    log_activity(
        "WORKSPACE_ACCOUNT_STRUCTURE_AUDIT",
        {
            "workspace_id": wid,
            "structure_score": report["structure_score"],
            "structure_grade": report["structure_grade"],
            "structure_tier": report["structure_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-account-structure-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "account_structure_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def public_click_fraud_auditor_post(request: Request) -> Response:
    """133rd OpenAPI Route: Public CORS-enabled zero-login Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Auditor (?format=json|html|csv|markdown)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicClickFraudAuditRequest(**body)
        report = evaluate_google_ads_click_fraud_audit(
            click_shield_mode=req.click_shield_mode,
            invalid_and_bot_click_share_pct=req.invalid_and_bot_click_share_pct,
            ip_exclusions_and_competitor_ips_blocked=req.ip_exclusions_and_competitor_ips_blocked,
            datacenter_vpn_and_bot_farms_filtered=req.datacenter_vpn_and_bot_farms_filtered,
            geo_presence_only_blocking_foreign_farms=req.geo_presence_only_blocking_foreign_farms,
            zero_scroll_bounce_velocity_alerts_active=req.zero_scroll_bounce_velocity_alerts_active,
            monthly_invalid_click_refund_audit_active=req.monthly_invalid_click_refund_audit_active,
            monthly_google_ads_spend=req.monthly_google_ads_spend,
            currency=req.currency,
            account_name=req.account_name,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    html_doc = build_click_fraud_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_click_fraud_audit_csv(report)
    slug = safe_export_slug(report.get("account_name") or "click-fraud")
    filename = f"{slug}-click-fraud-audit.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-click-fraud-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {"version": API_VERSION, "filename": filename, "click_fraud_audit": report, "html": html_doc, "csv": csv_doc},
        status_code=200,
    )


async def workspace_click_fraud_audit_post(request: Request) -> Response:
    """134th OpenAPI Route (1,220 CI Tests): secret-free Google Ads Click-Fraud, Bot-Traffic & IP-Exclusion Shield Audit grounded in one workspace (?format=json|html|csv|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceClickFraudAuditRequest(**body)
        report = run_workspace_click_fraud_audit(
            workspace_id=wid,
            click_shield_mode=req.click_shield_mode,
            invalid_and_bot_click_share_pct=req.invalid_and_bot_click_share_pct,
            ip_exclusions_and_competitor_ips_blocked=req.ip_exclusions_and_competitor_ips_blocked,
            datacenter_vpn_and_bot_farms_filtered=req.datacenter_vpn_and_bot_farms_filtered,
            geo_presence_only_blocking_foreign_farms=req.geo_presence_only_blocking_foreign_farms,
            zero_scroll_bounce_velocity_alerts_active=req.zero_scroll_bounce_velocity_alerts_active,
            monthly_invalid_click_refund_audit_active=req.monthly_invalid_click_refund_audit_active,
            account_name=req.account_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 422
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_click_fraud_audit_html(report, agency_name=req.agency_name)
    csv_doc = build_click_fraud_audit_csv(report)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-click-fraud-audit.html"
    log_activity(
        "WORKSPACE_CLICK_FRAUD_AUDIT",
        {
            "workspace_id": wid,
            "click_fraud_score": report["click_fraud_score"],
            "click_fraud_grade": report["click_fraud_grade"],
            "click_fraud_tier": report["click_fraud_tier"],
        },
        status="COMPLETED",
    )
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-click-fraud-paused.csv"'},
        )
    if fmt in ("md", "markdown"):
        return Response(content=report["markdown_report"], media_type="text/markdown; charset=utf-8")
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "click_fraud_audit": report,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def workspace_anomaly_audit_post(request: Request) -> Response:
    """Run a secret-free Spend Anomaly & Auto-Freeze drill against one workspace's stored caps (JSON or ?format=html)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceAnomalyAuditRequest(**body)
        audit = run_workspace_anomaly_audit(
            workspace_id=wid,
            today_spend=req.today_spend,
            baseline_cpc=req.baseline_cpc,
            current_cpc=req.current_cpc,
            baseline_ctr_pct=req.baseline_ctr_pct,
            current_ctr_pct=req.current_ctr_pct,
            baseline_cvr_pct=req.baseline_cvr_pct,
            current_cvr_pct=req.current_cvr_pct,
            campaign_name=req.campaign_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    agency_name = str(req.agency_name or "StrataMark AI").strip()[:100] or "StrataMark AI"
    html_doc = build_workspace_anomaly_audit_html(audit, agency_name=agency_name)
    slug = safe_export_slug(audit.get("workspace_name") or wid)
    filename = f"{slug}-anomaly-freeze-report.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "agency_name": agency_name,
            "filename": filename,
            "anomaly_audit": audit,
            "html": html_doc,
        },
        status_code=200,
    )


async def workspace_safety_brief_post(request: Request) -> Response:
    """Generate a white-label secret-free 1-Page Client Safety & Trust Brief (?format=json|html|markdown)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceSafetyBriefRequest(**body)
        brief = build_workspace_safety_brief(
            workspace_id=wid,
            client_contact=req.client_contact,
            agency_name=req.agency_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    html_doc = build_workspace_safety_brief_html(brief, agency_name=brief["agency_name"])
    slug = safe_export_slug(brief.get("workspace_name") or wid)
    filename = f"{slug}-client-safety-brief.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt in ("md", "markdown"):
        return Response(
            content=brief["markdown"],
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-client-safety-brief.md"'},
        )
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "filename": filename,
            "safety_brief": brief,
            "html": html_doc,
        },
        status_code=200,
    )


async def workspace_before_after_report_post(request: Request) -> Response:
    """Generate a secret-free Before vs. After Spend-Leak & Retainer Impact Report for one workspace."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceBeforeAfterReportRequest(**body)
        report = build_workspace_before_after_report(
            workspace_id=wid,
            monthly_ad_spend=req.monthly_ad_spend,
            waste_pct=req.waste_pct,
            agency_retainer=req.agency_retainer,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    agency_name = str(req.agency_name or "StrataMark AI").strip()[:100] or "StrataMark AI"
    html_doc = build_before_after_impact_html(report, agency_name=agency_name)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-before-after-impact-report.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse(
        {
            "version": API_VERSION,
            "workspace_id": wid,
            "agency_name": agency_name,
            "filename": filename,
            "report": report,
            "html": html_doc,
        },
        status_code=200,
    )


async def public_audit_readiness_post(request: Request) -> JSONResponse:
    """Public CORS-enabled zero-login Pre-Launch Campaign Safety & Budget Pacing Grader."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PublicLaunchReadinessRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    report = evaluate_public_launch_readiness(
        monthly_budget=req.monthly_budget,
        daily_budget=req.daily_budget,
        currency=req.currency,
        landing_url=req.landing_url,
        starts_paused=req.starts_paused,
        ig_starts_draft=req.ig_starts_draft,
        has_negative_keywords=req.has_negative_keywords,
        has_utm_tracking=req.has_utm_tracking,
        has_conversion_tracking=req.has_conversion_tracking,
        rsa_limits_verified=req.rsa_limits_verified,
        human_approval_gate=req.human_approval_gate,
        emergency_stop_tested=req.emergency_stop_tested,
        campaign_name=req.campaign_name,
    )
    return JSONResponse({"version": API_VERSION, "readiness": report}, status_code=200)


async def agency_portfolio_summary_get(request: Request) -> Response:
    """Secret-free multi-workspace Agency Portfolio Rollup & Budget Pacing Command (?format=json|html|csv)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    raw_ids = str(request.query_params.get("workspace_ids") or "").strip()
    ws_filter = [part.strip() for part in raw_ids.split(",") if part.strip()] if raw_ids else None
    agency_name = str(request.query_params.get("agency_name") or "StrataMark AI").strip()[:100] or "StrataMark AI"
    rollup = build_agency_portfolio_rollup(workspace_ids=ws_filter, db_path=get_default_db_path())
    html_doc = build_agency_portfolio_rollup_html(rollup, agency_name=agency_name)
    csv_doc = build_agency_portfolio_rollup_csv(rollup)
    slug = safe_export_slug(agency_name)

    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-agency-portfolio-report.html"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-agency-portfolio-pacing.csv"'},
        )
    return JSONResponse(
        {
            "version": API_VERSION,
            "agency_name": agency_name,
            "filename": f"{slug}-agency-portfolio-report.html",
            "portfolio": rollup,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def pricing_catalog(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "plans": list(SAAS_PLANS.values()),
            "supported_webhooks": ["dodopayments", "lemonsqueezy", "stripe", "razorpay", "custom"],
        }
    )


async def auth_register(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = RegisterUserRequest(**body)
        user = register_user(
            email=req.email,
            password=req.password,
            full_name=req.full_name,
            business_name=req.business_name,
            plan_tier="FREE",
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 409 if "already exists" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"user": user}, status_code=201)


async def auth_login(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = LoginUserRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    user = authenticate_user(req.email, req.password, db_path=get_default_db_path())
    if not user:
        return JSONResponse({"error": "Invalid email or password."}, status_code=401)
    return JSONResponse({"user": user}, status_code=200)


async def get_workspaces(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    rows = list_workspaces(db_path=get_default_db_path())
    return JSONResponse({"workspaces": rows})


async def create_workspace(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceCreateRequest(**body)
        ws = ensure_workspace(
            name=req.name,
            workspace_id=req.workspace_id,
            plan_tier=req.plan_tier,
            max_monthly_budget=req.max_monthly_budget,
            max_daily_budget=req.max_daily_budget,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"workspace": ws}, status_code=201)


async def workspace_usage(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    db_path = get_default_db_path()
    usage = get_workspace_usage(wid, db_path=db_path)
    vault_status = get_workspace_integrations_status(wid, db_path=db_path)
    has_channel = bool(
        vault_status.get("has_instagram_token")
        or (vault_status.get("has_google_ads_token") and vault_status.get("google_ads_customer_id"))
    )
    onboarding = get_workspace_onboarding_progress(
        wid,
        has_connected_channel=has_channel,
        db_path=db_path,
    )
    return JSONResponse({"usage": usage, "onboarding": onboarding})


async def workspace_runs(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    db_path = get_default_db_path()
    runs = list_workflow_runs(limit=20, workspace_id=wid, db_path=db_path)
    snapshots = list_performance_snapshots(limit=20, workspace_id=wid, db_path=db_path)
    trends = get_kpi_trend_series(workspace_id=wid, limit=20, db_path=db_path)
    return JSONResponse(
        {
            "workspace_id": wid,
            "workflow_runs": runs,
            "performance_snapshots": snapshots,
            "kpi_trends": trends,
        }
    )


async def workspace_runs_compare(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        run_a = int(request.query_params.get("run_a", ""))
        run_b = int(request.query_params.get("run_b", ""))
    except ValueError:
        return JSONResponse({"error": "Query parameters run_a and run_b must be integers."}, status_code=400)
    try:
        comparison = compare_workflow_runs(run_a, run_b, workspace_id=wid, db_path=get_default_db_path())
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    return JSONResponse({"comparison": comparison}, status_code=200)


async def workspace_members_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    members = list_workspace_members(wid, db_path=get_default_db_path())
    return JSONResponse({"workspace_id": wid, "members": members})


async def workspace_members_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceMemberInviteRequest(**body)
        member = invite_workspace_member(
            workspace_id=wid,
            email=req.email,
            full_name=req.full_name,
            password=req.password,
            role=req.role,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        msg = str(exc).lower()
        status = 409 if "already exists" in msg else (404 if "not found" in msg else 400)
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"member": member}, status_code=201)


async def workspace_member_role_put(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    email = request.path_params["email"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceMemberRoleRequest(**body)
        updated = update_workspace_member_role(wid, email, req.role, db_path=get_default_db_path())
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"member": updated}, status_code=200)


async def workspace_member_delete(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    email = request.path_params["email"]
    try:
        remove_workspace_member(wid, email, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"removed": True, "email": email}, status_code=200)


async def workspace_calendar(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    items = list_content_calendar(limit=30, workspace_id=wid, db_path=get_default_db_path())
    return JSONResponse({"workspace_id": wid, "content_calendar": items})


async def workspace_settings_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    settings = get_workspace_settings(wid, db_path=get_default_db_path())
    return JSONResponse({"settings": settings})


async def workspace_settings_put(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceSettingsUpdateRequest(**body)
        updated = update_workspace_settings(
            workspace_id=wid,
            business_name=req.business_name,
            product=req.product,
            audience=req.audience,
            goal=req.goal,
            monthly_budget=req.monthly_budget,
            currency=req.currency,
            landing_url=req.landing_url,
            max_monthly_budget=req.max_monthly_budget,
            max_daily_budget=req.max_daily_budget,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"settings": updated})


async def workspace_plan_put(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspacePlanUpdateRequest(**body)
        updated = update_workspace_plan(wid, req.plan_tier, db_path=get_default_db_path())
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"workspace": updated})


async def workspace_integrations_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    status = get_workspace_integrations_status(wid, db_path=get_default_db_path())
    return JSONResponse({"integrations": status})


async def workspace_integrations_put(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceIntegrationsUpdateRequest(**body)
        status = save_workspace_integrations(
            workspace_id=wid,
            instagram_account_id=req.instagram_account_id,
            instagram_access_token=req.instagram_access_token,
            google_ads_customer_id=req.google_ads_customer_id,
            google_ads_login_customer_id=req.google_ads_login_customer_id,
            google_ads_refresh_token=req.google_ads_refresh_token,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"integrations": status})


async def billing_webhook(request: Request) -> JSONResponse:
    raw_body = await request.body()
    secret = (os.getenv("BILLING_WEBHOOK_SECRET") or "").strip()
    if secret and not verify_request_webhook_signature(raw_body, dict(request.headers), secret):
        return JSONResponse({"error": "Invalid webhook signature."}, status_code=401)
    try:
        data = json.loads(raw_body.decode("utf-8"))
    except Exception:
        return JSONResponse({"error": "Invalid JSON webhook payload."}, status_code=400)
    if not isinstance(data, dict):
        return JSONResponse({"error": "Webhook payload must be a JSON object."}, status_code=400)
    try:
        normalized = parse_provider_webhook(data, db_path=get_default_db_path())
        req = BillingWebhookRequest(**normalized)
        result = process_payment_webhook(
            event_id=req.event_id,
            workspace_id=req.workspace_id,
            plan_tier=req.plan_tier,
            status=req.status,
            provider=req.provider,
            amount_minor=req.amount_minor,
            currency=req.currency,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse(result, status_code=200)


async def workspace_billing(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    events = list_billing_events(workspace_id=wid, limit=20, db_path=get_default_db_path())
    return JSONResponse({"workspace_id": wid, "billing_events": events})


async def workspace_billing_statement_get(request: Request) -> Response:
    """Return a white-label subscription & usage statement (JSON, printable HTML, or formula-safe CSV)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    db_path = get_default_db_path()
    known_ids = {w["id"] for w in list_workspaces(db_path=db_path)}
    if wid not in known_ids:
        return JSONResponse({"error": f"Workspace '{wid}' not found."}, status_code=404)

    usage = get_workspace_usage(wid, db_path=db_path)
    settings = get_workspace_settings(wid, db_path=db_path)
    merged_usage = {
        **usage,
        "currency": settings.get("currency", "USD"),
        "business_name": settings.get("business_name") or usage.get("workspace_name") or wid,
        "max_monthly_budget": float(settings.get("max_monthly_budget") or 25000.0),
        "max_daily_budget": float(settings.get("max_daily_budget") or 1000.0),
    }
    events = list_billing_events(workspace_id=wid, limit=50, db_path=db_path)
    agency_name = str(request.query_params.get("agency_name") or "StrataMark AI").strip()[:100] or "StrataMark AI"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    slug = safe_export_slug(merged_usage["business_name"])

    html_doc = build_workspace_billing_statement_html(merged_usage, events, agency_name=agency_name)
    csv_doc = build_billing_ledger_csv(merged_usage["business_name"], events)

    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-billing-statement.html"'},
        )
    if fmt == "csv":
        return Response(
            content=csv_doc,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-billing-ledger.csv"'},
        )
    return JSONResponse(
        {
            "workspace_id": wid,
            "filename": f"{slug}-billing-statement.html",
            "agency_name": agency_name,
            "summary": {
                "workspace_name": merged_usage["business_name"],
                "plan_tier": merged_usage["plan_tier"],
                "currency": merged_usage["currency"],
                "runs_this_month": merged_usage["runs_this_month"],
                "monthly_run_limit": merged_usage["monthly_run_limit"],
                "max_monthly_budget": merged_usage["max_monthly_budget"],
                "max_daily_budget": merged_usage["max_daily_budget"],
            },
            "receipt_count": len(events),
            "billing_events": events,
            "html": html_doc,
            "csv": csv_doc,
        },
        status_code=200,
    )


async def sandbox_simulate_endpoint(request: Request) -> JSONResponse:
    """Public CORS-enabled deterministic Guardrail Sandbox simulator (zero DB writes, zero LLM calls)."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = GuardrailSandboxRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    verdict = simulate_guardrail_attack(
        requested_monthly=req.requested_monthly,
        max_monthly=req.max_monthly,
        max_daily=req.max_daily,
        currency=req.currency,
        emergency_stop=req.emergency_stop,
        instagram_human_approved=req.instagram_human_approved,
        webhook_url=req.webhook_url,
        landing_url=req.landing_url,
        rsa_headline=req.rsa_headline,
        csv_campaign_name=req.csv_campaign_name,
    )
    return JSONResponse({"version": API_VERSION, "simulation": verdict}, status_code=200)


async def workspace_clone_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    src_wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceCloneRequest(**body)
        cloned = clone_workspace_template(
            source_workspace_id=src_wid,
            new_name=req.new_name,
            new_workspace_id=req.new_workspace_id,
            plan_tier=req.plan_tier,
            copy_budget_caps=req.copy_budget_caps,
            copy_brand_profile=req.copy_brand_profile,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        msg = str(exc).lower()
        status = 404 if "not found" in msg else (409 if "already exists" in msg else 400)
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "WORKSPACE_TEMPLATE_CLONED",
        {
            "workspace_id": cloned["workspace"]["id"],
            "source_workspace_id": src_wid,
            "credentials_copied": False,
        },
        status="COMPLETED",
    )
    return JSONResponse(cloned, status_code=201)


async def workspace_blueprint_export_get(request: Request) -> Response:
    """Export a strictly secret-free Workspace Guardrail Blueprint JSON (or downloadable file)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        blueprint = export_workspace_guardrail_blueprint(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "download":
        slug = safe_export_slug(blueprint.get("source_workspace_name") or wid)
        return Response(
            content=json.dumps(blueprint, indent=2),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-guardrail-blueprint.json"'},
        )
    return JSONResponse({"blueprint": blueprint}, status_code=200)


async def workspace_blueprint_import_post(request: Request) -> JSONResponse:
    """Create a brand-new isolated client workspace from a secret-free Guardrail Blueprint JSON."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceBlueprintImportRequest(**body)
        imported = import_workspace_guardrail_blueprint(
            blueprint=req.blueprint,
            new_name=req.new_name,
            new_workspace_id=req.new_workspace_id,
            plan_tier=req.plan_tier,
            apply_brand_defaults=req.apply_brand_defaults,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        msg = str(exc).lower()
        status = 409 if "already exists" in msg else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "WORKSPACE_BLUEPRINT_IMPORTED",
        {
            "workspace_id": imported["workspace"]["id"],
            "credentials_imported": False,
            "imported_counts": imported["imported_counts"],
        },
        status="COMPLETED",
    )
    return JSONResponse(imported, status_code=201)


async def workspace_campaign_export_bundle_get(request: Request) -> Response:
    """Return a 1-click secret-free Agency Client Handover Bundle (Blueprint + CSVs + Draft Calendar)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    db_path = get_default_db_path()
    try:
        bundle = build_workspace_handover_bundle(wid, db_path=db_path)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    events = list_billing_events(workspace_id=wid, limit=50, db_path=db_path)
    ws_name = bundle["workspace_name"]
    bundle["exports"] = {
        "negatives_google_ads_csv": build_workspace_negative_library_csv(
            f"{ws_name} - Guardrail Negatives",
            bundle.get("negative_keywords") or [],
        ),
        "billing_ledger_csv": build_billing_ledger_csv(ws_name, events),
    }

    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "download":
        slug = safe_export_slug(ws_name)
        return Response(
            content=json.dumps(bundle, indent=2),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-client-handover-bundle.json"'},
        )
    return JSONResponse({"bundle": bundle}, status_code=200)


async def workspace_guardrails_verify_post(request: Request) -> JSONResponse:
    """Verify a proposed campaign against one workspace's real stored spend caps, quota & negative blocklist."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceGuardrailVerifyRequest(**body)
        verdict = verify_workspace_campaign_guardrails(
            workspace_id=wid,
            requested_monthly=req.requested_monthly,
            landing_url=req.landing_url,
            rsa_headline=req.rsa_headline,
            target_keywords=req.target_keywords,
            emergency_stop=req.emergency_stop,
            instagram_human_approved=req.instagram_human_approved,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"verification": verdict}, status_code=200)


async def workspace_guardrail_score_get(request: Request) -> JSONResponse:
    """Return a workspace's live 0-100 Guardrail Hygiene Score, 7 pillars & SHA-256 fingerprint."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        report = compute_workspace_guardrail_score(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"guardrail_score": report}, status_code=200)


async def workspace_compliance_certificate_get(request: Request) -> Response:
    """Generate a white-label printable Boardroom Guardrail Compliance Certificate (JSON or ?format=html)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        report = compute_workspace_guardrail_score(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    agency_name = str(request.query_params.get("agency_name") or "StrataMark AI").strip()[:100] or "StrataMark AI"
    html_doc = build_workspace_compliance_certificate_html(report, agency_name=agency_name)
    slug = safe_export_slug(report.get("workspace_name") or wid)
    filename = f"{slug}-guardrail-compliance-certificate.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse(
        {
            "workspace_id": wid,
            "filename": filename,
            "agency_name": agency_name,
            "guardrail_score": report,
            "html": html_doc,
        },
        status_code=200,
    )


async def workspace_onboarding_pack_get(request: Request) -> Response:
    """Return a white-label Client Welcome & 30-Day Safe Kickoff Packet (JSON or ?format=html)."""
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        pack = build_workspace_onboarding_pack(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    agency_name = str(request.query_params.get("agency_name") or "StrataMark AI").strip()[:100] or "StrataMark AI"
    html_doc = build_workspace_onboarding_pack_html(pack, agency_name=agency_name)
    slug = safe_export_slug(pack.get("workspace_name") or wid)
    filename = f"{slug}-client-onboarding-pack.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse(
        {
            "workspace_id": wid,
            "filename": filename,
            "agency_name": agency_name,
            "onboarding_pack": pack,
            "html": html_doc,
        },
        status_code=200,
    )


async def workspace_summary_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        summary = get_workspace_executive_summary(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"summary": summary}, status_code=200)


async def workspace_audit_trail_get(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        limit = int(request.query_params.get("limit", "50"))
    except ValueError:
        limit = 50
    try:
        trail = get_workspace_compliance_audit_trail(
            wid,
            limit=limit,
            db_path=get_default_db_path(),
        )
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    fmt = (request.query_params.get("format") or "json").strip().lower()
    if fmt == "csv":
        csv_body = build_compliance_audit_trail_csv(trail)
        slug = safe_export_slug(trail.get("business_name") or wid)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{slug}-compliance-audit-trail.csv"',
            },
        )
    return JSONResponse({"audit_trail": trail}, status_code=200)


async def workspace_negatives_get(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    cat = request.query_params.get("category")
    try:
        items = list_workspace_negative_keywords(wid, category=cat, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    fmt = (request.query_params.get("format") or "json").strip().lower()
    if fmt == "csv":
        settings = get_workspace_settings(wid, db_path=get_default_db_path())
        biz = settings.get("business_name") or wid
        csv_body = build_workspace_negative_library_csv(f"{biz} - Negative Library", items)
        slug = safe_export_slug(biz)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{slug}-negative-library.csv"',
            },
        )
    return JSONResponse(
        {
            "workspace_id": wid,
            "count": len(items),
            "negatives": items,
            "starter_packs": NEGATIVE_KEYWORD_PACKS,
        },
        status_code=200,
    )


async def workspace_negatives_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = NegativeKeywordsAddRequest(**body)
        res = add_workspace_negative_keywords(
            workspace_id=wid,
            keywords=req.keywords,
            match_type=req.match_type,
            category=req.category,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "NEGATIVE_KEYWORDS_SAVED",
        {
            "workspace_id": wid,
            "added_count": res["added_count"],
            "match_type": req.match_type.upper(),
            "category": req.category,
        },
        status="COMPLETED",
    )
    return JSONResponse(res, status_code=201)


async def workspace_negatives_delete(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        item_id = int(request.path_params["item_id"])
    except ValueError:
        return JSONResponse({"error": "item_id must be an integer."}, status_code=400)
    deleted = delete_workspace_negative_keyword(wid, item_id, db_path=get_default_db_path())
    if not deleted:
        return JSONResponse({"error": f"Negative keyword #{item_id} not found in workspace '{wid}'."}, status_code=404)
    return JSONResponse({"deleted": True, "id": item_id, "workspace_id": wid}, status_code=200)


async def workspace_alerts_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        rules = get_workspace_alert_rules(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"alert_rules": rules}, status_code=200)


async def workspace_alerts_put(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceAlertRulesUpdateRequest(**body)
        updated = update_workspace_alert_rules(
            workspace_id=wid,
            budget_warn_pct=req.budget_warn_pct,
            budget_critical_pct=req.budget_critical_pct,
            min_ctr_pct=req.min_ctr_pct,
            min_health_score=req.min_health_score,
            max_cpa=req.max_cpa,
            auto_freeze_on_critical=req.auto_freeze_on_critical,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "ALERT_RULES_UPDATED",
        {
            "workspace_id": wid,
            "budget_warn_pct": updated["budget_warn_pct"],
            "budget_critical_pct": updated["budget_critical_pct"],
            "auto_freeze_on_critical": updated["auto_freeze_on_critical"],
        },
        status="COMPLETED",
    )
    return JSONResponse({"alert_rules": updated}, status_code=200)


async def workspace_alerts_evaluate_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceAlertEvaluateRequest(**body)
        result = evaluate_workspace_alert_rules(
            workspace_id=wid,
            current_spend=req.current_spend,
            ctr_percent=req.ctr_percent,
            health_score=req.health_score,
            current_cpa=req.current_cpa,
            monthly_budget_cap=req.monthly_budget_cap,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    if result["overall_status"] == "CRITICAL":
        log_activity(
            "ALERT_CRITICAL_TRIGGERED",
            {
                "workspace_id": wid,
                "spend_utilization_pct": result["spend_utilization_pct"],
                "recommend_emergency_stop": result["recommend_emergency_stop"],
                "codes": [a["code"] for a in result["alerts"]],
            },
            status="BLOCKED",
        )
    return JSONResponse({"evaluation": result}, status_code=200)


async def workspace_signoffs_get(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        limit = int(request.query_params.get("limit", "50"))
    except ValueError:
        limit = 50
    try:
        rows = list_campaign_signoffs(wid, limit=limit, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    fmt = (request.query_params.get("format") or "json").strip().lower()
    if fmt == "csv":
        settings = get_workspace_settings(wid, db_path=get_default_db_path())
        biz = settings.get("business_name") or wid
        csv_body = build_campaign_signoffs_csv(biz, rows)
        slug = safe_export_slug(biz)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{slug}-campaign-signoffs.csv"',
            },
        )
    return JSONResponse({"workspace_id": wid, "count": len(rows), "signoffs": rows}, status_code=200)


async def workspace_signoffs_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = CampaignSignoffCreateRequest(**body)
        receipt = record_campaign_signoff(
            workspace_id=wid,
            campaign_name=req.campaign_name,
            approver_name=req.approver_name,
            channel=req.channel,
            approver_role=req.approver_role,
            monthly_cap=req.monthly_cap,
            daily_cap=req.daily_cap,
            preflight_score=req.preflight_score,
            notes=req.notes,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "CAMPAIGN_LAUNCH_SIGNED_OFF",
        {
            "workspace_id": wid,
            "signoff_id": receipt["id"],
            "campaign_name": receipt["campaign_name"],
            "approver_role": receipt["approver_role"],
            "launch_status": receipt["launch_status"],
        },
        status="APPROVED",
    )
    return JSONResponse({"signoff": receipt}, status_code=201)


async def workspace_templates_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    vert = request.query_params.get("vertical")
    try:
        items = list_workspace_strategy_templates(wid, vertical=vert, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"workspace_id": wid, "count": len(items), "templates": items}, status_code=200)


async def workspace_templates_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = StrategyTemplateCreateRequest(**body)
        tpl = save_workspace_strategy_template(
            workspace_id=wid,
            name=req.name,
            vertical=req.vertical,
            goal=req.goal,
            google_ads_share=req.google_ads_share,
            positioning=req.positioning,
            offer=req.offer,
            default_negative_pack=req.default_negative_pack,
            notes=req.notes,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "STRATEGY_TEMPLATE_SAVED",
        {
            "workspace_id": wid,
            "template_id": tpl["id"],
            "name": tpl["name"],
            "vertical": tpl["vertical"],
        },
        status="COMPLETED",
    )
    return JSONResponse({"template": tpl}, status_code=201)


async def workspace_templates_delete(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        tpl_id = int(request.path_params["template_id"])
    except ValueError:
        return JSONResponse({"error": "template_id must be an integer."}, status_code=400)
    deleted = delete_workspace_strategy_template(wid, tpl_id, db_path=get_default_db_path())
    if not deleted:
        return JSONResponse({"error": f"Strategy template #{tpl_id} not found in workspace '{wid}'."}, status_code=404)
    return JSONResponse({"deleted": True, "id": tpl_id, "workspace_id": wid}, status_code=200)


async def workspace_cap_history_get(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        limit = int(request.query_params.get("limit", "50"))
    except ValueError:
        limit = 50
    try:
        history = list_workspace_cap_history(wid, limit=limit, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    fmt = (request.query_params.get("format") or "json").strip().lower()
    if fmt == "csv":
        settings = get_workspace_settings(wid, db_path=get_default_db_path())
        biz = settings.get("business_name") or wid
        csv_body = build_cap_history_csv(biz, history)
        slug = safe_export_slug(biz)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{slug}-cap-history.csv"',
            },
        )
    return JSONResponse({"workspace_id": wid, "count": len(history), "cap_history": history}, status_code=200)


async def workspaces_portfolio_overview_get(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    overview = get_agency_portfolio_overview(db_path=get_default_db_path())
    fmt = (request.query_params.get("format") or "json").strip().lower()
    if fmt == "csv":
        csv_body = build_agency_portfolio_csv(overview)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="stratamark-agency-portfolio-overview.csv"',
            },
        )
    return JSONResponse({"portfolio": overview}, status_code=200)


async def workspace_webhooks_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        cfg = get_workspace_webhook_config(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse(
        {
            "webhook": cfg,
            "supported_channels": list(SUPPORTED_WEBHOOK_CHANNELS),
            "supported_events": list(SUPPORTED_WEBHOOK_EVENTS),
        },
        status_code=200,
    )


async def workspace_webhooks_put(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceWebhookUpdateRequest(**body)
        cfg = update_workspace_webhook_config(
            workspace_id=wid,
            endpoint_url=req.endpoint_url,
            channel_type=req.channel_type,
            events=req.events,
            signing_secret=req.signing_secret,
            enabled=req.enabled,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "WORKSPACE_WEBHOOK_UPDATED",
        {
            "workspace_id": wid,
            "channel_type": cfg["channel_type"],
            "enabled": cfg["enabled"],
            "events_count": len(cfg["events"]),
        },
        status="COMPLETED",
    )
    return JSONResponse({"webhook": cfg}, status_code=200)


async def workspace_webhooks_delete(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        deleted = delete_workspace_webhook_config(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"deleted": deleted, "workspace_id": wid}, status_code=200)


async def workspace_webhooks_test_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceWebhookTestRequest(**body)
        preview = build_signed_webhook_preview(
            workspace_id=wid,
            event_type=req.event_type,
            sample_payload=req.sample_payload,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "WORKSPACE_WEBHOOK_TESTED",
        {
            "workspace_id": wid,
            "channel_type": preview["channel_type"],
            "event_type": preview["event_type"],
            "dry_run": True,
        },
        status="COMPLETED",
    )
    return JSONResponse({"test_delivery": preview}, status_code=200)


async def workspace_webhooks_deliveries_get(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        limit = int(request.query_params.get("limit", "50"))
    except ValueError:
        limit = 50
    ev_filter = request.query_params.get("event_type")
    try:
        rows = list_workspace_webhook_deliveries(
            wid,
            limit=limit,
            event_type=ev_filter,
            db_path=get_default_db_path(),
        )
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    fmt = (request.query_params.get("format") or "json").strip().lower()
    if fmt == "csv":
        settings = get_workspace_settings(wid, db_path=get_default_db_path())
        biz = settings.get("business_name") or wid
        csv_body = build_webhook_deliveries_csv(biz, rows)
        slug = safe_export_slug(biz)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{slug}-webhook-deliveries.csv"',
            },
        )
    return JSONResponse({"workspace_id": wid, "count": len(rows), "deliveries": rows}, status_code=200)


async def workspace_digest_schedule_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        sched = get_workspace_digest_schedule(wid, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse({"schedule": sched, "supported_days": list(SUPPORTED_DIGEST_DAYS)}, status_code=200)


async def workspace_digest_schedule_put(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceDigestScheduleUpdateRequest(**body)
        sched = update_workspace_digest_schedule(
            workspace_id=wid,
            enabled=req.enabled,
            day_of_week=req.day_of_week,
            send_hour_utc=req.send_hour_utc,
            recipients=req.recipients,
            include_spend_leaks=req.include_spend_leaks,
            include_cap_history=req.include_cap_history,
            include_signoffs=req.include_signoffs,
            include_webhook_status=req.include_webhook_status,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "WORKSPACE_DIGEST_SCHEDULE_UPDATED",
        {
            "workspace_id": wid,
            "enabled": sched["enabled"],
            "day_of_week": sched["day_of_week"],
            "send_hour_utc": sched["send_hour_utc"],
            "recipients_count": len(sched["recipients"]),
        },
        status="COMPLETED",
    )
    return JSONResponse({"schedule": sched}, status_code=200)


async def workspace_digest_schedule_preview_post(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_bytes = await request.body()
    if raw_bytes.strip():
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)
    else:
        body = {}
    try:
        req = WorkspaceDigestPreviewRequest(**body)
        preview = build_workspace_digest_schedule_preview(
            workspace_id=wid,
            agency_name=req.agency_name,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "WORKSPACE_DIGEST_PREVIEWED",
        {"workspace_id": wid, "recipients_count": preview["recipients_count"], "dry_run": True},
        status="COMPLETED",
    )
    fmt = (request.query_params.get("format") or "json").strip().lower()
    if fmt == "html":
        return Response(
            content=preview["html"],
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{preview["filename"]}"'},
        )
    return JSONResponse({"digest_preview": preview}, status_code=200)


async def workspace_api_keys_get(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    include_revoked = str(request.query_params.get("include_revoked", "")).strip().lower() in {"1", "true", "yes"}
    try:
        keys = list_workspace_api_keys(wid, include_revoked=include_revoked, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    return JSONResponse(
        {
            "workspace_id": wid,
            "count": len(keys),
            "api_keys": keys,
            "supported_scopes": list(SUPPORTED_API_KEY_SCOPES),
        },
        status_code=200,
    )


async def workspace_api_keys_post(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkspaceApiKeyCreateRequest(**body)
        minted = create_workspace_api_key(
            workspace_id=wid,
            label=req.label,
            scope=req.scope,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    log_activity(
        "WORKSPACE_API_KEY_CREATED",
        {"workspace_id": wid, "key_id": minted["id"], "label": minted["label"], "scope": minted["scope"]},
        status="COMPLETED",
    )
    return JSONResponse({"api_key": minted}, status_code=201)


async def workspace_api_keys_delete(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    try:
        key_id = int(request.path_params["key_id"])
    except ValueError:
        return JSONResponse({"error": "key_id must be an integer."}, status_code=400)
    try:
        revoked = revoke_workspace_api_key(wid, key_id, db_path=get_default_db_path())
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return JSONResponse({"error": str(exc)}, status_code=status)
    if not revoked:
        return JSONResponse({"error": f"Active API key #{key_id} not found in workspace '{wid}'."}, status_code=404)
    log_activity("WORKSPACE_API_KEY_REVOKED", {"workspace_id": wid, "key_id": key_id}, status="COMPLETED")
    return JSONResponse({"revoked": True, "id": key_id, "workspace_id": wid}, status_code=200)


async def run_workflow_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WorkflowRunRequest(**body)
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)

    preset = next(
        (p for p in MARKETING_STRATEGIES if p["name"] == req.strategy_name),
        MARKETING_STRATEGIES[0],
    )
    strategy_config = {
        **preset,
        "google_ads_share": req.google_ads_share,
        "agent_notes": req.agent_notes,
        "sample_limit": 50,
    }
    result = run_marketing_workflow(
        business=req.business.model_dump(),
        max_monthly=req.max_monthly,
        max_daily=req.max_daily,
        strategy_config=strategy_config,
        workspace_id=req.workspace_id,
        emergency_stop=req.emergency_stop,
        conversation_id=req.conversation_id,
        optimize_context=req.optimize_context,
    )
    status_code = 403 if result.get("blocked") else 200
    return JSONResponse(result, status_code=status_code)


async def workspace_audit_export(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    wid = request.path_params["workspace_id"]
    raw_limit = request.query_params.get("limit", "50")
    try:
        limit = max(1, min(int(raw_limit), 100))
    except ValueError:
        return JSONResponse({"error": "limit must be an integer between 1 and 100."}, status_code=400)
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    events = list_activity_events(limit=limit, workspace_id=wid, db_path=get_default_db_path())
    csv_text = build_audit_log_csv(events, workspace_name=wid)
    if fmt == "csv":
        filename = f"{safe_export_slug(wid)}-audit-log.csv"
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse({"workspace_id": wid, "row_count": len(events), "events": events, "csv": csv_text})


async def spend_leak_audit_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = SpendLeakAuditRequest(**body)
        report = audit_google_ads_spend(
            monthly_spend=req.monthly_spend,
            avg_cpc=req.avg_cpc,
            ctr_percent=req.ctr_percent,
            conversion_rate_percent=req.conversion_rate_percent,
            keywords=req.keywords,
            currency=req.currency,
            industry=req.industry,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"audit": report}, status_code=200)


async def budget_pacing_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = BudgetPacingRequest(**body)
        report = forecast_budget_pacing(
            monthly_budget_cap=req.monthly_budget_cap,
            spend_to_date=req.spend_to_date,
            current_day=req.current_day,
            days_in_month=req.days_in_month,
            conversions_to_date=req.conversions_to_date,
            currency=req.currency,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"pacing": report}, status_code=200)


async def landing_page_audit_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = LandingPageAuditRequest(**body)
        report = audit_landing_page_readiness(
            landing_url=req.landing_url,
            target_keyword=req.target_keyword,
            ad_headline=req.ad_headline,
            page_h1=req.page_h1,
            page_cta=req.page_cta,
            page_copy=req.page_copy,
            form_fields_count=req.form_fields_count,
            has_social_proof=req.has_social_proof,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"landing_audit": report}, status_code=200)


async def generate_proposal_endpoint(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = AgencyProposalRequest(**body)
        html_doc = build_agency_proposal_html(
            prospect_name=req.prospect_name,
            agency_name=req.agency_name,
            industry=req.industry,
            currency=req.currency,
            monthly_ad_spend=req.monthly_ad_spend,
            current_retainer=req.current_retainer,
            stratamark_plan=req.stratamark_plan,
            spend_leak_report=req.spend_leak_report,
            pacing_report=req.pacing_report,
            landing_report=req.landing_report,
            notes=req.notes,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    filename = f"{safe_export_slug(req.prospect_name)}-growth-proposal.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse({"filename": filename, "html": html_doc}, status_code=200)


async def rsa_copy_audit_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = RsaCopyAuditRequest(**body)
        report = audit_google_rsa_copy(
            final_url=req.final_url,
            headlines=req.headlines,
            descriptions=req.descriptions,
            path1=req.path1,
            path2=req.path2,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"rsa_audit": report}, status_code=200)


async def keyword_cleaner_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = KeywordCleanerRequest(**body)
        report = clean_and_wrap_google_keywords(
            raw_keywords=req.raw_keywords,
            campaign_name=req.campaign_name,
            ad_group=req.ad_group,
            include_exact=req.include_exact,
            include_phrase=req.include_phrase,
            auto_split_negatives=req.auto_split_negatives,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"keyword_cleaner": report}, status_code=200)


async def roas_profit_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = RoasProfitRequest(**body)
        report = calculate_roas_and_max_cpc(
            avg_order_value=req.avg_order_value,
            gross_margin_pct=req.gross_margin_pct,
            conversion_rate_pct=req.conversion_rate_pct,
            monthly_ad_spend=req.monthly_ad_spend,
            current_cpc=req.current_cpc,
            currency=req.currency,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"roas_profit": report}, status_code=200)


async def utm_links_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = UtmLinksRequest(**body)
        kit = build_multi_channel_utm_kit(
            base_url=req.base_url,
            campaign_name=req.campaign_name,
            content_label=req.content_label,
            keyword_term=req.keyword_term,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"utm_kit": kit}, status_code=200)


async def instagram_health_audit_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = InstagramHealthAuditRequest(**body)
        report = audit_instagram_account_health(
            followers=req.followers,
            avg_likes=req.avg_likes,
            avg_comments=req.avg_comments,
            avg_saves_shares=req.avg_saves_shares,
            weekly_reels=req.weekly_reels,
            weekly_carousels=req.weekly_carousels,
            cta_mode=req.cta_mode,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"instagram_audit": report}, status_code=200)


async def budget_split_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = BudgetSplitRequest(**body)
        report = allocate_cross_channel_budget(
            monthly_budget=req.monthly_budget,
            goal=req.goal,
            business_type=req.business_type,
            currency=req.currency,
            avg_cpc=req.avg_cpc,
            has_video_assets=req.has_video_assets,
            hard_daily_cap_override=req.hard_daily_cap_override,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"budget_split": report}, status_code=200)


async def preflight_audit_endpoint(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = PreflightAuditRequest(**body)
        report = audit_campaign_preflight(
            business_name=req.business_name,
            agency_name=req.agency_name,
            currency=req.currency,
            monthly_budget_cap=req.monthly_budget_cap,
            checks=req.checks,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    fmt = str(request.query_params.get("format", "json")).strip().lower()
    filename = f"{safe_export_slug(req.business_name)}-preflight-certificate.html"
    if fmt == "html":
        return Response(
            content=report["certificate_html"],
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse({"filename": filename, "preflight": report}, status_code=200)


async def competitor_matrix_endpoint(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = CompetitorMatrixRequest(**body)
        report = analyze_competitor_positioning(
            brand_name=req.brand_name,
            your_offer=req.your_offer,
            your_price_monthly=req.your_price_monthly,
            your_usp=req.your_usp,
            competitor_1_name=req.competitor_1_name,
            competitor_1_price=req.competitor_1_price,
            competitor_1_weakness=req.competitor_1_weakness,
            competitor_2_name=req.competitor_2_name,
            competitor_2_price=req.competitor_2_price,
            competitor_2_weakness=req.competitor_2_weakness,
            currency=req.currency,
            workspace_id=req.workspace_id,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    fmt = str(request.query_params.get("format", "json")).strip().lower()
    filename = f"{safe_export_slug(req.brand_name)}-positioning-brief.html"
    if fmt == "html":
        return Response(
            content=report["positioning_brief_html"],
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse({"filename": filename, "competitor_matrix": report}, status_code=200)


async def weekly_digest_endpoint(request: Request) -> Response:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = WeeklyDigestRequest(**body)
        html_doc = build_weekly_executive_digest_html(
            workspace_name=req.workspace_name,
            agency_name=req.agency_name,
            currency=req.currency,
            kpi_snapshot=req.kpi_snapshot,
            spend_leak_report=req.spend_leak_report,
            pacing_report=req.pacing_report,
            ig_health_report=req.ig_health_report,
            runs_count=req.runs_count,
            drafts_count=req.drafts_count,
            leads_count=req.leads_count,
            activity_events=req.activity_events,
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    filename = f"{safe_export_slug(req.workspace_name)}-weekly-executive-digest.html"
    fmt = str(request.query_params.get("format", "json")).strip().lower()
    if fmt == "html":
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse({"filename": filename, "html": html_doc}, status_code=200)


async def capture_lead_endpoint(request: Request) -> JSONResponse:
    """Public CORS-enabled endpoint for optional early-bird email & waitlist signups."""
    body, err = await _parse_json_body(request)
    if err:
        return err
    try:
        req = LeadCaptureRequest(**body)
        lead = capture_lead(
            email=req.email,
            name=req.name,
            source=req.source,
            currency=req.currency,
            monthly_ad_spend=req.monthly_ad_spend,
            notes=req.notes,
            db_path=get_default_db_path(),
        )
    except ValidationError as exc:
        return JSONResponse({"error": "Validation failed", "details": exc.errors()}, status_code=422)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    status_code = 201 if lead.get("created") else 200
    return JSONResponse({"lead": lead, "message": "Saved to StrataMark AI early-access list."}, status_code=status_code)


async def list_leads_endpoint(request: Request) -> JSONResponse:
    auth_err = _check_api_key(request)
    if auth_err:
        return auth_err
    try:
        limit = int(request.query_params.get("limit", "100"))
    except ValueError:
        limit = 100
    rows = list_leads(limit=limit, db_path=get_default_db_path())
    return JSONResponse({"count": len(rows), "leads": rows}, status_code=200)


async def openapi_schema_endpoint(request: Request) -> JSONResponse:
    return JSONResponse(build_openapi_spec(version=API_VERSION))


async def api_docs_endpoint(request: Request) -> HTMLResponse:
    return HTMLResponse(build_api_docs_html(version=API_VERSION))


routes = [
    Route("/health", health, methods=["GET"]),
    Route("/readiness/launch-checklist", readiness_launch_checklist, methods=["GET"]),
    Route("/metrics/public-summary", metrics_public_summary_get, methods=["GET"]),
    Route("/sandbox/simulate", sandbox_simulate_endpoint, methods=["POST"]),
    Route("/tools/negative-packs", public_negative_packs_get, methods=["GET"]),
    Route("/tools/utm-presets", public_utm_presets_get, methods=["GET"]),
    Route("/tools/launch-rubric", public_launch_rubric_get, methods=["GET"]),
    Route("/tools/audit-readiness", public_audit_readiness_post, methods=["POST"]),
    Route("/tools/before-after-scenarios", public_before_after_scenarios_get, methods=["GET"]),
    Route("/tools/guided-demo", public_guided_demo_get, methods=["GET"]),
    Route("/tools/anomaly-check", public_anomaly_check_post, methods=["POST"]),
    Route("/tools/guardrail-status-preview", public_guardrail_status_preview_get, methods=["GET"]),
    Route("/tools/proposal-deck", public_proposal_deck_post, methods=["POST"]),
    Route("/tools/quality-score-audit", public_quality_score_audit_post, methods=["POST"]),
    Route("/tools/qbr-scorecard", public_qbr_scorecard_post, methods=["POST"]),
    Route("/tools/search-terms-miner", public_search_terms_miner_post, methods=["POST"]),
    Route("/tools/negative-conflicts", public_negative_conflicts_post, methods=["POST"]),
    Route("/tools/bid-strategy-advisor", public_bid_strategy_advisor_post, methods=["POST"]),
    Route("/tools/ad-assets-grader", public_ad_assets_grader_post, methods=["POST"]),
    Route("/tools/ad-groups-grader", public_ad_groups_grader_post, methods=["POST"]),
    Route("/tools/schedule-geo-auditor", public_schedule_geo_auditor_post, methods=["POST"]),
    Route("/tools/conversion-health", public_conversion_health_post, methods=["POST"]),
    Route("/tools/pmax-auditor", public_pmax_auditor_post, methods=["POST"]),
    Route("/tools/shopping-feed-auditor", public_shopping_feed_auditor_post, methods=["POST"]),
    Route("/tools/youtube-placement-auditor", public_youtube_placement_auditor_post, methods=["POST"]),
    Route("/tools/audience-auditor", public_audience_auditor_post, methods=["POST"]),
    Route("/tools/offline-crm-auditor", public_offline_crm_auditor_post, methods=["POST"]),
    Route("/tools/broad-match-auditor", public_broad_match_auditor_post, methods=["POST"]),
    Route("/tools/account-health-scorecard", public_account_health_scorecard_post, methods=["POST"]),
    Route("/tools/auction-insights-auditor", public_auction_insights_auditor_post, methods=["POST"]),
    Route("/tools/device-speed-auditor", public_device_speed_auditor_post, methods=["POST"]),
    Route("/tools/local-call-auditor", public_local_call_auditor_post, methods=["POST"]),
    Route("/tools/rsa-experiment-auditor", public_rsa_experiment_auditor_post, methods=["POST"]),
    Route("/tools/seasonality-surge-auditor", public_seasonality_surge_auditor_post, methods=["POST"]),
    Route("/tools/agency-command-auditor", public_agency_command_auditor_post, methods=["POST"]),
    Route("/tools/instagram-funnel-auditor", public_instagram_funnel_auditor_post, methods=["POST"]),
    Route("/tools/lead-form-cro-auditor", public_lead_form_cro_auditor_post, methods=["POST"]),
    Route("/tools/brand-defense-auditor", public_brand_defense_auditor_post, methods=["POST"]),
    Route("/tools/display-placement-auditor", public_display_placement_auditor_post, methods=["POST"]),
    Route("/tools/ai-tokenomics-auditor", public_ai_tokenomics_auditor_post, methods=["POST"]),
    Route("/tools/auto-apply-guard-auditor", public_auto_apply_guard_auditor_post, methods=["POST"]),
    Route("/tools/dsa-url-guard-auditor", public_dsa_url_guard_auditor_post, methods=["POST"]),
    Route("/tools/tracking-template-auditor", public_tracking_template_auditor_post, methods=["POST"]),
    Route("/tools/consent-mode-auditor", public_consent_mode_auditor_post, methods=["POST"]),
    Route("/tools/account-structure-auditor", public_account_structure_auditor_post, methods=["POST"]),
    Route("/tools/click-fraud-auditor", public_click_fraud_auditor_post, methods=["POST"]),
    Route("/agency/portfolio-summary", agency_portfolio_summary_get, methods=["GET"]),
    Route("/pricing", pricing_catalog, methods=["GET"]),
    Route("/openapi.json", openapi_schema_endpoint, methods=["GET"]),
    Route("/docs", api_docs_endpoint, methods=["GET"]),
    Route("/billing/webhook", billing_webhook, methods=["POST"]),
    Route("/auth/register", auth_register, methods=["POST"]),
    Route("/auth/login", auth_login, methods=["POST"]),
    Route("/workspaces", get_workspaces, methods=["GET"]),
    Route("/workspaces", create_workspace, methods=["POST"]),
    Route("/workspaces/portfolio/overview", workspaces_portfolio_overview_get, methods=["GET"]),
    Route("/workspaces/import-blueprint", workspace_blueprint_import_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/usage", workspace_usage, methods=["GET"]),
    Route("/workspaces/{workspace_id}/runs", workspace_runs, methods=["GET"]),
    Route("/workspaces/{workspace_id}/runs/compare", workspace_runs_compare, methods=["GET"]),
    Route("/workspaces/{workspace_id}/members", workspace_members_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/members", workspace_members_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/members/{email}/role", workspace_member_role_put, methods=["PUT"]),
    Route("/workspaces/{workspace_id}/members/{email}", workspace_member_delete, methods=["DELETE"]),
    Route("/workspaces/{workspace_id}/calendar", workspace_calendar, methods=["GET"]),
    Route("/workspaces/{workspace_id}/settings", workspace_settings_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/settings", workspace_settings_put, methods=["PUT"]),
    Route("/workspaces/{workspace_id}/plan", workspace_plan_put, methods=["PUT"]),
    Route("/workspaces/{workspace_id}/integrations", workspace_integrations_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/integrations", workspace_integrations_put, methods=["PUT"]),
    Route("/workspaces/{workspace_id}/billing", workspace_billing, methods=["GET"]),
    Route("/workspaces/{workspace_id}/billing/statement", workspace_billing_statement_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/audit-export", workspace_audit_export, methods=["GET"]),
    Route("/workspaces/{workspace_id}/audit-trail", workspace_audit_trail_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/negatives", workspace_negatives_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/negatives", workspace_negatives_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/negatives/{item_id}", workspace_negatives_delete, methods=["DELETE"]),
    Route("/workspaces/{workspace_id}/alerts", workspace_alerts_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/alerts", workspace_alerts_put, methods=["PUT"]),
    Route("/workspaces/{workspace_id}/alerts/evaluate", workspace_alerts_evaluate_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/webhooks", workspace_webhooks_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/webhooks", workspace_webhooks_put, methods=["PUT"]),
    Route("/workspaces/{workspace_id}/webhooks", workspace_webhooks_delete, methods=["DELETE"]),
    Route("/workspaces/{workspace_id}/webhooks/test", workspace_webhooks_test_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/webhooks/deliveries", workspace_webhooks_deliveries_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/digest-schedule", workspace_digest_schedule_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/digest-schedule", workspace_digest_schedule_put, methods=["PUT"]),
    Route("/workspaces/{workspace_id}/digest-schedule/preview", workspace_digest_schedule_preview_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/api-keys", workspace_api_keys_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/api-keys", workspace_api_keys_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/api-keys/{key_id}", workspace_api_keys_delete, methods=["DELETE"]),
    Route("/workspaces/{workspace_id}/signoffs", workspace_signoffs_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/signoffs", workspace_signoffs_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/templates", workspace_templates_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/templates", workspace_templates_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/templates/{template_id}", workspace_templates_delete, methods=["DELETE"]),
    Route("/workspaces/{workspace_id}/cap-history", workspace_cap_history_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/clone", workspace_clone_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/blueprint", workspace_blueprint_export_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/campaigns/export-bundle", workspace_campaign_export_bundle_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/guardrails/verify", workspace_guardrails_verify_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/guardrail-score", workspace_guardrail_score_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/compliance-certificate", workspace_compliance_certificate_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/onboarding-pack", workspace_onboarding_pack_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/before-after-report", workspace_before_after_report_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/safety-brief", workspace_safety_brief_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/anomaly-audit", workspace_anomaly_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/guardrail-status", workspace_guardrail_status_get, methods=["GET"]),
    Route("/workspaces/{workspace_id}/proposal-deck", workspace_proposal_deck_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/quality-score-audit", workspace_quality_score_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/qbr-scorecard", workspace_qbr_scorecard_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/search-terms-audit", workspace_search_terms_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/negative-conflicts", workspace_negative_conflicts_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/bid-strategy-audit", workspace_bid_strategy_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/ad-assets-audit", workspace_ad_assets_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/ad-groups-audit", workspace_ad_groups_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/schedule-geo-audit", workspace_schedule_geo_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/conversion-health-audit", workspace_conversion_health_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/pmax-audit", workspace_pmax_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/shopping-feed-audit", workspace_shopping_feed_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/youtube-placement-audit", workspace_youtube_placement_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/audience-audit", workspace_audience_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/offline-crm-audit", workspace_offline_crm_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/broad-match-audit", workspace_broad_match_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/account-health-scorecard", workspace_account_health_scorecard_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/auction-insights-audit", workspace_auction_insights_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/device-speed-audit", workspace_device_speed_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/local-call-audit", workspace_local_call_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/rsa-experiment-audit", workspace_rsa_experiment_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/seasonality-surge-audit", workspace_seasonality_surge_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/agency-command-audit", workspace_agency_command_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/instagram-funnel-audit", workspace_instagram_funnel_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/lead-form-cro-audit", workspace_lead_form_cro_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/brand-defense-audit", workspace_brand_defense_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/display-placement-audit", workspace_display_placement_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/ai-tokenomics-audit", workspace_ai_tokenomics_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/auto-apply-guard-audit", workspace_auto_apply_guard_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/dsa-url-guard-audit", workspace_dsa_url_guard_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/tracking-template-audit", workspace_tracking_template_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/consent-mode-audit", workspace_consent_mode_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/account-structure-audit", workspace_account_structure_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/click-fraud-audit", workspace_click_fraud_audit_post, methods=["POST"]),
    Route("/workspaces/{workspace_id}/summary", workspace_summary_get, methods=["GET"]),
    Route("/workflows/run", run_workflow_endpoint, methods=["POST"]),
    Route("/audit/spend-leak", spend_leak_audit_endpoint, methods=["POST"]),
    Route("/audit/budget-pacing", budget_pacing_endpoint, methods=["POST"]),
    Route("/audit/landing-page", landing_page_audit_endpoint, methods=["POST"]),
    Route("/audit/rsa-copy", rsa_copy_audit_endpoint, methods=["POST"]),
    Route("/audit/keywords-clean", keyword_cleaner_endpoint, methods=["POST"]),
    Route("/audit/roas-profit", roas_profit_endpoint, methods=["POST"]),
    Route("/audit/utm-links", utm_links_endpoint, methods=["POST"]),
    Route("/audit/instagram-health", instagram_health_audit_endpoint, methods=["POST"]),
    Route("/audit/budget-split", budget_split_endpoint, methods=["POST"]),
    Route("/audit/preflight", preflight_audit_endpoint, methods=["POST"]),
    Route("/audit/competitor-matrix", competitor_matrix_endpoint, methods=["POST"]),
    Route("/reports/weekly-digest", weekly_digest_endpoint, methods=["POST"]),
    Route("/leads/capture", capture_lead_endpoint, methods=["POST"]),
    Route("/leads", list_leads_endpoint, methods=["GET"]),
    Route("/proposals/generate", generate_proposal_endpoint, methods=["POST"]),
]

DEFAULT_CORS_ORIGINS = [
    "https://rajatdudeja64-cpu.github.io",
    "https://stratamark-ai.streamlit.app",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://localhost:8501",
    "http://127.0.0.1:8501",
]


def _get_cors_origins() -> list[str]:
    raw = (os.getenv("STRATAMARK_CORS_ORIGINS") or "").strip()
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    parsed = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return parsed or list(DEFAULT_CORS_ORIGINS)


middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=_get_cors_origins(),
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key"],
    )
]

app = Starlette(debug=False, routes=routes, middleware=middleware)
