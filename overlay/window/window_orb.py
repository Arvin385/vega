"""Minimize-to-orb and restore-from-orb for the overlay window."""

from __future__ import annotations

import shutil
import subprocess

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QSize, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut

from overlay.widgets.minimize_control import MinimizeControl
from overlay.widgets.vega_orb import VegaOrb


class WindowOrbMixin:
    _ORB_HOME_SLOP = 20

    def _init_orb(self) -> None:
        self._overlay_minimized = False
        self._skip_snap_place = False
        self._orb_fade: QPropertyAnimation | None = None
        self.minimize_control = MinimizeControl(self.panel)
        self.minimize_control.minimize_requested.connect(self.minimize_to_orb)
        self.orb = VegaOrb()
        self.orb.clicked.connect(self._on_orb_clicked)
        self.orb.escape_pressed.connect(self.dismiss)
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.orb)
        esc.setContext(Qt.ShortcutContext.WindowShortcut)
        esc.activated.connect(self.dismiss)
        self.orb.hide()

    def _place_panel_controls(self) -> None:
        m = 8
        gap = 4
        self.expand_control.move(
            self.panel.width() - self.expand_control.width() - m,
            self.panel.height() - self.expand_control.height() - m,
        )
        self.minimize_control.move(
            self.expand_control.x() - self.minimize_control.width() - gap,
            self.expand_control.y(),
        )
        self.expand_control.raise_()
        self.minimize_control.raise_()

    def _orb_home_pos(self) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        size = self.orb.size()
        if screen is None:
            return QPoint(0, 0)
        geo = screen.geometry()
        x = geo.x() + (geo.width() - size.width()) // 2
        y = geo.y() + self.TOP_GAP
        return QPoint(x, y)

    def _orb_at_home(self) -> bool:
        delta = self.orb.pos() - self._orb_home_pos()
        return delta.manhattanLength() <= self._ORB_HOME_SLOP

    def _embed_orb(self) -> None:
        if QGuiApplication.platformName() != "xcb":
            return
        try:
            wid = int(self.orb.winId())
        except Exception:
            return
        subprocess.run(
            [
                "xprop", "-id", str(wid), "-f", "_NET_WM_WINDOW_TYPE", "32a",
                "-set", "_NET_WM_WINDOW_TYPE", "_NET_WM_WINDOW_TYPE_NOTIFICATION",
            ],
            check=False,
            capture_output=True,
        )
        subprocess.run(
            [
                "xprop", "-id", str(wid), "-f", "_NET_WM_STATE", "32a",
                "-set", "_NET_WM_STATE",
                "_NET_WM_STATE_SKIP_TASKBAR,_NET_WM_STATE_SKIP_PAGER,_NET_WM_STATE_ABOVE",
            ],
            check=False,
            capture_output=True,
        )
        if shutil.which("wmctrl"):
            subprocess.run(
                ["wmctrl", "-i", "-r", str(wid), "-b", "add,skip_taskbar,skip_pager,above"],
                check=False,
                capture_output=True,
            )

    def minimize_to_orb(self) -> None:
        if self._overlay_minimized:
            return
        geo = self.geometry()
        center = geo.center()
        size = self.orb.size()
        pos = QPoint(center.x() - size.width() // 2, center.y() - size.height() // 2)
        self._overlay_minimized = True
        self.hide()
        self._sync_voice_listener()
        self.orb.stop_fly()
        self.orb.move(pos)
        self.orb.show()
        self.orb.raise_()
        self.orb.activateWindow()
        self.orb.setFocus()
        self._embed_orb()

    def _on_orb_clicked(self) -> None:
        if not self._overlay_minimized:
            self.orb.hide()
            return
        if self._orb_at_home():
            self._restore_from_orb(animate=True)
            return
        home = self._orb_home_pos()
        self.orb.fly_to(home, lambda: self._restore_from_orb(animate=True))

    def _restore_from_orb(self, *, animate: bool = True) -> None:
        if not self._overlay_minimized and self.isVisible() and self.orb.isHidden():
            return
        self.orb.stop_fly()
        self.orb.hide()
        self._overlay_minimized = False
        target = self._target_size()
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.show()
            self.focus_prompt()
            self._sync_voice_listener()
            return
        geo = screen.geometry()
        home_x = geo.x() + (geo.width() - target.width()) // 2
        home_y = geo.y() + self.TOP_GAP
        if animate:
            start = QSize(
                max(180, min(target.width(), 320)),
                max(52, min(target.height(), 64)),
            )
            sx = home_x + (target.width() - start.width()) // 2
            self._skip_snap_place = True
            self._restore_after_capture = True
            self.setGeometry(sx, home_y, start.width(), start.height())
            self._fade_overlay_in()
            self.show()
            self.place_top(animate=True)
        else:
            self._restore_after_capture = True
            self.show()
            self.place_top(animate=False)
            if self._opacity is not None:
                self._opacity.setOpacity(1.0)
            self.setWindowOpacity(1.0)
        self.focus_prompt()
        self._sync_voice_listener()

    def _fade_overlay_in(self) -> None:
        if self._orb_fade is not None:
            self._orb_fade.stop()
        if self._opacity is not None:
            self._opacity.setOpacity(0.0)
            anim = QPropertyAnimation(self._opacity, b"opacity", self)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
        else:
            self.setWindowOpacity(0.0)
            anim = QPropertyAnimation(self, b"windowOpacity", self)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._orb_fade = anim
        anim.start()

    def _hide_orb(self) -> None:
        self.orb.stop_fly()
        self.orb.hide()
        self._overlay_minimized = False
        self.setWindowOpacity(1.0)
