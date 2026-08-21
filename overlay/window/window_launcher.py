"""/open and /search result handling for the overlay window."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from desktop.files.home_file_search import FileEntry
from desktop.applications.installed_applications import AppEntry, raise_matching_window
from overlay.widgets.launcher_icons import app_icon_for, file_icon_for


class WindowLauncherMixin:
    def _hide_results_panel(self) -> None:
        self.results.clear()
        self._pending_open_query = None
        self._pending_search_query = None

    def _show_app_results(self, query: str) -> None:
        self._pending_search_query = None
        self._pending_open_query = query
        self.response.hide()
        self.response.clear()
        self.activity.hide()
        if not self.app_index.ready:
            self._show_status("Indexing apps…")
            self.results.clear()
            self.app_index.when_ready(lambda: self._open_index_ready.emit(query))
            return
        hits = self.app_index.search(query)
        if not hits:
            self._show_status("No matches")
            self.results.clear()
            return
        rows = [
            (app_icon_for(e), e.name, e.generic_name or e.app_id, e) for e in hits
        ]
        self.results.set_rows(rows)
        self.place_top(animate=True)

    def _refresh_open_if_pending(self, query: str) -> None:
        if self._pending_open_query != query:
            return
        self._show_app_results(query)

    def _show_file_results(self, query: str) -> None:
        self._pending_open_query = None
        self._pending_search_query = query
        self.response.hide()
        self.response.clear()
        self.activity.hide()
        if not self.file_index.ready:
            self._show_status("Indexing files…")
            self.results.clear()
            self.file_index.when_ready(lambda: self._search_index_ready.emit(query))
            return
        hits = self.file_index.search(query)
        if not hits:
            self._show_status("No matches")
            self.results.clear()
            return
        home = os.path.expanduser("~")
        rows = []
        for e in hits:
            path = e.path
            display = "~" + path[len(home) :] if path.startswith(home + os.sep) else path
            rows.append((file_icon_for(e), e.name, display, e))
        self.results.set_rows(rows)
        self.place_top(animate=True)

    def _refresh_search_if_pending(self, query: str) -> None:
        if self._pending_search_query != query:
            return
        self._show_file_results(query)

    def _schedule_window_raise(self, hints: list[str]) -> None:
        delays_ms = (120, 350, 700, 1400, 2400)

        def _attempt(remaining: tuple[int, ...]) -> None:
            if raise_matching_window(hints):
                return
            if not remaining:
                return
            delay, *rest = remaining
            QTimer.singleShot(delay, lambda: _attempt(tuple(rest)))

        QTimer.singleShot(delays_ms[0], lambda: _attempt(delays_ms[1:]))

    def _on_result_activated(self, payload: object) -> None:
        if isinstance(payload, AppEntry):
            hints = [payload.name, payload.app_id]
            if payload.desktop_path:
                stem = Path(payload.desktop_path).stem
                hints.extend([stem, stem.replace("-", " "), stem.replace("_", " ")])
            if payload.exec_cmd:
                argv0 = payload.exec_cmd.split()[0]
                hints.append(Path(argv0).name)
            self._pending_open_query = None
            self.results.clear()
            self.dismiss()
            QApplication.processEvents()
            ok = self.app_index.launch(payload)
            if not ok:
                self.app_index.remove(payload)
                self.show()
                self.place_top(animate=False)
                self._show_app_results(payload.name)
                self.focus_prompt()
                return
            self._schedule_window_raise(hints)
            return
        if isinstance(payload, FileEntry):
            hints = [payload.name, Path(payload.path).stem, payload.parent_name]
            if payload.is_dir:
                hints.extend(["dolphin", "nautilus", "thunar", "nemo", "pcmanfm"])
            self._pending_search_query = None
            self.results.clear()
            self.dismiss()
            QApplication.processEvents()
            ok = self.file_index.open_path(payload)
            if not ok:
                self.file_index.remove(payload)
                self.show()
                self.place_top(animate=False)
                self._show_file_results(payload.name)
                self.focus_prompt()
                return
            self._schedule_window_raise(hints)
