"""Voice slash handling, mic listener, and spoken tool notes / replies."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from overlay.widgets.slash_commands import parse_voice_command
from settings.user_preferences import VegaPrefs
from voice.listener import MODE_IDLE, MODE_PAUSED, MODE_UTTER, MODE_WAKE, MicListener
from voice.tts import SpeechQueue, strip_for_speech


ECHO_COOLDOWN_MS = 1500
VOICE_USAGE = (
    "Usage: /voice  or  /voice on|off | tts [on|off] | stt [on|off] | "
    "wake [on|off] | concise | verbose"
)


class _VoiceBridge(QObject):
    wake = Signal()
    transcript = Signal(str)
    listening = Signal(str)
    tts_playing = Signal(bool)
    failed = Signal(str)


class WindowVoiceMixin:
    def _init_voice(self) -> None:
        self._voice_bridge = _VoiceBridge(self)
        self._voice_bridge.wake.connect(self._on_voice_wake, Qt.ConnectionType.QueuedConnection)
        self._voice_bridge.transcript.connect(
            self._on_voice_transcript, Qt.ConnectionType.QueuedConnection
        )
        self._voice_bridge.listening.connect(
            self._on_voice_listening, Qt.ConnectionType.QueuedConnection
        )
        self._voice_bridge.tts_playing.connect(
            self._on_tts_playing, Qt.ConnectionType.QueuedConnection
        )
        self._voice_bridge.failed.connect(
            self._on_voice_failed, Qt.ConnectionType.QueuedConnection
        )
        self._speech = SpeechQueue(on_playing=self._voice_bridge.tts_playing.emit)
        self._mic = MicListener(
            on_wake=self._voice_bridge.wake.emit,
            on_transcript=self._voice_bridge.transcript.emit,
            on_listening=self._voice_bridge.listening.emit,
            on_error=self._voice_bridge.failed.emit,
        )
        self._tts_playing = False
        self._voice_listen_ui = "off"
        self._pending_tool_note = ""
        self._voice_spoke_tool_note = False
        self._last_spoken: list[str] = []
        self._echo_timer = QTimer(self)
        self._echo_timer.setSingleShot(True)
        self._echo_timer.setInterval(ECHO_COOLDOWN_MS)
        self._echo_timer.timeout.connect(self._on_echo_clear)
        self._sync_voice_listener()

    def _shutdown_voice(self) -> None:
        try:
            self._speech.close()
        except Exception:
            pass
        try:
            self._mic.close()
        except Exception:
            pass

    def _voice_can_speak(self) -> bool:
        return VegaPrefs.voice_enabled() and VegaPrefs.voice_tts()

    def _voice_speak(self, text: str, *, reply: bool = False) -> None:
        spoken = strip_for_speech(text, reply=reply)
        if not spoken or not self._voice_can_speak():
            return
        self._echo_timer.stop()
        self._tts_playing = True
        self._last_spoken.append(spoken.lower())
        self._last_spoken = self._last_spoken[-4:]
        self._speech.speak(spoken)
        self._sync_voice_listener()

    def _stop_voice_speech(self) -> None:
        self._echo_timer.stop()
        self._tts_playing = False
        try:
            self._speech.stop()
        except Exception:
            pass

    def _agent_busy(self) -> bool:
        worker = getattr(self, "_worker", None)
        return worker is not None and worker.isRunning()

    def _overlay_is_up(self) -> bool:
        if getattr(self, "_overlay_minimized", False):
            return False
        return bool(self.isVisible())

    def _desired_listen_mode(self) -> str:
        if not VegaPrefs.voice_enabled() or not VegaPrefs.voice_stt():
            return MODE_IDLE
        if getattr(self, "_capturing_screen", False):
            return MODE_PAUSED
        if self._tts_playing or self._speech.busy or self._agent_busy():
            return MODE_PAUSED
        if self._overlay_is_up():
            return MODE_UTTER
        if VegaPrefs.voice_wake():
            return MODE_WAKE
        return MODE_IDLE

    def _sync_voice_listener(self) -> None:
        if not hasattr(self, "_mic"):
            return
        mode = self._desired_listen_mode()
        if mode == MODE_IDLE:
            self._mic.stop()
            return
        self._mic.set_mode(mode)

    def _handle_voice_slash(self, text: str) -> bool:
        cmd = parse_voice_command(text)
        if cmd is None:
            return False
        if cmd == "__invalid__":
            self._show_status(VOICE_USAGE)
            return True
        if cmd == "__toggle__":
            VegaPrefs.toggle_voice()
        elif cmd == "on":
            VegaPrefs.set_voice_enabled(True)
        elif cmd == "off":
            VegaPrefs.set_voice_enabled(False)
        elif cmd == "tts":
            VegaPrefs.toggle_voice_tts()
        elif cmd == "tts_on":
            VegaPrefs.set_voice_tts(True)
        elif cmd == "tts_off":
            VegaPrefs.set_voice_tts(False)
        elif cmd == "stt":
            VegaPrefs.toggle_voice_stt()
        elif cmd == "stt_on":
            VegaPrefs.set_voice_stt(True)
        elif cmd == "stt_off":
            VegaPrefs.set_voice_stt(False)
        elif cmd == "wake":
            VegaPrefs.toggle_voice_wake()
        elif cmd == "wake_on":
            VegaPrefs.set_voice_wake(True)
        elif cmd == "wake_off":
            VegaPrefs.set_voice_wake(False)
        elif cmd == VegaPrefs.STYLE_CONCISE:
            VegaPrefs.set_voice_style(VegaPrefs.STYLE_CONCISE)
        elif cmd == VegaPrefs.STYLE_VERBOSE:
            VegaPrefs.set_voice_style(VegaPrefs.STYLE_VERBOSE)
        if not VegaPrefs.voice_enabled() or not VegaPrefs.voice_tts():
            self._stop_voice_speech()
        self._sync_voice_listener()
        self._show_status(VegaPrefs.voice_status_line())
        return True

    def _on_voice_wake(self) -> None:
        self.activate_for_input()
        self._sync_voice_listener()

    def _on_voice_transcript(self, text: str) -> None:
        spoken = (text or "").strip()
        if not spoken:
            return
        busy = self._agent_busy() or self._tts_playing or self._speech.busy
        if busy:
            return
        if self._looks_like_echo(spoken):
            return
        self.prompt.blockSignals(True)
        self.prompt.setPlainText(spoken)
        cursor = self.prompt.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.prompt.setTextCursor(cursor)
        self.prompt.blockSignals(False)
        self.submit()

    def _looks_like_echo(self, text: str) -> bool:
        got = " ".join(text.lower().split())
        if not got:
            return False
        for spoken in self._last_spoken:
            ref = " ".join(spoken.split())
            if not ref:
                continue
            if got in ref or ref in got:
                return True
            got_words = set(got.split())
            ref_words = set(ref.split())
            if len(got_words) >= 4 and len(got_words & ref_words) / max(1, len(got_words)) >= 0.6:
                return True
        return False

    def _on_voice_listening(self, state: str) -> None:
        self._voice_listen_ui = state or "off"
        if self._agent_busy():
            return
        if getattr(self, "_show_compact_status", False) and self.transcript.blocks:
            kind, _primary, _extra = self.transcript.latest_status()
            if kind in {"tool", "thinking", "assistant", "error"}:
                return
        if state == "listening":
            self._show_compact_status = True
            self._set_compact_status("status", "Listening", "")
            self.place_top(animate=False)
        elif state == "speak":
            self._show_compact_status = True
            self._set_compact_status("status", "Speak…", "")
            self.place_top(animate=False)

    def _on_tts_playing(self, playing: bool) -> None:
        if playing:
            self._echo_timer.stop()
            self._tts_playing = True
            self._sync_voice_listener()
            return
        # Keep the mic closed until speaker echo dies down.
        self._tts_playing = True
        self._echo_timer.start(ECHO_COOLDOWN_MS)

    def _on_echo_clear(self) -> None:
        if self._speech.busy:
            self._tts_playing = True
            return
        self._tts_playing = False
        self._sync_voice_listener()

    def _on_voice_failed(self, message: str) -> None:
        if message:
            self._show_status(message)

    def _voice_on_turn_start(self) -> None:
        self._pending_tool_note = ""
        self._voice_spoke_tool_note = False
        self._sync_voice_listener()

    def _on_tool_note(self, text: str) -> None:
        note = (text or "").strip()
        self._pending_tool_note = note
        if not note or not self._voice_can_speak():
            return
        style = VegaPrefs.voice_style()
        if style == VegaPrefs.STYLE_VERBOSE:
            self._voice_speak(note)
            self._voice_spoke_tool_note = True
            return
        if not self._voice_spoke_tool_note:
            self._voice_speak(note)
            self._voice_spoke_tool_note = True

    def _voice_tool_note_for_start(self) -> str:
        note = self._pending_tool_note
        self._pending_tool_note = ""
        return note

    def _latest_final_reply(self) -> str:
        last_tool = -1
        last_asst = ""
        last_asst_idx = -1
        for i, block in enumerate(self.transcript.blocks):
            if block.kind == "tool":
                last_tool = i
            if block.kind == "assistant" and (block.text or "").strip():
                last_asst = block.text.strip()
                last_asst_idx = i
        if last_asst_idx > last_tool:
            return last_asst
        return ""

    def _voice_on_turn_finished(self, *, failed: bool = False) -> None:
        if failed:
            self._stop_voice_speech()
            self._sync_voice_listener()
            return
        reply = self._latest_final_reply()
        if reply:
            self._voice_speak(reply, reply=True)
        self._sync_voice_listener()
