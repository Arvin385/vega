"""Clickable /open and /search result rows, plus the muted Quick strip."""

from __future__ import annotations

from typing import Optional

from overlay.look.colors import RESPONSE
from overlay.look.markdown_html import markdown_to_qt_html

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class ResultsList(QFrame):
    activated = Signal(object)
    ROW_H = 48
    MAX_VISIBLE = 6

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("vegaResults")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(0)
        self._list = QListWidget()
        self._list.setObjectName("vegaResultsList")
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.itemClicked.connect(self._on_item_clicked)
        self._list.itemActivated.connect(self._on_item_clicked)
        layout.addWidget(self._list)
        self.hide()

    def content_height(self) -> int:
        if self.isHidden() or self._list.count() == 0:
            return 0
        n = min(self._list.count(), self.MAX_VISIBLE)
        return 6 + n * self.ROW_H

    def has_items(self) -> bool:
        return (not self.isHidden()) and self._list.count() > 0

    def clear(self) -> None:
        self._list.clear()
        self.hide()

    def move_selection(self, delta: int) -> None:
        if self._list.count() == 0:
            return
        row = self._list.currentRow()
        if row < 0:
            row = 0
        row = (row + delta) % self._list.count()
        self._list.setCurrentRow(row)
        item = self._list.item(row)
        if item is not None:
            self._list.scrollToItem(item)

    def activate_current(self) -> bool:
        item = self._list.currentItem()
        if item is None and self._list.count() > 0:
            self._list.setCurrentRow(0)
            item = self._list.currentItem()
        if item is None:
            return False
        payload = item.data(Qt.ItemDataRole.UserRole)
        if payload is None:
            return False
        self.activated.emit(payload)
        return True

    def set_rows(self, rows: list[tuple[QIcon, str, str, object]]) -> None:
        self._list.clear()
        if not rows:
            self.hide()
            return
        for icon, title, subtitle, payload in rows:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, payload)
            item.setSizeHint(QSize(0, self.ROW_H))
            self._list.addItem(item)
            row = QWidget()
            row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            row_l = QHBoxLayout(row)
            row_l.setContentsMargins(8, 4, 10, 4)
            row_l.setSpacing(12)
            icon_lbl = QLabel()
            icon_lbl.setFixedSize(32, 32)
            icon_lbl.setPixmap(icon.pixmap(32, 32))
            icon_lbl.setObjectName("vegaResultIcon")
            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(1)
            title_lbl = QLabel(title)
            title_lbl.setObjectName("vegaResultTitle")
            sub_lbl = QLabel(subtitle)
            sub_lbl.setObjectName("vegaResultSub")
            sub_lbl.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            text_col.addWidget(title_lbl)
            text_col.addWidget(sub_lbl)
            row_l.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
            row_l.addLayout(text_col, 1)
            self._list.setItemWidget(item, row)
        visible = min(len(rows), self.MAX_VISIBLE)
        self._list.setFixedHeight(visible * self.ROW_H)
        self._list.setCurrentRow(0)
        first = self._list.item(0)
        if first is not None:
            self._list.scrollToItem(first)
        self.show()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        payload = item.data(Qt.ItemDataRole.UserRole)
        if payload is not None:
            self.activated.emit(payload)


class QuickStrip(QFrame):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("vegaQuickStrip")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 6, 2, 4)
        layout.setSpacing(12)
        self._tag = QLabel("Quick")
        self._tag.setObjectName("vegaQuickTag")
        self._body = QLabel("")
        self._body.setObjectName("vegaQuickBody")
        self._body.setWordWrap(True)
        self._body.setTextFormat(Qt.TextFormat.RichText)
        self._body.setOpenExternalLinks(True)
        self._body.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        layout.addWidget(self._tag, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self._body, 1)
        self.hide()

    def content_height(self) -> int:
        if self.isHidden() or not self._body.text().strip():
            return 0
        return max(44, self.sizeHint().height())

    def clear(self) -> None:
        self._body.setText("")
        self.hide()

    def set_answer(self, text: str) -> None:
        body = text.strip()
        if not body:
            self.clear()
            return
        self._body.setText(markdown_to_qt_html(body, color=RESPONSE.name()))
        self.show()
