"""Subtle expand / collapse control in the bottom-right of the glass panel."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QToolButton

from overlay.look import theme
from overlay.look.colors import TEXT_MUTED


class ExpandControl(QToolButton):
    """Diagonal arrows: click to grow or shrink the activity panel."""

    toggled_expand = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("vegaExpandControl")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(QSize(22, 22))
        self.setToolTip("Show activity")
        self._activity_open = False
        self.clicked.connect(self._on_clicked)

    def set_activity_open(self, open: bool) -> None:
        self._activity_open = bool(open)
        self.setToolTip("Hide activity" if self._activity_open else "Show activity")
        self.update()

    def _on_clicked(self) -> None:
        self.set_activity_open(not self._activity_open)
        self.toggled_expand.emit(self._activity_open)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = theme.neon_alpha(160) if self.underMouse() else TEXT_MUTED
        painter.setPen(QPen(color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        w = self.width()
        h = self.height()
        pad = 6
        if self._activity_open:
            # Collapse: arrows toward center.
            painter.drawLine(pad + 2, pad + 6, pad + 6, pad + 2)
            painter.drawLine(w - pad - 6, h - pad - 2, w - pad - 2, h - pad - 6)
        else:
            # Expand: arrows toward corners.
            painter.drawLine(pad, pad + 6, pad, pad)
            painter.drawLine(pad, pad, pad + 6, pad)
            painter.drawLine(w - pad, h - pad - 6, w - pad, h - pad)
            painter.drawLine(w - pad, h - pad, w - pad - 6, h - pad)
