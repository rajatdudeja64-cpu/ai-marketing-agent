"""Sentry AI Agent Tracing & Conversations Observability (Stage 5.23).

Uses sentry-sdk 3.x OpenTelemetry-aligned GenAI spans (`gen_ai.invoke_agent`,
`gen_ai.execute_tool`, `gen_ai.chat` via GoogleGenAIIntegration) and
`gen_ai.conversation.id` session grouping.

Gracefully no-ops whenever `SENTRY_DSN` is not configured so local dev,
offline mode, and automated unit tests stay zero-dependency and fast.
"""

from contextlib import contextmanager
import json
import os
from typing import Any
import uuid

try:
    import sentry_sdk
    import sentry_sdk.ai as sentry_ai
    from sentry_sdk.consts import OP, SPANDATA
    from sentry_sdk.integrations.google_genai import GoogleGenAIIntegration

    _HAS_SENTRY = True
except Exception:  # pragma: no cover - optional runtime dependency fallback
    sentry_sdk = None
    sentry_ai = None
    OP = None
    SPANDATA = None
    GoogleGenAIIntegration = None
    _HAS_SENTRY = False

_SENTRY_INITIALIZED = False


def sanitize_sentry_dsn(raw: str | None) -> str:
    """Clean accidental quotes, trailing commas, or SENTRY_DSN=/dsn= prefixes from env values."""
    text = str(raw or "").strip()
    if not text:
        return ""
    for prefix in ("SENTRY_DSN=", "sentry_dsn=", "dsn=", "DSN="):
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    text = text.strip().rstrip(",;").strip()
    while len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        text = text[1:-1].strip()
    if not text.startswith(("https://", "http://")):
        return ""
    return text


def _get_sentry_dsn() -> str:
    dsn = sanitize_sentry_dsn(os.getenv("SENTRY_DSN"))
    if dsn:
        return dsn
    try:
        import streamlit as st

        secret_dsn = sanitize_sentry_dsn(st.secrets.get("SENTRY_DSN"))
        if secret_dsn:
            return secret_dsn
    except Exception:
        pass
    return ""


def _safe_compact_json(value: Any, max_len: int = 800) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except Exception:
            text = str(value)
    return text[:max_len]


def init_sentry_telemetry(
    dsn: str | None = None,
    environment: str | None = None,
    release: str = "stratamark-ai@5.24",
    traces_sample_rate: float = 1.0,
) -> bool:
    """Initialize Sentry AI Agent Tracing with GoogleGenAIIntegration once when DSN is valid."""
    global _SENTRY_INITIALIZED
    if not _HAS_SENTRY:
        return False
    if _SENTRY_INITIALIZED:
        return True

    resolved_dsn = sanitize_sentry_dsn(dsn) if dsn is not None else _get_sentry_dsn()
    if not resolved_dsn:
        return False

    env_name = (environment or os.getenv("SENTRY_ENVIRONMENT") or "production").strip()
    integrations = []
    if GoogleGenAIIntegration is not None:
        integrations.append(GoogleGenAIIntegration())

    try:
        sentry_sdk.init(
            dsn=resolved_dsn,
            environment=env_name,
            release=release,
            traces_sample_rate=float(traces_sample_rate),
            data_collection={"gen_ai": {"inputs": True, "outputs": True}},
            integrations=integrations,
        )
    except Exception:
        return False
    _SENTRY_INITIALIZED = True
    return True


def is_sentry_enabled() -> bool:
    return bool(_HAS_SENTRY and _SENTRY_INITIALIZED)


def get_telemetry_status() -> dict:
    """Return safe, non-secret observability status for /health and dashboards."""
    return {
        "provider": "sentry",
        "sdk_installed": _HAS_SENTRY,
        "sdk_version": getattr(sentry_sdk, "VERSION", None) if _HAS_SENTRY else None,
        "enabled": is_sentry_enabled(),
        "conversations_supported": bool(_HAS_SENTRY and sentry_ai is not None),
    }


def generate_conversation_id(prefix: str = "conv") -> str:
    """Generate a short, opaque, PII-free Sentry conversation ID."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@contextmanager
def start_agent_conversation(
    conversation_id: str | None = None,
    workspace_id: str = "default",
    pipeline_name: str = "StrataMark 7-Agent Marketing Pipeline",
    context_mode: str = "optimized",
):
    """Wrap an entire multi-agent workflow run in a Sentry 3.x Conversation + invoke_agent root span."""
    conv_id = (conversation_id or "").strip() or generate_conversation_id()
    if not is_sentry_enabled():
        yield conv_id
        return

    with sentry_sdk.isolation_scope() as scope:
        sentry_sdk.new_trace()
        sentry_ai.set_conversation_id(conv_id)
        scope.set_tag("workspace_id", str(workspace_id or "default"))
        scope.set_tag("stratamark.context_mode", str(context_mode))
        with sentry_sdk.start_span(
            name="invoke_agent StrataMark Orchestrator",
            attributes={
                "sentry.op": OP.GEN_AI_INVOKE_AGENT,
                "sentry.origin": "manual.ai.stratamark",
                SPANDATA.GEN_AI_OPERATION_NAME: "invoke_agent",
                SPANDATA.GEN_AI_AGENT_NAME: "StrataMark Orchestrator",
                SPANDATA.GEN_AI_PIPELINE_NAME: pipeline_name,
                SPANDATA.GEN_AI_CONVERSATION_ID: conv_id,
                "stratamark.workspace_id": str(workspace_id or "default"),
                "stratamark.context_mode": str(context_mode),
            },
        ):
            try:
                yield conv_id
            finally:
                try:
                    scope.remove_conversation_id()
                except Exception:
                    pass


@contextmanager
def trace_agent_span(
    agent_name: str,
    conversation_id: str | None = None,
    extra_data: dict | None = None,
):
    """Wrap an individual specialist AI agent execution in a `gen_ai.invoke_agent` child span."""
    if not is_sentry_enabled():
        yield None
        return

    attrs = {
        "sentry.op": OP.GEN_AI_INVOKE_AGENT,
        "sentry.origin": "manual.ai.stratamark",
        SPANDATA.GEN_AI_OPERATION_NAME: "invoke_agent",
        SPANDATA.GEN_AI_AGENT_NAME: agent_name,
    }
    if conversation_id:
        attrs[SPANDATA.GEN_AI_CONVERSATION_ID] = conversation_id
    for k, v in (extra_data or {}).items():
        if v is not None:
            attrs[str(k)] = v

    with sentry_sdk.start_span(
        name=f"invoke_agent {agent_name}",
        attributes=attrs,
    ) as span:
        yield span


@contextmanager
def trace_tool_span(
    tool_name: str,
    description: str = "",
    tool_input: Any = None,
):
    """Wrap deterministic guardrails, validators, or audit tools in a `gen_ai.execute_tool` span."""
    if not is_sentry_enabled():
        yield (lambda _out: None)
        return

    attrs = {
        "sentry.op": OP.GEN_AI_EXECUTE_TOOL,
        "sentry.origin": "manual.ai.stratamark",
        SPANDATA.GEN_AI_OPERATION_NAME: "execute_tool",
        SPANDATA.GEN_AI_TOOL_NAME: tool_name,
    }
    if description:
        attrs[SPANDATA.GEN_AI_TOOL_DESCRIPTION] = description
    if tool_input is not None:
        attrs[SPANDATA.GEN_AI_TOOL_INPUT] = _safe_compact_json(tool_input)

    with sentry_sdk.start_span(
        name=f"execute_tool {tool_name}",
        attributes=attrs,
    ) as span:

        def _set_output(output: Any) -> None:
            span.set_attribute(SPANDATA.GEN_AI_TOOL_OUTPUT, _safe_compact_json(output))

        yield _set_output


def attach_llm_diagnostics(
    model_id: str,
    attempt: int,
    fallback_used: bool,
    prompt_chars: int,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> None:
    """Attach retry, fallback, prompt-size, and token diagnostics to the active Sentry 3.x span."""
    if not is_sentry_enabled():
        return
    span = sentry_sdk.get_current_span()
    if span is None:
        return
    span.set_attribute("stratamark.llm.model_selected", model_id)
    span.set_attribute("stratamark.llm.attempt", int(attempt))
    span.set_attribute("stratamark.llm.fallback_used", bool(fallback_used))
    span.set_attribute("stratamark.llm.prompt_chars", int(prompt_chars))
    if input_tokens is not None:
        span.set_attribute("stratamark.llm.input_tokens", int(input_tokens))
    if output_tokens is not None:
        span.set_attribute("stratamark.llm.output_tokens", int(output_tokens))


def flush_sentry(timeout: float = 3.0) -> None:
    """Flush queued Sentry traces before script or job exit."""
    if is_sentry_enabled():
        sentry_sdk.flush(timeout=timeout)
