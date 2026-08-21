"""Live session transcript: user text, thinking, assistant, tool calls and results."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Optional

from agent.runtime.tool_display import human_tool_command, tool_title


@dataclass
class TranscriptBlock:
    kind: str  # user, thinking, assistant, tool, tool_result, status, error
    text: str = ""
    tool_name: str = ""
    tool_args: str = ""
    tool_id: str = ""
    active: bool = False
    cancelled: bool = False
    note: str = ""
    key: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("key", None)
        return data


class SessionTranscript:
    """Ordered activity log for the open session (until Esc archives it)."""

    def __init__(self) -> None:
        self.blocks: list[TranscriptBlock] = []
        self._seq = 0

    def snapshot(self) -> tuple[list[TranscriptBlock], int]:
        return deepcopy(self.blocks), self._seq

    def restore(self, blocks: list[TranscriptBlock], seq: int) -> None:
        self.blocks = deepcopy(blocks)
        self._seq = int(seq)

    def clear(self) -> None:
        self.blocks = []
        self._seq = 0

    def _push(self, block: TranscriptBlock) -> TranscriptBlock:
        self._seq += 1
        block.key = str(self._seq)
        self.blocks.append(block)
        return block

    def add_user(self, text: str) -> TranscriptBlock:
        return self._push(TranscriptBlock(kind="user", text=text))

    def add_thinking(self) -> TranscriptBlock:
        last = self.blocks[-1] if self.blocks else None
        if last is not None and last.kind == "thinking" and last.active:
            return last
        return self._push(TranscriptBlock(kind="thinking", active=True))

    def append_thinking(self, text: str) -> TranscriptBlock:
        block = self.add_thinking()
        block.text += text
        return block

    def finish_thinking(self) -> None:
        for block in reversed(self.blocks):
            if block.kind == "thinking" and block.active:
                block.active = False
                return

    def add_assistant(self) -> TranscriptBlock:
        last = self.blocks[-1] if self.blocks else None
        if last is not None and last.kind == "assistant" and last.active:
            return last
        return self._push(TranscriptBlock(kind="assistant", active=True))

    def append_assistant(self, text: str) -> TranscriptBlock:
        block = self.add_assistant()
        block.text += text
        return block

    def finish_assistant(self) -> None:
        for block in reversed(self.blocks):
            if block.kind == "assistant" and block.active:
                block.active = False
                return

    def start_tool(
        self,
        *,
        tool_id: str,
        name: str,
        arguments: str,
        note: str = "",
    ) -> TranscriptBlock:
        self.finish_thinking()
        self.finish_assistant()
        return self._push(
            TranscriptBlock(
                kind="tool",
                tool_id=tool_id,
                tool_name=name,
                tool_args=arguments,
                note=note or "",
                active=True,
            )
        )

    def finish_tool(self, tool_id: str, result: str, *, cancelled: bool = False) -> None:
        for block in reversed(self.blocks):
            if block.kind == "tool" and block.tool_id == tool_id:
                block.active = False
                block.cancelled = cancelled
                break
        self._push(
            TranscriptBlock(
                kind="tool_result",
                tool_id=tool_id,
                text=result,
                cancelled=cancelled,
            )
        )

    def add_status(self, text: str) -> TranscriptBlock:
        return self._push(TranscriptBlock(kind="status", text=text))

    def add_error(self, text: str) -> TranscriptBlock:
        self.finish_thinking()
        self.finish_assistant()
        return self._push(TranscriptBlock(kind="error", text=text))

    def latest_status(self) -> tuple[str, str, str]:
        """Compact-bubble summary: kind, primary line, optional muted command."""
        for block in reversed(self.blocks):
            if block.kind == "tool" and block.active:
                return (
                    "tool",
                    tool_title(block.tool_name, running=True),
                    human_tool_command(block.tool_name, block.tool_args),
                )
            if block.kind == "thinking" and block.active:
                text = block.text.strip()
                return "thinking", text if text else "Thinking", ""
            if block.kind == "assistant" and block.text.strip():
                return "assistant", block.text.strip(), ""
            if block.kind == "error":
                return "error", f"Error: {block.text}", ""
            if block.kind == "status":
                return "status", block.text, ""
        return "", "", ""

    def latest_status_line(self) -> str:
        _kind, primary, extra = self.latest_status()
        return f"{primary}  {extra}".strip()

    def active_tool(self) -> Optional[TranscriptBlock]:
        for block in reversed(self.blocks):
            if block.kind == "tool" and block.active:
                return block
        return None

    def model_history(self) -> list[dict]:
        """User/assistant pairs for the next language-model turn."""
        out: list[dict] = []
        for block in self.blocks:
            if block.kind == "user" and block.text.strip():
                out.append({"role": "user", "content": block.text.strip()})
            elif block.kind == "assistant" and block.text.strip():
                out.append({"role": "assistant", "content": block.text.strip()})
        return out

    def archive_messages(self) -> list[dict]:
        """Full activity log for disk, including tools and thinking."""
        return [block.to_dict() for block in self.blocks]
