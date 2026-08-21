"""Tool JSON schemas the language model can call."""

from __future__ import annotations

from agent.runtime.tools_catalog import (
    DESKTOP_TOOLS,
    PROPOSE_SKILL as _PROPOSE_SPEC,
    REVIEW_SKILLS as _REVIEW_SPEC,
    tools_for_turn,
)

TOOLS = [spec.schema() for spec in DESKTOP_TOOLS]
REVIEW_SKILLS = _REVIEW_SPEC.schema()
PROPOSE_SKILL = _PROPOSE_SPEC.schema()

__all__ = ["TOOLS", "REVIEW_SKILLS", "PROPOSE_SKILL", "tools_for_turn"]
