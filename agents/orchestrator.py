from agents.ads_agent import summarize_live_campaigns
from agents.strategy_agent import run_strategy_agent
from agents.research_agent import run_research_agent
from agents.content_agent import run_content_agent
from database.db import DEFAULT_WORKSPACE_ID, save_workflow_run
from integrations.instagram import summarize_instagram_account
from safety.guardrails import (
    check_budget_guardrail,
    check_workspace_quota,
    get_default_db_path,
    log_activity,
)
from utils.telemetry import (
    start_agent_conversation,
    trace_agent_span,
    trace_tool_span,
)


def _compact_instagram_profile_only(instagram_overview) -> str:
    if not isinstance(instagram_overview, dict):
        return ""
    profile = instagram_overview.get("profile") or {}
    username = str(profile.get("username") or "").strip()
    if not username:
        return ""
    followers = profile.get("followers_count", "n/a")
    media_count = profile.get("media_count", "n/a")
    return f"Instagram @{username} | followers: {followers} | posts: {media_count}"


def _compact_instagram_hooks(instagram_overview, max_posts: int = 3, caption_chars: int = 90) -> str:
    header = _compact_instagram_profile_only(instagram_overview)
    if not header:
        return ""
    recent = (instagram_overview or {}).get("recent_media") or []
    lines = [header]
    for item in recent[:max_posts]:
        mtype = str(item.get("Type") or "POST").strip()
        cap = " ".join(str(item.get("Caption") or "").split())[:caption_chars]
        lines.append(f"- [{mtype}] {cap}")
    return "\n".join(lines)


def build_scoped_agent_context(
    live_campaigns,
    instagram_overview,
    sample_limit: int = 50,
    optimize_context: bool = True,
) -> dict:
    """Build either full baseline context (3x broadcast) or role-scoped compact context.

    When an account has >5 live campaigns or verbose Instagram captions, scoping each
    specialist agent's context cuts redundant input tokens dramatically while keeping
    small accounts (<=5 campaigns) verbatim.
    """
    rows = list(live_campaigns or [])
    full_live = summarize_live_campaigns(rows, limit=sample_limit)
    full_ig = summarize_instagram_account(instagram_overview)
    raw_baseline_chars = (len(full_live) + len(full_ig)) * 3

    if not optimize_context or (len(rows) <= 5 and len(full_ig) <= 450):
        return {
            "strategy": (full_live, full_ig),
            "research": (full_live, full_ig),
            "content": (full_live, full_ig),
            "stats": {
                "mode": "baseline" if not optimize_context else "optimized_small",
                "campaigns_total": len(rows),
                "total_context_chars": raw_baseline_chars,
                "raw_baseline_chars": raw_baseline_chars,
                "chars_saved": 0,
                "reduction_pct": 0.0,
            },
        }

    top_live = summarize_live_campaigns(rows[:5], limit=5) if rows else ""
    extra_names = [
        str(r.get("Campaign Name") or "").strip()
        for r in rows[5 : max(5, min(int(sample_limit), 100))]
        if str(r.get("Campaign Name") or "").strip()
    ]
    ig_profile_only = _compact_instagram_profile_only(instagram_overview) or full_ig
    ig_hooks = _compact_instagram_hooks(instagram_overview, max_posts=3, caption_chars=90) or full_ig

    strategy_live = (
        f"{top_live}\n(+ {len(extra_names)} additional campaigns summarized to prevent token bloat)"
        if extra_names
        else top_live
    )
    research_live = (
        f"{top_live}\nExisting campaign names to avoid duplicating: {', '.join(extra_names[:25])}"
        if extra_names
        else top_live
    )
    content_live = (
        "Active campaign angles to avoid repeating: "
        + ", ".join(
            str(r.get("Campaign Name") or "").strip()
            for r in rows[:8]
            if str(r.get("Campaign Name") or "").strip()
        )
        if rows
        else ""
    )

    total_opt_chars = (
        len(strategy_live) + len(ig_profile_only)
        + len(research_live) + len(ig_profile_only)
        + len(content_live) + len(ig_hooks)
    )
    chars_saved = max(0, raw_baseline_chars - total_opt_chars)
    reduction_pct = round((chars_saved / raw_baseline_chars) * 100.0, 1) if raw_baseline_chars > 0 else 0.0

    return {
        "strategy": (strategy_live, ig_profile_only),
        "research": (research_live, ig_profile_only),
        "content": (content_live, ig_hooks),
        "stats": {
            "mode": "optimized",
            "campaigns_total": len(rows),
            "total_context_chars": total_opt_chars,
            "raw_baseline_chars": raw_baseline_chars,
            "chars_saved": chars_saved,
            "reduction_pct": reduction_pct,
        },
    }


def run_marketing_workflow(
    business: dict,
    max_monthly: float,
    max_daily: float,
    strategy_config: dict,
    live_campaigns=None,
    instagram_overview=None,
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    emergency_stop: bool = False,
    progress_callback=None,
    conversation_id: str | None = None,
    optimize_context: bool = True,
) -> dict:
    """Coordinate all agents behind hard safety guardrails with Sentry AI Agent Tracing."""
    context_mode = "optimized" if optimize_context else "baseline"
    with start_agent_conversation(
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        context_mode=context_mode,
    ) as active_conv_id:
        if progress_callback:
            progress_callback("1/4 Checking budget limits, workspace quota & safety guardrails...")

        with trace_tool_span(
            "check_budget_guardrail",
            description="Enforce hard daily/monthly budget caps and Emergency Stop before calling any LLM",
            tool_input={
                "requested_monthly": business["monthly_budget"],
                "max_monthly": max_monthly,
                "max_daily": max_daily,
                "emergency_stop": emergency_stop,
            },
        ) as set_budget_out:
            allowed, guardrail_msg = check_budget_guardrail(
                requested_monthly=business["monthly_budget"],
                max_monthly=max_monthly,
                max_daily=max_daily,
                emergency_stop=emergency_stop,
            )
            set_budget_out({"allowed": allowed, "message": guardrail_msg})
        if not allowed:
            return {"blocked": True, "guardrail_message": guardrail_msg, "conversation_id": active_conv_id}

        with trace_tool_span(
            "check_workspace_quota",
            description="Verify workspace monthly plan quota before running AI agents",
            tool_input={"workspace_id": workspace_id},
        ) as set_quota_out:
            quota_ok, quota_msg = check_workspace_quota(workspace_id=workspace_id, db_path=get_default_db_path())
            set_quota_out({"quota_ok": quota_ok, "message": quota_msg})
        if not quota_ok:
            return {"blocked": True, "guardrail_message": quota_msg, "conversation_id": active_conv_id}

        with trace_tool_span(
            "prepare_scoped_context",
            description="Build role-scoped Google Ads and Instagram context to minimize redundant prompt tokens",
            tool_input={
                "campaigns_count": len(live_campaigns or []),
                "sample_limit": strategy_config.get("sample_limit", 50),
                "optimize_context": optimize_context,
            },
        ) as set_ctx_out:
            ctx_pack = build_scoped_agent_context(
                live_campaigns=live_campaigns or [],
                instagram_overview=instagram_overview,
                sample_limit=strategy_config.get("sample_limit", 50),
                optimize_context=optimize_context,
            )
            set_ctx_out(ctx_pack["stats"])

        strat_live, strat_ig = ctx_pack["strategy"]
        res_live, res_ig = ctx_pack["research"]
        cont_live, cont_ig = ctx_pack["content"]

        if progress_callback:
            progress_callback(f"2/4 Strategy Agent is applying “{strategy_config['name']}”...")
        with trace_agent_span(
            "Strategy Agent",
            conversation_id=active_conv_id,
            extra_data={"stratamark.context_chars": len(strat_live) + len(strat_ig)},
        ):
            strategy = run_strategy_agent(business, strategy_config, strat_live, strat_ig)

        if progress_callback:
            progress_callback("3/4 Research Agent is finding high-intent keywords & audiences...")
        with trace_agent_span(
            "Research Agent",
            conversation_id=active_conv_id,
            extra_data={"stratamark.context_chars": len(res_live) + len(res_ig)},
        ):
            research = run_research_agent(business, strategy, res_live, res_ig)

        if progress_callback:
            progress_callback("4/4 Content Agent is writing & validating Google Ads + Instagram copy...")
        with trace_agent_span(
            "Content Agent",
            conversation_id=active_conv_id,
            extra_data={"stratamark.context_chars": len(cont_live) + len(cont_ig)},
        ):
            content = run_content_agent(business, strategy, research, cont_live, cont_ig)

        with trace_tool_span(
            "save_workflow_run",
            description="Persist completed workflow strategy, research, and drafts to workspace database",
            tool_input={"workspace_id": workspace_id, "business": business["name"]},
        ) as set_save_out:
            run_id = save_workflow_run(
                business=business,
                strategy=strategy,
                research=research,
                content=content,
                workspace_id=workspace_id,
                db_path=get_default_db_path(),
            )
            set_save_out({"run_id": run_id})

        log_activity(
            "WORKFLOW_COMPLETE",
            {
                "workspace_id": workspace_id,
                "business": business["name"],
                "strategy": strategy_config["name"],
                "run_id": run_id,
                "conversation_id": active_conv_id,
                "context_reduction_pct": ctx_pack["stats"]["reduction_pct"],
            },
            status="AWAITING_APPROVAL",
        )
        return {
            "blocked": False,
            "run_id": run_id,
            "conversation_id": active_conv_id,
            "context_stats": ctx_pack["stats"],
            "guardrail_message": guardrail_msg,
            "status": "AWAITING_APPROVAL",
            "strategy": strategy,
            "research": research,
            "content": content,
        }
