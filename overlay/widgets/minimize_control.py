"""Minus control next to expand — same 22px neon stroke language."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QToolButton

from overlay.look import theme
from overlay.look.colors import TEXT_MUTED


class MinimizeControl(QToolButton):
    """Horizontal minus: hide the overlay into the V orb."""

    minimize_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("vegaMinimizeControl")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(QSize(22, 22))
        self.setToolTip("Minimize")
        self.clicked.connect(self.minimize_requested.emit)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = theme.neon_alpha(160) if self.underMouse() else TEXT_MUTED
        painter.setPen(QPen(color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        y = self.height() / 2
        pad = 6
        painter.drawLine(pad, y, self.width() - pad, y)
