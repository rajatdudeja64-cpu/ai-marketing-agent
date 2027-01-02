import hmac
import html as html_lib
import json
import os
from pathlib import Path
import streamlit as st
from agents.orchestrator import run_marketing_workflow
from agents.ads_agent import execute_approved_google_ads_campaign, fetch_account_campaigns
from agents.analytics_agent import compute_performance_snapshot, run_analytics_agent
from agents.audit_agent import SUPPORTED_INDUSTRIES, audit_google_ads_spend
from agents.budget_split_agent import allocate_cross_channel_budget
from agents.competitor_agent import analyze_competitor_positioning
from agents.ig_audit_agent import audit_instagram_account_health
from agents.keyword_cleaner_agent import clean_and_wrap_google_keywords
from agents.landing_audit_agent import audit_landing_page_readiness
from agents.pacing_agent import forecast_budget_pacing
from agents.preflight_agent import PREFLIGHT_CHECK_SPECS, audit_campaign_preflight
from agents.roas_agent import calculate_roas_and_max_cpc
from agents.rsa_audit_agent import audit_google_rsa_copy
from agents.utm_agent import build_multi_channel_utm_kit
from agents.instagram_agent import (
    build_instagram_caption,
    execute_approved_instagram_media,
    execute_approved_instagram_post,
)
from agents.optimization_agent import (
    execute_approved_negative_keywords,
    execute_approved_pause_campaign,
)
from agents.strategy_presets import BUSINESS_PROFILES
from database.auth import (
    WORKSPACE_ROLES,
    authenticate_user,
    can_role_perform,
    invite_workspace_member,
    list_workspace_members,
    register_user,
    remove_workspace_member,
    update_workspace_member_role,
)
from database.backend import get_storage_status
from database.billing import SAAS_PLANS, build_checkout_url, list_billing_events
from database.leads import build_leads_csv, list_leads
from database.db import (
    DEFAULT_WORKSPACE_ID,
    NEGATIVE_KEYWORD_PACKS,
    PLAN_RUN_LIMITS,
    SUPPORTED_API_KEY_SCOPES,
    SUPPORTED_DIGEST_DAYS,
    SUPPORTED_WEBHOOK_CHANNELS,
    SUPPORTED_WEBHOOK_EVENTS,
    add_workspace_negative_keywords,
    build_agency_portfolio_rollup,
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
    ensure_workspace,
    evaluate_workspace_alert_rules,
    export_workspace_guardrail_blueprint,
    get_agency_portfolio_overview,
    get_kpi_trend_series,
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
    run_workspace_ai_tokenomics_audit,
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
    save_content_calendar_drafts,
    save_workspace_strategy_template,
    seed_calm_instagram_schedule,
    update_calendar_item_status,
    update_workspace_alert_rules,
    update_workspace_digest_schedule,
    update_workspace_plan,
    update_workspace_settings,
    update_workspace_webhook_config,
)
from database.vault import (
    clear_workspace_google_ads_credentials,
    clear_workspace_instagram_token,
    get_workspace_google_ads_credentials,
    get_workspace_instagram_credentials,
    get_workspace_integrations_status,
    save_workspace_integrations,
)
from integrations.instagram import fetch_instagram_overview, is_instagram_configured
from safety.guardrails import get_default_db_path, log_activity, validate_landing_url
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
    build_executive_report_html,
    build_google_ads_editor_csv,
    build_guardrail_status_badge_svg,
    build_instagram_calendar_csv,
    build_negative_conflicts_audit_html,
    build_negative_keywords_csv,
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

init_sentry_telemetry(release="stratamark-ai@5.94")

st.set_page_config(page_title="StrataMark AI — Marketing Control Center", layout="wide")


def _get_configured_passcode() -> str:
    env_code = (os.getenv("APP_PASSCODE") or "").strip()
    if env_code:
        return env_code
    try:
        secret_code = st.secrets.get("APP_PASSCODE")
        if secret_code and str(secret_code).strip():
            return str(secret_code).strip()
    except Exception:
        pass
    return ""


_required_passcode = _get_configured_passcode()
if _required_passcode and not st.session_state.get("admin_authenticated"):
    st.title("StrataMark AI — Launch Your Free Cloud Workspace ($0 Beta)")
    st.caption(
        "Create your isolated workspace in 15 seconds (zero credit card · 10 free AI runs/mo · hard spend caps · PAUSED Google Ads · DRAFT Instagram)."
    )
    auth_tab_cust, auth_tab_admin = st.tabs(["Create Free Account / Sign In", "Admin Passcode"])
    with auth_tab_cust:
        c_signup, c_login = st.columns(2)
        with c_signup:
            st.subheader("Create Free Workspace Account")
            with st.form("customer_signup_form"):
                s_name = st.text_input("Full Name", key="cust_reg_name")
                s_biz = st.text_input("Business Name", key="cust_reg_biz")
                s_email = st.text_input("Work Email", key="cust_reg_email")
                s_pass = st.text_input("Password (min 8 chars)", type="password", key="cust_reg_pass")
                do_signup = st.form_submit_button("Create Free Account ($0 Beta)", type="primary")
            if do_signup:
                try:
                    new_user = register_user(
                        email=s_email,
                        password=s_pass,
                        full_name=s_name,
                        business_name=s_biz,
                        plan_tier="FREE",
                        db_path=get_default_db_path(),
                    )
                    st.session_state["admin_authenticated"] = True
                    st.session_state["auth_role"] = "CUSTOMER"
                    st.session_state["auth_user"] = new_user
                    st.session_state["active_workspace_id"] = new_user["workspace_id"]
                    if new_user.get("business_name"):
                        st.session_state["biz_name"] = new_user["business_name"]
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))
        with c_login:
            st.subheader("Existing Customer Sign In")
            with st.form("customer_login_form"):
                c_email = st.text_input("Email", key="cust_login_email")
                c_pass = st.text_input("Password", type="password", key="cust_login_pass")
                do_login = st.form_submit_button("Sign In")
            if do_login:
                user = authenticate_user(c_email, c_pass, db_path=get_default_db_path())
                if user:
                    st.session_state["admin_authenticated"] = True
                    st.session_state["auth_role"] = "CUSTOMER"
                    st.session_state["auth_user"] = user
                    st.session_state["active_workspace_id"] = user["workspace_id"]
                    ws_info = get_workspace_usage(user["workspace_id"], db_path=get_default_db_path())
                    if ws_info.get("workspace_name"):
                        st.session_state["biz_name"] = ws_info["workspace_name"]
                    st.rerun()
                else:
                    st.error("Invalid email or password.")
    with auth_tab_admin:
        with st.form("admin_login_form"):
            entered = st.text_input("Admin Passcode", type="password", key="admin_passcode_input")
            unlock = st.form_submit_button("Unlock Control Center", type="primary")
        if unlock:
            if hmac.compare_digest(entered.strip(), _required_passcode):
                st.session_state["admin_authenticated"] = True
                st.session_state["auth_role"] = "ADMIN"
                st.session_state["auth_user"] = None
                st.rerun()
            else:
                st.error("Incorrect passcode. Please try again.")
    st.stop()

is_admin_session = (not _required_passcode) or (st.session_state.get("auth_role", "ADMIN") == "ADMIN")
workspace_role = (
    "ADMIN"
    if is_admin_session
    else str((st.session_state.get("auth_user") or {}).get("role") or "OWNER").upper()
)
can_run_workflow = can_role_perform(workspace_role, "run_workflow")
can_edit_settings = can_role_perform(workspace_role, "edit_settings")
can_manage_team = can_role_perform(workspace_role, "manage_team")
can_manage_channels = can_role_perform(workspace_role, "manage_channels")
can_publish_live = can_role_perform(workspace_role, "publish_live")

_header_storage = get_storage_status(get_default_db_path())
_storage_short = "Cloud PostgreSQL" if _header_storage["persistent"] else "SQLite"
st.title("StrataMark AI — Autonomous Marketing Control Center")
st.caption(
    f"Your AI Marketing Manager for Google Ads & Instagram · Hard Financial Guardrails · "
    f"Carousels, Stories & Reels · {_storage_short}"
)

PROFILES_BY_ID = {profile["id"]: profile for profile in BUSINESS_PROFILES}
GOAL_OPTIONS = ["Get More Sales", "Generate Leads", "Build Brand Awareness"]
CURRENCY_OPTIONS = ["USD", "GBP", "EUR", "INR"]


def _current_profile() -> dict:
    profile_id = st.session_state.get("profile_choice", BUSINESS_PROFILES[0]["id"])
    return PROFILES_BY_ID.get(profile_id, BUSINESS_PROFILES[0])


def _strategies_for_current_profile() -> dict:
    return {preset["name"]: preset for preset in _current_profile()["strategies"]}


def _apply_selected_strategy():
    strategies = _strategies_for_current_profile()
    choice = st.session_state.get("strategy_choice")
    if choice not in strategies:
        choice = next(iter(strategies))
        st.session_state["strategy_choice"] = choice
    preset = strategies[choice]
    st.session_state["cfg_positioning"] = preset["positioning"]
    st.session_state["cfg_persona"] = preset["target_persona"]
    st.session_state["cfg_offer"] = preset["offer"]
    st.session_state["cfg_tone"] = preset["tone"]
    st.session_state["cfg_channel"] = preset["primary_channel"]
    st.session_state["cfg_google_share"] = int(preset["google_ads_share"])
    st.session_state["cfg_keyword_focus"] = preset["keyword_focus"]
    st.session_state["cfg_steps"] = "\n".join(preset["core_steps"])
    st.session_state["cfg_notes"] = ""


def _apply_selected_profile():
    profile = _current_profile()
    biz = profile["business"]
    st.session_state["biz_name"] = biz["name"]
    st.session_state["biz_audience"] = biz["audience"]
    st.session_state["biz_product"] = biz["product"]
    st.session_state["biz_goal"] = biz["goal"]
    st.session_state["biz_budget"] = int(biz["monthly_budget"])
    st.session_state["biz_currency"] = biz["currency"]
    st.session_state["ads_final_url"] = biz["landing_url"]
    st.session_state["strategy_choice"] = profile["strategies"][0]["name"]
    _apply_selected_strategy()


def current_strategy_config() -> dict:
    steps = [line.strip() for line in st.session_state["cfg_steps"].splitlines() if line.strip()]
    return {
        "name": st.session_state["strategy_choice"],
        "positioning": st.session_state["cfg_positioning"].strip(),
        "target_persona": st.session_state["cfg_persona"].strip(),
        "offer": st.session_state["cfg_offer"].strip(),
        "tone": st.session_state["cfg_tone"].strip(),
        "primary_channel": st.session_state["cfg_channel"].strip(),
        "google_ads_share": int(st.session_state["cfg_google_share"]),
        "keyword_focus": st.session_state["cfg_keyword_focus"].strip(),
        "core_steps": steps,
        "agent_notes": st.session_state.get("cfg_notes", "").strip(),
        "sample_limit": int(st.session_state.get("sample_limit", 50)),
    }


if "profile_choice" not in st.session_state:
    st.session_state["profile_choice"] = BUSINESS_PROFILES[0]["id"]
    _apply_selected_profile()
if "cfg_positioning" not in st.session_state:
    _apply_selected_strategy()
if "sample_limit" not in st.session_state:
    st.session_state["sample_limit"] = 50
if "max_monthly" not in st.session_state:
    st.session_state["max_monthly"] = 25000
if "max_daily" not in st.session_state:
    st.session_state["max_daily"] = 1000
if "include_live_samples" not in st.session_state:
    st.session_state["include_live_samples"] = True
if "include_instagram_context" not in st.session_state:
    st.session_state["include_instagram_context"] = True


def _hydrate_workspace_settings(workspace_id: str, db_path, force_customer: bool = False) -> None:
    """Auto-load saved business profile & hard budget caps when switching workspaces."""
    saved = get_workspace_settings(workspace_id, db_path=db_path)
    st.session_state["max_monthly"] = max(1000, int(saved["max_monthly_budget"]))
    st.session_state["max_daily"] = max(100, int(saved["max_daily_budget"]))
    has_custom_profile = bool(saved["product"] or saved["audience"] or saved["landing_url"])
    if force_customer or has_custom_profile:
        st.session_state["biz_name"] = saved["business_name"]
        if saved["product"] or force_customer:
            st.session_state["biz_product"] = saved["product"]
        if saved["audience"] or force_customer:
            st.session_state["biz_audience"] = saved["audience"]
        if saved["goal"] in GOAL_OPTIONS:
            st.session_state["biz_goal"] = saved["goal"]
        st.session_state["biz_budget"] = max(0, int(saved["monthly_budget"]))
        if saved["currency"] in CURRENCY_OPTIONS:
            st.session_state["biz_currency"] = saved["currency"]
        if saved["landing_url"] or force_customer:
            st.session_state["ads_final_url"] = saved["landing_url"]
    st.session_state["_hydrated_workspace_id"] = workspace_id

with st.sidebar:
    if _required_passcode and st.session_state.get("admin_authenticated"):
        auth_user = st.session_state.get("auth_user")
        if auth_user:
            st.caption(f"Signed in as **{auth_user['full_name']}** ({auth_user['email']})")
        if st.button("Lock / Sign Out", width="stretch"):
            for k in (
                "admin_authenticated",
                "auth_role",
                "auth_user",
                "live_campaigns",
                "instagram_overview",
                "analytics_report",
                "last_result",
                "ads_launch_result",
                "ig_publish_result",
                "_hydrated_workspace_id",
            ):
                st.session_state.pop(k, None)
            st.rerun()
        st.divider()

    st.header("SaaS Workspace & Plan")
    _db_path = get_default_db_path()
    _workspaces = list_workspaces(db_path=_db_path)
    _ws_map = {ws["id"]: ws for ws in _workspaces}
    if not is_admin_session and st.session_state.get("auth_user"):
        active_workspace_id = st.session_state["auth_user"]["workspace_id"]
        st.session_state["active_workspace_id"] = active_workspace_id
        ws_label = _ws_map.get(active_workspace_id, {}).get("name", active_workspace_id)
        st.info(f"Isolated Workspace: **{ws_label}** · Role: **{workspace_role}**")
    else:
        pending_ws = st.session_state.pop("_pending_workspace_id", None)
        if pending_ws and pending_ws in _ws_map:
            st.session_state["active_workspace_id"] = pending_ws
        if "active_workspace_id" not in st.session_state or st.session_state["active_workspace_id"] not in _ws_map:
            st.session_state["active_workspace_id"] = DEFAULT_WORKSPACE_ID
        active_workspace_id = st.selectbox(
            "Client Workspace",
            list(_ws_map),
            format_func=lambda wid: f"{_ws_map[wid]['name']} ({_ws_map[wid]['plan_tier']})",
            key="active_workspace_id",
            help="Each client workspace keeps its own isolated workflow runs, content calendar, snapshots, and monthly plan quota.",
        )
    ws_usage = get_workspace_usage(active_workspace_id, db_path=_db_path)
    if st.session_state.get("_hydrated_workspace_id") != active_workspace_id:
        _hydrate_workspace_settings(
            active_workspace_id,
            db_path=_db_path,
            force_customer=not is_admin_session,
        )
    st.caption(
        f"Plan: **{ws_usage['plan_tier']}** · Monthly runs: **{ws_usage['runs_this_month']} / {ws_usage['monthly_run_limit']}** "
        f"· Drafts: **{ws_usage['pending_calendar_drafts']}**"
    )
    with st.expander("Plans & Billing", expanded=False):
        active_tier = ws_usage.get("plan_tier", "FREE")
        billing_email = (st.session_state.get("auth_user") or {}).get("email", "")
        for tier_key, plan in SAAS_PLANS.items():
            badge = " ← Current" if tier_key == active_tier else ""
            price_str = (
                "$0 / mo"
                if plan["price_usd"] == 0
                else f"${plan['price_usd']}/mo · £{plan['price_gbp']} · ₹{plan['price_inr']:,}"
            )
            st.markdown(f"**{plan['name']} ({tier_key})** · `{price_str}`{badge}")
            st.caption(" · ".join(plan["highlights"][:2]))
            if tier_key != active_tier and tier_key != "FREE":
                global_link = build_checkout_url(
                    tier_key,
                    workspace_id=active_workspace_id,
                    user_email=billing_email,
                    region="GLOBAL",
                )
                india_link = build_checkout_url(
                    tier_key,
                    workspace_id=active_workspace_id,
                    user_email=billing_email,
                    region="INDIA",
                )
                if global_link:
                    st.link_button(
                        f"Upgrade to {tier_key} (${plan['price_usd']}/mo · Global)",
                        global_link,
                        width="stretch",
                    )
                if india_link:
                    st.link_button(
                        f"Pay in INR / UPI (₹{plan['price_inr']:,}/mo)",
                        india_link,
                        width="stretch",
                    )
                if not global_link and not india_link:
                    st.caption(
                        f"Visit pricing.html or the link in `@stratamark.ai` bio with workspace ID `{active_workspace_id}` to activate {tier_key}."
                    )
        if st.checkbox("Load Receipts & Billing Statements", value=False, key=f"load_bill_{active_workspace_id}"):
            receipts = list_billing_events(workspace_id=active_workspace_id, limit=5, db_path=_db_path)
            if receipts:
                st.write("**Recent Receipts**")
                st.dataframe(receipts, width="stretch")
            _stmt_settings = get_workspace_settings(active_workspace_id, db_path=_db_path)
            _stmt_usage = {
                **ws_usage,
                "currency": _stmt_settings.get("currency", "USD"),
                "business_name": _stmt_settings.get("business_name") or ws_usage.get("workspace_name") or active_workspace_id,
                "max_monthly_budget": float(_stmt_settings.get("max_monthly_budget") or 25000.0),
                "max_daily_budget": float(_stmt_settings.get("max_daily_budget") or 1000.0),
            }
            _stmt_slug = safe_export_slug(_stmt_usage["business_name"])
            _stmt_html = build_workspace_billing_statement_html(_stmt_usage, receipts, agency_name="StrataMark AI")
            _stmt_csv = build_billing_ledger_csv(_stmt_usage["business_name"], receipts)
            st.download_button(
                "Download Subscription Statement (HTML/PDF)",
                data=_stmt_html.encode("utf-8"),
                file_name=f"{_stmt_slug}-billing-statement.html",
                mime="text/html",
                key=f"dl_billing_stmt_html_{active_workspace_id}",
                width="stretch",
            )
            st.download_button(
                "Download Billing Ledger CSV",
                data=_stmt_csv.encode("utf-8"),
                file_name=f"{_stmt_slug}-billing-ledger.csv",
                mime="text/csv",
                key=f"dl_billing_stmt_csv_{active_workspace_id}",
                width="stretch",
            )

    if can_manage_team:
        with st.expander("Team Members & Roles (Owner / Editor / Viewer)", expanded=False):
            st.caption("OWNER: full control · EDITOR: draft & export · VIEWER: read-only review.")
            if st.checkbox("Load Team Members & Role Controls", value=False, key=f"load_team_{active_workspace_id}"):
                members = list_workspace_members(active_workspace_id, db_path=_db_path)
                if members:
                    for m in members:
                        st.write(f"- **{m['full_name']}** (`{m['email']}`) — `{m['role']}`")
                else:
                    st.caption("No invited members in this workspace yet.")
                inv_name = st.text_input("Member Name", placeholder="Jordan Lee", key="inv_mem_name")
                inv_email = st.text_input("Member Email", placeholder="jordan@agency.com", key="inv_mem_email")
                inv_pass = st.text_input("Temp Password (8+ chars)", type="password", key="inv_mem_pass")
                inv_role = st.selectbox("Member Role", ["EDITOR", "VIEWER", "OWNER"], key="inv_mem_role")
                if st.button("Add Team Member", key="invite_member_btn"):
                    try:
                        added_m = invite_workspace_member(
                            workspace_id=active_workspace_id,
                            email=inv_email,
                            full_name=inv_name,
                            password=inv_pass,
                            role=inv_role,
                            db_path=_db_path,
                        )
                        log_activity(
                            "WORKSPACE_MEMBER_INVITED",
                            {"workspace_id": active_workspace_id, "email": added_m["email"], "role": added_m["role"]},
                            status="COMPLETED",
                        )
                        st.success(f"Added {added_m['full_name']} as {added_m['role']}.")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))
                if members:
                    member_emails = [m["email"] for m in members]
                    sel_email = st.selectbox("Manage Member", member_emails, key="mgr_mem_email")
                    new_m_role = st.selectbox("Change Role To", list(WORKSPACE_ROLES), key="mgr_mem_role")
                    mc1, mc2 = st.columns(2)
                    if mc1.button("Update Role", key="update_member_role_btn"):
                        try:
                            upd = update_workspace_member_role(active_workspace_id, sel_email, new_m_role, db_path=_db_path)
                            st.success(f"Updated {upd['email']} to {upd['role']}.")
                            st.rerun()
                        except ValueError as err:
                            st.error(str(err))
                    if mc2.button("Remove", key="remove_member_btn"):
                        try:
                            remove_workspace_member(active_workspace_id, sel_email, db_path=_db_path)
                            st.info(f"Removed {sel_email} from workspace.")
                            st.rerun()
                        except ValueError as err:
                            st.error(str(err))
    if is_admin_session:
        storage_info = get_storage_status(_db_path)
        if storage_info["persistent"]:
            st.caption(f"Storage: **{storage_info['label']}** (`{storage_info['host']}`)")
        else:
            st.caption(f"Storage: **{storage_info['label']}** (set `DATABASE_URL` for cloud persistence)")
    if is_admin_session:
        with st.expander("+ Add Client Workspace", expanded=False):
            new_ws_name = st.text_input("Client Business Name", placeholder="Acme Fitness", key="new_ws_name")
            new_ws_plan = st.selectbox("Subscription Tier", list(PLAN_RUN_LIMITS), key="new_ws_plan")
            if st.button("Create Workspace", key="create_ws_btn"):
                if not new_ws_name.strip():
                    st.error("Enter a client business name first.")
                else:
                    created_ws = ensure_workspace(
                        name=new_ws_name.strip(),
                        plan_tier=new_ws_plan,
                        db_path=_db_path,
                    )
                    st.session_state["_pending_workspace_id"] = created_ws["id"]
                    st.success(f"Workspace '{created_ws['name']}' ready ({created_ws['plan_tier']} plan).")
                    st.rerun()
        with st.expander("Clone Active Workspace as Client Template", expanded=False):
            st.caption("Copies brand template & hard spend caps only — encrypted tokens & client history are never copied.")
            clone_ws_name = st.text_input("New Client Workspace Name", placeholder="Northstar Dental", key="clone_ws_name")
            clone_copy_caps = st.checkbox("Copy hard daily & monthly spend caps", value=True, key="clone_ws_caps")
            clone_copy_brand = st.checkbox("Copy brand profile & currency defaults", value=True, key="clone_ws_brand")
            if st.button("Clone Workspace Template", key="clone_ws_btn"):
                if not clone_ws_name.strip():
                    st.error("Enter a new client workspace name first.")
                else:
                    try:
                        cloned = clone_workspace_template(
                            source_workspace_id=active_workspace_id,
                            new_name=clone_ws_name.strip(),
                            copy_budget_caps=bool(clone_copy_caps),
                            copy_brand_profile=bool(clone_copy_brand),
                            db_path=_db_path,
                        )
                        log_activity(
                            "WORKSPACE_TEMPLATE_CLONED",
                            {
                                "workspace_id": cloned["workspace"]["id"],
                                "source_workspace_id": active_workspace_id,
                                "credentials_copied": False,
                            },
                            status="COMPLETED",
                        )
                        st.session_state["_pending_workspace_id"] = cloned["workspace"]["id"]
                        st.success(f"Cloned '{cloned['workspace']['name']}' cleanly (zero credentials copied).")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))
        _bp_slug = safe_export_slug(ws_usage.get("workspace_name") or active_workspace_id)
        with st.expander("Guardrail Blueprint (Export / Import JSON)", expanded=False):
            st.caption("Export or stamp hard caps, negatives, alerts & templates — strictly ZERO tokens, keys, or emails.")
            if st.checkbox("Prepare Blueprint, Certificate & Onboarding Downloads", value=False, key=f"load_bp_dl_{active_workspace_id}"):
                _bp_payload = export_workspace_guardrail_blueprint(active_workspace_id, db_path=_db_path)
                _bp_slug = safe_export_slug(_bp_payload.get("source_workspace_name") or active_workspace_id)
                st.download_button(
                    "Download Secret-Free Blueprint JSON",
                    data=json.dumps(_bp_payload, indent=2).encode("utf-8"),
                    file_name=f"{_bp_slug}-guardrail-blueprint.json",
                    mime="application/json",
                    key=f"dl_blueprint_json_{active_workspace_id}",
                    width="stretch",
                )
                _handover_bundle = build_workspace_handover_bundle(active_workspace_id, db_path=_db_path)
                st.download_button(
                    "Download Client Handover Bundle JSON",
                    data=json.dumps(_handover_bundle, indent=2).encode("utf-8"),
                    file_name=f"{_bp_slug}-client-handover-bundle.json",
                    mime="application/json",
                    key=f"dl_handover_bundle_{active_workspace_id}",
                    width="stretch",
                )
                _g_score = compute_workspace_guardrail_score(active_workspace_id, db_path=_db_path)
                st.caption(
                    f"Guardrail Hygiene Score: **{_g_score['score']}/100 ({_g_score['grade']})** · "
                    f"Seal: `{_g_score['certificate_id']}`"
                )
                _cert_html = build_workspace_compliance_certificate_html(_g_score, agency_name="StrataMark AI")
                st.download_button(
                    "Download Guardrail Compliance Certificate (HTML/PDF)",
                    data=_cert_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-guardrail-compliance-certificate.html",
                    mime="text/html",
                    key=f"dl_compliance_cert_{active_workspace_id}",
                    width="stretch",
                )
                _onb_pack = build_workspace_onboarding_pack(active_workspace_id, db_path=_db_path)
                _onb_html = build_workspace_onboarding_pack_html(_onb_pack, agency_name="StrataMark AI")
                st.download_button(
                    "Download Client Onboarding Kickoff Pack (HTML/PDF)",
                    data=_onb_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-client-onboarding-pack.html",
                    mime="text/html",
                    key=f"dl_onboarding_pack_{active_workspace_id}",
                    width="stretch",
                )
            bp_new_name = st.text_input("Import into New Client Name", placeholder="Harbor MedSpa", key="bp_import_name")
            bp_raw_json = st.text_area("Paste Blueprint JSON", height=110, key="bp_import_json")
            bp_apply_brand = st.checkbox("Apply blueprint brand defaults", value=True, key="bp_import_brand")
            if st.button("Import Guardrail Blueprint", key="bp_import_btn"):
                try:
                    parsed_bp = json.loads(bp_raw_json or "{}")
                    imp = import_workspace_guardrail_blueprint(
                        blueprint=parsed_bp,
                        new_name=bp_new_name.strip(),
                        apply_brand_defaults=bool(bp_apply_brand),
                        db_path=_db_path,
                    )
                    log_activity(
                        "WORKSPACE_BLUEPRINT_IMPORTED",
                        {"workspace_id": imp["workspace"]["id"], "credentials_imported": False},
                        status="COMPLETED",
                    )
                    st.session_state["_pending_workspace_id"] = imp["workspace"]["id"]
                    st.success(f"Imported '{imp['workspace']['name']}' (zero credentials imported).")
                    st.rerun()
                except (json.JSONDecodeError, ValueError) as err:
                    st.error(f"Blueprint import error: {err}")
        with st.expander("Agency Portfolio Rollup & Pacing Report (v5.56)", expanded=False):
            if st.checkbox("Prepare Agency & Client White-Label Reports (73 Downloads)", value=False, key=f"load_agency_dl_{active_workspace_id}"):
                _port_rollup = build_agency_portfolio_rollup(db_path=_db_path)
                _port_risk = _port_rollup.get("risk_breakdown") or {}
                st.caption(
                    f"Workspaces: **{_port_rollup['workspace_count']}** · "
                    f"Avg Hygiene: **{_port_rollup['avg_guardrail_score']}/100 ({_port_rollup['portfolio_grade']})** · "
                    f"Healthy: {_port_risk.get('healthy', 0)} · Watch: {_port_risk.get('watch', 0)} · Critical: {_port_risk.get('critical', 0)}"
                )
                _port_html = build_agency_portfolio_rollup_html(_port_rollup, agency_name="StrataMark AI")
                _port_csv = build_agency_portfolio_rollup_csv(_port_rollup)
                st.download_button(
                    "Download Agency Portfolio Pacing Report (HTML/PDF)",
                    data=_port_html.encode("utf-8"),
                    file_name="stratamark-agency-portfolio-report.html",
                    mime="text/html",
                    key="dl_agency_portfolio_html",
                    width="stretch",
                )
                st.download_button(
                    "Download Agency Portfolio Pacing CSV",
                    data=_port_csv.encode("utf-8"),
                    file_name="stratamark-agency-portfolio-pacing.csv",
                    mime="text/csv",
                    key="dl_agency_portfolio_csv",
                    width="stretch",
                )
                _ba_rep = build_workspace_before_after_report(active_workspace_id, db_path=_db_path)
                _ba_html = build_before_after_impact_html(_ba_rep, agency_name="StrataMark AI")
                st.download_button(
                    "Download Before vs. After Impact Report (HTML/PDF)",
                    data=_ba_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-before-after-impact-report.html",
                    mime="text/html",
                    key=f"dl_before_after_html_{active_workspace_id}",
                    width="stretch",
                )
                _sb_data = build_workspace_safety_brief(active_workspace_id, db_path=_db_path)
                _sb_html = build_workspace_safety_brief_html(_sb_data, agency_name="StrataMark AI")
                st.download_button(
                    "Download 1-Page Client Safety & Trust Brief (HTML/PDF)",
                    data=_sb_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-client-safety-brief.html",
                    mime="text/html",
                    key=f"dl_safety_brief_html_{active_workspace_id}",
                    width="stretch",
                )
                _anom_audit = run_workspace_anomaly_audit(active_workspace_id, db_path=_db_path)
                _anom_html = build_workspace_anomaly_audit_html(_anom_audit, agency_name="StrataMark AI")
                st.download_button(
                    "Download Spend Anomaly & Freeze Drill Report (HTML/PDF)",
                    data=_anom_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-anomaly-freeze-report.html",
                    mime="text/html",
                    key=f"dl_anomaly_audit_html_{active_workspace_id}",
                    width="stretch",
                )
                _gr_status = build_workspace_guardrail_status(active_workspace_id, db_path=_db_path)
                _gr_html = build_workspace_guardrail_status_html(_gr_status, agency_name="StrataMark AI")
                _gr_svg = build_guardrail_status_badge_svg(_gr_status)
                st.download_button(
                    "Download Live Guardrail Status Card (HTML/PDF)",
                    data=_gr_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-guardrail-status-card.html",
                    mime="text/html",
                    key=f"dl_guardrail_status_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download Live Guardrail Shield Badge (SVG)",
                    data=_gr_svg.encode("utf-8"),
                    file_name=f"{_bp_slug}-guardrail-badge.svg",
                    mime="image/svg+xml",
                    key=f"dl_guardrail_badge_svg_{active_workspace_id}",
                    width="stretch",
                )
                _prop_deck = build_workspace_proposal_deck(active_workspace_id, agency_name="StrataMark AI", db_path=_db_path)
                _prop_html = build_client_proposal_deck_html(_prop_deck)
                st.download_button(
                    "Download 10-Second Client Proposal Deck (HTML/PDF)",
                    data=_prop_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-google-ads-proposal-deck.html",
                    mime="text/html",
                    key=f"dl_proposal_deck_html_{active_workspace_id}",
                    width="stretch",
                )
                _qs_audit = run_workspace_quality_score_audit(active_workspace_id, db_path=_db_path)
                _qs_html = build_quality_score_action_plan_html(_qs_audit, agency_name="StrataMark AI")
                st.download_button(
                    "Download Quality Score & CPC Savings Action Plan (HTML/PDF)",
                    data=_qs_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-quality-score-action-plan.html",
                    mime="text/html",
                    key=f"dl_quality_score_html_{active_workspace_id}",
                    width="stretch",
                )
                _qbr_doc = build_workspace_qbr_scorecard(active_workspace_id, agency_name="StrataMark AI", db_path=_db_path)
                _qbr_html = build_qbr_scorecard_html(_qbr_doc)
                _qbr_csv = build_qbr_scorecard_csv(_qbr_doc)
                st.download_button(
                    "Download Quarterly QBR Executive Scorecard (HTML/PDF)",
                    data=_qbr_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-qbr-executive-scorecard.html",
                    mime="text/html",
                    key=f"dl_qbr_scorecard_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download Quarterly QBR Ledger CSV",
                    data=_qbr_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-qbr-scorecard.csv",
                    mime="text/csv",
                    key=f"dl_qbr_scorecard_csv_{active_workspace_id}",
                    width="stretch",
                )
                _stm_doc = run_workspace_search_terms_audit(active_workspace_id, db_path=_db_path)
                _stm_html = build_search_terms_audit_html(_stm_doc, agency_name="StrataMark AI")
                _stm_csv = build_search_terms_negatives_csv(_stm_doc)
                st.download_button(
                    "Download Search Terms Waste Audit (HTML/PDF)",
                    data=_stm_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-search-terms-waste-audit.html",
                    mime="text/html",
                    key=f"dl_search_terms_audit_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download Harvested Negatives (Google Ads Editor CSV)",
                    data=_stm_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-harvested-negatives.csv",
                    mime="text/csv",
                    key=f"dl_search_terms_negatives_csv_{active_workspace_id}",
                    width="stretch",
                )
                _ncf_doc = run_workspace_negative_conflict_audit(active_workspace_id, db_path=_db_path)
                _ncf_html = build_negative_conflicts_audit_html(_ncf_doc, agency_name="StrataMark AI")
                _ncf_csv = build_clean_negatives_conflict_free_csv(_ncf_doc)
                st.download_button(
                    "Download Negative Conflict Audit (HTML/PDF)",
                    data=_ncf_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-negative-conflict-audit.html",
                    mime="text/html",
                    key=f"dl_negative_conflicts_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download Verified Conflict-Free Negatives CSV",
                    data=_ncf_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-conflict-free-negatives.csv",
                    mime="text/csv",
                    key=f"dl_negative_conflicts_csv_{active_workspace_id}",
                    width="stretch",
                )
                _bid_doc = run_workspace_bid_strategy_audit(active_workspace_id, db_path=_db_path)
                _bid_html = build_bid_strategy_audit_html(_bid_doc, agency_name="StrataMark AI")
                _bid_csv = build_bid_strategy_blueprint_csv(_bid_doc)
                st.download_button(
                    "Download Bid Strategy & Learning-Mode Audit (HTML/PDF)",
                    data=_bid_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-bid-strategy-audit.html",
                    mime="text/html",
                    key=f"dl_bid_strategy_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download Safe Bid Strategy Blueprint (CSV)",
                    data=_bid_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-bid-strategy-blueprint.csv",
                    mime="text/csv",
                    key=f"dl_bid_strategy_csv_{active_workspace_id}",
                    width="stretch",
                )
                _ast_doc = run_workspace_assets_audit(active_workspace_id, db_path=_db_path)
                _ast_html = build_ad_assets_audit_html(_ast_doc, agency_name="StrataMark AI")
                _ast_csv = build_ad_assets_editor_csv(_ast_doc)
                st.download_button(
                    "Download Ad Extensions & Asset Coverage Audit (HTML/PDF)",
                    data=_ast_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-ad-assets-audit.html",
                    mime="text/html",
                    key=f"dl_ad_assets_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download Google Ads Editor Ad Assets CSV (PAUSED)",
                    data=_ast_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-ad-assets-editor.csv",
                    mime="text/csv",
                    key=f"dl_ad_assets_csv_{active_workspace_id}",
                    width="stretch",
                )
                _ag_doc = run_workspace_ad_groups_audit(active_workspace_id, db_path=_db_path)
                _ag_html = build_ad_groups_audit_html(_ag_doc, agency_name="StrataMark AI")
                _ag_csv = build_ad_groups_stag_editor_csv(_ag_doc)
                st.download_button(
                    "Download Ad Group STAG Structure Audit (HTML/PDF)",
                    data=_ag_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-ad-groups-stag-audit.html",
                    mime="text/html",
                    key=f"dl_ad_groups_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED STAG Restructure CSV (Google Ads Editor)",
                    data=_ag_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-ad-groups-stag-paused.csv",
                    mime="text/csv",
                    key=f"dl_ad_groups_csv_{active_workspace_id}",
                    width="stretch",
                )
                _sg_doc = run_workspace_schedule_geo_audit(active_workspace_id, db_path=_db_path)
                _sg_html = build_schedule_geo_audit_html(_sg_doc, agency_name="StrataMark AI")
                _sg_csv = build_schedule_geo_editor_csv(_sg_doc)
                st.download_button(
                    "Download Geo, Dayparting & Network Audit (HTML/PDF)",
                    data=_sg_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-schedule-geo-audit.html",
                    mime="text/html",
                    key=f"dl_schedule_geo_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Ad Schedule & Geo Lock CSV (Editor)",
                    data=_sg_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-schedule-geo-paused.csv",
                    mime="text/csv",
                    key=f"dl_schedule_geo_csv_{active_workspace_id}",
                    width="stretch",
                )
                _ch_doc = run_workspace_conversion_health_audit(active_workspace_id, db_path=_db_path)
                _ch_html = build_conversion_health_audit_html(_ch_doc, agency_name="StrataMark AI")
                _ch_csv = build_conversion_health_csv(_ch_doc)
                st.download_button(
                    "Download Conversion Tracking Health Audit (HTML/PDF)",
                    data=_ch_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-conversion-health-audit.html",
                    mime="text/html",
                    key=f"dl_conversion_health_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download Conversion Action Hygiene CSV (PAUSED Review)",
                    data=_ch_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-conversion-health-blueprint.csv",
                    mime="text/csv",
                    key=f"dl_conversion_health_csv_{active_workspace_id}",
                    width="stretch",
                )
                _pm_doc = run_workspace_pmax_audit(active_workspace_id, db_path=_db_path)
                _pm_html = build_pmax_audit_html(_pm_doc, agency_name="StrataMark AI")
                _pm_csv = build_pmax_guardrails_csv(_pm_doc)
                st.download_button(
                    "Download Performance Max Brand Cannibalization Audit (HTML/PDF)",
                    data=_pm_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-pmax-brand-audit.html",
                    mime="text/html",
                    key=f"dl_pmax_audit_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED PMax Guardrails & Exclusions CSV",
                    data=_pm_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-pmax-guardrails-paused.csv",
                    mime="text/csv",
                    key=f"dl_pmax_audit_csv_{active_workspace_id}",
                    width="stretch",
                )
                _sf_doc = run_workspace_shopping_feed_audit(active_workspace_id, db_path=_db_path)
                _sf_html = build_shopping_feed_html(_sf_doc, agency_name="StrataMark AI")
                _sf_csv = build_shopping_feed_csv(_sf_doc)
                st.download_button(
                    "Download Shopping Feed & GMC Disapproval Audit (HTML/PDF)",
                    data=_sf_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-shopping-feed-audit.html",
                    mime="text/html",
                    key=f"dl_shopping_feed_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Shopping Feed Guardrails CSV",
                    data=_sf_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-shopping-feed-paused.csv",
                    mime="text/csv",
                    key=f"dl_shopping_feed_csv_{active_workspace_id}",
                    width="stretch",
                )
                _yt_doc = run_workspace_youtube_guard_audit(active_workspace_id, db_path=_db_path)
                _yt_html = build_youtube_guard_html(_yt_doc, agency_name="StrataMark AI")
                _yt_csv = build_youtube_guard_csv(_yt_doc)
                st.download_button(
                    "Download YouTube & Demand Gen Placement Audit (HTML/PDF)",
                    data=_yt_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-youtube-placement-audit.html",
                    mime="text/html",
                    key=f"dl_youtube_guard_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED YouTube Placement Exclusions CSV",
                    data=_yt_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-youtube-exclusions-paused.csv",
                    mime="text/csv",
                    key=f"dl_youtube_guard_csv_{active_workspace_id}",
                    width="stretch",
                )
                _aud_doc = run_workspace_audience_audit(active_workspace_id, db_path=_db_path)
                _aud_html = build_audience_audit_html(_aud_doc, agency_name="StrataMark AI")
                _aud_csv = build_audience_audit_csv(_aud_doc)
                st.download_button(
                    "Download Remarketing & Audience Hygiene Audit (HTML/PDF)",
                    data=_aud_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-audience-hygiene-audit.html",
                    mime="text/html",
                    key=f"dl_audience_audit_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Audience & Customer Match Guardrails CSV",
                    data=_aud_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-audience-guardrails-paused.csv",
                    mime="text/csv",
                    key=f"dl_audience_audit_csv_{active_workspace_id}",
                    width="stretch",
                )
                _crm_doc = run_workspace_offline_crm_audit(active_workspace_id, db_path=_db_path)
                _crm_html = build_offline_crm_audit_html(_crm_doc, agency_name="StrataMark AI")
                _crm_csv = build_offline_crm_audit_csv(_crm_doc)
                st.download_button(
                    "Download Offline CRM & Attribution Audit (HTML/PDF)",
                    data=_crm_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-offline-crm-audit.html",
                    mime="text/html",
                    key=f"dl_offline_crm_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Offline CRM Guardrails CSV",
                    data=_crm_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-offline-crm-paused.csv",
                    mime="text/csv",
                    key=f"dl_offline_crm_csv_{active_workspace_id}",
                    width="stretch",
                )
                _bm_doc = run_workspace_broad_match_audit(active_workspace_id, db_path=_db_path)
                _bm_html = build_broad_match_audit_html(_bm_doc, agency_name="StrataMark AI")
                _bm_csv = build_broad_match_audit_csv(_bm_doc)
                st.download_button(
                    "Download Broad Match & Close-Variant Audit (HTML/PDF)",
                    data=_bm_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-broad-match-audit.html",
                    mime="text/html",
                    key=f"dl_broad_match_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Broad Match Guardrails CSV",
                    data=_bm_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-broad-match-paused.csv",
                    mime="text/csv",
                    key=f"dl_broad_match_csv_{active_workspace_id}",
                    width="stretch",
                )
                _exec_doc = run_workspace_account_health_scorecard(active_workspace_id, db_path=_db_path)
                _exec_html = build_account_health_html(_exec_doc, agency_name="StrataMark AI")
                _exec_csv = build_account_health_csv(_exec_doc)
                st.download_button(
                    "Download Executive Account Health Scorecard (HTML/PDF)",
                    data=_exec_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-executive-health-scorecard.html",
                    mime="text/html",
                    key=f"dl_account_health_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Executive Account Guardrails CSV",
                    data=_exec_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-executive-guardrails-paused.csv",
                    mime="text/csv",
                    key=f"dl_account_health_csv_{active_workspace_id}",
                    width="stretch",
                )
                _auc_doc = run_workspace_auction_insights_audit(active_workspace_id, db_path=_db_path)
                _auc_html = build_auction_insights_html(_auc_doc, agency_name="StrataMark AI")
                _auc_csv = build_auction_insights_csv(_auc_doc)
                st.download_button(
                    "Download Auction Insights & IS Audit (HTML/PDF)",
                    data=_auc_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-auction-insights-audit.html",
                    mime="text/html",
                    key=f"dl_auction_insights_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Auction Insights Guardrails CSV",
                    data=_auc_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-auction-insights-paused.csv",
                    mime="text/csv",
                    key=f"dl_auction_insights_csv_{active_workspace_id}",
                    width="stretch",
                )
                _ds_doc = run_workspace_device_speed_audit(active_workspace_id, db_path=_db_path)
                _ds_html = build_device_speed_audit_html(_ds_doc, agency_name="StrataMark AI")
                _ds_csv = build_device_speed_audit_csv(_ds_doc)
                st.download_button(
                    "Download Mobile Device & Speed CRO Audit (HTML/PDF)",
                    data=_ds_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-device-speed-cro-audit.html",
                    mime="text/html",
                    key=f"dl_device_speed_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Mobile CRO Guardrails CSV",
                    data=_ds_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-device-speed-paused.csv",
                    mime="text/csv",
                    key=f"dl_device_speed_csv_{active_workspace_id}",
                    width="stretch",
                )
                _lc_doc = run_workspace_local_call_audit(active_workspace_id, db_path=_db_path)
                _lc_html = build_local_call_audit_html(_lc_doc, agency_name="StrataMark AI")
                _lc_csv = build_local_call_audit_csv(_lc_doc)
                st.download_button(
                    "Download Local & Call-Only Lead Audit (HTML/PDF)",
                    data=_lc_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-local-call-audit.html",
                    mime="text/html",
                    key=f"dl_local_call_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Local Call Guardrails CSV",
                    data=_lc_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-local-call-paused.csv",
                    mime="text/csv",
                    key=f"dl_local_call_csv_{active_workspace_id}",
                    width="stretch",
                )
                _rsa_doc = run_workspace_rsa_experiment_audit(active_workspace_id, db_path=_db_path)
                _rsa_html = build_rsa_experiment_audit_html(_rsa_doc, agency_name="StrataMark AI")
                _rsa_csv = build_rsa_experiment_audit_csv(_rsa_doc)
                st.download_button(
                    "Download RSA Fatigue & A/B Experiment Audit (HTML/PDF)",
                    data=_rsa_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-rsa-experiment-audit.html",
                    mime="text/html",
                    key=f"dl_rsa_experiment_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED RSA Creative Guardrails CSV",
                    data=_rsa_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-rsa-experiment-paused.csv",
                    mime="text/csv",
                    key=f"dl_rsa_experiment_csv_{active_workspace_id}",
                    width="stretch",
                )
                _ss_doc = run_workspace_seasonality_surge_audit(active_workspace_id, db_path=_db_path)
                _ss_html = build_seasonality_surge_audit_html(_ss_doc, agency_name="StrataMark AI")
                _ss_csv = build_seasonality_surge_audit_csv(_ss_doc)
                st.download_button(
                    "Download Seasonality & Peak Surge Audit (HTML/PDF)",
                    data=_ss_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-seasonality-surge-audit.html",
                    mime="text/html",
                    key=f"dl_seasonality_surge_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Peak Surge Guardrails CSV",
                    data=_ss_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-seasonality-surge-paused.csv",
                    mime="text/csv",
                    key=f"dl_seasonality_surge_csv_{active_workspace_id}",
                    width="stretch",
                )
                _ac_doc = run_workspace_agency_command_audit(active_workspace_id, db_path=_db_path)
                _ac_html = build_agency_command_audit_html(_ac_doc, agency_name="StrataMark AI")
                _ac_csv = build_agency_command_audit_csv(_ac_doc)
                st.download_button(
                    "Download Agency Portfolio Command Audit (HTML/PDF)",
                    data=_ac_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-agency-command-audit.html",
                    mime="text/html",
                    key=f"dl_agency_command_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Agency Command Guardrails CSV",
                    data=_ac_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-agency-command-paused.csv",
                    mime="text/csv",
                    key=f"dl_agency_command_csv_{active_workspace_id}",
                    width="stretch",
                )
                _igf_doc = run_workspace_instagram_funnel_audit(active_workspace_id, db_path=_db_path)
                _igf_html = build_instagram_funnel_audit_html(_igf_doc, agency_name="StrataMark AI")
                _igf_csv = build_instagram_funnel_audit_csv(_igf_doc)
                st.download_button(
                    "Download Instagram Reels & Bio-Link Funnel Audit (HTML/PDF)",
                    data=_igf_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-instagram-funnel-audit.html",
                    mime="text/html",
                    key=f"dl_instagram_funnel_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download DRAFT Instagram Funnel Guardrails CSV",
                    data=_igf_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-instagram-funnel-draft.csv",
                    mime="text/csv",
                    key=f"dl_instagram_funnel_csv_{active_workspace_id}",
                    width="stretch",
                )
                _lfc_doc = run_workspace_lead_form_cro_audit(active_workspace_id, db_path=_db_path)
                _lfc_html = build_lead_form_cro_audit_html(_lfc_doc, agency_name="StrataMark AI")
                _lfc_csv = build_lead_form_cro_audit_csv(_lfc_doc)
                st.download_button(
                    "Download Lead-Form CRO & Spam Shield Audit (HTML/PDF)",
                    data=_lfc_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-lead-form-cro-audit.html",
                    mime="text/html",
                    key=f"dl_lead_form_cro_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Lead-Form CRO Guardrails CSV",
                    data=_lfc_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-lead-form-cro-paused.csv",
                    mime="text/csv",
                    key=f"dl_lead_form_cro_csv_{active_workspace_id}",
                    width="stretch",
                )
                _bd_doc = run_workspace_brand_defense_audit(active_workspace_id, db_path=_db_path)
                _bd_html = build_brand_defense_audit_html(_bd_doc, agency_name="StrataMark AI")
                _bd_csv = build_brand_defense_audit_csv(_bd_doc)
                st.download_button(
                    "Download Brand-Bidding & Trademark Defense Audit (HTML/PDF)",
                    data=_bd_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-brand-defense-audit.html",
                    mime="text/html",
                    key=f"dl_brand_defense_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Brand Defense Guardrails CSV",
                    data=_bd_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-brand-defense-paused.csv",
                    mime="text/csv",
                    key=f"dl_brand_defense_csv_{active_workspace_id}",
                    width="stretch",
                )
                _dp_doc = run_workspace_display_placement_audit(active_workspace_id, db_path=_db_path)
                _dp_html = build_display_placement_audit_html(_dp_doc, agency_name="StrataMark AI")
                _dp_csv = build_display_placement_audit_csv(_dp_doc)
                st.download_button(
                    "Download Display & Mobile-App Junk-Click Shield Audit (HTML/PDF)",
                    data=_dp_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-display-placement-audit.html",
                    mime="text/html",
                    key=f"dl_display_placement_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Display Placement Exclusions CSV",
                    data=_dp_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-display-placement-paused.csv",
                    mime="text/csv",
                    key=f"dl_display_placement_csv_{active_workspace_id}",
                    width="stretch",
                )
                _tk_doc = run_workspace_ai_tokenomics_audit(active_workspace_id, db_path=_db_path)
                _tk_html = build_ai_tokenomics_audit_html(_tk_doc, agency_name="StrataMark AI")
                _tk_csv = build_ai_tokenomics_audit_csv(_tk_doc)
                st.download_button(
                    "Download AI Marketing Tokenomics & Spend-Cap ROI Audit (HTML/PDF)",
                    data=_tk_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-ai-tokenomics-audit.html",
                    mime="text/html",
                    key=f"dl_ai_tokenomics_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED AI Tokenomics Guardrails CSV",
                    data=_tk_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-ai-tokenomics-paused.csv",
                    mime="text/csv",
                    key=f"dl_ai_tokenomics_csv_{active_workspace_id}",
                    width="stretch",
                )
                _aar_doc = run_workspace_auto_apply_guard_audit(active_workspace_id, db_path=_db_path)
                _aar_html = build_auto_apply_guard_html(_aar_doc, agency_name="StrataMark AI")
                _aar_csv = build_auto_apply_guard_csv(_aar_doc)
                st.download_button(
                    "Download Auto-Apply (AAR) & Search Partners Guard Audit (HTML/PDF)",
                    data=_aar_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-auto-apply-guard-audit.html",
                    mime="text/html",
                    key=f"dl_auto_apply_guard_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Auto-Apply Governance CSV",
                    data=_aar_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-auto-apply-guard-paused.csv",
                    mime="text/csv",
                    key=f"dl_auto_apply_guard_csv_{active_workspace_id}",
                    width="stretch",
                )
                _dsa_doc = run_workspace_dsa_url_guard_audit(active_workspace_id, db_path=_db_path)
                _dsa_html = build_dsa_url_guard_html(_dsa_doc, agency_name="StrataMark AI")
                _dsa_csv = build_dsa_url_guard_csv(_dsa_doc)
                st.download_button(
                    "Download DSA & URL-Bleed Guard Audit (HTML/PDF)",
                    data=_dsa_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-dsa-url-guard-audit.html",
                    mime="text/html",
                    key=f"dl_dsa_url_guard_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED DSA URL Exclusions CSV",
                    data=_dsa_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-dsa-url-guard-paused.csv",
                    mime="text/csv",
                    key=f"dl_dsa_url_guard_csv_{active_workspace_id}",
                    width="stretch",
                )
                _trk_doc = run_workspace_tracking_template_audit(active_workspace_id, db_path=_db_path)
                _trk_html = build_tracking_template_audit_html(_trk_doc, agency_name="StrataMark AI")
                _trk_csv = build_tracking_template_audit_csv(_trk_doc)
                st.download_button(
                    "Download Tracking Template & GA4 Attribution Audit (HTML/PDF)",
                    data=_trk_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-tracking-template-audit.html",
                    mime="text/html",
                    key=f"dl_tracking_template_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED ValueTrack Suffix & GA4 Fixes CSV",
                    data=_trk_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-tracking-template-paused.csv",
                    mime="text/csv",
                    key=f"dl_tracking_template_csv_{active_workspace_id}",
                    width="stretch",
                )
                _cm2_doc = run_workspace_consent_mode_audit(active_workspace_id, db_path=_db_path)
                _cm2_html = build_consent_mode_audit_html(_cm2_doc, agency_name="StrataMark AI")
                _cm2_csv = build_consent_mode_audit_csv(_cm2_doc)
                st.download_button(
                    "Download Consent Mode v2 & Enhanced Conversions Audit (HTML/PDF)",
                    data=_cm2_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-consent-mode-audit.html",
                    mime="text/html",
                    key=f"dl_consent_mode_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Consent Mode v2 & CMP Fixes CSV",
                    data=_cm2_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-consent-mode-paused.csv",
                    mime="text/csv",
                    key=f"dl_consent_mode_csv_{active_workspace_id}",
                    width="stretch",
                )
                _str_doc = run_workspace_account_structure_audit(active_workspace_id, db_path=_db_path)
                _str_html = build_account_structure_audit_html(_str_doc, agency_name="StrataMark AI")
                _str_csv = build_account_structure_audit_csv(_str_doc)
                st.download_button(
                    "Download Account-Structure Consolidation & Hagakure Audit (HTML/PDF)",
                    data=_str_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-account-structure-audit.html",
                    mime="text/html",
                    key=f"dl_account_structure_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Account Consolidation Fixes CSV",
                    data=_str_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-account-structure-paused.csv",
                    mime="text/csv",
                    key=f"dl_account_structure_csv_{active_workspace_id}",
                    width="stretch",
                )
                _cfd_doc = run_workspace_click_fraud_audit(active_workspace_id, db_path=_db_path)
                _cfd_html = build_click_fraud_audit_html(_cfd_doc, agency_name="StrataMark AI")
                _cfd_csv = build_click_fraud_audit_csv(_cfd_doc)
                st.download_button(
                    "Download Click-Fraud & IP-Exclusion Shield Audit (HTML/PDF)",
                    data=_cfd_html.encode("utf-8"),
                    file_name=f"{_bp_slug}-click-fraud-audit.html",
                    mime="text/html",
                    key=f"dl_click_fraud_html_{active_workspace_id}",
                    width="stretch",
                )
                st.download_button(
                    "Download PAUSED Click-Fraud & IP Exclusions CSV",
                    data=_cfd_csv.encode("utf-8"),
                    file_name=f"{_bp_slug}-click-fraud-paused.csv",
                    mime="text/csv",
                    key=f"dl_click_fraud_csv_{active_workspace_id}",
                    width="stretch",
                )
        with st.expander("Manage Client Plan Tier", expanded=False):
            tier_list = list(PLAN_RUN_LIMITS)
            cur_tier = ws_usage.get("plan_tier", "FREE")
            cur_idx = tier_list.index(cur_tier) if cur_tier in tier_list else 0
            chosen_tier = st.selectbox(
                "Plan Tier for Active Workspace",
                tier_list,
                index=cur_idx,
                format_func=lambda t: f"{t} ({PLAN_RUN_LIMITS[t]} runs/mo)",
                key="manage_ws_plan_tier",
            )
            if st.button("Update Plan Tier", key="update_ws_plan_btn"):
                updated_ws = update_workspace_plan(active_workspace_id, chosen_tier, db_path=_db_path)
                log_activity(
                    "WORKSPACE_PLAN_UPDATED",
                    {"workspace_id": active_workspace_id, "plan_tier": updated_ws["plan_tier"]},
                    status="COMPLETED",
                )
                st.success(f"Updated '{updated_ws['name']}' to {updated_ws['plan_tier']} ({updated_ws['monthly_run_limit']} runs/mo).")
                st.rerun()

    st.divider()
    st.header("Safety & Budget Controls")
    emergency_stop = st.toggle("Emergency Stop (Pause All Actions)", value=False)
    max_monthly = st.number_input("Hard Monthly Budget Limit", min_value=1000, step=1000, key="max_monthly")
    max_daily = st.number_input("Hard Daily Spend Cap", min_value=100, step=100, key="max_daily")
    if emergency_stop:
        st.error("EMERGENCY STOP ACTIVE — All campaign actions are blocked.")
    if st.button("Save Business & Budget Settings", key="save_ws_settings_btn", width="stretch", disabled=not can_edit_settings):
        try:
            update_workspace_settings(
                workspace_id=active_workspace_id,
                business_name=st.session_state.get("biz_name", ""),
                product=st.session_state.get("biz_product", ""),
                audience=st.session_state.get("biz_audience", ""),
                goal=st.session_state.get("biz_goal", GOAL_OPTIONS[0]),
                monthly_budget=float(st.session_state.get("biz_budget", 2000)),
                currency=st.session_state.get("biz_currency", "USD"),
                landing_url=st.session_state.get("ads_final_url", ""),
                max_monthly_budget=float(max_monthly),
                max_daily_budget=float(max_daily),
                db_path=_db_path,
            )
            st.success(f"Saved workspace profile & budget caps to {_storage_short}.")
        except ValueError as err:
            st.error(str(err))

    st.divider()
    st.header("Business Profile & Strategy")
    st.selectbox(
        "Active Business Profile",
        list(PROFILES_BY_ID),
        key="profile_choice",
        on_change=_apply_selected_profile,
        help="Switch between StrataMark AI, the Milkbasket demo, or a Custom Business profile.",
    )
    active_strategies = _strategies_for_current_profile()
    st.radio(
        "Select a strategy",
        list(active_strategies),
        key="strategy_choice",
        on_change=_apply_selected_strategy,
    )
    st.caption(active_strategies[st.session_state["strategy_choice"]]["summary"])
    st.slider(
        "Google Ads share of monthly budget (%)",
        min_value=10,
        max_value=90,
        step=5,
        key="cfg_google_share",
    )
    instagram_share = 100 - int(st.session_state["cfg_google_share"])
    st.caption(f"Instagram receives the other {instagram_share}%. The agent cannot change this split.")

    with st.expander("Agent inputs", expanded=True):
        st.caption("These fields are sent to the strategy, research, and content agents on the next run.")
        st.text_area("Positioning", key="cfg_positioning", height=90)
        st.text_input("Ideal buyer", key="cfg_persona")
        st.text_area("Offer", key="cfg_offer", height=70)
        st.text_input("Tone", key="cfg_tone")
        st.text_input("Primary channel", key="cfg_channel")
        st.text_area("Keyword focus", key="cfg_keyword_focus", height=70)
        st.text_area("Core steps (one per line)", key="cfg_steps", height=120)
        st.text_area(
            "Extra instructions",
            key="cfg_notes",
            height=70,
            placeholder="Example: focus on US & UK buyers, and do not mention discounts",
        )

    st.checkbox("Send live campaign samples to the agent", key="include_live_samples")
    st.number_input(
        "Live campaign samples",
        min_value=5,
        max_value=100,
        step=5,
        key="sample_limit",
        help="How many existing Google Ads campaigns to load and pass to the agent (default 50).",
    )

    if is_admin_session:
        st.divider()
        st.header("Google Ads Connection")
        login_customer_id = st.text_input("Manager Account ID", value="5201301135")
        customer_id = st.text_input("Client Account ID", value="7315795729")
        active_gads_token = None
        gads_can_use_live = True

        st.divider()
        st.header("Instagram Connection")
        if is_instagram_configured():
            st.success("Instagram token detected in .env / secrets")
        else:
            st.warning("INSTAGRAM_ACCESS_TOKEN not found in .env")
        ig_account_id = st.text_input(
            "Instagram Account ID",
            value=os.getenv("INSTAGRAM_ACCOUNT_ID", "17841463635019567"),
        )
        st.checkbox("Send live Instagram profile & posts to the agent", key="include_instagram_context")
        active_ig_token = None
        ig_can_use_live = True
        ig_token_available = is_instagram_configured()
    else:
        st.divider()
        st.header("Your Encrypted Ad Channels")
        ws_int = get_workspace_integrations_status(active_workspace_id, db_path=_db_path)
        cust_tok, cust_acc = get_workspace_instagram_credentials(active_workspace_id, db_path=_db_path)
        cust_gads_tok, cust_gads_cid, cust_gads_lcid = get_workspace_google_ads_credentials(
            active_workspace_id, db_path=_db_path
        )
        customer_id = cust_gads_cid
        login_customer_id = cust_gads_lcid
        active_gads_token = cust_gads_tok
        gads_can_use_live = bool(cust_gads_cid and cust_gads_tok)

        ig_account_id = cust_acc or ""
        active_ig_token = cust_tok
        ig_can_use_live = bool(cust_tok)
        ig_token_available = bool(cust_tok)
        if ws_int["has_instagram_token"]:
            st.success(f"Own Instagram connected ({ws_int['instagram_token_masked']})")
        else:
            st.caption("Connect your own Instagram Business token below (Fernet-encrypted at rest).")
        with st.expander("Connect Your Own Instagram (Encrypted)", expanded=False):
            c_ig_acc = st.text_input(
                "Your Instagram Account ID",
                value=ws_int["instagram_account_id"],
                placeholder="178414...",
                key="cust_vault_ig_acc",
            )
            c_ig_tok = st.text_input(
                "Your Instagram Access Token",
                type="password",
                placeholder="Paste your Meta Graph API token",
                key="cust_vault_ig_tok",
            )
            vc1, vc2 = st.columns(2)
            if vc1.button("Save Encrypted", key="cust_vault_save_btn", disabled=not can_manage_channels):
                if not c_ig_tok.strip() and not ws_int["has_instagram_token"]:
                    st.error("Enter an Instagram Access Token first.")
                else:
                    save_workspace_integrations(
                        workspace_id=active_workspace_id,
                        instagram_account_id=c_ig_acc.strip(),
                        instagram_access_token=c_ig_tok.strip() or None,
                        db_path=_db_path,
                    )
                    st.success("Saved encrypted Instagram credentials for your workspace.")
                    st.rerun()
            if ws_int["has_instagram_token"] and vc2.button(
                "Disconnect", key="cust_vault_clear_btn", disabled=not can_manage_channels
            ):
                clear_workspace_instagram_token(active_workspace_id, db_path=_db_path)
                st.session_state.pop("instagram_overview", None)
                st.info("Disconnected your workspace Instagram token.")
                st.rerun()

        if ws_int.get("has_google_ads_token") and ws_int.get("google_ads_customer_id"):
            st.success(
                f"Own Google Ads connected ({ws_int['google_ads_customer_id']} · {ws_int['google_ads_token_masked']})"
            )
        else:
            st.caption("Connect your own Google Ads account below (Fernet-encrypted at rest).")
        with st.expander("Connect Your Own Google Ads (Encrypted)", expanded=False):
            c_gads_cid = st.text_input(
                "Your Google Ads Customer ID",
                value=ws_int["google_ads_customer_id"],
                placeholder="123-456-7890",
                key="cust_vault_gads_cid",
            )
            c_gads_lcid = st.text_input(
                "Optional Manager Account ID (MCC)",
                value=ws_int["google_ads_login_customer_id"],
                placeholder="Leave blank if standalone account",
                key="cust_vault_gads_lcid",
            )
            c_gads_tok = st.text_input(
                "Your Google Ads OAuth Token / Refresh Token",
                type="password",
                placeholder="Paste OAuth access token (ya29...) or refresh token",
                key="cust_vault_gads_tok",
            )
            gc1, gc2 = st.columns(2)
            if gc1.button("Save Encrypted", key="cust_vault_gads_save_btn", disabled=not can_manage_channels):
                if not c_gads_cid.strip():
                    st.error("Enter your Google Ads Customer ID first.")
                elif not c_gads_tok.strip() and not ws_int.get("has_google_ads_token"):
                    st.error("Enter a Google Ads OAuth Access Token or Refresh Token first.")
                else:
                    save_workspace_integrations(
                        workspace_id=active_workspace_id,
                        google_ads_customer_id=c_gads_cid.strip(),
                        google_ads_login_customer_id=c_gads_lcid.strip(),
                        google_ads_refresh_token=c_gads_tok.strip() or None,
                        db_path=_db_path,
                    )
                    st.success("Saved encrypted Google Ads credentials for your workspace.")
                    st.rerun()
            if (ws_int.get("has_google_ads_token") or ws_int.get("google_ads_customer_id")) and gc2.button(
                "Disconnect", key="cust_vault_gads_clear_btn", disabled=not can_manage_channels
            ):
                clear_workspace_google_ads_credentials(active_workspace_id, db_path=_db_path)
                st.session_state.pop("live_campaigns", None)
                st.info("Disconnected your workspace Google Ads credentials.")
                st.rerun()

if not is_admin_session:
    onboarding = get_workspace_onboarding_progress(
        workspace_id=active_workspace_id,
        has_connected_channel=bool(ig_can_use_live or gads_can_use_live),
        db_path=_db_path,
    )
    with st.expander(
        f"Quick-Start Onboarding Checklist ({onboarding['completed_count']} / {onboarding['total_steps']} Complete)",
        expanded=not onboarding["all_complete"],
    ):
        st.progress(onboarding["percent_complete"] / 100.0)
        for step in onboarding["steps"]:
            marker = "✅" if step["done"] else "⬜"
            st.markdown(f"{marker} **{step['title']}** — {step['hint']}")

try:
    _live_ribbon = build_workspace_guardrail_status(
        active_workspace_id,
        emergency_stop=bool(emergency_stop),
        db_path=_db_path,
    )
    _rb_cur = str(st.session_state.get("biz_currency") or _live_ribbon["currency"]).upper()
    _rb_sym = {"USD": "$", "GBP": "£", "EUR": "€", "INR": "₹"}.get(_rb_cur, "$")
    _rb_daily = float(max_daily)
    _rb_monthly = float(max_monthly)
    _rb_30_4x = round(_rb_daily * 30.4, 2)
    _rb_30_4x_ok = _rb_30_4x <= round(_rb_monthly * 1.05, 2)
    _rb_estop = bool(emergency_stop)
    _rb_border = "#f43f5e" if _rb_estop else ("#f59e0b" if not _rb_30_4x_ok else "#10b981")
    _rb_bg = "rgba(190,18,60,0.14)" if _rb_estop else ("rgba(180,83,9,0.14)" if not _rb_30_4x_ok else "rgba(16,185,129,0.10)")
    _rb_headline = (
        "EMERGENCY STOP ENGAGED — ALL AD SPEND & PUBLISHING FROZEN"
        if _rb_estop
        else (
            f"LIVE GUARDRAIL RIBBON ACTIVE · GRADE {_live_ribbon['grade']} · ZERO AUTO-SPEND ENFORCED"
            if _rb_30_4x_ok
            else f"LIVE GUARDRAIL RIBBON · 30.4x DAILY CEILING WARNING ({_rb_sym}{_rb_30_4x:,.0f} > {_rb_sym}{_rb_monthly:,.0f})"
        )
    )
    _rb_conn = int((_live_ribbon.get("channels") or {}).get("connected_count") or 0)
    if is_admin_session and _rb_conn == 0:
        _adm_live = int(bool(customer_id.strip())) + int(bool(ig_token_available))
        _rb_vault_label = f"{_adm_live}/2 Connected (Admin Secrets)" if _adm_live > 0 else "0/2 Encrypted (Fernet AES-128)"
    else:
        _rb_vault_label = f"{_rb_conn}/2 Encrypted (Fernet AES-128)"
    st.markdown(
        f"""
        <div style="border:1px solid {_rb_border}; background:{_rb_bg}; border-radius:12px; padding:12px 16px; margin-bottom:12px;">
          <div style="font-weight:700; font-size:0.9rem; margin-bottom:6px;">
            🛡️ {html_lib.escape(_rb_headline)}
          </div>
          <div style="display:flex; flex-wrap:wrap; gap:14px; font-size:0.82rem; opacity:0.95;">
            <span><strong>Daily Cap:</strong> {html_lib.escape(_rb_sym)}{_rb_daily:,.0f}/day</span>
            <span><strong>Monthly Cap:</strong> {html_lib.escape(_rb_sym)}{_rb_monthly:,.0f}/mo ({html_lib.escape(_rb_cur)})</span>
            <span><strong>Google Ads:</strong> PAUSED by Default</span>
            <span><strong>Instagram:</strong> DRAFT (Human Approval)</span>
            <span><strong>Emergency Stop:</strong> {'ENGAGED' if _rb_estop else 'ARMED & READY'}</span>
            <span><strong>Channels:</strong> {html_lib.escape(_rb_vault_label)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
except ValueError:
    pass

with st.expander("Workspace Executive Summary & Guardrail Status", expanded=False):
    if st.checkbox("Load Executive Summary Metrics", value=False, key=f"load_exec_sum_{active_workspace_id}"):
        try:
            ws_summary = get_workspace_executive_summary(active_workspace_id, db_path=_db_path)
            es1, es2, es3, es4, es5 = st.columns(5)
            es1.metric("Plan & Quota", f"{ws_summary['plan_tier']}", f"{ws_summary['usage']['runs_this_month']}/{ws_summary['usage']['monthly_run_limit']} runs")
            es2.metric("Onboarding", f"{ws_summary['onboarding']['percent_complete']}%", f"{ws_summary['onboarding']['completed_count']}/{ws_summary['onboarding']['total_steps']} steps")
            es3.metric("Encrypted Channels", f"{ws_summary['channels']['connected_count']} / 2")
            es4.metric("Hard Monthly Cap", f"{ws_summary['currency']} {ws_summary['hard_caps']['max_monthly_budget']:,.0f}")
            es5.metric("Latest Health Score", f"{ws_summary['latest_health_score']}/100" if ws_summary["latest_health_score"] is not None else "Pending")
        except ValueError:
            pass

strategy_config = current_strategy_config()
share = strategy_config["google_ads_share"]
st.info(
    f"**Selected strategy:** {strategy_config['name']}  \n"
    f"**Offer:** {strategy_config['offer']}  \n"
    f"**Channel:** {strategy_config['primary_channel']}  \n"
    f"**Budget split:** {share}% Google Ads / {100 - share}% Instagram"
)

with st.form("business_form"):
    col1, col2 = st.columns(2)
    with col1:
        name = st.text_input(
            "Business Name",
            key="biz_name",
            placeholder="StrataMark AI",
        )
        audience = st.text_input(
            "Target Audience & Location",
            key="biz_audience",
            placeholder="Small business owners & founders in the US, UK, and worldwide",
        )
        goal = st.selectbox("Primary Marketing Goal", GOAL_OPTIONS, key="biz_goal")
    with col2:
        product = st.text_area(
            "What do you sell?",
            key="biz_product",
            placeholder="Describe your product or service",
        )
        c1, c2 = st.columns([2, 1])
        with c1:
            monthly_budget = st.number_input("Requested Monthly Ad Budget", min_value=0, step=1000, key="biz_budget")
        with c2:
            currency = st.selectbox("Currency", CURRENCY_OPTIONS, key="biz_currency")
    submitted = st.form_submit_button("Run Multi-Agent Workflow", type="primary", disabled=not can_run_workflow)
if not can_run_workflow:
    st.info("Your workspace role is VIEWER (read-only). You can review history, charts, and download reports; ask an OWNER to run new plans or change spend caps.")

if submitted:
    if not name.strip() or not product.strip():
        st.error("Please enter both a Business Name and a description of what you sell.")
    else:
        business = {
            "name": name.strip(),
            "product": product.strip(),
            "audience": audience.strip(),
            "goal": goal,
            "monthly_budget": float(monthly_budget),
            "currency": currency,
        }
        if not is_admin_session:
            try:
                update_workspace_settings(
                    workspace_id=active_workspace_id,
                    business_name=business["name"],
                    product=business["product"],
                    audience=business["audience"],
                    goal=business["goal"],
                    monthly_budget=business["monthly_budget"],
                    currency=business["currency"],
                    landing_url=st.session_state.get("ads_final_url", ""),
                    max_monthly_budget=float(max_monthly),
                    max_daily_budget=float(max_daily),
                    db_path=get_default_db_path(),
                )
            except Exception:
                pass
        live_rows = []
        if gads_can_use_live and st.session_state.get("include_live_samples"):
            live_rows = (st.session_state.get("live_campaigns") or [])[: strategy_config["sample_limit"]]
            if not live_rows:
                st.warning("No live campaigns are loaded yet. Refresh the list at the bottom to include them in the next run.")
        ig_context_data = (
            st.session_state.get("instagram_overview")
            if ig_can_use_live and st.session_state.get("include_instagram_context")
            else None
        )
        with st.status("Running AI Marketing Agents...", expanded=True) as status_box:
            try:
                result = run_marketing_workflow(
                    business=business,
                    max_monthly=float(max_monthly),
                    max_daily=float(max_daily),
                    strategy_config=strategy_config,
                    live_campaigns=live_rows,
                    instagram_overview=ig_context_data,
                    workspace_id=active_workspace_id,
                    emergency_stop=emergency_stop,
                    progress_callback=lambda msg: st.write(msg),
                )
                st.session_state["last_result"] = result
                st.session_state["last_business"] = business
                st.session_state["last_strategy_config"] = strategy_config
                st.session_state["ads_launch_result"] = None
                st.session_state["ig_publish_result"] = None
                if result["blocked"]:
                    status_box.update(label="Blocked by Safety Guardrails", state="error")
                else:
                    status_box.update(label="All 3 Agents Finished — Ready for Approval & Google Ads Launch", state="complete")
            except Exception as e:
                status_box.update(label="Agent Error", state="error")
                st.error(f"Something went wrong: {e}")

result = st.session_state.get("last_result")
if result:
    if result["blocked"]:
        st.error(result["guardrail_message"])
    else:
        st.success(result["guardrail_message"])
        telem = get_telemetry_status()
        ctx_stats = result.get("context_stats") or {}
        conv_id = result.get("conversation_id") or ""
        telem_label = "Sentry AI Tracing LIVE" if telem.get("enabled") else "Sentry AI Tracing Ready"
        if ctx_stats.get("chars_saved", 0) > 0:
            ctx_note = (
                f"Scoped Context Optimizer saved {ctx_stats['chars_saved']:,} chars "
                f"({ctx_stats['reduction_pct']}% reduction)"
            )
        else:
            ctx_note = "Scoped Context Optimizer active"
        st.caption(f"Observability: {telem_label} · {ctx_note}" + (f" · Conversation: `{conv_id}`" if conv_id else ""))
        business = st.session_state["last_business"]
        cur = business["currency"]
        strategy = result["strategy"]
        research = result["research"]
        content = result["content"]

        export_slug = safe_export_slug(business.get("name", "client"))
        export_url = st.session_state.get("ads_final_url", "")
        with st.expander("1-Click Client Export Pack (Google Ads CSV · 7-Day Calendar CSV · Printable Report)", expanded=True):
            st.caption("Download client-ready deliverables immediately — Google Ads exports always start PAUSED and Instagram drafts start as DRAFT.")
            ex1, ex2, ex3 = st.columns(3)
            ex1.download_button(
                "Download Google Ads Editor CSV",
                data=build_google_ads_editor_csv(business, result, final_url=export_url),
                file_name=f"{export_slug}-google-ads-editor.csv",
                mime="text/csv",
                width="stretch",
                key="dl_gads_csv",
            )
            ex2.download_button(
                "Download 7-Day IG Calendar CSV",
                data=build_instagram_calendar_csv(business, result),
                file_name=f"{export_slug}-instagram-calendar.csv",
                mime="text/csv",
                width="stretch",
                key="dl_ig_csv",
            )
            ex3.download_button(
                "Download Executive Report (HTML / PDF)",
                data=build_executive_report_html(
                    business,
                    result,
                    max_monthly=float(max_monthly),
                    max_daily=float(max_daily),
                    final_url=export_url,
                ),
                file_name=f"{export_slug}-executive-strategy-report.html",
                mime="text/html",
                width="stretch",
                key="dl_exec_html",
            )

        tab1, tab2, tab3, tab4, tab5 = st.tabs([
            "1. Strategy",
            "2. Keywords & Audience",
            "3. Ads & Instagram",
            "4. Launch to Google Ads",
            "5. Publish to Instagram",
        ])

        with tab1:
            st.subheader(strategy.get("strategy_name") or "Positioning & Target Persona")
            st.write(f"**Positioning:** {strategy['positioning']}")
            st.write(f"**Ideal Buyer:** {strategy['target_persona']}")
            st.write(f"**Offer:** {strategy.get('offer', '')}")
            st.write(f"**Tone:** {strategy.get('tone', '')}  ·  **Channel:** {strategy.get('primary_channel', '')}")
            m1, m2 = st.columns(2)
            m1.metric("Google Ads Monthly Budget", f"{cur} {strategy['google_ads_monthly_budget']:,.0f}")
            m2.metric("Instagram Monthly Budget", f"{cur} {strategy['instagram_monthly_budget']:,.0f}")
            st.subheader("Core Action Steps")
            for i, step in enumerate(strategy.get("core_steps", []), 1):
                st.write(f"{i}. {step}")

        with tab2:
            st.subheader("High-Intent Google Ads Keywords")
            st.table(research.get("high_intent_keywords", []))
            c1, c2, c3 = st.columns(3)
            c1.write("**Negative Keywords (Blocked)**")
            for kw in research.get("negative_keywords", []):
                c1.write(f"- {kw}")
            c2.write("**Target Locations**")
            for loc in research.get("target_locations", []):
                c2.write(f"- {loc}")
            c3.write("**Instagram Interests**")
            for interest in research.get("audience_interests", []):
                c3.write(f"- {interest}")

        with tab3:
            issues = content.get("validation_issues", [])
            if issues:
                st.warning("Guardrail Character-Limit Warnings:\n" + "\n".join(f"- {x}" for x in issues))
            else:
                st.success("All Google Ads headlines (<=30 chars) and descriptions (<=90 chars) passed validation!")
            st.subheader("Google Ads Headlines")
            for h in content.get("google_ads_headlines", []):
                st.write(f"- {h} `({len(h)}/30 chars)`")
            st.subheader("Google Ads Descriptions")
            for d in content.get("google_ads_descriptions", []):
                st.write(f"- {d} `({len(d)}/90 chars)`")
            st.subheader("Instagram Content Plan")
            ig_draft_posts = content.get("instagram_posts", [])
            if ig_draft_posts and st.button("Save Drafts to 7-Day Content Calendar (DRAFT)", key="save_cal_btn"):
                cal_ids = save_content_calendar_drafts(
                    business_name=business["name"],
                    posts=ig_draft_posts,
                    workspace_id=active_workspace_id,
                    db_path=get_default_db_path(),
                )
                log_activity(
                    "CONTENT_CALENDAR_SAVED",
                    {"business": business["name"], "drafts_saved": len(cal_ids)},
                    status="COMPLETED",
                )
                st.success(f"Saved {len(cal_ids)} Instagram drafts to your Content Calendar as DRAFT (nothing published).")
            for i, post in enumerate(ig_draft_posts, 1):
                with st.expander(f"Post {i}: {post.get('format', 'Post')}", expanded=True):
                    st.write(f"**Visual Idea:** {post.get('visual_idea', '')}")
                    st.write(f"**Caption:** {post.get('caption', '')}")
                    st.write("**Hashtags:** " + " ".join(post.get("hashtags", [])))

        with tab4:
            st.subheader("Google Ads Campaign Preview & Approval Gate")
            gads_monthly = float(strategy["google_ads_monthly_budget"])
            daily_preview = max(1.0, round(gads_monthly / 30, 2)) if gads_monthly > 0 else 0.0
            strategy_name = strategy.get("strategy_name", "")
            preview_campaign_name = (
                f"{business['name']} - {strategy_name} - AI Search"
                if strategy_name
                else f"{business['name']} - AI Search"
            )
            neg_keywords = research.get("negative_keywords", [])
            st.info(
                f"**Campaign Name:** {preview_campaign_name}  \n"
                f"**Target Account:** {customer_id} (Test Sandbox)  \n"
                f"**Daily Budget:** {cur} {daily_preview:,.2f}/day  \n"
                f"**Keywords:** {len(research.get('high_intent_keywords', []))} positive · {len(neg_keywords)} negative  \n"
                f"**Initial Status:** PAUSED (safe — no ads will serve automatically)"
            )

            final_url = st.text_input(
                "Landing Page URL (required by Google Ads)",
                key="ads_final_url",
                placeholder="https://www.example.com",
            )
            if not is_admin_session:
                st.info("Live Google Ads launch is restricted to Admin accounts. Your strategy, keywords, and ad previews remain fully available.")
            if st.button(
                "Approve & Launch Full PAUSED Campaign (Ad Group + Keywords + Ad)",
                type="primary",
                disabled=emergency_stop or not is_admin_session,
            ):
                url_ok, url_msg = validate_landing_url(final_url)
                if not url_ok:
                    st.error(url_msg)
                else:
                    with st.spinner("Sending approved campaign to Google Ads API (v26)..."):
                        try:
                            log_activity("HUMAN_APPROVAL", {"business": business["name"], "daily_budget": daily_preview, "strategy": strategy_name}, status="APPROVED")
                            launch = execute_approved_google_ads_campaign(
                                business_name=business["name"],
                                google_ads_monthly_budget=gads_monthly,
                                max_monthly=float(max_monthly),
                                max_daily=float(max_daily),
                                customer_id=customer_id,
                                login_customer_id=login_customer_id,
                                keywords=research.get("high_intent_keywords", []),
                                headlines=content.get("google_ads_headlines", []),
                                descriptions=content.get("google_ads_descriptions", []),
                                final_url=url_msg,
                                strategy_name=strategy_name,
                                negative_keywords=neg_keywords,
                                emergency_stop=emergency_stop,
                            )
                            st.session_state["ads_launch_result"] = launch
                        except Exception as e:
                            st.error(f"Google Ads API Error: {e}")

            launch = st.session_state.get("ads_launch_result")
            if launch:
                if launch["success"]:
                    st.success(f"{launch['message']} Resource: `{launch['data']['campaign_resource']}`")
                else:
                    st.error(launch["message"])

        with tab5:
            st.subheader("Instagram Multi-Format Publisher & Human Approval Gate")
            st.caption(
                "Nothing is ever auto-posted. Publish a Single Image, multi-slide Carousel (2–10 slides), "
                "Story (Image/Video), or Reel (MP4 Video) only after reviewing and ticking the approval box."
            )
            ig_posts = content.get("instagram_posts", [])
            if not ig_posts:
                st.info("No Instagram post drafts were generated in this run.")
            else:
                post_labels = [
                    f"Post {i}: {p.get('format', 'Post')}" for i, p in enumerate(ig_posts, 1)
                ]
                selected_idx = st.selectbox(
                    "Choose an AI-drafted post to prepare",
                    range(len(ig_posts)),
                    format_func=lambda idx: post_labels[idx],
                    key="ig_selected_post_idx",
                )
                chosen_post = ig_posts[selected_idx]
                suggested_fmt = str(chosen_post.get("format", "Single Image"))
                st.info(
                    f"**Suggested Format:** {suggested_fmt}  \n"
                    f"**Visual Idea:** {chosen_post.get('visual_idea', '')}"
                )

                format_options = [
                    ("IMAGE", "Single Image (Feed Post)"),
                    ("CAROUSEL", "Carousel (2–10 Swipeable Slides)"),
                    ("STORIES", "Story (24h Vertical Image or Video)"),
                    ("REELS", "Reel (Vertical MP4 Video)"),
                ]
                fmt_codes = [c for c, _ in format_options]
                fmt_labels = dict(format_options)
                sug_lower = suggested_fmt.lower()
                default_fmt_idx = 0
                if "carousel" in sug_lower:
                    default_fmt_idx = 1
                elif "story" in sug_lower or "stories" in sug_lower:
                    default_fmt_idx = 2
                elif "reel" in sug_lower or "video" in sug_lower:
                    default_fmt_idx = 3

                chosen_fmt = st.selectbox(
                    "Publish Format",
                    fmt_codes,
                    index=default_fmt_idx,
                    format_func=lambda code: fmt_labels[code],
                    key=f"ig_publish_format_{selected_idx}",
                )

                default_caption = build_instagram_caption(
                    chosen_post.get("caption", ""),
                    chosen_post.get("hashtags", []),
                )
                if chosen_fmt == "STORIES":
                    st.caption("Instagram Stories do not use feed captions — add your text/stickers directly on the 1080×1920 Story visual.")
                    caption_input = ""
                else:
                    caption_input = st.text_area(
                        "Final Instagram Caption (editable)",
                        value=default_caption,
                        height=150,
                        key=f"ig_caption_draft_{selected_idx}",
                    )
                    tag_count = sum(1 for w in caption_input.split() if w.startswith("#") and len(w) > 1)
                    st.caption(f"Length: {len(caption_input.strip())}/2,200 chars · Hashtags: {tag_count}/30")

                media_urls: list[str] = []
                share_to_feed = True
                is_story_video = False
                cover_url = ""

                if chosen_fmt == "IMAGE":
                    ig_image_url = st.text_input(
                        "Public HTTPS Image URL (required by Meta Graph API)",
                        value="",
                        placeholder="https://example.com/your-post-image.jpg",
                        key="ig_publish_image_url",
                    )
                    if ig_image_url.strip():
                        media_urls = [ig_image_url.strip()]
                elif chosen_fmt == "CAROUSEL":
                    carousel_raw = st.text_area(
                        "Public HTTPS Slide URLs (one URL per line, 2 to 10 slides)",
                        value="",
                        height=130,
                        placeholder="https://example.com/slide-1.jpg\nhttps://example.com/slide-2.jpg\nhttps://example.com/slide-3.jpg",
                        key="ig_publish_carousel_urls",
                    )
                    media_urls = [line.strip() for line in carousel_raw.splitlines() if line.strip()]
                    st.caption(f"Slides queued: {len(media_urls)} / 10 (minimum 2 required)")
                elif chosen_fmt == "STORIES":
                    story_url = st.text_input(
                        "Public HTTPS Story Image or MP4 Video URL (1080×1920 recommended)",
                        value="",
                        placeholder="https://example.com/story-1.jpg",
                        key="ig_publish_story_url",
                    )
                    is_story_video = st.checkbox(
                        "This Story is an MP4 video",
                        value=story_url.strip().lower().endswith((".mp4", ".mov")),
                        key="ig_publish_story_is_video",
                    )
                    if story_url.strip():
                        media_urls = [story_url.strip()]
                else:
                    reel_url = st.text_input(
                        "Public HTTPS Reel MP4 Video URL (9:16 vertical, H.264 MP4)",
                        value="",
                        placeholder="https://example.com/reel-1.mp4",
                        key="ig_publish_reel_url",
                    )
                    r1, r2 = st.columns([2, 1])
                    cover_url = r1.text_input(
                        "Optional Cover Image URL (HTTPS .jpg)",
                        value="",
                        placeholder="https://example.com/reel-cover.jpg",
                        key="ig_publish_reel_cover_url",
                    )
                    share_to_feed = r2.checkbox(
                        "Also share Reel to main grid",
                        value=True,
                        key="ig_publish_reel_share_feed",
                    )
                    if reel_url.strip():
                        media_urls = [reel_url.strip()]

                ig_profile_loaded = (st.session_state.get("instagram_overview") or {}).get("profile") or {}
                ig_handle = f"@{ig_profile_loaded['username']}" if ig_profile_loaded.get("username") else f"Account ID {ig_account_id}"
                ig_human_approved = st.checkbox(
                    f"I have reviewed this exact {fmt_labels[chosen_fmt]} and approve publishing to {ig_handle}.",
                    value=False,
                    key="ig_human_approval_checkbox",
                )
                if not ig_can_use_live:
                    st.info("Connect your own encrypted Instagram token in the sidebar to enable live publishing for your workspace.")
                publish_disabled = emergency_stop or not ig_human_approved or not ig_token_available or not ig_can_use_live or not can_publish_live
                if st.button(f"Approve & Publish {fmt_labels[chosen_fmt]} to Instagram", type="primary", disabled=publish_disabled):
                    with st.spinner(f"Publishing approved {fmt_labels[chosen_fmt]} to Instagram Graph API (may take 10–30s for Carousels/Reels)..."):
                        try:
                            log_activity(
                                "HUMAN_APPROVAL_INSTAGRAM",
                                {
                                    "account": ig_handle,
                                    "post_type": chosen_fmt,
                                    "media_count": len(media_urls),
                                    "caption_length": len(caption_input.strip()),
                                },
                                status="APPROVED",
                            )
                            ig_res = execute_approved_instagram_media(
                                post_type=chosen_fmt,
                                caption=caption_input,
                                media_urls=media_urls,
                                account_id=ig_account_id.strip() or None,
                                share_to_feed=share_to_feed,
                                is_story_video=is_story_video,
                                cover_url=cover_url,
                                human_approved=ig_human_approved,
                                emergency_stop=emergency_stop,
                                access_token=active_ig_token,
                            )
                            st.session_state["ig_publish_result"] = ig_res
                        except Exception as e:
                            st.error(f"Instagram API Error: {e}")

                ig_pub = st.session_state.get("ig_publish_result")
                if ig_pub:
                    if ig_pub["success"]:
                        st.success(ig_pub["message"])
                    else:
                        st.error(ig_pub["message"])

st.divider()
st.subheader("Live Campaigns in Google Ads Account")
st.markdown(
    "Refresh **reads** campaigns that already exist in the client account. It does not create a campaign and it does not spend. "
    "The app calls Google Ads API v26 `googleAds:searchStream` with the manager account as `login-customer-id`. "
    "The query returns the newest campaigns first, up to the sample size in the sidebar, including channel and daily budget. "
    "A second query adds 30-day impressions, clicks, and cost when the account has them. "
    "Paused campaigns with no delivery stay in the list, because a metrics-only query would hide them. "
    "**Approve & Launch** is a different action: it creates one new PAUSED search campaign only after you confirm."
)
sample_limit = int(st.session_state.get("sample_limit", 50))
loaded = (st.session_state.get("live_campaigns") or []) if gads_can_use_live else []
st.caption(
    f"Sample size is {sample_limit}. {len(loaded)} campaigns are loaded. "
    "With “Send live campaign samples to the agent” on, the next workflow receives these rows."
)
if not gads_can_use_live:
    st.info(
        "Connect your own encrypted Google Ads Customer ID & OAuth token in the sidebar to sync your workspace's live campaigns (read-only)."
    )
if st.button("Refresh Live Campaigns from Google Ads", disabled=not gads_can_use_live):
    with st.spinner(f"Fetching up to {sample_limit} campaigns from Google Ads API..."):
        try:
            st.session_state["live_campaigns"] = fetch_account_campaigns(
                customer_id,
                login_customer_id,
                sample_limit=sample_limit,
                refresh_token=active_gads_token,
            )
            loaded = st.session_state["live_campaigns"]
        except Exception as e:
            st.error(f"Could not fetch campaigns: {e}")

if loaded:
    st.caption(f"{len(loaded)} campaigns in this sample.")
    st.dataframe(loaded, width="stretch")

st.divider()
st.subheader("Connected Instagram Account (Read-Only)")
st.markdown(
    "Refresh **reads** your connected Instagram Business/Creator profile and recent posts via Meta Graph API. "
    "It is strictly read-only — it **never** publishes posts, sends messages, or spends money."
)
if not ig_can_use_live:
    st.info("Connect your own encrypted Instagram token in the sidebar to sync your workspace's Instagram profile & posts.")
if st.button("Refresh Instagram Profile & Posts", disabled=not ig_can_use_live):
    with st.spinner("Fetching Instagram profile & recent posts (read-only)..."):
        try:
            st.session_state["instagram_overview"] = fetch_instagram_overview(
                account_id=ig_account_id.strip() or None,
                media_limit=10,
                access_token=active_ig_token,
            )
        except Exception as e:
            st.error(f"Could not fetch Instagram data: {e}")

ig_overview = st.session_state.get("instagram_overview") if ig_can_use_live else None
if ig_overview:
    ig_profile = ig_overview.get("profile") or {}
    st.write(f"**@{ig_profile.get('username', '')}** — {ig_profile.get('name', '')}")
    if ig_profile.get("biography"):
        st.caption(ig_profile["biography"])
    im1, im2, im3 = st.columns(3)
    im1.metric("Followers", f"{ig_profile.get('followers_count', 0):,}" if isinstance(ig_profile.get("followers_count"), int) else "n/a")
    im2.metric("Following", f"{ig_profile.get('follows_count', 0):,}" if isinstance(ig_profile.get("follows_count"), int) else "n/a")
    im3.metric("Total Posts", f"{ig_profile.get('media_count', 0):,}" if isinstance(ig_profile.get("media_count"), int) else "n/a")
    ig_media = ig_overview.get("recent_media") or []
    if ig_overview.get("insights_note"):
        st.info(ig_overview["insights_note"])
    if ig_media:
        st.dataframe(ig_media, width="stretch")
    else:
        st.info("No recent Instagram posts returned yet.")

with st.expander("Direct Instagram Publisher (Image / Carousel / Story / Reel — No AI Run Needed)", expanded=False):
    st.caption(
        "Publish an already-prepared Single Image, Carousel (2–10 slides), Story, or Reel directly via Meta Graph API v24.0 "
        "without waiting on Gemini. Still protected by Emergency Stop, Admin-only lock, and explicit human approval."
    )
    direct_fmt_options = [
        ("REELS", "Reel (Vertical MP4 Video)"),
        ("IMAGE", "Single Image (Feed Post)"),
        ("CAROUSEL", "Carousel (2–10 Swipeable Slides)"),
        ("STORIES", "Story (24h Vertical Image or Video)"),
    ]
    direct_fmt_codes = [c for c, _ in direct_fmt_options]
    direct_fmt_labels = dict(direct_fmt_options)
    direct_fmt = st.selectbox(
        "Direct Publish Format",
        direct_fmt_codes,
        format_func=lambda code: direct_fmt_labels[code],
        key="direct_ig_format",
    )

    if direct_fmt == "STORIES":
        st.caption("Instagram Stories do not use feed captions.")
        direct_caption = ""
    else:
        direct_caption = st.text_area(
            "Instagram Caption",
            value="",
            height=130,
            placeholder="Paste your approved Instagram caption & hashtags here...",
            key="direct_ig_caption",
        )
        d_tags = sum(1 for w in direct_caption.split() if w.startswith("#") and len(w) > 1)
        st.caption(f"Length: {len(direct_caption.strip())}/2,200 chars · Hashtags: {d_tags}/30")

    direct_urls: list[str] = []
    direct_share_feed = True
    direct_story_vid = False
    direct_cover = ""

    if direct_fmt == "IMAGE":
        d_img = st.text_input("Public HTTPS Image URL", placeholder="https://example.com/post.jpg", key="direct_ig_image_url")
        if d_img.strip():
            direct_urls = [d_img.strip()]
    elif direct_fmt == "CAROUSEL":
        d_car = st.text_area(
            "Public HTTPS Slide URLs (one URL per line, 2–10 slides)",
            height=120,
            key="direct_ig_carousel_urls",
        )
        direct_urls = [line.strip() for line in d_car.splitlines() if line.strip()]
        st.caption(f"Slides queued: {len(direct_urls)} / 10")
    elif direct_fmt == "STORIES":
        d_st = st.text_input("Public HTTPS Story Image or MP4 URL", placeholder="https://example.com/story.jpg", key="direct_ig_story_url")
        direct_story_vid = st.checkbox("This Story is an MP4 video", value=d_st.strip().lower().endswith((".mp4", ".mov")), key="direct_ig_story_vid")
        if d_st.strip():
            direct_urls = [d_st.strip()]
    else:
        d_reel = st.text_input("Public HTTPS Reel MP4 Video URL", placeholder="https://example.com/reel.mp4", key="direct_ig_reel_url")
        dr1, dr2 = st.columns([2, 1])
        direct_cover = dr1.text_input("Optional Cover Image URL (HTTPS .jpg)", placeholder="https://example.com/cover.jpg", key="direct_ig_reel_cover")
        direct_share_feed = dr2.checkbox("Also share Reel to main grid", value=True, key="direct_ig_reel_share")
        if d_reel.strip():
            direct_urls = [d_reel.strip()]

    d_profile = (st.session_state.get("instagram_overview") or {}).get("profile") or {}
    d_handle = f"@{d_profile['username']}" if d_profile.get("username") else f"Account ID {ig_account_id}"
    direct_approved = st.checkbox(
        f"I have reviewed this exact {direct_fmt_labels[direct_fmt]} and approve publishing to {d_handle}.",
        value=False,
        key="direct_ig_approval",
    )
    if not ig_can_use_live:
        st.info("Connect your own encrypted Instagram token in the sidebar to use Direct Instagram Publisher.")
    direct_disabled = emergency_stop or not direct_approved or not ig_token_available or not ig_can_use_live or not can_publish_live
    if st.button(
        f"Approve & Direct Publish {direct_fmt_labels[direct_fmt]}",
        type="primary",
        disabled=direct_disabled,
        key="direct_ig_publish_btn",
    ):
        with st.spinner(f"Publishing approved {direct_fmt_labels[direct_fmt]} via Meta Graph API (up to 2 min for Reels)..."):
            try:
                log_activity(
                    "HUMAN_APPROVAL_INSTAGRAM",
                    {"account": d_handle, "post_type": direct_fmt, "media_count": len(direct_urls), "direct": True},
                    status="APPROVED",
                )
                d_res = execute_approved_instagram_media(
                    post_type=direct_fmt,
                    caption=direct_caption,
                    media_urls=direct_urls,
                    account_id=ig_account_id.strip() or None,
                    share_to_feed=direct_share_feed,
                    is_story_video=direct_story_vid,
                    cover_url=direct_cover,
                    human_approved=direct_approved,
                    emergency_stop=emergency_stop,
                    access_token=active_ig_token,
                )
                st.session_state["direct_ig_publish_result"] = d_res
            except Exception as e:
                st.error(f"Instagram API Error: {e}")

    d_pub = st.session_state.get("direct_ig_publish_result")
    if d_pub:
        if d_pub["success"]:
            st.success(d_pub["message"])
        else:
            st.error(d_pub["message"])

st.divider()
with st.expander("Google Ads Spend-Leak & Negative Keyword Auditor ($0 Instant Scan)", expanded=False):
    st.caption(
        "Spot broad-match leaks, non-buyer search waste, and missing negative blockers in 5 seconds — "
        "runs locally at $0 API cost without touching your live Google Ads account."
    )
    sa1, sa2, sa3, sa4 = st.columns(4)
    audit_spend = sa1.number_input(
        "Monthly Google Ads Spend",
        min_value=10.0,
        value=float(max(100.0, float(st.session_state.get("biz_budget", 2000)))),
        step=100.0,
        key="audit_monthly_spend",
    )
    audit_cpc = sa2.number_input(
        "Average CPC",
        min_value=0.05,
        value=2.50,
        step=0.25,
        key="audit_avg_cpc",
    )
    audit_ctr = sa3.number_input(
        "Average CTR (%)",
        min_value=0.0,
        max_value=100.0,
        value=1.6,
        step=0.1,
        key="audit_ctr_pct",
    )
    audit_conv = sa4.number_input(
        "Conversion Rate (%)",
        min_value=0.0,
        max_value=100.0,
        value=1.8,
        step=0.1,
        key="audit_conv_pct",
    )
    sb1, sb2 = st.columns([1, 2])
    audit_industry = sb1.selectbox("Business Industry", list(SUPPORTED_INDUSTRIES), key="audit_industry")
    audit_keywords = sb2.text_area(
        "Active Google Ads Keywords (comma or newline separated)",
        value="marketing, free ai marketing tool, google ads agency jobs, ai marketing manager for small business",
        height=85,
        key="audit_keywords_input",
    )
    if st.button("Run Instant Spend-Leak Audit", type="primary", key="run_spend_audit_btn"):
        try:
            st.session_state["spend_leak_audit"] = audit_google_ads_spend(
                monthly_spend=float(audit_spend),
                avg_cpc=float(audit_cpc),
                ctr_percent=float(audit_ctr),
                conversion_rate_percent=float(audit_conv),
                keywords=audit_keywords,
                currency=str(st.session_state.get("biz_currency", "USD")),
                industry=audit_industry,
                workspace_id=active_workspace_id,
            )
        except ValueError as err:
            st.error(str(err))

    leak_report = st.session_state.get("spend_leak_audit")
    if leak_report:
        l_cur = leak_report["currency"]
        lm1, lm2, lm3, lm4 = st.columns(4)
        lm1.metric("Ad Efficiency Score", f"{leak_report['efficiency_score']} / 100", f"{leak_report['risk_level']} RISK")
        lm2.metric("Est. Monthly Waste", f"{l_cur} {leak_report['estimated_monthly_waste']:,.2f}", f"{leak_report['waste_percent']}% leak")
        lm3.metric("Est. Annual Waste", f"{l_cur} {leak_report['estimated_annual_waste']:,.0f}")
        lm4.metric("Wasted Clicks / Mo", f"{leak_report['estimated_wasted_clicks']:,}")

        if leak_report["flagged_keywords"]:
            st.warning(f"Flagged {len(leak_report['flagged_keywords'])} Leaky Keyword(s) — Pause or Tighten Match Types:")
            st.dataframe(leak_report["flagged_keywords"], width="stretch")

        st.write("**Priority Guardrail Fixes**")
        for idx, fix in enumerate(leak_report["priority_fixes"], 1):
            st.write(f"{idx}. {fix}")

        neg_list = leak_report["recommended_negative_keywords"]
        st.write(f"**Recommended Blocking Negative Keywords ({len(neg_list)} ready to paste):**")
        st.code("\n".join(neg_list), language="text")
        neg_slug = safe_export_slug(st.session_state.get("biz_name", "client"))
        st.download_button(
            "Download Blocking Negative Keywords CSV (Google Ads Editor)",
            data=build_negative_keywords_csv(
                f"{st.session_state.get('biz_name', 'StrataMark AI')} - Negative Blockers",
                neg_list,
            ),
            file_name=f"{neg_slug}-negative-keywords.csv",
            mime="text/csv",
            key="dl_audit_neg_csv",
        )

with st.expander("Guardrail Calculators & Agency Proposal Studio (Zero Cost)"):
    st.caption(
        "Six instant deterministic tools: budget pacing, landing-page message match, white-label agency proposals, "
        "RSA copy validation, keyword match cleaning, and break-even ROAS + GA4 UTM tracking."
    )
    gtab1, gtab2, gtab3, gtab4, gtab5, gtab6 = st.tabs(
        [
            "1. Budget Pacing Forecaster",
            "2. Landing Page Message-Match",
            "3. Agency Pitch Proposal PDF",
            "4. Google Search RSA Validator",
            "5. Keyword Match-Type Cleaner",
            "6. ROAS & GA4 UTM Studio",
        ]
    )

    with gtab1:
        pc1, pc2, pc3, pc4, pc5 = st.columns(5)
        pace_cap = pc1.number_input("Monthly Budget Cap", min_value=50.0, value=float(max(50.0, max_monthly)), step=100.0, key="pace_cap_in")
        pace_spent = pc2.number_input("Spend So Far", min_value=0.0, value=round(float(max(50.0, max_monthly)) * 0.62, 2), step=50.0, key="pace_spent_in")
        pace_day = pc3.number_input("Current Day of Month", min_value=1, max_value=31, value=15, step=1, key="pace_day_in")
        pace_days = pc4.number_input("Days in Month", min_value=28, max_value=31, value=30, step=1, key="pace_days_in")
        pace_convs = pc5.number_input("Conversions So Far", min_value=0, value=18, step=1, key="pace_convs_in")
        if st.button("Forecast Budget Pacing", type="primary", key="run_pacing_btn"):
            try:
                st.session_state["pacing_report"] = forecast_budget_pacing(
                    monthly_budget_cap=float(pace_cap),
                    spend_to_date=float(pace_spent),
                    current_day=int(pace_day),
                    days_in_month=int(pace_days),
                    conversions_to_date=int(pace_convs),
                    currency=st.session_state.get("biz_currency", "USD"),
                    workspace_id=active_workspace_id,
                )
            except ValueError as exc:
                st.error(str(exc))

        pace_rep = st.session_state.get("pacing_report")
        if pace_rep:
            pcur = pace_rep["currency"]
            pm1, pm2, pm3, pm4 = st.columns(4)
            pm1.metric("Pacing Status", f"{pace_rep['status']} ({pace_rep['pacing_index_pct']}%)")
            pm2.metric("Projected Month-End", f"{pcur} {pace_rep['projected_month_end_spend']:,.0f}")
            pm3.metric("Safe Daily Cap", f"{pcur} {pace_rep['recommended_daily_cap']:,.2f}/day")
            exhaust_txt = "0 days" if pace_rep["days_until_exhaustion"] == 0 else (
                f"{pace_rep['days_until_exhaustion']} days" if pace_rep["days_until_exhaustion"] is not None else "No spend"
            )
            pm4.metric("Budget Runs Out In", exhaust_txt)
            if pace_rep["pause_recommended"]:
                st.error("GUARDRAIL ALERT: Overspend risk detected — pause broad campaigns or lower daily cap immediately.")
            for rec in pace_rep["recommendations"]:
                st.info(rec)

    with gtab2:
        lc1, lc2 = st.columns(2)
        lp_url = lc1.text_input("Landing Page URL", value=st.session_state.get("landing_url", "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/"), key="lp_url_in")
        lp_kw = lc2.text_input("Target Google Ads Keyword", value="ai marketing manager for small business", key="lp_kw_in")
        lc3, lc4 = st.columns(2)
        lp_ad_hl = lc3.text_input("Primary Google Ad Headline", value="AI Marketing Manager | Hard Caps", key="lp_ad_hl_in")
        lp_h1 = lc4.text_input("Landing Page H1 Headline", value="StrataMark AI — Your 7-Agent AI Marketing Manager", key="lp_h1_in")
        lc5, lc6, lc7 = st.columns([2, 1, 1])
        lp_cta = lc5.text_input("Primary Above-the-Fold CTA", value="Start Free Workspace", key="lp_cta_in")
        lp_fields = lc6.number_input("Lead Form Fields", min_value=0, max_value=30, value=3, step=1, key="lp_fields_in")
        lp_proof = lc7.checkbox("Has Social Proof / Trust Bar", value=True, key="lp_proof_in")
        lp_copy = st.text_area(
            "Hero Subheadline / Supporting Offer Copy",
            value="Plan Google Ads and Instagram in 60 seconds with hard spend caps, PAUSED-by-default launches, and no credit card required.",
            height=70,
            key="lp_copy_in",
        )
        if st.button("Audit Landing Page Message-Match", type="primary", key="run_lp_audit_btn"):
            try:
                st.session_state["landing_audit_report"] = audit_landing_page_readiness(
                    landing_url=lp_url,
                    target_keyword=lp_kw,
                    ad_headline=lp_ad_hl,
                    page_h1=lp_h1,
                    page_cta=lp_cta,
                    page_copy=lp_copy,
                    form_fields_count=int(lp_fields),
                    has_social_proof=bool(lp_proof),
                    workspace_id=active_workspace_id,
                )
            except ValueError as exc:
                st.error(str(exc))

        lp_rep = st.session_state.get("landing_audit_report")
        if lp_rep:
            lm1, lm2, lm3 = st.columns(3)
            lm1.metric("Readiness Score", f"{lp_rep['readiness_score']} / 100 ({lp_rep['grade']})")
            lm2.metric("Keyword Match", f"{lp_rep['keyword_match_pct']}%")
            lm3.metric("Estimated Quality Score", lp_rep["estimated_qs_band"].split(" (")[0])
            st.dataframe(lp_rep["checks"], width="stretch")
            st.write("**Prioritized Fix Checklist:**")
            for idx_fix, fix_item in enumerate(lp_rep["fix_checklist"], start=1):
                st.write(f"{idx_fix}. {fix_item}")

    with gtab3:
        pr1, pr2, pr3 = st.columns(3)
        prop_prospect = pr1.text_input("Prospect / Client Business Name", value="Acme Dental Clinic", key="prop_prospect_in")
        prop_agency = pr2.text_input("Your Agency / Studio Name", value=st.session_state.get("biz_name", "StrataMark AI Partner"), key="prop_agency_in")
        prop_industry = pr3.selectbox("Prospect Industry", list(SUPPORTED_INDUSTRIES), key="prop_industry_in")
        pr4, pr5, pr6, pr7 = st.columns(4)
        prop_cur = pr4.selectbox("Currency", ["USD", "GBP", "EUR", "INR"], key="prop_cur_in")
        prop_ad_spend = pr5.number_input("Prospect Monthly Ad Spend", min_value=0.0, value=3000.0, step=250.0, key="prop_spend_in")
        prop_retainer = pr6.number_input("Current Monthly Agency Retainer", min_value=0.0, value=1500.0, step=100.0, key="prop_retainer_in")
        prop_plan = pr7.selectbox("StrataMark Tier", ["AGENCY", "PRO"], key="prop_plan_in")
        prop_notes = st.text_input("Optional Custom Pitch Note", value="", placeholder="e.g., Focus Week 1 on pausing broad-match mobile leaks.", key="prop_notes_in")
        if prop_prospect.strip():
            proposal_html = build_agency_proposal_html(
                prospect_name=prop_prospect,
                agency_name=prop_agency,
                industry=prop_industry,
                currency=prop_cur,
                monthly_ad_spend=float(prop_ad_spend),
                current_retainer=float(prop_retainer),
                stratamark_plan=prop_plan,
                spend_leak_report=st.session_state.get("spend_leak_audit"),
                pacing_report=st.session_state.get("pacing_report"),
                landing_report=st.session_state.get("landing_audit_report"),
                notes=prop_notes,
            )
            st.download_button(
                "Download Branded Client Pitch Proposal (HTML / Save as PDF)",
                data=proposal_html,
                file_name=f"{safe_export_slug(prop_prospect)}-growth-proposal.html",
                mime="text/html",
                key="dl_agency_proposal_html",
            )

    with gtab4:
        rc1, rc2, rc3 = st.columns([2, 1, 1])
        rsa_url = rc1.text_input("Final URL (HTTPS)", value=st.session_state.get("landing_url", "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/"), key="rsa_url_in")
        rsa_p1 = rc2.text_input("Path 1 (<=15)", value="google-ads", key="rsa_p1_in")
        rsa_p2 = rc3.text_input("Path 2 (<=15)", value="free-audit", key="rsa_p2_in")
        rh1, rh2, rh3 = st.columns(3)
        rsa_h1 = rh1.text_input("Headline 1 (<=30)", value="AI Marketing Manager", key="rsa_h1_in")
        rsa_h2 = rh2.text_input("Headline 2 (<=30)", value="Hard Google Ads Spend Caps", key="rsa_h2_in")
        rsa_h3 = rh3.text_input("Headline 3 (<=30)", value="Start Free Workspace ($0)", key="rsa_h3_in")
        rd1, rd2 = st.columns(2)
        rsa_d1 = rd1.text_input("Description 1 (<=90)", value="Plan Google Ads & Instagram in 60s. Every campaign launches PAUSED with hard caps.", key="rsa_d1_in")
        rsa_d2 = rd2.text_input("Description 2 (<=90)", value="Audit spend leaks, budget pacing & landing pages free. Zero credit card required.", key="rsa_d2_in")
        if st.button("Validate Google Search RSA Copy", type="primary", key="run_rsa_audit_btn"):
            st.session_state["rsa_audit_report"] = audit_google_rsa_copy(
                final_url=rsa_url,
                headlines=[rsa_h1, rsa_h2, rsa_h3],
                descriptions=[rsa_d1, rsa_d2],
                path1=rsa_p1,
                path2=rsa_p2,
                workspace_id=active_workspace_id,
            )
        rsa_rep = st.session_state.get("rsa_audit_report")
        if rsa_rep:
            rm1, rm2, rm3 = st.columns(3)
            rm1.metric("Ad Readiness Score", f"{rsa_rep['readiness_score']} / 100", rsa_rep["grade"])
            rm2.metric("Char Limit Errors", str(rsa_rep["char_error_count"]))
            rm3.metric("Policy Risk Flags", str(rsa_rep["policy_warning_count"]))
            st.info(f"**SERP Preview:** {rsa_rep['display_path']}  \n**{rsa_rep['headline_preview']}**  \n{rsa_rep['description_preview']}")
            st.dataframe(rsa_rep["checks"], width="stretch")
            for idx_r, fix_r in enumerate(rsa_rep["fix_checklist"], start=1):
                st.warning(f"{idx_r}. {fix_r}")
            st.download_button(
                "Download PAUSED Google Ads Editor RSA CSV",
                data=rsa_rep["paused_editor_csv"],
                file_name=f"{safe_export_slug(rsa_h1 or 'google-ads-rsa')}-paused.csv",
                mime="text/csv",
                key="dl_rsa_paused_csv",
            )

    with gtab5:
        kc1, kc2 = st.columns(2)
        kw_camp = kc1.text_input("Campaign Name", value="High-Intent Search Campaign", key="kw_clean_camp_in")
        kw_ag = kc2.text_input("Ad Group Name", value="Core Buyer Terms", key="kw_clean_ag_in")
        kw_raw_in = st.text_area(
            "Raw Keywords (one per line or comma separated)",
            value="ai marketing manager for small business\n[AI Marketing Manager for Small Business]\ngoogle ads management agency\nfree google ads tool\nppc manager jobs",
            height=95,
            key="kw_clean_raw_in",
        )
        ko1, ko2, ko3 = st.columns(3)
        kw_inc_ex = ko1.checkbox("Wrap [Exact Match]", value=True, key="kw_clean_exact_in")
        kw_inc_ph = ko2.checkbox('Wrap "Phrase Match"', value=True, key="kw_clean_phrase_in")
        kw_auto_neg = ko3.checkbox("Auto-Split Non-Buyer Waste", value=True, key="kw_clean_autoneg_in")
        if st.button("Clean & Wrap Keywords", type="primary", key="run_kw_clean_btn"):
            st.session_state["kw_cleaner_report"] = clean_and_wrap_google_keywords(
                raw_keywords=kw_raw_in,
                campaign_name=kw_camp,
                ad_group=kw_ag,
                include_exact=bool(kw_inc_ex),
                include_phrase=bool(kw_inc_ph),
                auto_split_negatives=bool(kw_auto_neg),
                workspace_id=active_workspace_id,
            )
        kw_rep = st.session_state.get("kw_cleaner_report")
        if kw_rep:
            km1, km2, km3, km4 = st.columns(4)
            km1.metric("Clean Terms", str(kw_rep["clean_count"]))
            km2.metric("Duplicates Removed", str(kw_rep["duplicates_removed"]))
            km3.metric("Broad 1-Word Warnings", str(len(kw_rep["broad_warnings"])))
            km4.metric("Auto-Split Negatives", str(kw_rep["negatives_count"]))
            ko_c1, ko_c2, ko_c3 = st.columns(3)
            ko_c1.code("\n".join(kw_rep["exact_wrapped"]) or "(none)", language="text")
            ko_c2.code("\n".join(kw_rep["phrase_wrapped"]) or "(none)", language="text")
            ko_c3.code("\n".join(kw_rep["negative_wrapped"]) or "(none)", language="text")
            st.download_button(
                "Download PAUSED Google Ads Keywords CSV",
                data=kw_rep["paused_editor_csv"],
                file_name=f"{safe_export_slug(kw_camp or 'keywords')}-paused.csv",
                mime="text/csv",
                key="dl_kw_clean_paused_csv",
            )

    with gtab6:
        st.write("**A. Break-Even ROAS & Max-CPC Profit Calculator**")
        rc1, rc2, rc3, rc4, rc5 = st.columns(5)
        r_aov = rc1.number_input("Avg Order Value / LTV", min_value=1.0, value=180.0, step=10.0, key="roas_aov_in")
        r_margin = rc2.number_input("Gross Margin (%)", min_value=1.0, max_value=100.0, value=45.0, step=1.0, key="roas_margin_in")
        r_conv = rc3.number_input("Conv. Rate (%)", min_value=0.1, max_value=100.0, value=3.2, step=0.1, key="roas_conv_in")
        r_spend = rc4.number_input("Monthly Spend", min_value=0.0, value=2000.0, step=100.0, key="roas_spend_in")
        r_cpc = rc5.number_input("Current Avg CPC", min_value=0.05, value=1.80, step=0.1, key="roas_cpc_in")
        if st.button("Calculate Break-Even ROAS & Max CPC", type="primary", key="run_roas_calc_btn"):
            try:
                st.session_state["roas_report"] = calculate_roas_and_max_cpc(
                    avg_order_value=float(r_aov),
                    gross_margin_pct=float(r_margin),
                    conversion_rate_pct=float(r_conv),
                    monthly_ad_spend=float(r_spend),
                    current_cpc=float(r_cpc),
                    currency=st.session_state.get("biz_currency", "USD"),
                    workspace_id=active_workspace_id,
                )
            except ValueError as exc:
                st.error(str(exc))
        roas_rep = st.session_state.get("roas_report")
        if roas_rep:
            rcur = roas_rep["currency"]
            rm1, rm2, rm3, rm4 = st.columns(4)
            rm1.metric("Break-Even ROAS", f"{roas_rep['break_even_roas']:.2f}x", roas_rep["status"])
            rm2.metric("Max Profitable CPC", f"{rcur} {roas_rep['max_profitable_cpc']:.2f}")
            rm3.metric("Safe Target CPC (25% Buffer)", f"{rcur} {roas_rep['safe_target_cpc']:.2f}")
            rm4.metric("Projected Net Profit / Mo", f"{rcur} {roas_rep['projected_net_profit']:,.0f}")
            for rec in roas_rep["recommendations"]:
                st.info(rec)

        st.divider()
        st.write("**B. GA4 Multi-Channel UTM Builder & Google Ads ValueTrack Template**")
        uc1, uc2, uc3 = st.columns([2, 1, 1])
        u_base = uc1.text_input("Base Landing URL (HTTPS)", value=st.session_state.get("landing_url", "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/"), key="utm_base_in")
        u_camp = uc2.text_input("Campaign Slug", value="q1_growth_launch", key="utm_camp_in")
        u_content = uc3.text_input("Creative / Content Tag", value="free_tools_v1", key="utm_content_in")
        if st.button("Generate 6-Channel UTM Kit & ValueTrack", key="run_utm_btn"):
            try:
                st.session_state["utm_kit"] = build_multi_channel_utm_kit(
                    base_url=u_base,
                    campaign_name=u_camp,
                    content_label=u_content,
                    workspace_id=active_workspace_id,
                )
            except ValueError as exc:
                st.error(str(exc))
        utm_kit = st.session_state.get("utm_kit")
        if utm_kit:
            st.code(utm_kit["google_ads_valuetrack_template"], language="text")
            st.dataframe(utm_kit["channel_links"], width="stretch")
            st.download_button(
                "Download Multi-Channel UTM Sheet CSV",
                data=utm_kit["tracking_csv"],
                file_name=f"{safe_export_slug(utm_kit['campaign_slug'])}-utm-links.csv",
                mime="text/csv",
                key="dl_utm_kit_csv",
            )
            st.caption("Automatically embeds any Spend-Leak, Budget Pacing, or Landing Page audits run in this session.")

        st.divider()
        st.write("**C. Instagram Account Health & Bio-CTA Safety Auditor**")
        igc1, igc2, igc3, igc4 = st.columns(4)
        ig_fol = igc1.number_input("Followers", min_value=1, value=5000, step=100, key="ig_audit_fol_in")
        ig_lik = igc2.number_input("Avg Likes / Post", min_value=0, value=95, step=5, key="ig_audit_lik_in")
        ig_com = igc3.number_input("Avg Comments / Post", min_value=0, value=12, step=1, key="ig_audit_com_in")
        ig_sav = igc4.number_input("Avg Saves + Shares", min_value=0, value=38, step=2, key="ig_audit_sav_in")
        igc5, igc6, igc7 = st.columns(3)
        ig_reels = igc5.number_input("Reels / Week", min_value=0, max_value=21, value=2, step=1, key="ig_audit_reels_in")
        ig_cars = igc6.number_input("Carousels / Week", min_value=0, max_value=21, value=1, step=1, key="ig_audit_cars_in")
        ig_cta = igc7.selectbox("Primary CTA Style", ["LINK_IN_BIO", "DM_KEYWORD", "NONE"], key="ig_audit_cta_in")
        if st.button("Audit Instagram Account Health", key="run_ig_health_btn"):
            try:
                st.session_state["ig_health_report"] = audit_instagram_account_health(
                    followers=int(ig_fol),
                    avg_likes=float(ig_lik),
                    avg_comments=float(ig_com),
                    avg_saves_shares=float(ig_sav),
                    weekly_reels=int(ig_reels),
                    weekly_carousels=int(ig_cars),
                    cta_mode=str(ig_cta),
                    workspace_id=active_workspace_id,
                )
            except ValueError as exc:
                st.error(str(exc))
        ig_rep = st.session_state.get("ig_health_report")
        if ig_rep:
            im1, im2, im3, im4 = st.columns(4)
            im1.metric("IG Health Score", f"{ig_rep['health_score']} / 100", f"Grade {ig_rep['grade']}")
            im2.metric("Engagement Rate", f"{ig_rep['engagement_rate_pct']:.2f}%")
            im3.metric("Save / Share Virality", f"{ig_rep['save_share_virality_pct']:.1f}%")
            im4.metric("Est. Reel Reach", f"~{ig_rep['estimated_reel_reach']:,}")
            for fix_ig in ig_rep["priority_fixes"]:
                st.warning(fix_ig)

        st.divider()
        st.write("**D. Cross-Channel Budget Allocator (Google Ads PAUSED vs. Instagram DRAFT)**")
        bs1, bs2, bs3, bs4 = st.columns(4)
        bs_budget = bs1.number_input("Monthly Budget", min_value=50.0, value=float(st.session_state.get("biz_budget", 2000)), step=100.0, key="bs_budget_in")
        bs_goal = bs2.selectbox("Primary Goal", ["LEADS", "SALES", "BRAND_AWARENESS"], key="bs_goal_in")
        bs_biz = bs3.selectbox("Business Type", ["LOCAL_SERVICE", "SAAS_B2B", "ECOMMERCE", "COACH_CREATOR"], key="bs_biz_in")
        bs_cpc = bs4.number_input("Avg Google CPC", min_value=0.05, value=2.50, step=0.25, key="bs_cpc_in")
        bs_vid = st.checkbox("We can publish short vertical Reels (15–20s)", value=True, key="bs_vid_in")
        if st.button("Allocate Cross-Channel Hard Caps", key="run_budget_split_btn"):
            try:
                st.session_state["budget_split_report"] = allocate_cross_channel_budget(
                    monthly_budget=float(bs_budget),
                    goal=str(bs_goal),
                    business_type=str(bs_biz),
                    currency=st.session_state.get("biz_currency", "USD"),
                    avg_cpc=float(bs_cpc),
                    has_video_assets=bool(bs_vid),
                    workspace_id=active_workspace_id,
                )
            except ValueError as exc:
                st.error(str(exc))
        bs_rep = st.session_state.get("budget_split_report")
        if bs_rep:
            bcur = bs_rep["currency"]
            bm1, bm2, bm3, bm4 = st.columns(4)
            bm1.metric("Google Ads Split (PAUSED)", f"{bs_rep['google_ads_share_pct']}%", f"{bcur} {bs_rep['google_daily_cap']:.2f}/day")
            bm2.metric("Instagram Split (DRAFT)", f"{bs_rep['instagram_share_pct']}%", f"{bcur} {bs_rep['instagram_daily_cap']:.2f}/day")
            bm3.metric("Est. Monthly Search Clicks", f"~{bs_rep['estimated_monthly_google_clicks']:,}")
            bm4.metric("Est. Monthly IG Reach", f"~{bs_rep['estimated_monthly_ig_reach']:,}")
            for w_bs in bs_rep["guardrail_warnings"]:
                st.warning(w_bs)
            st.download_button(
                "Download Guardrail Budget Plan CSV",
                data=bs_rep["budget_plan_csv"],
                file_name=f"{safe_export_slug(bs_biz)}-budget-split-plan.csv",
                mime="text/csv",
                key="dl_budget_split_csv",
            )

        st.divider()
        st.write("**E. 12-Point Pre-Launch Safety Audit & Readiness Certificate**")
        pf_cols = st.columns(2)
        pf_checks: dict[str, bool] = {}
        for idx_pf, spec_pf in enumerate(PREFLIGHT_CHECK_SPECS):
            col_pf = pf_cols[idx_pf % 2]
            default_val = spec_pf["key"] not in ("blocking_negatives_loaded", "utm_valuetrack_configured", "weekly_digest_ready")
            pf_checks[spec_pf["key"]] = col_pf.checkbox(
                f"[{spec_pf['channel']}] {spec_pf['label']}",
                value=default_val,
                key=f"pf_chk_{spec_pf['key']}",
            )
        if st.button("Generate Pre-Launch Safety Certificate", key="run_preflight_audit_btn"):
            st.session_state["preflight_report"] = audit_campaign_preflight(
                business_name=st.session_state.get("biz_name", "Client Account") or "Client Account",
                agency_name=_ws_map.get(active_workspace_id, {}).get("name", "StrataMark AI"),
                currency=st.session_state.get("biz_currency", "USD"),
                monthly_budget_cap=float(st.session_state.get("biz_budget", 2000) or 2000),
                checks=pf_checks,
                workspace_id=active_workspace_id,
            )
        pf_rep = st.session_state.get("preflight_report")
        if pf_rep:
            pm1, pm2, pm3 = st.columns(3)
            pm1.metric("Readiness Score", f"{pf_rep['readiness_score']} / 100", f"Grade {pf_rep['grade']}")
            pm2.metric("Launch Verdict", pf_rep["verdict"].replace("_", " "))
            pm3.metric("Critical Blockers", str(len(pf_rep["critical_blockers"])))
            for blk in pf_rep["critical_blockers"]:
                st.error(blk)
            st.download_button(
                "Download Pre-Launch Safety Certificate (HTML / Save as PDF)",
                data=pf_rep["certificate_html"],
                file_name=f"{safe_export_slug(pf_rep['business_name'])}-preflight-certificate.html",
                mime="text/html",
                key="dl_preflight_cert_html",
            )

        st.divider()
        st.write("**F. Competitor Offer & Google Ads Angle Matrix**")
        cm1, cm2, cm3 = st.columns(3)
        cm_brand = cm1.text_input("Your Brand", value=st.session_state.get("biz_name", "StrataMark AI") or "StrataMark AI", key="cm_brand_in")
        cm_price = cm2.number_input("Your Monthly Price", min_value=0.0, value=24.0, step=10.0, key="cm_price_in")
        cm_usp = cm3.text_input("Your Core USP", value="Hard spend caps & PAUSED launch", key="cm_usp_in")
        cm_offer = st.text_input("Your Offer Summary", value="7-agent Google Ads & Instagram SaaS", key="cm_offer_in")
        cc1, cc2, cc3 = st.columns(3)
        cm_c1_name = cc1.text_input("Competitor 1", value="Traditional PPC Agency", key="cm_c1_name_in")
        cm_c1_price = cc2.number_input("Comp 1 Price / Mo", min_value=0.0, value=2000.0, step=100.0, key="cm_c1_price_in")
        cm_c1_weak = cc3.text_input("Comp 1 Weakness", value="Long retainers & slow reporting", key="cm_c1_weak_in")
        cc4, cc5, cc6 = st.columns(3)
        cm_c2_name = cc4.text_input("Competitor 2 (Optional)", value="Generic AI Wrapper", key="cm_c2_name_in")
        cm_c2_price = cc5.number_input("Comp 2 Price / Mo", min_value=0.0, value=99.0, step=10.0, key="cm_c2_price_in")
        cm_c2_weak = cc6.text_input("Comp 2 Weakness", value="Zero hard budget guardrails", key="cm_c2_weak_in")
        if st.button("Generate Competitor Positioning Matrix", key="run_comp_matrix_btn"):
            try:
                st.session_state["comp_matrix_report"] = analyze_competitor_positioning(
                    brand_name=cm_brand,
                    your_offer=cm_offer,
                    your_price_monthly=float(cm_price),
                    your_usp=cm_usp,
                    competitor_1_name=cm_c1_name,
                    competitor_1_price=float(cm_c1_price),
                    competitor_1_weakness=cm_c1_weak,
                    competitor_2_name=cm_c2_name,
                    competitor_2_price=float(cm_c2_price),
                    competitor_2_weakness=cm_c2_weak,
                    currency=st.session_state.get("biz_currency", "USD"),
                    workspace_id=active_workspace_id,
                )
            except ValueError as exc:
                st.error(str(exc))
        cm_rep = st.session_state.get("comp_matrix_report")
        if cm_rep:
            cmm1, cmm2, cmm3 = st.columns(3)
            cmm1.metric("Differentiation Score", f"{cm_rep['differentiation_score']} / 100", f"Grade {cm_rep['grade']}")
            cmm2.metric("Price Advantage", f"{cm_rep['price_advantage_pct']:.1f}%")
            cmm3.metric("Annual Buyer Savings", f"{cm_rep['currency']} {cm_rep['annual_price_advantage']:,.0f}")
            st.write("**Policy-Safe RSA Headline Angles (<=30 chars):** " + " | ".join(cm_rep["rsa_headline_angles"]))
            st.download_button(
                "Download Competitive Positioning Brief (HTML / Save as PDF)",
                data=cm_rep["positioning_brief_html"],
                file_name=f"{safe_export_slug(cm_rep['brand_name'])}-positioning-brief.html",
                mime="text/html",
                key="dl_comp_matrix_html",
            )

st.divider()
st.subheader("Performance Monitor & AI Optimization (Read-Only)")
st.markdown(
    "Summarizes live **Google Ads** and **Instagram** metrics loaded above and generates prioritized growth recommendations. "
    "Strictly read-only — **no budgets, campaigns, or Instagram posts are changed automatically**."
)
live_snapshot = compute_performance_snapshot(loaded, ig_overview)
gads_kpi = live_snapshot["google_ads"]
ig_kpi = live_snapshot["instagram"]

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Google Ads Campaigns", f"{gads_kpi['total_campaigns']} ({gads_kpi['enabled_campaigns']} active)")
k2.metric("30d Impressions", f"{gads_kpi['impressions_30d']:,}")
k3.metric("30d CTR", f"{gads_kpi['ctr_percent']:.2f}%")
k4.metric("30d Avg CPC", f"{gads_kpi['avg_cpc_30d']:,.2f}")
k5.metric("Instagram Followers", f"{ig_kpi['followers']:,}" if ig_kpi["loaded"] else "Not loaded")
k6.metric("IG Avg Engagement / Post", f"{ig_kpi['avg_engagement_per_post']:.1f}" if ig_kpi["loaded"] else "Not loaded")

if gads_kpi.get("underperforming_campaigns"):
    st.warning(
        "Underperforming Google Ads Campaigns Detected (Review Before Adjusting):\n"
        + "\n".join(f"- {item}" for item in gads_kpi["underperforming_campaigns"])
    )

if st.button("Generate AI Performance Audit & Recommendations"):
    if not gads_kpi["loaded"] and not ig_kpi["loaded"]:
        st.warning("Refresh either Live Google Ads Campaigns or Instagram Profile & Posts above first so the audit has real data.")
    else:
        with st.spinner("Performance Analytics Agent is reviewing your live metrics..."):
            try:
                audit_business = st.session_state.get("last_business") or {
                    "name": name.strip() or "Business",
                    "product": product.strip(),
                    "audience": audience.strip(),
                    "goal": goal,
                    "currency": currency,
                }
                st.session_state["analytics_report"] = run_analytics_agent(
                    business=audit_business,
                    live_campaigns=loaded,
                    instagram_overview=ig_overview,
                    workspace_id=active_workspace_id,
                )
            except Exception as e:
                st.error(f"Performance audit failed: {e}")

analytics_report = st.session_state.get("analytics_report")
if analytics_report:
    analysis = analytics_report["analysis"]
    a1, a2 = st.columns([1, 3])
    a1.metric("Marketing Health Score", f"{analysis['health_score']} / 100")
    a2.info(analysis["executive_summary"])
    if analysis["top_wins"]:
        st.write("**Top Wins Observed**")
        for win in analysis["top_wins"]:
            st.write(f"- {win}")
    if analysis["priority_recommendations"]:
        st.write("**Prioritized Optimization Recommendations (Human Approval Required for Execution)**")
        st.dataframe(analysis["priority_recommendations"], width="stretch")
    if analysis["next_7_day_checklist"]:
        st.write("**Next 7-Day Action Checklist**")
        for idx, item in enumerate(analysis["next_7_day_checklist"], 1):
            st.write(f"{idx}. {item}")

with st.expander("Controlled Optimization Actions (Human-Approved Only)"):
    st.caption(
        "Only spend-protecting actions are permitted here (pausing a campaign or adding blocking negative keywords). "
        "Budgets can never be increased automatically."
    )
    if not loaded:
        st.info("Click 'Refresh Live Campaigns from Google Ads' above to select a campaign for optimization.")
    else:
        camp_options = {
            f"{row.get('Campaign Name', 'Unnamed')} (ID: {row.get('Campaign ID', '')} · {row.get('Status', '')})": row
            for row in loaded
            if str(row.get("Campaign ID", "")).strip().isdigit()
        }
        if not camp_options:
            st.info("No numeric campaign IDs available in the loaded sample.")
        else:
            selected_label = st.selectbox("Select Campaign", list(camp_options), key="opt_selected_campaign")
            selected_row = camp_options[selected_label]
            opt_camp_id = str(selected_row.get("Campaign ID", "")).strip()
            opt_camp_name = str(selected_row.get("Campaign Name", "")).strip()

            oc1, oc2 = st.columns(2)
            with oc1:
                st.write("**Action 1: Pause Campaign**")
                confirm_pause = st.checkbox(
                    f"I approve pausing campaign {opt_camp_id} ({opt_camp_name}).",
                    value=False,
                    key="opt_confirm_pause",
                )
                if st.button(
                    "Approve & Pause Campaign",
                    disabled=emergency_stop or not confirm_pause or not is_admin_session,
                    key="opt_pause_btn",
                ):
                    try:
                        res = execute_approved_pause_campaign(
                            customer_id=customer_id,
                            login_customer_id=login_customer_id,
                            campaign_id=opt_camp_id,
                            campaign_name=opt_camp_name,
                            human_approved=confirm_pause,
                            emergency_stop=emergency_stop,
                        )
                        if res["success"]:
                            st.success(res["message"])
                        else:
                            st.error(res["message"])
                    except Exception as e:
                        st.error(f"Google Ads API Error: {e}")

            with oc2:
                st.write("**Action 2: Add Blocking Negative Keywords**")
                neg_input = st.text_area(
                    "Negative keywords (one per line or comma-separated)",
                    height=90,
                    placeholder="free jobs\ninternship\ntutorial",
                    key="opt_neg_input",
                )
                confirm_neg = st.checkbox(
                    f"I approve adding these negative keywords to campaign {opt_camp_id}.",
                    value=False,
                    key="opt_confirm_neg",
                )
                if st.button(
                    "Approve & Add Negative Keywords",
                    disabled=emergency_stop or not confirm_neg or not is_admin_session,
                    key="opt_neg_btn",
                ):
                    raw_terms = [
                        part.strip()
                        for line in neg_input.splitlines()
                        for part in line.split(",")
                        if part.strip()
                    ]
                    try:
                        res = execute_approved_negative_keywords(
                            customer_id=customer_id,
                            login_customer_id=login_customer_id,
                            campaign_id=opt_camp_id,
                            negative_keywords=raw_terms,
                            campaign_name=opt_camp_name,
                            human_approved=confirm_neg,
                            emergency_stop=emergency_stop,
                        )
                        if res["success"]:
                            st.success(res["message"])
                        else:
                            st.error(res["message"])
                    except Exception as e:
                        st.error(f"Google Ads API Error: {e}")

with st.expander(f"Content Calendar & Approval Queue ({_storage_short})"):
    if st.checkbox("Load Content Calendar & Approval Queue", value=False, key=f"load_cal_{active_workspace_id}"):
        db_path = get_default_db_path()
        if is_admin_session and st.button("+ Load Recommended 7-Day Schedule (DRAFT)", key="seed_calm_schedule_btn"):
            added = seed_calm_instagram_schedule(
                business_name=name.strip() or "StrataMark AI",
                workspace_id=active_workspace_id,
                db_path=db_path,
            )
            if added:
                st.success(f"Added {len(added)} calm 48h-spaced Instagram drafts (Dec 8 – Dec 12) as DRAFT.")
            else:
                st.info("Your recommended 7-day Instagram schedule is already loaded in this workspace.")
        cal_items = list_content_calendar(limit=20, workspace_id=active_workspace_id, db_path=db_path)
        if cal_items:
            st.dataframe(cal_items, width="stretch")
            draft_ids = [item["ID"] for item in cal_items if item["Status"] == "DRAFT"]
            if draft_ids:
                c_sel, c_btn1, c_btn2 = st.columns([2, 1, 1])
                chosen_cal_id = c_sel.selectbox("Review Draft ID", draft_ids, key="cal_review_id")
                if c_btn1.button("Mark Approved", key="cal_approve_btn"):
                    update_calendar_item_status(chosen_cal_id, "APPROVED", db_path=db_path)
                    log_activity("CONTENT_CALENDAR_APPROVED", {"calendar_id": chosen_cal_id}, status="APPROVED")
                    st.success(f"Draft #{chosen_cal_id} marked APPROVED (ready for manual publish in Tab 5).")
                if c_btn2.button("Skip Draft", key="cal_skip_btn"):
                    update_calendar_item_status(chosen_cal_id, "SKIPPED", db_path=db_path)
                    st.info(f"Draft #{chosen_cal_id} marked SKIPPED.")
        else:
            st.caption("No scheduled drafts yet. Run a workflow and click 'Save Drafts to 7-Day Content Calendar' in Tab 3, or load the recommended schedule above.")

with st.expander(f"Reusable Workspace Negative Keyword Library ({_storage_short})"):
    if st.checkbox("Load Workspace Negative Keyword Library", value=False, key=f"load_neg_lib_{active_workspace_id}"):
        st.caption(
            "Save reusable Google Ads negative keyword blocklists strictly scoped to this workspace. "
            "Export a formula-safe Google Ads Editor CSV anytime so wasted search clicks stay blocked across every launch."
        )
        neg_db = get_default_db_path()
        neg_ws_label = _ws_map.get(active_workspace_id, {}).get("name", active_workspace_id)
        pk_col1, pk_col2 = st.columns([2, 1])
        chosen_pack = pk_col1.selectbox(
            "1-Click Starter Blocklist Pack",
            list(NEGATIVE_KEYWORD_PACKS.keys()),
            key="neg_lib_pack_sel",
        )
        if pk_col2.button("+ Load Starter Pack", key="neg_lib_pack_btn"):
            res_pack = add_workspace_negative_keywords(
                workspace_id=active_workspace_id,
                keywords=NEGATIVE_KEYWORD_PACKS[chosen_pack],
                match_type="PHRASE",
                category=chosen_pack,
                db_path=neg_db,
            )
            st.success(f"Added {res_pack['added_count']} blocking terms ({res_pack['skipped_duplicates']} duplicates skipped).")

        nl_col1, nl_col2, nl_col3 = st.columns([3, 1, 1])
        custom_neg_raw = nl_col1.text_area(
            "Add Custom Negative Keywords (one per line or comma-separated)",
            placeholder="free\njobs\nsalary\ncompetitor name",
            height=88,
            key="neg_lib_custom_raw",
        )
        custom_neg_match = nl_col2.selectbox("Match Type", ["PHRASE", "EXACT", "BROAD"], key="neg_lib_match")
        custom_neg_cat = nl_col3.text_input("Category", value="Custom Blocklist", key="neg_lib_cat")
        if st.button("Save to Workspace Negative Library", type="primary", key="neg_lib_save_btn"):
            try:
                res_add = add_workspace_negative_keywords(
                    workspace_id=active_workspace_id,
                    keywords=custom_neg_raw,
                    match_type=custom_neg_match,
                    category=custom_neg_cat,
                    db_path=neg_db,
                )
                st.success(f"Saved {res_add['added_count']} negative keyword(s). Workspace library now has {res_add['total_count']} terms.")
            except ValueError as err:
                st.warning(str(err))

        saved_negs = list_workspace_negative_keywords(active_workspace_id, db_path=neg_db)
        if saved_negs:
            st.dataframe(saved_negs, width="stretch")
            nl_act1, nl_act2, nl_act3 = st.columns([2, 1, 2])
            rm_choices = {f"#{it['id']} · {it['keyword']} ({it['match_type']})": it["id"] for it in saved_negs}
            rm_lbl = nl_act1.selectbox("Remove Saved Term", list(rm_choices.keys()), key="neg_lib_rm_sel")
            if nl_act2.button("Delete Term", key="neg_lib_rm_btn"):
                if delete_workspace_negative_keyword(active_workspace_id, rm_choices[rm_lbl], db_path=neg_db):
                    st.success("Removed term from workspace negative library.")
            nl_act3.download_button(
                "Download Google Ads Editor Negative Library CSV",
                data=build_workspace_negative_library_csv(f"{neg_ws_label} - Negative Library", saved_negs),
                file_name=f"{safe_export_slug(neg_ws_label)}-negative-library.csv",
                mime="text/csv",
                key="dl_ws_neg_lib_csv",
            )
        else:
            st.caption("No saved negative keywords in this workspace yet. Load a 1-click starter pack or paste custom terms above.")

with st.expander(f"Workspace Spend-Threshold & KPI Alert Rules ({_storage_short})"):
    if st.checkbox("Load Spend-Threshold & KPI Alert Rules", value=False, key=f"load_alert_rules_{active_workspace_id}"):
        st.caption(
            "Configure hard warning & critical budget alert thresholds, minimum CTR / Health Score floors, and "
            "Emergency Stop triggers strictly scoped to this workspace."
        )
        alert_db = get_default_db_path()
        try:
            cur_rules = get_workspace_alert_rules(active_workspace_id, db_path=alert_db)
            ar1, ar2, ar3 = st.columns(3)
            warn_in = ar1.number_input(
                "Spend Warning (% of Hard Cap)",
                min_value=10.0,
                max_value=95.0,
                value=float(cur_rules["budget_warn_pct"]),
                step=5.0,
                key="alert_warn_pct_in",
            )
            crit_in = ar2.number_input(
                "Spend Critical (% of Hard Cap)",
                min_value=15.0,
                max_value=100.0,
                value=float(cur_rules["budget_critical_pct"]),
                step=5.0,
                key="alert_crit_pct_in",
            )
            ctr_in = ar3.number_input(
                "Min Google Ads CTR (%)",
                min_value=0.0,
                max_value=50.0,
                value=float(cur_rules["min_ctr_pct"]),
                step=0.25,
                key="alert_min_ctr_in",
            )
            ar4, ar5, ar6 = st.columns(3)
            hlth_in = ar4.number_input(
                "Min Health Score (0-100)",
                min_value=0,
                max_value=100,
                value=int(cur_rules["min_health_score"]),
                step=5,
                key="alert_min_health_in",
            )
            cpa_in = ar5.number_input(
                f"Max CPA Ceiling ({cur_rules['currency']}, 0 = off)",
                min_value=0.0,
                value=float(cur_rules["max_cpa"]),
                step=5.0,
                key="alert_max_cpa_in",
            )
            freeze_in = ar6.checkbox(
                "Recommend Emergency Stop on CRITICAL",
                value=bool(cur_rules["auto_freeze_on_critical"]),
                key="alert_freeze_in",
            )
            if st.button("Save Workspace Alert Rules", type="primary", key="save_alert_rules_btn"):
                try:
                    saved_r = update_workspace_alert_rules(
                        workspace_id=active_workspace_id,
                        budget_warn_pct=warn_in,
                        budget_critical_pct=crit_in,
                        min_ctr_pct=ctr_in,
                        min_health_score=int(hlth_in),
                        max_cpa=cpa_in,
                        auto_freeze_on_critical=freeze_in,
                        db_path=alert_db,
                    )
                    st.success(
                        f"Saved alert rules: Warn at {saved_r['budget_warn_pct']:.0f}%, Critical at {saved_r['budget_critical_pct']:.0f}%, Min CTR {saved_r['min_ctr_pct']:.2f}%."
                    )
                except ValueError as err:
                    st.error(str(err))

            st.divider()
            st.write("**Run Instant Guardrail Alert Check**")
            ev1, ev2, ev3 = st.columns(3)
            test_spend = ev1.number_input(
                f"Current Month Spend ({cur_rules['currency']})",
                min_value=0.0,
                value=round(float(cur_rules["max_monthly_budget"]) * 0.80, 2),
                step=100.0,
                key="alert_eval_spend_in",
            )
            test_ctr = ev2.number_input("Current CTR (%)", min_value=0.0, max_value=100.0, value=1.8, step=0.1, key="alert_eval_ctr_in")
            test_health = ev3.number_input("Current Health Score", min_value=0, max_value=100, value=78, step=1, key="alert_eval_health_in")
            if st.button("Evaluate Alert Rules Now", key="run_alert_eval_btn"):
                ev_res = evaluate_workspace_alert_rules(
                    workspace_id=active_workspace_id,
                    current_spend=test_spend,
                    ctr_percent=test_ctr,
                    health_score=int(test_health),
                    db_path=alert_db,
                )
                if ev_res["overall_status"] == "CRITICAL":
                    st.error(
                        f"CRITICAL ({ev_res['spend_utilization_pct']}% cap used) — Emergency Stop Recommended: {ev_res['recommend_emergency_stop']}"
                    )
                elif ev_res["overall_status"] == "WARNING":
                    st.warning(f"WARNING ({ev_res['spend_utilization_pct']}% cap used) — {ev_res['triggered_count']} alert(s) triggered.")
                else:
                    st.success(f"ALL CLEAR ({ev_res['spend_utilization_pct']}% cap used) — 0 guardrail alerts triggered.")
                if ev_res["alerts"]:
                    st.dataframe(ev_res["alerts"], width="stretch")
        except Exception as exc:
            st.caption(f"Alert rules unavailable: {exc}")

with st.expander(f"Outbound Alert Webhooks Studio ({_storage_short})"):
    if st.checkbox("Load Outbound Alert Webhooks Studio", value=False, key=f"load_webhooks_{active_workspace_id}"):
        st.caption(
            "Route workspace guardrail alerts (CRITICAL spend breaches, campaign sign-offs, cap changes) to Slack, Discord, "
            "Zapier, or any HTTPS endpoint with SSRF protection and Fernet-encrypted HMAC-SHA256 signing."
        )
        wh_db = get_default_db_path()
        try:
            cur_wh = get_workspace_webhook_config(active_workspace_id, db_path=wh_db)
            wc1, wc2 = st.columns([3, 1])
            wh_url_in = wc1.text_input(
                "HTTPS Webhook Endpoint URL",
                value=cur_wh["endpoint_url"],
                placeholder="https://hooks.slack.com/services/T000/B000/XXXX",
                key="wh_url_in",
            )
            wh_chan_idx = (
                list(SUPPORTED_WEBHOOK_CHANNELS).index(cur_wh["channel_type"])
                if cur_wh["channel_type"] in SUPPORTED_WEBHOOK_CHANNELS
                else 0
            )
            wh_chan_in = wc2.selectbox(
                "Channel Format",
                list(SUPPORTED_WEBHOOK_CHANNELS),
                index=wh_chan_idx,
                key="wh_chan_in",
            )
            wh_events_in = st.multiselect(
                "Subscribed Guardrail Events",
                list(SUPPORTED_WEBHOOK_EVENTS),
                default=[e for e in cur_wh["events"] if e in SUPPORTED_WEBHOOK_EVENTS] or ["ALERT_CRITICAL_TRIGGERED"],
                key="wh_events_in",
            )
            wc3, wc4 = st.columns([2, 1])
            wh_secret_in = wc3.text_input(
                "HMAC Signing Secret (leave blank to keep/auto-generate)",
                value="",
                type="password",
                placeholder=cur_wh["signing_secret_masked"] or "Auto-generated whsec_... on save",
                key="wh_secret_in",
            )
            wh_enabled_in = wc4.checkbox("Webhook Enabled", value=bool(cur_wh["enabled"]) if cur_wh["configured"] else True, key="wh_enabled_in")
            wb1, wb2, wb3 = st.columns(3)
            if wb1.button("Save Outbound Webhook", type="primary", key="save_ws_webhook_btn"):
                try:
                    saved_wh = update_workspace_webhook_config(
                        workspace_id=active_workspace_id,
                        endpoint_url=wh_url_in,
                        channel_type=wh_chan_in,
                        events=wh_events_in,
                        signing_secret=wh_secret_in or None,
                        enabled=wh_enabled_in,
                        db_path=wh_db,
                    )
                    st.success(
                        f"Saved {saved_wh['channel_type']} webhook ({len(saved_wh['events'])} events · Secret {saved_wh['signing_secret_masked']})."
                    )
                except ValueError as err:
                    st.error(str(err))
            if wb2.button("Preview Signed HMAC Test Payload", key="test_ws_webhook_btn"):
                try:
                    preview_wh = build_signed_webhook_preview(
                        workspace_id=active_workspace_id,
                        event_type=wh_events_in[0] if wh_events_in else "ALERT_CRITICAL_TRIGGERED",
                        db_path=wh_db,
                    )
                    st.success(
                        f"Dry-run HMAC-SHA256 preview signed for {preview_wh['channel_type']} ({preview_wh['event_type']})."
                    )
                    st.json(
                        {
                            "endpoint_url": preview_wh["endpoint_url"],
                            "headers": preview_wh["headers"],
                            "payload": preview_wh["payload"],
                        }
                    )
                except ValueError as err:
                    st.warning(str(err))
            if wb3.button("Remove Webhook", key="del_ws_webhook_btn"):
                if delete_workspace_webhook_config(active_workspace_id, db_path=wh_db):
                    st.info("Removed outbound alert webhook from this workspace.")
                else:
                    st.caption("No outbound webhook was configured for this workspace.")
            if cur_wh["configured"]:
                st.caption(
                    f"Active target: `{cur_wh['channel_type']}` · Signing Secret: `{cur_wh['signing_secret_masked']}` · "
                    f"Header: `{cur_wh['signature_header']}` (`{cur_wh['signature_algorithm']}`)"
                )
            wh_deliveries = list_workspace_webhook_deliveries(active_workspace_id, limit=25, db_path=wh_db)
            if wh_deliveries:
                wh_ws_label = _ws_map.get(active_workspace_id, {}).get("name", active_workspace_id)
                st.caption(f"Recorded Webhook Delivery & Signed Preview Receipts: {len(wh_deliveries)}")
                if st.checkbox("Show Webhook Delivery Audit Table", value=False, key="show_wh_deliveries_tbl"):
                    st.dataframe(wh_deliveries, width="stretch")
                st.download_button(
                    "Download Webhook Delivery Audit CSV",
                    data=build_webhook_deliveries_csv(wh_ws_label, wh_deliveries),
                    file_name=f"{safe_export_slug(wh_ws_label)}-webhook-deliveries.csv",
                    mime="text/csv",
                    key="dl_ws_webhook_deliveries_csv",
                )
        except Exception as exc:
            st.caption(f"Outbound webhooks unavailable: {exc}")

with st.expander(f"Workspace Scoped API Keys Studio ({_storage_short})"):
    if st.checkbox("Load Scoped Workspace API Keys Studio", value=False, key=f"load_api_keys_{active_workspace_id}"):
        st.caption(
            "Issue client-isolated API tokens (`READ_ONLY`, `READ_WRITE`, or `ADMIN`). Only the SHA-256 hash is stored; "
            "raw keys display once on creation and can be revoked instantly."
        )
        ak_db = get_default_db_path()
        try:
            ak1, ak2 = st.columns([2, 1])
            ak_label = ak1.text_input("Key Label", placeholder="Client Reporting Script / Zapier", key="ws_ak_label_in")
            ak_scope = ak2.selectbox("Scope", list(SUPPORTED_API_KEY_SCOPES), index=0, key="ws_ak_scope_in")
            if st.button("Issue Scoped Workspace API Key", type="primary", key="ws_ak_create_btn"):
                try:
                    minted_ak = create_workspace_api_key(
                        workspace_id=active_workspace_id,
                        label=ak_label,
                        scope=ak_scope,
                        db_path=ak_db,
                    )
                    st.success(f"Issued `{minted_ak['scope']}` API key '{minted_ak['label']}'. Copy it now — it will never be shown again:")
                    st.code(minted_ak["api_key"], language="text")
                except ValueError as err:
                    st.error(str(err))

            active_aks = list_workspace_api_keys(active_workspace_id, include_revoked=False, db_path=ak_db)
            st.caption(f"Active Scoped API Keys in Workspace: {len(active_aks)}")
            if active_aks:
                if st.checkbox("Show Issued API Keys Table", value=False, key="show_ws_apikeys_tbl"):
                    st.dataframe(active_aks, width="stretch")
                rk1, rk2 = st.columns([3, 1])
                rk_map = {f"#{k['id']} · {k['label']} ({k['scope']} · {k['masked_key']})": k["id"] for k in active_aks}
                rk_pick = rk1.selectbox("Revoke Active Key", list(rk_map.keys()), key="ws_ak_revoke_sel")
                if rk2.button("Revoke Key", key="ws_ak_revoke_btn"):
                    if revoke_workspace_api_key(active_workspace_id, rk_map[rk_pick], db_path=ak_db):
                        st.warning("Revoked API key immediately.")
        except Exception as exc:
            st.caption(f"Scoped API keys unavailable: {exc}")

with st.expander(f"Human Campaign Sign-Off & Approval Ledger ({_storage_short})"):
    if st.checkbox("Load Human Campaign Sign-Off Ledger", value=False, key=f"load_signoffs_{active_workspace_id}"):
        st.caption(
            "Record immutable human sign-off receipts (OWNER/EDITOR only) before toggling PAUSED Google Ads campaigns "
            "or DRAFT Instagram schedules live. Included automatically in your workspace Compliance Audit Trail."
        )
        so_db = get_default_db_path()
        so_ws_label = _ws_map.get(active_workspace_id, {}).get("name", active_workspace_id)
        so_c1, so_c2, so_c3 = st.columns([2, 1, 1])
        so_camp = so_c1.text_input("Campaign / Schedule Name", value=f"{so_ws_label} - High-Intent Search", key="so_camp_in")
        so_chan = so_c2.selectbox("Channel", ["Google Ads", "Instagram", "Cross-Channel"], key="so_chan_in")
        so_pf = so_c3.number_input("Pre-Flight Score", min_value=0, max_value=100, value=95, step=1, key="so_pf_in")
        so_c4, so_c5, so_c6 = st.columns([2, 1, 2])
        so_appr = so_c4.text_input("Approver Full Name", value="Workspace Owner", key="so_appr_in")
        so_role = so_c5.selectbox("Approver Role", ["OWNER", "EDITOR"], key="so_role_in")
        so_notes = so_c6.text_input("Sign-Off Notes", placeholder="Verified daily cap & negative keywords", key="so_notes_in")
        if st.button("Record Human Launch Sign-Off", type="primary", key="so_record_btn"):
            try:
                rec = record_campaign_signoff(
                    workspace_id=active_workspace_id,
                    campaign_name=so_camp,
                    approver_name=so_appr,
                    channel=so_chan,
                    approver_role=so_role,
                    preflight_score=int(so_pf),
                    notes=so_notes,
                    db_path=so_db,
                )
                st.success(
                    f"Recorded Sign-Off #{rec['id']} for '{rec['campaign_name']}' ({rec['launch_status']} default · approved by {rec['approver_name']})."
                )
            except (ValueError, PermissionError) as err:
                st.error(str(err))

        saved_so = list_campaign_signoffs(active_workspace_id, limit=25, db_path=so_db)
        if saved_so:
            st.dataframe(saved_so, width="stretch")
            st.download_button(
                "Download Campaign Sign-Off Ledger CSV",
                data=build_campaign_signoffs_csv(so_ws_label, saved_so),
                file_name=f"{safe_export_slug(so_ws_label)}-campaign-signoffs.csv",
                mime="text/csv",
                key="dl_ws_signoffs_csv",
            )
        else:
            st.caption("No human launch sign-offs recorded yet for this workspace.")

with st.expander(f"Saved Campaign Strategy Templates ({_storage_short})"):
    if st.checkbox("Load Saved Campaign Strategy Templates", value=False, key=f"load_templates_{active_workspace_id}"):
        st.caption(
            "Save reusable vertical strategy presets (channel split %, positioning, offer, default negative pack) strictly "
            "scoped to this workspace so recurring launches take 5 seconds."
        )
        tpl_db = get_default_db_path()
        tc1, tc2, tc3 = st.columns([2, 1, 1])
        tpl_name = tc1.text_input("Template Name", placeholder="Local Dental High-Intent Launch", key="tpl_name_in")
        tpl_vert = tc2.selectbox("Vertical", ["Local Services", "B2B SaaS", "E-Commerce", "Agency", "General"], key="tpl_vert_in")
        tpl_share = tc3.slider("Google Ads Share (%)", min_value=10, max_value=90, value=65, step=5, key="tpl_share_in")
        tc4, tc5 = st.columns(2)
        tpl_pos = tc4.text_input("Positioning Angle", placeholder="Zero-wait local specialist with transparent pricing", key="tpl_pos_in")
        tpl_offer = tc5.text_input("Core Offer / Hook", placeholder="Free 15-min consultation + transparent quote", key="tpl_offer_in")
        tpl_pack = st.selectbox("Default Negative Keyword Pack", list(NEGATIVE_KEYWORD_PACKS.keys()), key="tpl_pack_in")
        if st.button("Save Strategy Template", type="primary", key="tpl_save_btn"):
            try:
                saved_tpl = save_workspace_strategy_template(
                    workspace_id=active_workspace_id,
                    name=tpl_name,
                    vertical=tpl_vert,
                    google_ads_share=int(tpl_share),
                    positioning=tpl_pos,
                    offer=tpl_offer,
                    default_negative_pack=tpl_pack,
                    db_path=tpl_db,
                )
                st.success(
                    f"Saved template '{saved_tpl['name']}' ({saved_tpl['google_ads_share']}% Ads / {saved_tpl['instagram_share']}% IG)."
                )
            except ValueError as err:
                st.warning(str(err))

        saved_tpls = list_workspace_strategy_templates(active_workspace_id, db_path=tpl_db)
        if saved_tpls:
            st.dataframe(saved_tpls, width="stretch")
            td1, td2 = st.columns([3, 1])
            td_map = {f"#{t['id']} · {t['name']} ({t['vertical']})": t["id"] for t in saved_tpls}
            td_pick = td1.selectbox("Remove Strategy Template", list(td_map.keys()), key="tpl_del_sel")
            if td2.button("Delete Template", key="tpl_del_btn"):
                if delete_workspace_strategy_template(active_workspace_id, td_map[td_pick], db_path=tpl_db):
                    st.success("Deleted strategy template from workspace.")
        else:
            st.caption("No saved strategy templates in this workspace yet.")

with st.expander(f"Weekly Executive Digest Scheduler ({_storage_short})"):
    if st.checkbox("Load Weekly Executive Digest Scheduler", value=False, key=f"load_digest_sched_{active_workspace_id}"):
        st.caption(
            "Configure recurring Monday/weekly guardrail & KPI executive digest preferences per client workspace "
            "and preview the exact boardroom HTML packet on demand."
        )
        ds_db = get_default_db_path()
        try:
            cur_ds = get_workspace_digest_schedule(active_workspace_id, db_path=ds_db)
            dc1, dc2, dc3 = st.columns([1, 1, 1])
            ds_enabled = dc1.checkbox("Enable Weekly Digest", value=bool(cur_ds["enabled"]), key="ds_enabled_in")
            ds_day_idx = (
                list(SUPPORTED_DIGEST_DAYS).index(cur_ds["day_of_week"])
                if cur_ds["day_of_week"] in SUPPORTED_DIGEST_DAYS
                else 0
            )
            ds_day = dc2.selectbox("Delivery Day", list(SUPPORTED_DIGEST_DAYS), index=ds_day_idx, key="ds_day_in")
            ds_hour = dc3.number_input("Send Hour (UTC 0–23)", min_value=0, max_value=23, value=int(cur_ds["send_hour_utc"]), step=1, key="ds_hour_in")
            ds_recips = st.text_input(
                "Recipient Emails (comma-separated, up to 10)",
                value=", ".join(cur_ds["recipients"]),
                placeholder="founder@company.com, cmo@client.com",
                key="ds_recips_in",
            )
            di1, di2, di3, di4 = st.columns(4)
            ds_leaks = di1.checkbox("Spend Leaks", value=bool(cur_ds["include_spend_leaks"]), key="ds_leaks_in")
            ds_caps = di2.checkbox("Cap History", value=bool(cur_ds["include_cap_history"]), key="ds_caps_in")
            ds_so = di3.checkbox("Sign-Offs", value=bool(cur_ds["include_signoffs"]), key="ds_so_in")
            ds_wh = di4.checkbox("Webhook Audit", value=bool(cur_ds["include_webhook_status"]), key="ds_wh_in")
            db1, db2 = st.columns(2)
            if db1.button("Save Weekly Digest Schedule", type="primary", key="save_ws_digest_sched_btn"):
                try:
                    saved_ds = update_workspace_digest_schedule(
                        workspace_id=active_workspace_id,
                        enabled=ds_enabled,
                        day_of_week=ds_day,
                        send_hour_utc=int(ds_hour),
                        recipients=ds_recips,
                        include_spend_leaks=ds_leaks,
                        include_cap_history=ds_caps,
                        include_signoffs=ds_so,
                        include_webhook_status=ds_wh,
                        db_path=ds_db,
                    )
                    st.success(
                        f"Saved schedule: {saved_ds['day_of_week']} at {saved_ds['send_hour_utc']:02d}:00 UTC "
                        f"({len(saved_ds['recipients'])} recipient(s) · Next run: {saved_ds['next_scheduled_run_utc'][:16]}Z)."
                    )
                except ValueError as err:
                    st.error(str(err))
            if db2.button("Preview Scheduled Digest Packet", key="preview_ws_digest_sched_btn"):
                prev_ds = build_workspace_digest_schedule_preview(
                    workspace_id=active_workspace_id,
                    agency_name=st.session_state.get("biz_name", "StrataMark AI"),
                    db_path=ds_db,
                )
                st.success(
                    f"Prepared dry-run digest packet ({len(prev_ds['sections_included'])} guardrail sections · "
                    f"Next run {prev_ds['next_scheduled_run_utc'][:16]}Z)."
                )
                st.download_button(
                    "Download Scheduled Weekly Digest HTML",
                    data=prev_ds["html"],
                    file_name=prev_ds["filename"],
                    mime="text/html",
                    key="dl_ws_sched_digest_html",
                )
            st.caption(
                f"Next scheduled UTC window: `{cur_ds['next_scheduled_run_utc'][:16]}Z` · "
                f"Status: `{'ENABLED' if cur_ds['enabled'] else 'PAUSED'}`"
            )
        except Exception as exc:
            st.caption(f"Weekly digest scheduler unavailable: {exc}")

with st.expander(f"Saved History, KPI Trends & Strategy Comparison ({_storage_short})"):
    if st.checkbox("Load Saved History, KPI Trends & Weekly Executive Digest", value=False, key=f"load_saved_hist_{active_workspace_id}"):
        db_path = get_default_db_path()
        saved_runs = list_workflow_runs(limit=15, workspace_id=active_workspace_id, db_path=db_path)
        saved_snaps = list_performance_snapshots(limit=15, workspace_id=active_workspace_id, db_path=db_path)
        trend_points = get_kpi_trend_series(workspace_id=active_workspace_id, limit=20, db_path=db_path)
        digest_ws_label = _ws_map.get(active_workspace_id, {}).get("name", active_workspace_id)
        digest_cal = list_content_calendar(limit=50, workspace_id=active_workspace_id, db_path=db_path)
        digest_events = list_activity_events(limit=10, workspace_id=active_workspace_id, db_path=db_path)
        digest_leads_count = len(list_leads(limit=200, db_path=db_path)) if is_admin_session else 0
        weekly_digest_html = build_weekly_executive_digest_html(
            workspace_name=digest_ws_label,
            agency_name=st.session_state.get("biz_name", "StrataMark AI"),
            currency=st.session_state.get("biz_currency", "USD"),
            kpi_snapshot=saved_snaps[0] if saved_snaps else None,
            spend_leak_report=st.session_state.get("spend_leak_audit"),
            pacing_report=st.session_state.get("pacing_report"),
            ig_health_report=st.session_state.get("ig_health_report"),
            runs_count=len(saved_runs),
            drafts_count=len(digest_cal),
            leads_count=digest_leads_count,
            activity_events=digest_events,
        )
        st.download_button(
            "Download Weekly Client Executive Digest (HTML / Save as PDF)",
            data=weekly_digest_html,
            file_name=f"{safe_export_slug(digest_ws_label)}-weekly-executive-digest.html",
            mime="text/html",
            key="dl_weekly_exec_digest_html",
        )

        st.write("**KPI Trend Charts (Historical Performance)**")
        if len(trend_points) >= 2:
            tc1, tc2 = st.columns(2)
            with tc1:
                st.caption("Marketing Health Score & Google Ads CTR (%)")
                st.line_chart(
                    trend_points,
                    x="Snapshot",
                    y=["Health Score", "Google Ads CTR (%)"],
                )
            with tc2:
                st.caption("Instagram Followers & Avg Engagement")
                st.line_chart(
                    trend_points,
                    x="Snapshot",
                    y=["Instagram Followers", "IG Avg Engagement"],
                )
        else:
            st.caption("Save 2 or more Performance Audits above to unlock interactive KPI trend charts.")

        st.write("**Recent Workflow Runs**")
        if saved_runs:
            st.dataframe(saved_runs, width="stretch")
            if len(saved_runs) >= 2:
                st.write("**Side-by-Side Strategy Comparison**")
                run_labels = {
                    r["Run ID"]: f"Run #{r['Run ID']} · {r['Strategy']} ({r['Total Budget']})"
                    for r in saved_runs
                }
                run_ids = list(run_labels)
                sc1, sc2 = st.columns(2)
                run_a_id = sc1.selectbox(
                    "Baseline Run (A)",
                    run_ids,
                    index=min(1, len(run_ids) - 1),
                    format_func=lambda rid: run_labels[rid],
                    key="compare_run_a",
                )
                run_b_id = sc2.selectbox(
                    "Candidate Run (B)",
                    run_ids,
                    index=0,
                    format_func=lambda rid: run_labels[rid],
                    key="compare_run_b",
                )
                if run_a_id != run_b_id:
                    try:
                        diff = compare_workflow_runs(run_a_id, run_b_id, workspace_id=active_workspace_id, db_path=db_path)
                        ra, rb = diff["run_a"], diff["run_b"]
                        ccur = rb["currency"]
                        dm1, dm2, dm3 = st.columns(3)
                        dm1.metric("Monthly Budget", f"{ccur} {rb['monthly_budget']:,.0f}", f"{diff['monthly_budget_delta']:+,.0f}")
                        dm2.metric("Google Ads Budget", f"{ccur} {rb['google_ads_budget']:,.0f}", f"{diff['google_ads_budget_delta']:+,.0f}")
                        dm3.metric("Instagram Budget", f"{ccur} {rb['instagram_budget']:,.0f}", f"{diff['instagram_budget_delta']:+,.0f}")
                        st.write(f"- **Baseline (Run #{ra['id']}):** {ra['strategy_name']} — {ra['offer']}")
                        st.write(f"- **Candidate (Run #{rb['id']}):** {rb['strategy_name']} — {rb['offer']}")
                        if diff["added_keywords"]:
                            st.write("**Added Keywords in Run B:** " + ", ".join(diff["added_keywords"][:12]))
                        if diff["removed_keywords"]:
                            st.write("**Removed Keywords vs Run A:** " + ", ".join(diff["removed_keywords"][:12]))
                    except ValueError as err:
                        st.warning(str(err))
                else:
                    st.caption("Select two different runs above to view budget and keyword differences.")
        else:
            st.caption("No workflow runs saved yet. Run the multi-agent workflow above to save your first plan.")

        st.write("**Saved Performance Snapshots**")
        if saved_snaps:
            st.dataframe(saved_snaps, width="stretch")
        else:
            st.caption("No performance snapshots saved yet. Run a Performance Audit above to start tracking trends.")

with st.expander("Recent Activity Audit Log & Compliance Trail"):
    if st.checkbox("Load Compliance Audit Trail & Activity Log", value=False, key=f"load_audit_trail_{active_workspace_id}"):
        audit_ws_label = _ws_map.get(active_workspace_id, {}).get("name", active_workspace_id)
        try:
            _compliance_trail = get_workspace_compliance_audit_trail(
                active_workspace_id,
                limit=50,
                db_path=get_default_db_path(),
            )
            _ct_cols = st.columns(4)
            _ct_cols[0].metric(
                "Compliance Grade",
                f"{_compliance_trail['compliance_grade']} ({_compliance_trail['compliance_score']}/100)",
            )
            _ct_cols[1].metric(
                "Hard Caps",
                "ENFORCED" if _compliance_trail["guardrail_posture"]["within_monthly_cap"] else "REVIEW",
            )
            _ct_cols[2].metric(
                "Encrypted Channels",
                f"{_compliance_trail['vault_status']['connected_channels']} / 2",
            )
            _ct_cols[3].metric(
                "Workspace Team",
                f"{_compliance_trail['access_control']['total_members']} members",
            )
            _ct_dl1, _ct_dl2 = st.columns(2)
            _ct_dl1.download_button(
                "Download Compliance Audit Trail (JSON)",
                data=json.dumps(_compliance_trail, indent=2, ensure_ascii=False),
                file_name=f"{safe_export_slug(audit_ws_label)}-compliance-audit-trail.json",
                mime="application/json",
                key="dl_ws_compliance_trail_json",
            )
            _ct_dl2.download_button(
                "Download Compliance Audit Trail (CSV)",
                data=build_compliance_audit_trail_csv(_compliance_trail),
                file_name=f"{safe_export_slug(audit_ws_label)}-compliance-audit-trail.csv",
                mime="text/csv",
                key="dl_ws_compliance_trail_csv",
            )
            _cap_hist = list_workspace_cap_history(active_workspace_id, limit=25, db_path=get_default_db_path())
            if _cap_hist:
                st.write("**Immutable Hard Spend-Cap Change Ledger**")
                st.dataframe(_cap_hist, width="stretch")
                st.download_button(
                    "Download Spend-Cap Change History CSV",
                    data=build_cap_history_csv(audit_ws_label, _cap_hist),
                    file_name=f"{safe_export_slug(audit_ws_label)}-cap-history.csv",
                    mime="text/csv",
                    key="dl_ws_cap_history_csv",
                )
            st.divider()
        except Exception:
            pass
        ws_events = list_activity_events(limit=50, workspace_id=active_workspace_id, db_path=get_default_db_path())
        if not is_admin_session:
            st.caption("Showing isolated guardrail and activity logs for your workspace only.")
            if ws_events:
                ws_audit_csv = build_audit_log_csv(ws_events, workspace_name=audit_ws_label)
                st.download_button(
                    "Download Workspace Audit Log CSV",
                    data=ws_audit_csv,
                    file_name=f"{safe_export_slug(audit_ws_label)}-audit-log.csv",
                    mime="text/csv",
                    key="dl_ws_audit_csv_customer",
                )
                st.dataframe(
                    [
                        {
                            "Timestamp": ev["timestamp"],
                            "Action": ev["action"],
                            "Status": ev["status"],
                            "Details": json.dumps(ev["details"], ensure_ascii=False)[:180],
                        }
                        for ev in ws_events[:20]
                    ],
                    width="stretch",
                )
            else:
                st.caption("No workspace activity events logged yet. Run a workflow or spend-leak audit above to generate your first compliance log.")
        else:
            all_db_events = list_activity_events(limit=100, workspace_id=None, db_path=get_default_db_path())
            export_source = ws_events if ws_events else all_db_events
            if export_source:
                export_label = audit_ws_label if ws_events else "all-workspaces"
                admin_audit_csv = build_audit_log_csv(export_source, workspace_name=export_label)
                st.download_button(
                    "Download Audit Log CSV (Compliance Export)",
                    data=admin_audit_csv,
                    file_name=f"{safe_export_slug(export_label)}-audit-log.csv",
                    mime="text/csv",
                    key="dl_ws_audit_csv_admin",
                )
            log_path = Path("activity_log.jsonl")
            if log_path.exists():
                raw_lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()][-10:]
                entries = []
                for line in reversed(raw_lines):
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
                if entries:
                    st.json(entries)

if is_admin_session:
    with st.expander(f"Agency Multi-Client Portfolio Overview ({_storage_short})"):
        st.caption(
            "Admin-only secret-safe command view across every client workspace: quota utilization, hard spend caps, "
            "encrypted channel counts, human sign-offs, and latest Health Scores."
        )
        if st.checkbox("Load Multi-Client Portfolio Metrics", value=False, key="load_agency_portfolio_overview"):
            try:
                _port = get_agency_portfolio_overview(db_path=get_default_db_path())
                pm1, pm2, pm3, pm4 = st.columns(4)
                pm1.metric("Total Workspaces", f"{_port['total_workspaces']}")
                pm2.metric("Connected Channels", f"{_port['connected_channels_total']}")
                pm3.metric("Human Sign-Offs", f"{_port['total_campaign_signoffs']}")
                pm4.metric(
                    "Avg Health Score",
                    f"{_port['avg_health_score']} / 100" if _port["avg_health_score"] is not None else "N/A",
                )
                if _port["workspaces"]:
                    if st.checkbox("Show Full Multi-Client Portfolio Table", value=False, key="show_agency_portfolio_tbl"):
                        st.dataframe(_port["workspaces"], width="stretch")
                    st.download_button(
                        "Download Agency Portfolio Overview CSV",
                        data=build_agency_portfolio_csv(_port),
                        file_name="stratamark-agency-portfolio-overview.csv",
                        mime="text/csv",
                        key="dl_agency_portfolio_csv",
                    )
            except Exception as exc:
                st.caption(f"Portfolio overview unavailable: {exc}")

    with st.expander(f"Early-Bird Website Leads & Waitlist ({_storage_short})"):
        st.caption(
            "Admin-only view of optional early-bird signups submitted via your public website tools "
            "(stored persistently in Neon PostgreSQL / SQLite)."
        )
        if st.checkbox("Load Captured Website Leads", value=False, key="load_admin_leads_chk"):
            captured_leads = list_leads(limit=200, db_path=get_default_db_path())
            st.metric("Captured Early-Bird Leads", str(len(captured_leads)))
            if captured_leads:
                st.download_button(
                    "Download Website Leads CSV",
                    data=build_leads_csv(captured_leads),
                    file_name="stratamark-early-access-leads.csv",
                    mime="text/csv",
                    key="dl_admin_leads_csv",
                )
                st.dataframe(captured_leads, width="stretch")
            else:
                st.caption("No early-bird signups yet — leads submitted via your public website appear here automatically.")
