"""Themed activity rows: turns, thinking, tools. Updated in place while streaming."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette, QTextDocument
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from agent.runtime.tool_display import human_tool_command, tool_title
from agent.runtime.transcript import TranscriptBlock
from overlay.look import theme
from overlay.look.colors import TEXT_MUTED, THINKING_GREY
from overlay.look.markdown_html import markdown_to_qt_html

_RESULT_CHARS = 8000


def _soften_thinking(text: str) -> str:
    """Keep paragraph breaks; collapse runaway blank lines for a readable CoT."""
    lines = [line.rstrip() for line in (text or "").replace("\r\n", "\n").split("\n")]
    out: list[str] = []
    blank = False
    for line in lines:
        if line.strip():
            out.append(line)
            blank = False
        elif out and not blank:
            out.append("")
            blank = True
    return "\n".join(out).strip()


def overlay_font(point_size: int = 13, *, bold: bool = False) -> QFont:
    font = QFont("Source Sans 3", point_size)
    font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Medium)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    if not font.exactMatch():
        font = QFont("Source Sans Pro", point_size)
        font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Medium)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    return font


def _paint_text(widget: QWidget, color: QColor) -> None:
    pal = widget.palette()
    pal.setColor(QPalette.ColorRole.WindowText, color)
    pal.setColor(QPalette.ColorRole.Text, color)
    pal.setColor(QPalette.ColorRole.ButtonText, color)
    widget.setPalette(pal)


class ActivityBody(QLabel):
    """Wrapped, selectable text that updates in place. Always parented."""

    def __init__(
        self,
        object_name: str,
        parent: QWidget,
        *,
        color: QColor | None = None,
        markdown: bool = False,
    ):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setFont(overlay_font(13))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumWidth(40)
        self._markdown = markdown
        self._source = ""
        self._color = color
        if markdown:
            self.setTextFormat(Qt.TextFormat.RichText)
            self.setOpenExternalLinks(True)
            self.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.LinksAccessibleByMouse
            )
        else:
            self.setTextFormat(Qt.TextFormat.PlainText)
            self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if color is not None:
            _paint_text(self, color)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if width <= 0:
            return 18
        if self._markdown:
            doc = QTextDocument()
            doc.setDefaultFont(self.font())
            doc.setDocumentMargin(0)
            doc.setHtml(self.text() or "")
            doc.setTextWidth(float(width))
            return max(18, int(doc.size().height()) + 2)
        rect = self.fontMetrics().boundingRect(
            0, 0, width, 100000, Qt.TextFlag.TextWordWrap, self.text() or " "
        )
        return max(18, rect.height() + 2)

    def sizeHint(self) -> QSize:
        width = min(self.width() if self.width() > 1 else 480, 880)
        return QSize(width, self.heightForWidth(width))

    def set_stream_text(self, text: str) -> None:
        next_text = text or ""
        if next_text == self._source:
            self.updateGeometry()
            return
        self._source = next_text
        if self._markdown:
            tint = self._color.name() if self._color is not None else None
            self.setText(markdown_to_qt_html(next_text, color=tint))
        else:
            self.setText(next_text)
        self.updateGeometry()


class TaggedRow(QWidget):
    """Muted tag + body, matching Quick / slash-menu typography."""

    def __init__(self, tag: str, body_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(3)
        self._tag = QLabel(tag, self)
        self._tag.setObjectName("vegaActivityTag")
        self._tag.setFont(overlay_font(12))
        self._tag.setVisible(bool(tag))
        self.body = ActivityBody(body_name, self, markdown=body_name == "vegaActivityBodyVega")
        col.addWidget(self._tag)
        col.addWidget(self.body)

    def bind(self, block: TranscriptBlock) -> None:
        self.body.set_stream_text(block.text or "")

    def refit(self) -> None:
        self.body.updateGeometry()


class ThinkingRow(QWidget):
    """Grey chain-of-thought, open by default. Never uses white text."""

    toggled = Signal(str, bool)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._open = True
        self._key = ""
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self._toggle = QPushButton("▾  Thinking", self)
        self._toggle.setObjectName("vegaThinkingToggle")
        self._toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle.setFlat(True)
        self._toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._toggle.setFont(overlay_font(12))
        _paint_text(self._toggle, THINKING_GREY)
        self._toggle.clicked.connect(self._on_toggle)
        self.body = ActivityBody(
            "vegaActivityThinking", self, color=THINKING_GREY, markdown=True
        )
        col.addWidget(self._toggle, 0, Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.body)

    def bind(self, block: TranscriptBlock, *, opened: bool) -> None:
        self._key = block.key
        self._open = opened
        self.body.set_stream_text(_soften_thinking(block.text or ""))
        self._apply_open()

    def is_open(self) -> bool:
        return self._open

    def refit(self) -> None:
        if self.body.isVisible():
            self.body.updateGeometry()

    def _on_toggle(self) -> None:
        self._open = not self._open
        self._apply_open()
        if self._key:
            self.toggled.emit(self._key, self._open)

    def _apply_open(self) -> None:
        self.body.setVisible(self._open)
        mark = "▾" if self._open else "▸"
        self._toggle.setText(f"{mark}  Thinking")


class ToolRow(QWidget):
    """Bold neon 'Running name…' plus a muted human-readable command."""

    cancel_tool = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 2, 0, 2)
        col.setSpacing(4)
        head = QWidget(self)
        head.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        row = QHBoxLayout(head)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._name = QLabel(head)
        self._name.setObjectName("vegaActivityToolName")
        self._name.setFont(overlay_font(13, bold=True))
        self._name.setWordWrap(True)
        self._name.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._cancel = QPushButton("×", head)
        self._cancel.setObjectName("vegaToolCancel")
        self._cancel.setFlat(True)
        self._cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._cancel.setFixedSize(22, 22)
        self._cancel.setToolTip("Cancel this tool and stop the agent")
        self._cancel.clicked.connect(self.cancel_tool.emit)
        self._cancel.hide()
        row.addWidget(self._name, 1)
        row.addWidget(self._cancel, 0, Qt.AlignmentFlag.AlignTop)
        self._note = ActivityBody("vegaActivityBodyVega", self, markdown=True)
        self._command = ActivityBody("vegaActivityToolCommand", self, color=TEXT_MUTED)
        col.addWidget(head)
        col.addWidget(self._note)
        col.addWidget(self._command)

    def bind(self, block: TranscriptBlock) -> None:
        title = tool_title(
            block.tool_name, running=bool(block.active), cancelled=bool(block.cancelled)
        )
        if block.cancelled:
            title = f"{title}  cancelled"
        self._name.setText(title)
        _paint_text(self._name, theme.neon())
        note = (block.note or "").strip()
        self._note.set_stream_text(note)
        self._note.setVisible(bool(note))
        command = human_tool_command(block.tool_name, block.tool_args)
        self._command.set_stream_text(command)
        self._command.setVisible(bool(command))
        self._cancel.setVisible(bool(block.active))

    def refit(self) -> None:
        if self._note.isVisible():
            self._note.updateGeometry()
        if self._command.isVisible():
            self._command.updateGeometry()


class ResultRow(TaggedRow):
    def __init__(self, parent: QWidget | None = None):
        super().__init__("Result", "vegaActivityBodyMuted", parent)

    def bind(self, block: TranscriptBlock) -> None:
        self._tag.setText("Cancelled" if block.cancelled else "Result")
        text = (block.text or "").strip()
        if len(text) > _RESULT_CHARS:
            text = text[: _RESULT_CHARS - 1] + "…"
        self.body.set_stream_text(text)


def row_for_kind(kind: str, parent: QWidget) -> QWidget:
    if kind == "thinking":
        return ThinkingRow(parent)
    if kind == "tool":
        return ToolRow(parent)
    if kind == "tool_result":
        return ResultRow(parent)
    if kind == "user":
        return TaggedRow("You", "vegaActivityBody", parent)
    if kind == "assistant":
        return TaggedRow("Vega", "vegaActivityBodyVega", parent)
    if kind == "error":
        return TaggedRow("Error", "vegaActivityBodyMuted", parent)
    return TaggedRow("Vega", "vegaActivityBodyMuted", parent)
