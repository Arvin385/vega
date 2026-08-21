"""Cooperative cancel for the agent loop, HTTP stream, and foreground tools."""

from __future__ import annotations

import os
import signal
import threading
from typing import Optional


class AgentCancel:
    """Shared stop flag. Safe to call request() from the Qt thread."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._http_response = None
        self._foreground_proc = None

    def reset(self) -> None:
        self._event.clear()
        with self._lock:
            self._http_response = None
            self._foreground_proc = None

    @property
    def requested(self) -> bool:
        return self._event.is_set()

    def attach_http(self, response) -> None:
        with self._lock:
            self._http_response = response
        if self.requested:
            self._close_http()

    def detach_http(self) -> None:
        with self._lock:
            self._http_response = None

    def attach_process(self, proc) -> None:
        with self._lock:
            self._foreground_proc = proc
        if self.requested:
            self._kill_process()

    def detach_process(self) -> None:
        with self._lock:
            self._foreground_proc = None

    def request(self) -> None:
        self._event.set()
        self._close_http()
        self._kill_process()

    def _close_http(self) -> None:
        with self._lock:
            response = self._http_response
            self._http_response = None
        if response is None:
            return
        try:
            response.close()
        except Exception:
            pass

    def _kill_process(self) -> None:
        with self._lock:
            proc = self._foreground_proc
            self._foreground_proc = None
        if proc is None:
            return
        pid = getattr(proc, "pid", None)
        if not pid:
            return
        try:
            os.killpg(pid, signal.SIGTERM)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


STOP_COMMANDS = frozenset({"stop", "/stop"})


def is_stop_command(text: str) -> bool:
    return (text or "").strip().lower() in STOP_COMMANDS
