"""One language-model turn: text, thinking, and tool calls."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class TurnResult:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    thinking: bool = False
    thinking_text: str = ""
