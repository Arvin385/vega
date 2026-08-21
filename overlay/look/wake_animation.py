"""Boot animation overlay and neon drawing helpers.

Leave this alone unless you are changing the wake animation. Launcher
behavior lives in gui.py.
"""

from __future__ import annotations

import subprocess
from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    Property,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from overlay.look import theme
from settings.user_preferences import VegaPrefs


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 0.0 if x < edge0 else 1.0
    t = clamp01((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def _draw_soft_light(
    painter: QPainter,
    center: QPointF,
    rx: float,
    ry: float,
    alpha: float,
    *,
    hot: float = 1.0,
) -> None:
    """Volumetric bloom — reads as emitted light, not a stroked line."""
    if alpha <= 0.01 or rx <= 0.5 or ry <= 0.5:
        return
    grad = QRadialGradient(center, max(rx, ry))
    grad.setColorAt(0.0, theme.hot_bloom(int(210 * alpha * hot)))
    grad.setColorAt(0.18, theme.neon_alpha(int(150 * alpha)))
    grad.setColorAt(0.45, theme.neon_alpha(int(48 * alpha)))
    grad.setColorAt(1.0, theme.neon_alpha(0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    painter.drawEllipse(center, rx, ry)


def _draw_neon_stroke(
    painter: QPainter,
    path: QPainterPath,
    *,
    alpha: float,
    core_width: float = 1.6,
) -> None:
    """Layered glow stroke — outer bloom, mid neon, hot core."""
    if alpha <= 0.01:
        return

    layers = (
        (14.0, theme.neon_alpha(int(16 * alpha))),
        (7.0, theme.neon_alpha(int(44 * alpha))),
        (3.2, theme.neon_alpha(int(130 * alpha))),
        (core_width, theme.hot_core(int(230 * alpha))),
    )
    for width, color in layers:
        pen = QPen(
            color,
            width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawPath(path)


def _draw_spike(
    painter: QPainter,
    origin: QPointF,
    end: QPointF,
    *,
    alpha: float,
    core_width: float = 1.4,
) -> None:
    """Single diffraction spike — brightest at the star, fading toward the tip."""
    if alpha <= 0.01:
        return

    dx = end.x() - origin.x()
    dy = end.y() - origin.y()
    segments = 7
    for i in range(segments):
        t0 = i / segments
        t1 = (i + 1) / segments
        seg_a = alpha * (0.5 + 0.5 * (1.0 - (t0 + t1) * 0.5) ** 1.6)
        p0 = QPointF(origin.x() + dx * t0, origin.y() + dy * t0)
        p1 = QPointF(origin.x() + dx * t1, origin.y() + dy * t1)
        path = QPainterPath()
        path.moveTo(p0)
        path.lineTo(p1)
        taper = core_width * (1.0 - t0 * 0.65)
        _draw_neon_stroke(painter, path, alpha=seg_a, core_width=max(0.6, taper))


def _draw_star_cross(
    painter: QPainter,
    center: QPointF,
    *,
    half_h: float,
    half_v: float,
    alpha: float,
    diagonal_scale: float = 0.55,
) -> None:
    """Bright-star diffraction cross (+ primary, faint X secondary)."""
    if alpha <= 0.01:
        return

    _draw_spike(
        painter,
        center,
        QPointF(center.x() - half_h, center.y()),
        alpha=alpha,
        core_width=1.55,
    )
    _draw_spike(
        painter,
        center,
        QPointF(center.x() + half_h, center.y()),
        alpha=alpha,
        core_width=1.55,
    )
    _draw_spike(
        painter,
        center,
        QPointF(center.x(), center.y() - half_v),
        alpha=alpha * 0.92,
        core_width=1.45,
    )
    _draw_spike(
        painter,
        center,
        QPointF(center.x(), center.y() + half_v),
        alpha=alpha * 0.85,
        core_width=1.35,
    )

    d = min(half_h, half_v) * diagonal_scale
    diag_a = alpha * 0.42
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        _draw_spike(
            painter,
            center,
            QPointF(center.x() + sx * d, center.y() + sy * d),
            alpha=diag_a,
            core_width=1.0,
        )


class BootPulseOverlay(QWidget):
    """North-star wake: light rises from the display hardware toward Vega."""

    finished = Signal()
    peakReached = Signal()
    edgeFuel = Signal(float)

    PROFILES = {
        VegaPrefs.ANIM_LONG: {
            "duration_ms": 1380,
            "intensity": 0.72,
            "peak_at": 0.50,
            "fade_ms": 320,
            "glow_ms": 700,
        },
        VegaPrefs.ANIM_SHORT: {
            "duration_ms": 720,
            "intensity": 0.42,
            "peak_at": 0.28,
            "fade_ms": 1,
            "glow_ms": 520,
        },
    }

    def __init__(
        self,
        variant: str = VegaPrefs.ANIM_LONG,
        *,
        bar_rect: Optional[QRectF] = None,
    ):
        super().__init__()
        self._variant = (
            variant if variant in self.PROFILES else VegaPrefs.ANIM_LONG
        )
        profile = self.PROFILES[self._variant]
        self._t = 0.0
        self._peak_emitted = False
        self._peak_at = float(profile["peak_at"])
        self.fade_ms = int(profile["fade_ms"])
        self.glow_ms = int(profile["glow_ms"])
        self._intensity = float(profile["intensity"])
        self._bar_rect = QRectF(bar_rect) if bar_rect is not None else QRectF()

        self.setWindowTitle("")
        self.setWindowIcon(QIcon())
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(int(profile["duration_ms"]))
        if self._variant == VegaPrefs.ANIM_SHORT:
            self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        else:
            self._anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._anim.finished.connect(self._on_finished)

    def _get_progress(self) -> float:
        return self._t

    def _set_progress(self, value: float) -> None:
        self._t = float(value)
        if not self._peak_emitted and self._t >= self._peak_at:
            self._peak_emitted = True
            self.peakReached.emit()
        if self._variant == VegaPrefs.ANIM_SHORT:
            fuel = 0.72 * _smoothstep(0.10, 0.48, self._t) * (
                1.0 - 0.55 * _smoothstep(0.70, 1.0, self._t)
            )
            self.edgeFuel.emit(fuel)
        self.update()

    progress = Property(float, _get_progress, _set_progress)

    def play(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.peakReached.emit()
            self.finished.emit()
            return
        self.setGeometry(screen.geometry())
        self.show()
        self.raise_()
        self._embed()
        self._anim.start()

    def _embed(self) -> None:
        if QGuiApplication.platformName() != "xcb":
            return
        try:
            wid = int(self.winId())
        except Exception:
            return
        subprocess.run(
            [
                "xprop",
                "-id",
                str(wid),
                "-f",
                "_NET_WM_WINDOW_TYPE",
                "32a",
                "-set",
                "_NET_WM_WINDOW_TYPE",
                "_NET_WM_WINDOW_TYPE_NOTIFICATION",
            ],
            check=False,
            capture_output=True,
        )
        subprocess.run(
            [
                "xprop",
                "-id",
                str(wid),
                "-f",
                "_NET_WM_STATE",
                "32a",
                "-set",
                "_NET_WM_STATE",
                "_NET_WM_STATE_SKIP_TASKBAR,_NET_WM_STATE_SKIP_PAGER,_NET_WM_STATE_ABOVE",
            ],
            check=False,
            capture_output=True,
        )

    def _on_finished(self) -> None:
        self.hide()
        self.finished.emit()

    def paintEvent(self, event) -> None:
        if self._variant == VegaPrefs.ANIM_SHORT:
            self._paint_short(event)
        else:
            self._paint_long(event)

    def _paint_short(self, event) -> None:
        t = self._t
        if t <= 0.0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        w = float(self.width())

        if self._bar_rect.width() > 8 and self._bar_rect.height() > 8:
            box = QRectF(self._bar_rect)
        else:
            bw = min(880.0, max(440.0, w - 48.0))
            box = QRectF((w - bw) * 0.5, 6.0, bw, 58.0)

        cx = box.center().x()
        cy = box.center().y()
        radius = 12.0

        envelope = (
            _smoothstep(0.0, 0.12, t)
            * (1.0 - _smoothstep(0.78, 1.0, t))
            * self._intensity
        )
        if envelope <= 0.01:
            return

        gather = _smoothstep(0.0, 0.70, t)
        gather = gather * gather * (3.0 - 2.0 * gather)
        absorb = _smoothstep(0.30, 0.88, t)
        field_a = envelope * (1.0 - absorb * 0.92)

        face = QPainterPath()
        face.addRoundedRect(box, radius, radius)
        outside = QPainterPath()
        outside.addRect(QRectF(self.rect()))
        painter.setClipPath(outside.subtracted(face))

        if field_a > 0.01:
            halo_w = box.width() * (1.35 - 0.4 * gather) + w * 0.05 * (1.0 - gather)
            halo_h = 34.0 + 44.0 * (1.0 - gather)
            _draw_soft_light(
                painter,
                QPointF(cx, box.top() - 6.0),
                halo_w * 0.5,
                halo_h,
                field_a * 0.38,
                hot=0.85,
            )

        if field_a > 0.02:
            reach = (w * 0.20) * (1.0 - gather) + 10.0
            filament_a = field_a * 0.42 * (1.0 - gather * 0.35)
            left_end = QPointF(box.left() - 1.0, cy)
            right_end = QPointF(box.right() + 1.0, cy)
            _draw_spike(
                painter,
                left_end,
                QPointF(box.left() - reach, cy),
                alpha=filament_a,
                core_width=0.95,
            )
            _draw_spike(
                painter,
                right_end,
                QPointF(box.right() + reach, cy),
                alpha=filament_a,
                core_width=0.95,
            )
            top_end = QPointF(cx, box.top() - 1.0)
            _draw_spike(
                painter,
                top_end,
                QPointF(cx, max(0.0, box.top() - 28.0 * (1.0 - gather))),
                alpha=filament_a * 0.5,
                core_width=0.8,
            )

        painter.setClipping(False)

        rim_a = (
            envelope
            * _smoothstep(0.18, 0.48, t)
            * (1.0 - _smoothstep(0.86, 1.0, t))
            * (0.45 + 0.55 * absorb)
        )
        if rim_a > 0.01:
            outer = box.adjusted(-1.5, -1.5, 1.5, 1.5)
            rim = QPainterPath()
            rim.addRoundedRect(outer, radius + 1.0, radius + 1.0)
            _draw_neon_stroke(painter, rim, alpha=rim_a * 0.75, core_width=1.0)

    def _paint_long(self, event) -> None:
        t = self._t
        if t <= 0.0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        cx = w * 0.5

        bottom = h
        top = 0.0
        bezel = max(12.0, h * 0.03)

        envelope = (
            _smoothstep(0.0, 0.07, t)
            * (1.0 - _smoothstep(0.78, 1.0, t))
            * self._intensity
        )
        if envelope <= 0.01:
            return

        chin_raw = _smoothstep(0.0, 0.09, t)
        horiz = 1.0 - (1.0 - chin_raw) ** 2.2
        chin_alpha = envelope * (1.0 - _smoothstep(0.16, 0.38, t))
        if horiz > 0.01 and chin_alpha > 0.01:
            half = (w * 0.46) * horiz

            painter.setPen(Qt.PenStyle.NoPen)
            painter.save()
            painter.translate(cx, bottom)
            painter.scale(1.0, (bezel * 2.0) / max(half, 1.0))
            _draw_soft_light(painter, QPointF(0, 0), half, half, chin_alpha * 0.72, hot=1.0)
            painter.restore()

            seam = QPainterPath()
            seam.moveTo(cx - half, bottom - 1.5)
            seam.lineTo(cx + half, bottom - 1.5)
            _draw_neon_stroke(painter, seam, alpha=chin_alpha * 0.82, core_width=1.35)
            _draw_soft_light(
                painter,
                QPointF(cx, bottom - bezel * 0.3),
                60.0 + 42.0 * horiz,
                bezel * 1.05,
                chin_alpha * 0.55,
            )

        rise = _smoothstep(0.06, 0.50, t)
        if rise > 0.01:
            head_y = bottom + (top + bezel * 0.55 - bottom) * rise
            beacon_a = envelope * (0.4 + 0.6 * (1.0 - _smoothstep(0.55, 0.88, t)))
            tip = 4.0 * rise * (1.0 - rise)

            mid_y = (bottom + head_y) * 0.5
            col_h = max(8.0, bottom - head_y)
            col_w = w * (0.055 + 0.04 * (1.0 - rise * 0.7))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.save()
            painter.translate(cx, mid_y)
            painter.scale(col_w / col_h, 1.0)
            _draw_soft_light(
                painter, QPointF(0, 0), col_h * 0.55, col_h * 0.55, beacon_a * 0.38
            )
            painter.restore()

            spine = QPainterPath()
            spine.moveTo(cx, bottom - bezel * 0.2)
            spine.lineTo(cx, head_y)
            _draw_neon_stroke(painter, spine, alpha=beacon_a * 0.80, core_width=1.2)
            _draw_soft_light(
                painter,
                QPointF(cx, head_y),
                40.0 + 18.0 * rise,
                28.0 + 12.0 * rise,
                beacon_a * (0.55 + 0.25 * tip),
                hot=1.1,
            )

        spread = _smoothstep(0.48, 0.90, t)
        if spread > 0.01:
            star = QPointF(cx, top + bezel * 0.45)
            travel = 0.5 * spread
            star_a = envelope * (1.0 - _smoothstep(0.40, 1.0, spread))

            painter.setPen(Qt.PenStyle.NoPen)
            _draw_soft_light(
                painter,
                star,
                58.0 + 26.0 * spread,
                20.0 + 8.0 * spread,
                star_a * 0.85,
                hot=1.15,
            )
            _draw_soft_light(painter, star, 12.0, 7.0, star_a * 0.95, hot=1.25)

            half_h = (w * 0.5) * travel
            half_v = bezel * (2.4 + 1.8 * spread) + h * 0.032 * spread

            _draw_star_cross(
                painter,
                star,
                half_h=half_h,
                half_v=half_v,
                alpha=star_a * 0.88,
                diagonal_scale=0.48,
            )

            cyan_a = star_a * _smoothstep(0.5, 0.62, t) * (
                1.0 - _smoothstep(0.75, 0.92, t)
            )
            if cyan_a > 0.01:
                accent = theme.whisper()
                cyan = QRadialGradient(star, 22.0)
                cyan.setColorAt(
                    0.0,
                    QColor(accent.red(), accent.green(), accent.blue(), int(48 * cyan_a)),
                )
                cyan.setColorAt(
                    0.45,
                    QColor(accent.red(), accent.green(), accent.blue(), int(12 * cyan_a)),
                )
                cyan.setColorAt(
                    1.0,
                    QColor(accent.red(), accent.green(), accent.blue(), 0),
                )
                painter.setBrush(cyan)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(star, 22.0, 8.0)
