"""Always-on-top neon V orb used when the overlay is minimized."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtGui import QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from overlay.look import theme
from overlay.look.colors import PANEL_FILL


class VegaOrb(QWidget):
    clicked = Signal()
    escape_pressed = Signal()
    SIZE = 56
    DRAG_SLOP = 8

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("vegaOrb")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeUtility, True)
        self.setFixedSize(QSize(self.SIZE, self.SIZE))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._press = QPoint()
        self._origin = QPoint()
        self._dragged = False
        self._fly: Optional[QPropertyAnimation] = None
        self._on_fly_done: Optional[Callable[[], None]] = None

    def stop_fly(self) -> None:
        self._on_fly_done = None
        if self._fly is not None:
            anim = self._fly
            self._fly = None
            anim.stop()

    def fly_to(self, pos: QPoint, on_done: Optional[Callable[[], None]] = None) -> None:
        self.stop_fly()
        if self.pos() == pos:
            if on_done is not None:
                on_done()
            return
        self._on_fly_done = on_done
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setDuration(220)
        anim.setStartValue(self.pos())
        anim.setEndValue(pos)
        anim.finished.connect(self._fly_finished)
        self._fly = anim
        anim.start()

    def _fly_finished(self) -> None:
        self._fly = None
        done = self._on_fly_done
        self._on_fly_done = None
        if done is not None:
            done()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.stop_fly()
        self._press = event.globalPosition().toPoint()
        self._origin = self.pos()
        self._dragged = False
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        now = event.globalPosition().toPoint()
        delta = now - self._press
        if not self._dragged and delta.manhattanLength() < self.DRAG_SLOP:
            return
        self._dragged = True
        self.move(self._origin + delta)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        dragged = self._dragged
        self._dragged = False
        event.accept()
        if not dragged:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.escape_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = self.rect().adjusted(6, 6, -6, -6)
        path = QPainterPath()
        path.addEllipse(rect)
        painter.fillPath(path, PANEL_FILL)
        for width, alpha in ((10.0, 28), (5.5, 70), (2.2, 140)):
            painter.setPen(
                QPen(
                    theme.neon_alpha(alpha),
                    width,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawPath(path)
        painter.setPen(QPen(theme.neon_alpha(200), 1.4))
        painter.drawPath(path)
        font = QFont("Source Sans 3", 22)
        font.setWeight(QFont.Weight.DemiBold)
        if not font.exactMatch():
            font = QFont("Source Sans Pro", 22)
            font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(theme.neon())
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "V")
