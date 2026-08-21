"""Single-line launcher prompt."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter, QPalette, QTextOption
from PySide6.QtWidgets import QFrame, QTextEdit, QWidget

from overlay.look.colors import PLACEHOLDER, TEXT_MUTED
from overlay.widgets.slash_menu import SlashCommandHighlighter


class VegaPrompt(QTextEdit):
    returnPressed = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("vegaPrompt")
        self.setAcceptRichText(False)
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.setWordWrapMode(QTextOption.WrapMode.NoWrap)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setUndoRedoEnabled(True)
        self.document().setDocumentMargin(0)
        self.setPlaceholderText("")
        self._placeholder = PLACEHOLDER
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.PlaceholderText, TEXT_MUTED)
        self.setPalette(pal)
        self._highlighter = SlashCommandHighlighter(self.document())
        self.textChanged.connect(self.viewport().update)

    def text(self) -> str:
        return self.toPlainText()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.toPlainText():
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setPen(TEXT_MUTED)
        painter.setFont(self.font())
        metrics = self.fontMetrics()
        y = (self.viewport().height() + metrics.ascent() - metrics.descent()) // 2
        painter.drawText(2, y, self._placeholder)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.returnPressed.emit()
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source):
        if source is None:
            return
        text = source.text().replace("\r\n", "\n").replace("\r", "\n")
        text = " ".join(line.strip() for line in text.split("\n") if line.strip())
        self.insertPlainText(text)
