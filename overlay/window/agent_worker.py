"""Background thread that runs the agent loop."""

from __future__ import annotations

import threading
from typing import Optional, Sequence

from PySide6.QtCore import QThread, Signal

from agent.runtime.cancel import AgentCancel
from agent.runtime.journal import ActionJournal
from agent.model.language_model import VegaLLM, VegaLLMError
from agent.runtime.loop import run_agent
from agent.skills.catalog import SkillCatalog, format_injected
from agent.skills.session import SkillSession


class StreamWorker(QThread):
    assistant_token = Signal(str)
    thinking_token = Signal(str)
    tool_start = Signal(str, str, str)  # id, name, args
    tool_note = Signal(str)
    tool_result = Signal(str, str)  # id, text
    skill_proposed = Signal(str)
    failed = Signal(str)
    cancelled = Signal(str)
    hide_overlay = Signal()
    show_overlay = Signal()

    def __init__(
        self,
        llm: VegaLLM,
        message: str,
        *,
        screen_query: Optional[str] = None,
        history: Optional[Sequence[dict]] = None,
        cancel: Optional[AgentCancel] = None,
        stay_visible: bool = False,
        skills_text: str = "",
        user_turn: int = 1,
        authoring: bool = False,
        catalog: Optional[SkillCatalog] = None,
        skill_session: Optional[SkillSession] = None,
        journal: Optional[ActionJournal] = None,
        file_index=None,
    ):
        super().__init__()
        self._llm = llm
        self._message = message
        self._screen_query = screen_query
        self._history = list(history or ())
        self.cancel = cancel or AgentCancel()
        self.stay_visible = stay_visible
        self.history_user_content = message
        self.ok = False
        self._skills_text = skills_text
        self._user_turn = user_turn
        self._authoring = authoring
        self._catalog = catalog
        self._skill_session = skill_session
        self._journal = journal
        self._file_index = file_index
        self.hide_ack = threading.Event()

    def request_stop(self) -> None:
        self.cancel.request()
        self.hide_ack.set()

    def acknowledge_hidden(self) -> None:
        self.hide_ack.set()

    def run(self):
        try:
            screen_hint = self._screen_query is not None
            query = self._message
            if screen_hint:
                query = "Look at the current screen and answer:\n" + self._message
                self.history_user_content = query
            if (
                not self._authoring
                and self._catalog is not None
                and self._skill_session is not None
            ):
                loaded = self._skill_session.resolve(self._catalog, query)
                self._skills_text = format_injected(loaded)
            if self.cancel.requested:
                self.cancelled.emit("Stopped.")
                return
            for event in run_agent(
                self._llm,
                self._message,
                history=self._history,
                screen_hint=screen_hint,
                cancel=self.cancel,
                stay_visible=self.stay_visible,
                skills_text=self._skills_text,
                user_turn=self._user_turn,
                authoring=self._authoring,
                catalog=self._catalog,
                skill_session=self._skill_session,
                journal=self._journal,
                file_index=self._file_index,
            ):
                if event.kind == "assistant_token":
                    self.assistant_token.emit(event.text)
                elif event.kind == "thinking_token":
                    self.thinking_token.emit(event.text)
                elif event.kind == "tool_note":
                    self.tool_note.emit(event.text)
                elif event.kind == "tool_start":
                    self.tool_start.emit(event.tool_id, event.tool_name, event.tool_args)
                elif event.kind == "tool_result":
                    self.tool_result.emit(event.tool_id, event.text)
                elif event.kind == "skill_proposed":
                    self.skill_proposed.emit(event.text)
                elif event.kind == "hide":
                    self.hide_ack.clear()
                    self.hide_overlay.emit()
                    self.hide_ack.wait(timeout=1.5)
                elif event.kind == "show":
                    self.show_overlay.emit()
                elif event.kind == "cancelled":
                    self.cancelled.emit(event.text or "Stopped.")
                    return
                elif event.kind == "error":
                    self.failed.emit(event.text)
                    return
            self.ok = True
        except VegaLLMError as exc:
            if self.cancel.requested:
                self.cancelled.emit("Stopped.")
            else:
                self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            if self.cancel.requested:
                self.cancelled.emit("Stopped.")
            else:
                self.failed.emit(f"Unexpected error: {exc}")
