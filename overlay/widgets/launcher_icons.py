"""Icons for /open and /search result rows."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from desktop.files.home_file_search import FileEntry
from desktop.applications.installed_applications import AppEntry


def _icon_from_name(name: str, fallbacks: tuple[str, ...] = ()) -> QIcon:
    if name:
        if os.path.isabs(name) and os.path.isfile(name):
            icon = QIcon(name)
            if not icon.isNull():
                return icon
        icon = QIcon.fromTheme(name)
        if not icon.isNull():
            return icon
    for fb in fallbacks:
        icon = QIcon.fromTheme(fb)
        if not icon.isNull():
            return icon
    return QIcon()


def _paint_glyph_icon(*, folder: bool) -> QIcon:
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if folder:
        painter.setBrush(QColor(210, 180, 90))
        painter.setPen(QPen(QColor(120, 95, 40), 2))
        tab = QPainterPath()
        tab.moveTo(8, 22)
        tab.lineTo(8, 18)
        tab.quadTo(8, 14, 12, 14)
        tab.lineTo(28, 14)
        tab.quadTo(32, 14, 34, 18)
        tab.lineTo(56, 18)
        tab.quadTo(58, 18, 58, 20)
        tab.lineTo(58, 22)
        tab.closeSubpath()
        painter.drawPath(tab)
        painter.drawRoundedRect(8, 22, 48, 34, 4, 4)
    else:
        painter.setBrush(QColor(230, 232, 220))
        painter.setPen(QPen(QColor(120, 124, 100), 2))
        page = QPainterPath()
        page.moveTo(16, 8)
        page.lineTo(40, 8)
        page.lineTo(50, 18)
        page.lineTo(50, 56)
        page.lineTo(16, 56)
        page.closeSubpath()
        painter.drawPath(page)
        painter.setPen(QPen(QColor(120, 124, 100), 2))
        painter.drawLine(40, 8, 40, 18)
        painter.drawLine(40, 18, 50, 18)
        painter.setPen(QPen(QColor(160, 164, 140), 2))
        for y in (28, 36, 44):
            painter.drawLine(24, y, 42, y)
    painter.end()
    return QIcon(pm)


def app_icon_for(entry: AppEntry) -> QIcon:
    icon = _icon_from_name(
        entry.icon_name,
        fallbacks=(
            "application-x-executable",
            "exec",
            "system-run",
            "application-default-icon",
        ),
    )
    if icon.isNull():
        return _paint_glyph_icon(folder=False)
    return icon


def file_icon_for(entry: FileEntry) -> QIcon:
    if entry.is_dir:
        icon = _icon_from_name(
            "folder",
            fallbacks=("inode-directory", "folder-open", "document-open"),
        )
        return icon if not icon.isNull() else _paint_glyph_icon(folder=True)
    icon = _icon_from_name(
        "text-x-generic",
        fallbacks=("text-plain", "application-octet-stream", "document"),
    )
    return icon if not icon.isNull() else _paint_glyph_icon(folder=False)
