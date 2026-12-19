"""Reproducible Before/After Sentry AI Agent Tracing Benchmark (Stage 5.23).

Runs a realistic 50-campaign agency account through StrataMark AI's multi-agent
orchestrator under a shared Sentry Conversation (`gen_ai.conversation.id`):
  Turn 1 (Guardrail Block): Oversized budget caught in <2ms with 0 LLM tokens spent
  Turn 2 (Baseline): Legacy 3x redundant broadcast of all 50 campaigns + IG captions
  Turn 3 (Optimized): Scoped Context Router trimming redundant tokens across agents

Run locally (requires SENTRY_DSN and GEMINI_API_KEY in .env):
    ./venv/bin/python -m utils.sentry_trace_benchmark
"""

import json
import os
import time
from dotenv import load_dotenv

from agents.orchestrator import run_marketing_workflow
from agents.strategy_presets import MARKETING_STRATEGIES
from utils.telemetry import flush_sentry, generate_conversation_id, init_sentry_telemetry


def build_realistic_agency_fixtures() -> tuple[dict, list[dict], dict]:
    business = {
        "name": "StrataMark AI Demo Agency",
        "product": "Autonomous AI marketing manager for Google Ads and Instagram with hard spend caps",
        "audience": "Small business owners and SaaS founders in US, UK, Europe & India",
        "goal": "Generate Leads",
        "monthly_budget": 2000.0,
        "currency": "USD",
    }
    channels = ["SEARCH", "SEARCH", "PERFORMANCE_MAX", "DISPLAY"]
    statuses = ["ENABLED", "PAUSED", "ENABLED", "PAUSED"]
    live_campaigns = [
        {
            "Campaign ID": str(24554600000 + i),
            "Campaign Name": f"US-UK SaaS Search - Segment {i:02d} - High Intent Leads",
            "Status": statuses[i % len(statuses)],
            "Channel": channels[i % len(channels)],
            "Daily Budget": f"{40 + (i % 6) * 15:.2f}",
            "Impressions (30d)": 1200 + i * 185,
            "Clicks (30d)": 28 + i * 4,
            "Cost (30d)": f"{75.50 + i * 11.25:.2f}",
        }
        for i in range(1, 51)
    ]
    ig_overview = {
        "profile": {
            "username": "stratamark.ai",
            "followers_count": 9906,
            "media_count": 28,
        },
        "recent_media": [
            {
                "Type": "CAROUSEL_ALBUM",
                "Caption": (
                    f"Post #{i}: Most small businesses waste 30-45% of their monthly Google Ads spend on broad-match "
                    "non-buyer clicks like free, jobs, tutorial, and internship. Here is how StrataMark AI enforces "
                    "hard spend caps, PAUSED-by-default launches, and 7-day DRAFT Instagram calendars safely."
                ),
                "Likes": 14 + i * 3,
                "Comments": 2 + i,
            }
            for i in range(1, 11)
        ],
    }
    return business, live_campaigns, ig_overview


def run_benchmark() -> dict:
    load_dotenv()
    sentry_ok = init_sentry_telemetry(
        environment=os.getenv("SENTRY_ENVIRONMENT", "sentry-challenge-benchmark"),
        release="stratamark-ai@5.23",
    )
    if not sentry_ok:
        raise RuntimeError("SENTRY_DSN is missing. Add SENTRY_DSN=... to your local .env file first.")

    business, live_campaigns, ig_overview = build_realistic_agency_fixtures()
    strategy_config = {
        **MARKETING_STRATEGIES[0],
        "agent_notes": "Focus on US and UK small business founders running Google Search Ads.",
        "sample_limit": 50,
    }
    conv_id = generate_conversation_id(prefix="stratamark_conv")
    summary = {"conversation_id": conv_id, "turns": []}

    # Turn 1: Guardrail Block (0 LLM tokens spent!)
    t0 = time.perf_counter()
    blocked_res = run_marketing_workflow(
        business={**business, "monthly_budget": 15000.0},
        max_monthly=2500.0,
        max_daily=100.0,
        strategy_config=strategy_config,
        live_campaigns=live_campaigns,
        instagram_overview=ig_overview,
        workspace_id="sentry-benchmark",
        conversation_id=conv_id,
        optimize_context=True,
    )
    summary["turns"].append(
        {
            "turn": 1,
            "label": "guardrail_blocked_overspend",
            "blocked": blocked_res.get("blocked"),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    )

    # Turn 2: Baseline (3x redundant broadcast of all 50 campaigns + 10 verbose IG captions)
    t1 = time.perf_counter()
    base_res = run_marketing_workflow(
        business=business,
        max_monthly=2500.0,
        max_daily=100.0,
        strategy_config=strategy_config,
        live_campaigns=live_campaigns,
        instagram_overview=ig_overview,
        workspace_id="sentry-benchmark",
        conversation_id=conv_id,
        optimize_context=False,
    )
    summary["turns"].append(
        {
            "turn": 2,
            "label": "baseline_redundant_context",
            "blocked": base_res.get("blocked"),
            "duration_ms": round((time.perf_counter() - t1) * 1000, 1),
            "context_stats": base_res.get("context_stats"),
        }
    )

    # Turn 3: Optimized (Scoped Context Router)
    t2 = time.perf_counter()
    opt_res = run_marketing_workflow(
        business=business,
        max_monthly=2500.0,
        max_daily=100.0,
        strategy_config=strategy_config,
        live_campaigns=live_campaigns,
        instagram_overview=ig_overview,
        workspace_id="sentry-benchmark",
        conversation_id=conv_id,
        optimize_context=True,
    )
    summary["turns"].append(
        {
            "turn": 3,
            "label": "optimized_scoped_context",
            "blocked": opt_res.get("blocked"),
            "duration_ms": round((time.perf_counter() - t2) * 1000, 1),
            "context_stats": opt_res.get("context_stats"),
        }
    )

    flush_sentry(timeout=5.0)
    return summary


if __name__ == "__main__":
    out = run_benchmark()
    print(json.dumps(out, indent=2))
