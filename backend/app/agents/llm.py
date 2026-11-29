"""Single ChatAnthropic model factory and llm/rules engine resolution."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage

from app.agents.schemas import AgentEngine

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MODEL = "claude-opus-5-5"

EffortLevel = Literal["low", "medium", "high"]


def _read_env_value(key: str) -> str:
    val = os.environ.get(key)
    if val is not None and val.strip():
        return val.strip()
    env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        cfg = dotenv_values(env_file)
        file_val = cfg.get(key)
        if file_val is not None and file_val.strip():
            return file_val.strip()
    return ""


def get_anthropic_api_key() -> str:
    """Return ANTHROPIC_API_KEY from process env or .env (never log or expose this value)."""
    return _read_env_value("ANTHROPIC_API_KEY")


def is_api_key_present() -> bool:
    return bool(get_anthropic_api_key())


def get_configured_model_name() -> str:
    return _read_env_value("AEGIS_LLM_MODEL") or DEFAULT_MODEL


def get_configured_engine() -> AgentEngine:
    """Resolve active engine ('llm' or 'rules') from AEGIS_AGENTS_MODE and key presence."""
    raw_mode = _read_env_value("AEGIS_AGENTS_MODE").lower()
    if raw_mode == "rules":
        return "rules"
    if not is_api_key_present():
        return "rules"
    return "llm"


def get_effort_for_role(role: Literal["verification", "flood", "supervisor"]) -> EffortLevel:
    env_map = {
        "verification": "AEGIS_LLM_EFFORT_VERIFICATION",
        "flood": "AEGIS_LLM_EFFORT_FLOOD",
        "supervisor": "AEGIS_LLM_EFFORT_SUPERVISOR",
    }
    default_map: dict[str, EffortLevel] = {
        "verification": "low",
        "flood": "low",
        "supervisor": "medium",
    }
    override = _read_env_value(env_map[role]).lower()
    if override in ("low", "medium", "high"):
        return override  # type: ignore[return-value]
    return default_map[role]


def build_chat_model(
    role: Literal["verification", "flood", "supervisor"],
    *,
    max_tokens: int = 2048,
) -> BaseChatModel:
    """Build ChatAnthropic with Opus 5.5 constraints (no temperature/top_p/top_k/thinking)."""
    api_key = get_anthropic_api_key()
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured.")
    effort = get_effort_for_role(role)
    return ChatAnthropic(
        model=get_configured_model_name(),
        api_key=api_key,  # type: ignore[arg-type]
        max_tokens=max_tokens,
        output_config={"effort": effort},
        default_request_timeout=45.0,
        max_retries=1,
    )


def has_refusal_stop_reason(messages: list[BaseMessage]) -> bool:
    """Check whether the final AI message stopped due to a safety refusal."""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            meta = msg.response_metadata or {}
            if meta.get("stop_reason") == "refusal":
                return True
            break
    return False
