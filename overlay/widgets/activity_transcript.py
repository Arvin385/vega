"""Scrollable session activity: turns, thinking, tool calls, results."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from agent.runtime.transcript import SessionTranscript, TranscriptBlock
from overlay.widgets.activity_rows import (
    ResultRow,
    TaggedRow,
    ThinkingRow,
    ToolRow,
    overlay_font,
    row_for_kind,
)


class ActivityTranscript(QScrollArea):
    """Expanded-mode history. Compact bubble uses latest_status_line instead."""

    cancel_tool = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("vegaActivity")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.viewport().setAutoFillBackground(False)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFont(overlay_font(13))

        self._inner = QWidget(self)
        self._inner.setObjectName("vegaActivityInner")
        self._inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._inner.setAutoFillBackground(False)
        self._layout = QVBoxLayout(self._inner)
        self._layout.setContentsMargins(0, 10, 2, 8)
        self._layout.setSpacing(14)
        self._layout.addStretch(1)
        self.setWidget(self._inner)

        self._rows: list[QWidget] = []
        self._thinking_open: dict[str, bool] = {}

    def rebuild(self, transcript: SessionTranscript) -> None:
        self.sync(transcript, reset=True)

    def sync(self, transcript: SessionTranscript, *, reset: bool = False) -> None:
        stick = self._near_bottom()
        blocks = transcript.blocks
        if reset or len(blocks) < len(self._rows):
            self._clear_rows()
        while len(self._rows) < len(blocks):
            block = blocks[len(self._rows)]
            row = row_for_kind(block.kind, self._inner)
            if isinstance(row, ToolRow):
                row.cancel_tool.connect(self.cancel_tool.emit)
            if isinstance(row, ThinkingRow):
                row.toggled.connect(self._remember_thinking)
            self._rows.append(row)
            self._layout.insertWidget(self._layout.count() - 1, row)
        for row, block in zip(self._rows, blocks):
            self._bind(row, block)
        if stick:
            QTimer.singleShot(0, self._scroll_end)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        width = max(1, self.viewport().width())
        self._inner.setMaximumWidth(width)
        for row in self._rows:
            refit = getattr(row, "refit", None)
            if callable(refit):
                refit()

    def _near_bottom(self) -> bool:
        bar = self.verticalScrollBar()
        return bar.maximum() <= 0 or bar.value() >= bar.maximum() - 32

    def _scroll_end(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _remember_thinking(self, key: str, opened: bool) -> None:
        if key:
            self._thinking_open[key] = opened

    def _clear_rows(self) -> None:
        while self._rows:
            widget = self._rows.pop()
            self._layout.removeWidget(widget)
            widget.deleteLater()
        self._thinking_open.clear()

    def _bind(self, row: QWidget, block: TranscriptBlock) -> None:
        if isinstance(row, ThinkingRow):
            opened = self._thinking_open.get(block.key, True)
            row.bind(block, opened=opened)
            return
        if isinstance(row, (ToolRow, ResultRow, TaggedRow)):
            row.bind(block)
            return
