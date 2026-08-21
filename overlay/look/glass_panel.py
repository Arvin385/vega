"""Rounded glass panel drawn so the outer window can stay fully transparent."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Property, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QWidget

from overlay.look import theme
from overlay.look.colors import PANEL_FILL
from overlay.look.wake_animation import clamp01


class VegaPanel(QFrame):
    RADIUS = 12

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("vegaPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._glow = 0.0

    def _get_glow(self) -> float:
        return self._glow

    def _set_glow(self, value: float) -> None:
        self._glow = float(value)
        self.update()

    glow = Property(float, _get_glow, _set_glow)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0, 0, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, self.RADIUS, self.RADIUS)
        painter.fillPath(path, PANEL_FILL)
        g = clamp01(self._glow)
        if g > 0.02:
            layers = (
                (10.0, int(16 * g)),
                (5.5, int(36 * g)),
                (2.4, int(70 * g)),
            )
            for width, alpha in layers:
                pen = QPen(
                    theme.neon_alpha(alpha),
                    width,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
                painter.setPen(pen)
                painter.drawPath(path)
        border = QColor(theme.panel_border())
        if g > 0.01:
            border.setAlpha(min(255, border.alpha() + int(110 * g)))
        painter.setPen(border)
        painter.drawPath(path)
        rim_a = 34 + int(130 * g)
        painter.setPen(theme.neon_alpha(rim_a))
        inner = self.rect().adjusted(1, 1, -2, -2)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner, self.RADIUS - 1, self.RADIUS - 1)
        painter.drawPath(inner_path)
        top = QPainterPath()
        top.moveTo(rect.left() + self.RADIUS, rect.top() + 0.5)
        top.lineTo(rect.right() - self.RADIUS, rect.top() + 0.5)
        if g > 0.05:
            painter.setPen(theme.hot_core(int(40 + 120 * g)))
            painter.drawPath(top)
            w = theme.whisper()
            painter.setPen(QColor(w.red(), w.green(), w.blue(), int(18 * g)))
            painter.drawPath(top)
        else:
            painter.setPen(theme.whisper())
            painter.drawPath(top)
