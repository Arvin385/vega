"""Prompt submit, slash commands, and agent-turn wiring."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from agent.runtime.cancel import AgentCancel, is_stop_command
from overlay.look import theme
from overlay.window.agent_worker import StreamWorker
from overlay.widgets.slash_commands import (
    parse_anim_command,
    parse_learn_command,
    parse_mode_command,
    parse_open_command,
    parse_screen_command,
    parse_search_command,
    parse_skill_command,
)
from overlay.window.window_skill import is_create_skill_intent
from settings.config import MODE_LOCAL, MODE_PRIVATE, SCREEN_HIDE_MS
from settings.user_preferences import VegaPrefs
from tools.screen.screen_text import ScreenContextIndex


class WindowAgentMixin:
    def _accept_slash_command(self, command: str) -> None:
        cmd = command.strip()
        insertion = cmd + " " if cmd in self._SLASH_NEEDS_SPACE else cmd
        self.prompt.blockSignals(True)
        self.prompt.setPlainText(insertion)
        cursor = self.prompt.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.prompt.setTextCursor(cursor)
        self.prompt.blockSignals(False)
        self.slash_menu.hide()
        self._clear_quick()
        self.place_top(animate=False)
        self.focus_prompt()
        if (
            cmd == "/thinking"
            or cmd == "/skill"
            or cmd == "/learn"
            or cmd.startswith("/anim ")
            or cmd == "/anim none"
            or cmd == "/mode"
            or cmd.startswith("/mode ")
            or cmd == "/voice"
            or cmd.startswith("/voice ")
        ):
            self.submit()
        elif cmd == "/anim":
            self.slash_menu.update_for_text(self.prompt.text())
            self.place_top(animate=False)

    def _show_status(self, message: str) -> None:
        self.prompt.clear()
        self._clear_quick()
        self._hide_results_panel()
        self.transcript.add_status(message)
        self._refresh_activity()

    def submit(self):
        if self.slash_menu.has_items():
            self.slash_menu.activate_current()
            return
        text = self.prompt.text().strip()
        if self.results.has_items() and not text:
            self.results.activate_current()
            return
        if not text:
            return
        if self._worker is not None and self._worker.isRunning():
            if is_stop_command(text):
                self.prompt.clear()
                self.stop_agent()
                return
            self._pending_followup = text
            self.prompt.clear()
            self.stop_agent()
            return
        if self._handle_slash(text):
            return
        if not self.skill_session.authoring and is_create_skill_intent(text):
            topic = self._skill_topic_from_text(text)
            self.prompt.clear()
            self._enter_skill_authoring(topic)
            return
        if getattr(self, "learn", None) is not None and self.learn.active:
            if self._learn_stop_phrase(text):
                self.prompt.clear()
                self._stop_learn()
                return
        if not self.skill_session.authoring and self._is_learn_intent(text):
            self.prompt.clear()
            self._enter_learn(self._learn_topic_from_text(text))
            return
        self._start_agent_turn(text, screen_query=None)

    def _handle_slash(self, text: str) -> bool:
        anim = parse_anim_command(text)
        if anim is not None:
            if anim == "":
                current = VegaPrefs.animation_preference()
                self._show_status(
                    f"Boot animation: {VegaPrefs.anim_label(current)}\n"
                    "Set with /anim long | short | none"
                )
            elif anim == "__invalid__":
                self._show_status("Usage: /anim long | short | none")
            else:
                VegaPrefs.set_animation_preference(anim)
                self._show_status(f"Boot animation set to {VegaPrefs.anim_label(anim)}.")
            return True
        if text.lower() == "/thinking":
            enabled = VegaPrefs.toggle_thinking()
            self.llm.think = enabled
            self._show_status(f"Thinking {'on' if enabled else 'off'}.")
            return True
        if self._handle_voice_slash(text):
            return True
        skill_cmd = parse_skill_command(text)
        if skill_cmd is not None:
            self.prompt.clear()
            self._enter_skill_authoring(skill_cmd)
            return True
        learn_cmd = parse_learn_command(text)
        if learn_cmd is not None:
            self.prompt.clear()
            token = learn_cmd.strip().lower()
            first = token.split()[0] if token else ""
            if first in {"stop", "done"}:
                self._stop_learn()
            elif first in {"mark", "step"}:
                rest = learn_cmd.strip().split(None, 1)
                self._mark_learn(rest[1] if len(rest) > 1 else "")
            else:
                self._enter_learn(learn_cmd)
            return True
        mode_cmd = parse_mode_command(text)
        if mode_cmd is not None:
            if mode_cmd == "__invalid__":
                self._show_status("Usage: /mode  or  /mode private | local")
            else:
                nxt = (
                    MODE_LOCAL if VegaPrefs.llm_mode() == MODE_PRIVATE else MODE_PRIVATE
                ) if mode_cmd == "__toggle__" else mode_cmd
                self._set_llm_mode(nxt)
                self.prompt.clear()
                self._clear_quick()
                self._show_status(f"LLM: {theme.mode_label(nxt)}.")
            return True
        open_query = parse_open_command(text)
        if open_query is not None:
            if not open_query:
                self._show_status("Usage: /open <app name>")
            else:
                self.prompt.clear()
                self._clear_quick()
                self._show_app_results(open_query)
                self.focus_prompt()
            return True
        search_query = parse_search_command(text)
        if search_query is not None:
            if not search_query:
                self._show_status("Usage: /search <file or folder>")
            else:
                self.prompt.clear()
                self._clear_quick()
                self._show_file_results(search_query)
                self.focus_prompt()
            return True
        screen_query = parse_screen_command(text)
        if screen_query is not None:
            if not screen_query:
                self._show_status("Usage: /screen <question about the screen>")
                return True
            if self.screen_index is None:
                self.screen_index = ScreenContextIndex()
            self._start_agent_turn(screen_query, screen_query=screen_query)
            return True
        return False

    def _start_agent_turn(self, text: str, *, screen_query: Optional[str]) -> None:
        self.prompt.clear()
        self._clear_quick()
        self._hide_results_panel()
        self._turn_failed = False
        user_text = (
            "Look at the current screen and answer:\n" + text
            if screen_query is not None
            else text
        )
        self.transcript.add_user(user_text)
        self._refresh_activity()
        generation = self._chat_generation
        turn = self.skill_session.bump_user_turn()
        busy_before = self._agent_busy()
        mode_before = self._desired_listen_mode()
        self._voice_on_turn_start()
        mode_after_voice = self._desired_listen_mode()
        self._worker = StreamWorker(
            self.llm,
            screen_query if screen_query is not None else text,
            screen_query=screen_query,
            history=self.transcript.model_history()[:-1],
            cancel=AgentCancel(),
            stay_visible=self._activity_open,
            user_turn=turn,
            authoring=self.skill_session.authoring,
            catalog=self.skill_catalog,
            skill_session=self.skill_session,
            journal=self.journal,
            file_index=self.file_index,
        )
        w = self._worker
        w.assistant_token.connect(self._on_assistant_token)
        w.thinking_token.connect(self._on_thinking_token)
        w.tool_note.connect(self._on_tool_note)
        w.tool_start.connect(self._on_tool_start)
        w.tool_result.connect(self._on_tool_result)
        w.skill_proposed.connect(self._on_skill_proposed)
        w.failed.connect(self._on_failed)
        w.cancelled.connect(self._on_cancelled)
        w.hide_overlay.connect(self._on_hide_for_tools)
        w.show_overlay.connect(self._on_screen_captured)
        w.finished.connect(lambda: self._on_finished(generation))
        if screen_query is not None:
            self._capturing_screen = True

            def _start_capture() -> None:
                if generation != self._chat_generation:
                    return
                self.hide()
                QApplication.processEvents()
                if self._worker is not None:
                    self._worker.start()

            self._pulse_capture_then(_start_capture)
            return
        self._worker.start()

    def _on_hide_for_tools(self) -> None:
        self._capturing_screen = True
        self._sync_voice_listener()
        if not getattr(self, "_overlay_minimized", False):
            self.hide()
        QApplication.processEvents()
        worker = self._worker
        delay = max(50, int(SCREEN_HIDE_MS))
        QTimer.singleShot(
            delay,
            lambda w=worker: w.acknowledge_hidden() if w is not None else None,
        )

    def _on_screen_captured(self):
        if not self._capturing_screen:
            return
        self._capturing_screen = False
        self._sync_voice_listener()
        if getattr(self, "_overlay_minimized", False):
            return
        self._restore_after_capture = True
        self.show()
        self.place_top(animate=False)
        self.raise_()
        self._settle_after_capture()

    def _on_thinking_token(self, token: str) -> None:
        self.transcript.append_thinking(token)
        self._refresh_activity()

    def _on_assistant_token(self, token: str) -> None:
        self.transcript.finish_thinking()
        self.transcript.append_assistant(token)
        self._refresh_activity()

    def _on_tool_start(self, tool_id: str, name: str, arguments: str) -> None:
        note = self._voice_tool_note_for_start()
        self.transcript.start_tool(
            tool_id=tool_id, name=name, arguments=arguments, note=note
        )
        self._refresh_activity()

    def _on_tool_result(self, tool_id: str, text: str) -> None:
        cancelled = "Cancelled by the user" in (text or "")
        self.transcript.finish_tool(tool_id, text, cancelled=cancelled)
        self._refresh_activity()

    def _reveal_after_agent(self) -> None:
        if getattr(self, "_overlay_minimized", False):
            self._capturing_screen = False
            return
        if not self.isVisible():
            self._restore_after_capture = True
            self.show()
            self._capturing_screen = False

    def _on_failed(self, message: str):
        self._turn_failed = True
        self._reveal_after_agent()
        self.transcript.add_error(message)
        self._refresh_activity()
        self._voice_on_turn_finished(failed=True)

    def _on_job_fire(self, prompt: str) -> None:
        self.activate_for_input()
        text = (prompt or "").strip()
        if not text:
            return
        if self._worker is not None and self._worker.isRunning():
            self._pending_followup = text
            return
        QTimer.singleShot(250, lambda: self._start_agent_turn(text, screen_query=None))

    def _on_cancelled(self, message: str):
        self._reveal_after_agent()
        self.transcript.add_status(message or "Stopped.")
        self._refresh_activity()
        self._voice_on_turn_finished(failed=True)

    def _on_finished(self, generation: int):
        worker = self._worker
        self._worker = None
        if generation != self._chat_generation:
            return
        self._reveal_after_agent()
        self.transcript.finish_thinking()
        self.transcript.finish_assistant()
        if not self._turn_failed and worker is not None and worker.ok:
            self._voice_on_turn_finished()
        else:
            self._stop_voice_speech()
            self._sync_voice_listener()
        follow = self._pending_followup
        self._pending_followup = None
        if not getattr(self, "_overlay_minimized", False):
            self.place_top()
            self.focus_prompt()
        self._skill_on_turn_finished()
        if follow and not is_stop_command(follow):
            note = (
                f"{follow}\n\n"
                "(The previous loop was cancelled by the user. Do not continue it.)"
            )
            QTimer.singleShot(0, lambda: self._start_agent_turn(note, screen_query=None))
