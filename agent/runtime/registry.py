"""Explicit tool registry: schema, run, overlay label, hide hints."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Union

from agent.runtime.cancel import AgentCancel
from agent.runtime.journal import ActionJournal
from settings.config import TOOL_RESULT_CHARS


class ToolError(RuntimeError):
    """Raised when a desktop tool fails in a user-visible way."""


@dataclass
class ToolResult:
    text: str
    image_b64: Optional[str] = None


@dataclass
class ToolContext:
    cancel: Optional[AgentCancel] = None
    catalog: Any = None
    skill_session: Any = None
    journal: Optional[ActionJournal] = None
    user_message: str = ""
    file_index: Any = None
    stay_visible: bool = False


RunFn = Callable[[dict, ToolContext], Union[str, ToolResult]]
DisplayFn = Callable[[dict], str]
HideFn = Callable[[dict, bool], bool]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    run: RunFn
    display: DisplayFn
    required: list[str] = field(default_factory=list)
    hide_for: Optional[HideFn] = None
    clip_limit: Optional[int] = None
    meta: bool = False

    def schema(self) -> dict:
        params: dict = {
            "type": "object",
            "properties": self.parameters,
        }
        if self.required:
            params["required"] = list(self.required)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": params,
            },
        }


def clip_text(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… truncated ({len(text) - limit} more chars)"


def as_result(value: Union[str, ToolResult]) -> ToolResult:
    if isinstance(value, ToolResult):
        return value
    return ToolResult(text=str(value))


def dispatch(spec: ToolSpec, args: dict, ctx: ToolContext) -> ToolResult:
    if ctx.cancel is not None and ctx.cancel.requested:
        return ToolResult(text="Cancelled by the user.")
    result = as_result(spec.run(args, ctx))
    limit = spec.clip_limit if spec.clip_limit is not None else TOOL_RESULT_CHARS
    result.text = clip_text(result.text, limit)
    return result
