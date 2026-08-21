"""Wake animation wiring for the overlay window."""

from __future__ import annotations

import shutil
import subprocess

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF
from PySide6.QtGui import QGuiApplication

from overlay.look.wake_animation import BootPulseOverlay
from settings.user_preferences import VegaPrefs


class WindowBootMixin:
    def _bar_overlay_rect(self) -> QRectF:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QRectF()
        origin = screen.geometry().topLeft()
        top_left = self.panel.mapToGlobal(QPoint(0, 0))
        return QRectF(
            float(top_left.x() - origin.x()),
            float(top_left.y() - origin.y()),
            float(self.panel.width()),
            float(self.panel.height()),
        )

    def _will_boot_short(self) -> bool:
        s = VegaPrefs._settings()
        if not s.value(VegaPrefs.KEY_WELCOME, False, type=bool):
            return False
        return VegaPrefs.animation_preference() == VegaPrefs.ANIM_SHORT

    def _will_boot_none(self) -> bool:
        s = VegaPrefs._settings()
        if not s.value(VegaPrefs.KEY_WELCOME, False, type=bool):
            return False
        return VegaPrefs.animation_preference() == VegaPrefs.ANIM_NONE

    def _finish_boot_without_overlay(self) -> None:
        if self._opacity is not None:
            self._opacity.setOpacity(1.0)
        self.panel.glow = 0.16
        self._apply_shadow()
        self.focus_prompt()

    def _start_boot_sequence(self):
        if self._boot_played:
            return
        self._boot_played = True
        variant = VegaPrefs.resolve_boot_variant()
        if variant == VegaPrefs.ANIM_NONE:
            self._finish_boot_without_overlay()
            return
        if variant == VegaPrefs.ANIM_SHORT and self._opacity is not None:
            self._opacity.setOpacity(1.0)
        overlay = BootPulseOverlay(variant, bar_rect=self._bar_overlay_rect())
        self._boot_overlay = overlay
        overlay.peakReached.connect(self._on_boot_peak)
        overlay.finished.connect(self._on_boot_finished)
        if variant == VegaPrefs.ANIM_SHORT:
            overlay.edgeFuel.connect(self._on_edge_fuel)
        overlay.play()

    def _on_edge_fuel(self, amount: float) -> None:
        if (
            self._glow_anim is not None
            and self._glow_anim.state() == QPropertyAnimation.State.Running
        ):
            return
        target = float(amount)
        current = self.panel.glow
        self.panel.glow = current + (target - current) * 0.35

    def _on_boot_peak(self):
        fade_ms = 320
        glow_ms = 700
        is_short = False
        if self._boot_overlay is not None:
            fade_ms = self._boot_overlay.fade_ms
            glow_ms = self._boot_overlay.glow_ms
            is_short = self._boot_overlay._variant == VegaPrefs.ANIM_SHORT
        if not is_short and self._opacity is not None:
            if self._fade_anim is not None:
                self._fade_anim.stop()
            self._fade_anim = QPropertyAnimation(self._opacity, b"opacity", self)
            self._fade_anim.setStartValue(self._opacity.opacity())
            self._fade_anim.setEndValue(1.0)
            self._fade_anim.setDuration(max(1, fade_ms))
            self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._fade_anim.start()
        if self._glow_anim is not None:
            self._glow_anim.stop()
        self._glow_anim = QPropertyAnimation(self.panel, b"glow", self)
        start_glow = self.panel.glow if is_short else 0.0
        peak_glow = 1.0 if not is_short else max(0.7, start_glow)
        self._glow_anim.setStartValue(start_glow)
        self._glow_anim.setKeyValueAt(0.4, peak_glow)
        self._glow_anim.setEndValue(0.2 if is_short else 0.22)
        self._glow_anim.setDuration(glow_ms)
        self._glow_anim.setEasingCurve(
            QEasingCurve.Type.InOutSine if is_short else QEasingCurve.Type.OutCubic
        )
        self._glow_anim.start()
        self.focus_prompt()

    def _on_boot_finished(self):
        if self._opacity is not None:
            self._opacity.setOpacity(1.0)
        self._apply_shadow()
        if self._boot_overlay is not None:
            self._boot_overlay.deleteLater()
            self._boot_overlay = None
        self.focus_prompt()

    def _pulse_capture_then(self, on_ready) -> None:
        if self._capture_glow_anim is not None:
            self._capture_glow_anim.stop()
        if self._glow_anim is not None:
            self._glow_anim.stop()
        start = max(0.16, float(self.panel.glow))
        anim = QPropertyAnimation(self.panel, b"glow", self)
        anim.setDuration(220)
        anim.setStartValue(start)
        anim.setKeyValueAt(0.4, 1.0)
        anim.setEndValue(0.55)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _finish() -> None:
            self._capture_glow_anim = None
            on_ready()

        anim.finished.connect(_finish)
        self._capture_glow_anim = anim
        anim.start()

    def _settle_after_capture(self) -> None:
        if self._capture_glow_anim is not None:
            self._capture_glow_anim.stop()
        anim = QPropertyAnimation(self.panel, b"glow", self)
        anim.setDuration(320)
        anim.setStartValue(max(0.55, float(self.panel.glow)))
        anim.setEndValue(0.18)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._capture_glow_anim = anim
        anim.start()

    def _embed_window(self):
        if QGuiApplication.platformName() != "xcb":
            return
        try:
            wid = int(self.winId())
        except Exception:
            return
        subprocess.run(
            ["xprop", "-id", str(wid), "-f", "_NET_WM_WINDOW_TYPE", "32a",
             "-set", "_NET_WM_WINDOW_TYPE", "_NET_WM_WINDOW_TYPE_NOTIFICATION"],
            check=False, capture_output=True,
        )
        subprocess.run(
            ["xprop", "-id", str(wid), "-f", "_NET_WM_STATE", "32a",
             "-set", "_NET_WM_STATE",
             "_NET_WM_STATE_SKIP_TASKBAR,_NET_WM_STATE_SKIP_PAGER,_NET_WM_STATE_ABOVE"],
            check=False, capture_output=True,
        )
        if shutil.which("wmctrl"):
            subprocess.run(
                ["wmctrl", "-i", "-r", str(wid), "-b", "add,skip_taskbar,skip_pager,above"],
                check=False, capture_output=True,
            )
