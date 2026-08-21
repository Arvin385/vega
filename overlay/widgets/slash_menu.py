"""Slash-command highlighter and picker."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from overlay.look import theme

SLASH_CATALOG: tuple[tuple[str, str], ...] = (
    ("/screen", "Ask about the screen (vision + OCR)"),
    ("/skill", "Create a reusable skill with the user"),
    ("/learn", "Watch me and turn a demo into a skill"),
    ("/learn mark", "Mark a step while Vega is watching"),
    ("/learn stop", "Stop watching and write the skill"),
    ("/thinking", "Toggle model thinking (persisted)"),
    ("/voice", "Toggle voice mode (persisted)"),
    ("/voice on", "Enable voice"),
    ("/voice off", "Disable voice"),
    ("/voice tts", "Toggle spoken replies"),
    ("/voice tts on", "Speak notes and replies"),
    ("/voice tts off", "Mute spoken replies"),
    ("/voice stt", "Toggle speech-to-text"),
    ("/voice stt on", "Listen when the overlay is up"),
    ("/voice stt off", "Stop listening"),
    ("/voice wake", "Toggle Hey Vega when hidden"),
    ("/voice wake on", "Wake on Hey Vega"),
    ("/voice wake off", "No wake word"),
    ("/voice concise", "Speak first tool note + final reply"),
    ("/voice verbose", "Speak every tool note + final reply"),
    ("/mode", "Toggle private server / local Ollama"),
    ("/mode private", "Private server (yellow)"),
    ("/mode local", "Local Ollama (neon red)"),
    ("/open", "Find and launch an app"),
    ("/search", "Find files and folders"),
    ("/anim", "Show current boot animation"),
    ("/anim long", "Full north-star boot"),
    ("/anim short", "Quick edge-light boot"),
    ("/anim none", "Disable boot animation"),
)


class SlashCommandHighlighter(QSyntaxHighlighter):
    _COMMANDS = (
        "/screen",
        "/skill",
        "/learn",
        "/thinking",
        "/voice",
        "/anim",
        "/open",
        "/search",
        "/mode",
    )

    def __init__(self, document):
        super().__init__(document)
        self._fmt = QTextCharFormat()
        self._fmt.setForeground(theme.neon())
        self._fmt.setFontWeight(QFont.Weight.DemiBold)
        self._fmt.setBackground(theme.neon_chip())

    def highlightBlock(self, text: str) -> None:
        self._fmt.setForeground(theme.neon())
        self._fmt.setBackground(theme.neon_chip())
        lower = text.lower()
        for cmd in self._COMMANDS:
            n = len(cmd)
            if (
                lower == cmd
                or lower.startswith(cmd + " ")
                or lower.startswith(cmd + ":")
                or lower.startswith(cmd + "\t")
            ):
                self.setFormat(0, n, self._fmt)
                return


def slash_has_args(text: str, command: str) -> bool:
    lower = text.lower()
    n = len(command)
    if not (
        lower.startswith(command + " ")
        or lower.startswith(command + ":")
        or lower.startswith(command + "\t")
    ):
        return False
    rest = text[n:].lstrip(" \t:")
    return bool(rest)


def slash_query_active(text: str) -> bool:
    if not text.startswith("/"):
        return False
    for cmd in ("/screen", "/skill", "/learn", "/open", "/search", "/mode"):
        if slash_has_args(text, cmd):
            return False
    return True


def filter_slash_commands(text: str) -> list[tuple[str, str]]:
    if not slash_query_active(text):
        return []
    q = text.lower().rstrip()
    if q == "/":
        return list(SLASH_CATALOG)
    matches = [(cmd, hint) for cmd, hint in SLASH_CATALOG if cmd.startswith(q)]
    if matches:
        return matches
    return [(cmd, hint) for cmd, hint in SLASH_CATALOG if q[1:] and q[1:] in cmd]


class SlashMenu(QFrame):
    activated = Signal(str)
    ROW_H = 34

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("vegaSlashMenu")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(0)
        self._list = QListWidget()
        self._list.setObjectName("vegaSlashList")
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self._list)
        self.hide()

    def content_height(self) -> int:
        if self.isHidden() or self._list.count() == 0:
            return 0
        n = min(self._list.count(), 6)
        return 6 + n * self.ROW_H

    def has_items(self) -> bool:
        return self.isVisible() and self._list.count() > 0

    def current_command(self) -> Optional[str]:
        item = self._list.currentItem()
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def move_selection(self, delta: int) -> None:
        if self._list.count() == 0:
            return
        row = self._list.currentRow()
        if row < 0:
            row = 0
        row = (row + delta) % self._list.count()
        self._list.setCurrentRow(row)

    def activate_current(self) -> bool:
        cmd = self.current_command()
        if not cmd:
            return False
        self.activated.emit(cmd)
        return True

    def update_for_text(self, text: str) -> None:
        matches = filter_slash_commands(text)
        self._list.clear()
        if not matches:
            self.hide()
            return
        for cmd, hint in matches:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, cmd)
            item.setSizeHint(QSize(0, self.ROW_H))
            self._list.addItem(item)
            row = QWidget()
            row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            row_l = QHBoxLayout(row)
            row_l.setContentsMargins(10, 0, 10, 0)
            row_l.setSpacing(12)
            cmd_lbl = QLabel(cmd)
            cmd_lbl.setObjectName("vegaSlashCmd")
            hint_lbl = QLabel(hint)
            hint_lbl.setObjectName("vegaSlashHint")
            hint_lbl.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            row_l.addWidget(cmd_lbl, 0)
            row_l.addWidget(hint_lbl, 1)
            self._list.setItemWidget(item, row)
        self._list.setCurrentRow(0)
        self._list.setFixedHeight(min(len(matches), 6) * self.ROW_H)
        self.show()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        cmd = item.data(Qt.ItemDataRole.UserRole)
        if cmd:
            self.activated.emit(str(cmd))
