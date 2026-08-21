"""Vega overlay window — prompt, slash commands, activity transcript."""

from __future__ import annotations

import os
import sys
import time
from html import escape
from typing import Optional

if sys.platform.startswith("linux") and not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from agent.memory.chat_archive import archive_session
from agent.model.language_model import VegaLLM
from agent.runtime.journal import ActionJournal
from agent.runtime.transcript import SessionTranscript
from desktop.files.home_file_search import FileIndex
from desktop.applications.installed_applications import AppIndex
from overlay.look import theme
from overlay.widgets.activity_transcript import ActivityTranscript
from overlay.window.agent_worker import StreamWorker
from overlay.widgets.expand_control import ExpandControl
from overlay.widgets.skill_actions import SkillActions
from overlay.look.glass_panel import VegaPanel
from overlay.widgets.launcher_results import QuickStrip, ResultsList
from overlay.widgets.prompt_bar import VegaPrompt
from overlay.widgets.quick_preview import QUICK_DEBOUNCE_MS
from overlay.widgets.slash_menu import SlashMenu
from overlay.window.window_agent import WindowAgentMixin
from overlay.window.window_boot import WindowBootMixin
from overlay.window.window_launcher import WindowLauncherMixin
from overlay.window.window_learn import WindowLearnMixin
from overlay.window.window_orb import WindowOrbMixin
from overlay.window.window_quick import WindowQuickMixin
from overlay.window.window_skill import WindowSkillMixin
from overlay.window.window_voice import WindowVoiceMixin
from overlay.look.colors import RESPONSE, TEXT_MUTED, THINKING_GREY
from overlay.look.markdown_html import markdown_to_qt_html
from overlay.look.window_styles import overlay_stylesheet
from overlay.look.wake_animation import BootPulseOverlay
from settings.config import MODE_LOCAL, QUICK_MODEL, QUICK_TIMEOUT
from settings.user_preferences import VegaPrefs
from tools.terminal import session_processes
from tools.screen.screen_text import ScreenContextIndex


class VegaWindow(
    WindowBootMixin,
    WindowQuickMixin,
    WindowLauncherMixin,
    WindowVoiceMixin,
    WindowAgentMixin,
    WindowSkillMixin,
    WindowLearnMixin,
    WindowOrbMixin,
    QWidget,
):
    TOP_GAP = 0
    MAX_WIDTH = 880
    MAX_RESPONSE_H = 280
    _SHELL_TB = 24
    _PANEL_TB = 24
    _PROMPT_H = 34
    _PANEL_GAP = 8
    _SLASH_NEEDS_SPACE = frozenset({"/screen", "/anim", "/open", "/search", "/learn"})
    _open_index_ready = Signal(str)
    _search_index_ready = Signal(str)
    nuclear_kill = Signal()

    def __init__(
        self,
        llm: Optional[VegaLLM] = None,
        *,
        screen_index: Optional[ScreenContextIndex] = None,
        app_index: Optional[AppIndex] = None,
        file_index: Optional[FileIndex] = None,
        quick_llm: Optional[VegaLLM] = None,
    ):
        super().__init__()
        self.llm = llm or VegaLLM()
        theme.set_mode(VegaPrefs.llm_mode())
        self.llm.set_mode(theme.mode())
        self.llm.think = VegaPrefs.thinking_enabled()
        self.quick_llm = quick_llm or VegaLLM(
            mode=MODE_LOCAL, model=QUICK_MODEL, think=False, timeout=QUICK_TIMEOUT
        )
        self.screen_index = screen_index
        self.app_index = app_index or AppIndex()
        self.file_index = file_index or FileIndex()
        self._worker: Optional[StreamWorker] = None
        self._quick_worker = None
        self._quick_generation = 0
        self._quick_pending_text = None
        self._quick_timer = QTimer(self)
        self._quick_timer.setSingleShot(True)
        self._quick_timer.setInterval(QUICK_DEBOUNCE_MS)
        self._quick_timer.timeout.connect(self._run_quick_reply)
        self._pending_open_query = None
        self._pending_search_query = None
        self._activity_open = False
        self._show_compact_status = False
        self.transcript = SessionTranscript()
        self.journal = ActionJournal()
        self._init_skills()
        self._init_learn()
        self._init_voice()
        self._chat_generation = 0
        self._turn_failed = False
        self._capturing_screen = False
        self._restore_after_capture = False
        self._size_anim = None
        self._boot_played = False
        self._boot_overlay: Optional[BootPulseOverlay] = None
        self._fade_anim = None
        self._glow_anim = None
        self._capture_glow_anim = None
        self._pending_followup: Optional[str] = None
        self._dismissing = False
        self._esc_at = 0.0

        self.setWindowTitle("")
        self.setWindowIcon(QIcon())
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeUtility, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        shell = QVBoxLayout(self)
        shell.setContentsMargins(18, 6, 18, 18)
        shell.setSpacing(0)
        self.panel = VegaPanel()
        self._panel_layout = QVBoxLayout(self.panel)
        self._panel_layout.setContentsMargins(18, 12, 18, 22)
        self._panel_layout.setSpacing(self._PANEL_GAP)

        font = QFont("Source Sans 3", 14)
        font.setWeight(QFont.Weight.Medium)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
        if not font.exactMatch():
            font = QFont("Source Sans Pro", 14)
            font.setWeight(QFont.Weight.Medium)
            font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
            font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)

        self.prompt = VegaPrompt()
        self.prompt.setFixedHeight(self._PROMPT_H)
        self.prompt.setFont(font)
        self.prompt.returnPressed.connect(self.submit)
        self.prompt.installEventFilter(self)
        self.prompt.textChanged.connect(self._on_prompt_text_changed)
        self.slash_menu = SlashMenu()
        self.slash_menu.activated.connect(self._accept_slash_command)
        self.quick_strip = QuickStrip()
        self.results = ResultsList()
        self.results.activated.connect(self._on_result_activated)
        self.response = QTextBrowser(self.panel)
        self.response.setObjectName("vegaResponse")
        body_font = QFont(font.family(), 13)
        body_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        body_font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
        self.response.setFont(body_font)
        self.response.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.response.setFrameShape(QFrame.Shape.NoFrame)
        self.response.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.response.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.response.setLineWrapMode(QTextBrowser.LineWrapMode.WidgetWidth)
        self.response.hide()
        self.activity = ActivityTranscript(self.panel)
        self.activity.cancel_tool.connect(self.stop_agent)
        self.activity.hide()
        self.expand_control = ExpandControl(self.panel)
        self.expand_control.toggled_expand.connect(self._set_activity_open)
        self.skill_actions = SkillActions(self.panel)
        self.skill_actions.activated.connect(self._on_skill_action)

        self._panel_layout.addWidget(self.prompt)
        self._panel_layout.addWidget(self.slash_menu)
        self._panel_layout.addWidget(self.quick_strip)
        self._panel_layout.addWidget(self.results)
        self._panel_layout.addWidget(self.skill_actions)
        self._panel_layout.addWidget(self.response)
        self._panel_layout.addWidget(self.activity, 1)
        shell.addWidget(self.panel)
        self._init_orb()

        self._opacity = QGraphicsOpacityEffect(self.panel)
        self._opacity.setOpacity(0.0)
        self.panel.setGraphicsEffect(self._opacity)
        self.setStyleSheet(overlay_stylesheet())
        self._fit_height(animate=False)
        self.place_top(animate=False)
        self._wire_screen_changes()
        self._open_index_ready.connect(self._refresh_open_if_pending)
        self._search_index_ready.connect(self._refresh_search_if_pending)
        kill = QShortcut(QKeySequence("Ctrl+Esc"), self)
        kill.setContext(Qt.ShortcutContext.ApplicationShortcut)
        kill.activated.connect(self.nuclear_kill.emit)
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(self._on_escape)

    def _set_activity_open(self, open: bool) -> None:
        self._activity_open = bool(open)
        self.expand_control.set_activity_open(self._activity_open)
        self.place_top(animate=True)
        if self._activity_open:
            self.activity.sync(self.transcript)

    def _refresh_activity(self) -> None:
        kind, primary, extra = self.transcript.latest_status()
        if primary:
            self._show_compact_status = True
            self._set_compact_status(kind, primary, extra)
        if self._activity_open:
            self.activity.sync(self.transcript)
            return
        self.place_top()

    def _set_compact_status(self, kind: str, primary: str, extra: str = "") -> None:
        if kind == "thinking":
            self.response.setHtml(
                markdown_to_qt_html(primary, color=THINKING_GREY.name())
            )
            return
        if kind == "tool":
            html = (
                f'<span style="color:{theme.neon().name()};font-weight:700;">'
                f"{escape(primary)}</span>"
            )
            if extra:
                html += (
                    f'&nbsp;&nbsp;<span style="color:{TEXT_MUTED.name()};">'
                    f"{escape(extra)}</span>"
                )
            self.response.setHtml(html)
            return
        if kind == "assistant":
            self.response.setHtml(markdown_to_qt_html(primary, color=RESPONSE.name()))
            return
        self.response.setPlainText(f"{primary}  {extra}".strip())

    def apply_theme(self) -> None:
        self.setStyleSheet(overlay_stylesheet())
        self.panel.update()
        highlighter = getattr(self.prompt, "_highlighter", None)
        if highlighter is not None:
            highlighter.rehighlight()
        if getattr(self, "orb", None) is not None:
            self.orb.update()
        self.update()

    def _set_llm_mode(self, mode: str) -> None:
        stored = VegaPrefs.set_llm_mode(mode)
        theme.set_mode(stored)
        self.llm.set_mode(stored)
        self.apply_theme()

    def _wire_screen_changes(self):
        app = QGuiApplication.instance()
        if app is None:
            return
        app.screenAdded.connect(lambda _s: self.place_top(animate=False))
        app.primaryScreenChanged.connect(lambda _s: self.place_top(animate=False))
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            screen.geometryChanged.connect(lambda _g: self.place_top(animate=False))

    def _apply_shadow(self):
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 170))
        self.panel.setGraphicsEffect(shadow)
        self._opacity = None

    def set_screen_index(self, screen_index: Optional[ScreenContextIndex]) -> None:
        self.screen_index = screen_index

    def _target_width(self) -> int:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return self.MAX_WIDTH
        usable = screen.geometry().width() - 48
        wide = 1100 if self._activity_open else self.MAX_WIDTH
        return max(440, min(wide, usable))

    def _activity_height(self) -> int:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return 360
        return max(280, int(screen.availableGeometry().height() * 0.48))

    def _compact_status_height(self) -> int:
        width = max(100, self._target_width() - 72)
        doc = self.response.document()
        doc.setTextWidth(width)
        content = int(doc.size().height()) + 12
        return max(28, min(content, self.MAX_RESPONSE_H))

    def _target_size(self) -> QSize:
        width = self._target_width()
        height = self._SHELL_TB + self._PANEL_TB + self._PROMPT_H
        for widget in (self.slash_menu, self.quick_strip, self.results, self.skill_actions):
            h = widget.content_height()
            if h > 0:
                height += self._PANEL_GAP + h
                widget.show()
            else:
                widget.hide()
        results_h = self.results.content_height()
        if self._activity_open and results_h == 0:
            ah = self._activity_height()
            height += self._PANEL_GAP + ah
            self.activity.show()
            self.activity.setFixedHeight(ah)
            self.response.hide()
            self.response.setFixedHeight(0)
        elif self._show_compact_status and results_h == 0:
            rh = self._compact_status_height()
            height += self._PANEL_GAP + rh
            self.response.show()
            self.response.setFixedHeight(rh)
            self.activity.hide()
            self.activity.setFixedHeight(0)
        else:
            self.response.hide()
            self.response.setFixedHeight(0)
            self.activity.hide()
            self.activity.setFixedHeight(0)
        return QSize(width, height)

    def _fit_height(self, *, animate: bool = False):
        target = self._target_size()
        if not animate or not self.isVisible():
            if self._size_anim is not None:
                self._size_anim.stop()
            self.resize(target)
            self._place_panel_controls()
            return
        if self._size_anim is None:
            self._size_anim = QPropertyAnimation(self, b"size", self)
            self._size_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._size_anim.setDuration(150)
            self._size_anim.valueChanged.connect(lambda _v: self._place_panel_controls())
        if self.size() == target:
            self._place_panel_controls()
            return
        self._size_anim.stop()
        self._size_anim.setStartValue(self.size())
        self._size_anim.setEndValue(target)
        self._size_anim.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_panel_controls()

    def place_top(self, *, animate: bool = False):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        target = self._target_size()
        geo = screen.geometry()
        x = geo.x() + (geo.width() - target.width()) // 2
        y = geo.y() + self.TOP_GAP
        if animate and self.isVisible():
            self.move(x, y)
            self._fit_height(animate=True)
        else:
            if self._size_anim is not None:
                self._size_anim.stop()
            self.setGeometry(x, y, target.width(), target.height())
        handle = self.windowHandle()
        if handle is not None:
            handle.setPosition(QPoint(x, y))
        self._place_panel_controls()

    def focus_prompt(self):
        self.raise_()
        self.activateWindow()
        handle = self.windowHandle()
        if handle is not None:
            handle.requestActivate()
        self.prompt.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def activate_for_input(self):
        if getattr(self, "_overlay_minimized", False):
            self._restore_from_orb(animate=True)
            return
        if self.isHidden():
            self.show()
        self.place_top(animate=False)
        if self._opacity is not None and self._opacity.opacity() < 1.0:
            self._opacity.setOpacity(1.0)
        self.setWindowOpacity(1.0)
        self.focus_prompt()
        cursor = self.prompt.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.prompt.setTextCursor(cursor)
        self._sync_voice_listener()

    def _clear_chat_session(self) -> None:
        self._skill_prepare_archive()
        self._archive_session()
        self._skill_on_session_clear()
        self._chat_generation += 1
        self.transcript.clear()
        self.journal.clear()
        if getattr(self, "learn", None) is not None and self.learn.active:
            self.learn.stop()
        self._show_compact_status = False
        self._turn_failed = False
        self._capturing_screen = False
        self._pending_followup = None
        self.response.clear()
        self.prompt.clear()
        self.activity.sync(self.transcript, reset=True)
        self._clear_quick()
        self._hide_results_panel()
        self.slash_menu.hide()

    def _archive_session(self) -> None:
        try:
            archive_session(
                self.transcript.model_history(),
                mode=theme.mode(),
                transcript=self.transcript.archive_messages(),
            )
        except Exception:
            pass

    def stop_agent(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
        self._quick_generation += 1
        self._quick_timer.stop()
        self._stop_voice_speech()
        self._sync_voice_listener()

    def _on_escape(self) -> None:
        now = time.monotonic()
        if now - self._esc_at < 0.08:
            return
        self._esc_at = now
        if self.slash_menu.has_items():
            self.slash_menu.hide()
            self.place_top(animate=False)
            return
        self.dismiss()

    def dismiss(self) -> None:
        if self._dismissing:
            return
        self._dismissing = True
        self.stop_agent()
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.request_stop()
            for sig in (
                worker.assistant_token, worker.thinking_token, worker.tool_start,
                worker.tool_result, worker.failed, worker.cancelled,
                worker.hide_overlay, worker.show_overlay, worker.finished,
                worker.skill_proposed, worker.tool_note,
            ):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
        self._hide_orb()
        self.hide()
        try:
            self._clear_chat_session()
            self._sync_voice_listener()
            if self._capture_glow_anim is not None:
                self._capture_glow_anim.stop()
                self._capture_glow_anim = None
            if self._glow_anim is not None:
                self._glow_anim.stop()
            self.panel.glow = 0.16
        finally:
            self._dismissing = False

    def emergency_shutdown(self) -> None:
        self.stop_agent()
        self._shutdown_voice()
        session_processes.kill_all()
        scheduler = getattr(self, "job_scheduler", None)
        if scheduler is not None:
            scheduler.cancel_in_flight()
        self._hide_orb()
        self.hide()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape:
            self._on_escape()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.prompt and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if self.slash_menu.has_items():
                if key == Qt.Key.Key_Down:
                    self.slash_menu.move_selection(1)
                    return True
                if key == Qt.Key.Key_Up:
                    self.slash_menu.move_selection(-1)
                    return True
                if key == Qt.Key.Key_Tab:
                    self.slash_menu.activate_current()
                    return True
                if key == Qt.Key.Key_Escape:
                    self._on_escape()
                    return True
            if self.results.has_items():
                if key == Qt.Key.Key_Down:
                    self.results.move_selection(1)
                    return True
                if key == Qt.Key.Key_Up:
                    self.results.move_selection(-1)
                    return True
                if (
                    key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                    and not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                    and not self.prompt.text().strip()
                ):
                    self.results.activate_current()
                    return True
            if key == Qt.Key.Key_Escape:
                self._on_escape()
                return True
        return super().eventFilter(obj, event)

    def _on_prompt_text_changed(self) -> None:
        self.slash_menu.update_for_text(self.prompt.text())
        self._schedule_quick_reply()
        self.place_top(animate=False)


    def showEvent(self, event):
        super().showEvent(event)
        if self._restore_after_capture:
            self._restore_after_capture = False
            if getattr(self, "_skip_snap_place", False):
                self._skip_snap_place = False
                return
            self.place_top(animate=False)
            if self._opacity is not None:
                self._opacity.setOpacity(1.0)
            self._sync_voice_listener()
            return
        self.place_top(animate=False)
        if (self._will_boot_short() or self._will_boot_none()) and self._opacity is not None:
            self._opacity.setOpacity(1.0)
        for delay in (0, 50, 150, 400):
            QTimer.singleShot(delay, self._embed_window)
        QTimer.singleShot(0, lambda: self.place_top(animate=False))
        instant = self._will_boot_short() or self._will_boot_none()
        QTimer.singleShot(0 if instant else 30, self._start_boot_sequence)
        self._sync_voice_listener()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync_voice_listener()

    def closeEvent(self, event):
        if self._boot_overlay is not None:
            self._boot_overlay.close()
            self._boot_overlay = None
        event.ignore()
        self.dismiss()
