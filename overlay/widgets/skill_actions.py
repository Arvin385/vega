"""Glass action row for skill test / accept / edit / delete."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget

_MODES = {
    "test_new": ("test",),
    "review": ("accept", "edit", "delete"),
    "review_edit": ("accept", "again", "delete"),
}

_LABELS = {
    "test": "Test New Skill",
    "accept": "Accept skill",
    "edit": "Edit Skill",
    "delete": "Delete Skill",
    "again": "Test Again",
}


class SkillActions(QFrame):
    activated = Signal(str)
    ROW_H = 38

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("vegaSkillActions")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._mode = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 2)
        layout.setSpacing(8)
        self._buttons: dict[str, QPushButton] = {}
        for key, label in _LABELS.items():
            button = QPushButton(label, self)
            button.setObjectName("vegaSkillAction")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _=False, k=key: self.activated.emit(k))
            layout.addWidget(button)
            self._buttons[key] = button
        layout.addStretch(1)
        self.hide()

    def content_height(self) -> int:
        if self.isHidden() or not self._mode:
            return 0
        return self.ROW_H

    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in _MODES else ""
        visible = _MODES.get(self._mode, ())
        for key, button in self._buttons.items():
            button.setVisible(key in visible)
        if visible:
            self.show()
        else:
            self.hide()
