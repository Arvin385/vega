"""Persistent Qt overlay plus localhost HTTP trigger and emergency stop.

Keybind should run show_overlay.sh (POST /trigger). Nuclear kill is
emergency_stop.sh (POST /kill). Start this with `make serve`.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if sys.platform.startswith("linux") and not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from agent.model.language_model import VegaLLM
from desktop.files.home_file_search import FileIndex
from desktop.applications.installed_applications import AppIndex
from overlay.look import theme
from overlay.window import VegaWindow
from settings.config import MODE_LOCAL, QUICK_MODEL, QUICK_TIMEOUT, SERVER_HOST, SERVER_PORT
from settings.user_preferences import VegaPrefs


class TriggerBridge(QObject):
    triggered = Signal()
    shutdown = Signal()
    kill = Signal()
    learn_mark = Signal(str)
    learn_stop = Signal()
    job_fire = Signal(str)


class _Handler(BaseHTTPRequestHandler):
    bridge: TriggerBridge

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[vega-v2] " + (fmt % args) + "\n")

    def _send(self, code: int, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") == "/health":
            self._send(200, b'{"ok":true}')
            return
        self._send(404, b'{"error":"not found"}')

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.rstrip("/")
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        payload: dict = {}
        if raw:
            try:
                parsed = json.loads(raw.decode("utf-8"))
                if isinstance(parsed, dict):
                    payload = parsed
            except (json.JSONDecodeError, UnicodeDecodeError):
                payload = {}
        if path == "/trigger":
            self.bridge.triggered.emit()
            self._send(200, b'{"ok":true,"action":"trigger"}')
            return
        if path == "/kill":
            self.bridge.kill.emit()
            self._send(200, b'{"ok":true,"action":"kill"}')
            return
        if path == "/shutdown":
            self.bridge.shutdown.emit()
            self._send(200, b'{"ok":true,"action":"shutdown"}')
            return
        if path == "/learn/mark":
            note = str(payload.get("note") or payload.get("text") or "")
            self.bridge.learn_mark.emit(note)
            self._send(200, b'{"ok":true,"action":"learn_mark"}')
            return
        if path == "/learn/stop":
            self.bridge.learn_stop.emit()
            self._send(200, b'{"ok":true,"action":"learn_stop"}')
            return
        self._send(404, b'{"error":"not found"}')


def _serve(bridge: TriggerBridge) -> ThreadingHTTPServer:
    _Handler.bridge = bridge
    httpd = ThreadingHTTPServer((SERVER_HOST, SERVER_PORT), _Handler)
    thread = threading.Thread(
        target=httpd.serve_forever,
        name="vega-v2-http",
        daemon=True,
    )
    thread.start()
    return httpd


def _warm_ocr(window: VegaWindow) -> None:
    from tools.screen.screen_text import ScreenContextIndex

    window.set_screen_index(ScreenContextIndex())


def _warm_indexes(app_index: AppIndex, file_index: FileIndex) -> None:
    app_index.start()
    file_index.start()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("vega-v2")
    app.setDesktopFileName("vega-v2")
    app.setQuitOnLastWindowClosed(False)

    theme.set_mode(VegaPrefs.llm_mode())
    llm = VegaLLM(mode=theme.mode(), think=VegaPrefs.thinking_enabled())
    quick_llm = VegaLLM(
        mode=MODE_LOCAL,
        model=QUICK_MODEL,
        think=False,
        timeout=QUICK_TIMEOUT,
    )
    app_index = AppIndex()
    file_index = FileIndex()
    window = VegaWindow(
        llm,
        app_index=app_index,
        file_index=file_index,
        quick_llm=quick_llm,
    )

    bridge = TriggerBridge()
    bridge.triggered.connect(window.activate_for_input, Qt.ConnectionType.QueuedConnection)

    def _on_shutdown() -> None:
        window._shutdown_voice()
        app.quit()

    bridge.shutdown.connect(_on_shutdown, Qt.ConnectionType.QueuedConnection)

    def _on_kill() -> None:
        window.emergency_shutdown()
        QTimer.singleShot(50, app.quit)

    bridge.kill.connect(_on_kill, Qt.ConnectionType.QueuedConnection)
    window.nuclear_kill.connect(_on_kill, Qt.ConnectionType.QueuedConnection)

    from tools.automation.jobs import JobScheduler

    def _on_job(prompt: str) -> None:
        bridge.job_fire.emit(prompt)

    scheduler = JobScheduler(on_fire=_on_job)
    window.job_scheduler = scheduler
    scheduler.start()
    bridge.learn_mark.connect(window._mark_learn, Qt.ConnectionType.QueuedConnection)
    bridge.learn_stop.connect(window._stop_learn, Qt.ConnectionType.QueuedConnection)
    bridge.job_fire.connect(window._on_job_fire, Qt.ConnectionType.QueuedConnection)

    try:
        httpd = _serve(bridge)
    except OSError as exc:
        print(f"Cannot bind {SERVER_HOST}:{SERVER_PORT}: {exc}", file=sys.stderr)
        print("Is Vega v2 already running?", file=sys.stderr)
        return 1

    print(
        f"Vega v2 listening on http://{SERVER_HOST}:{SERVER_PORT}  "
        f"mode={theme.mode()} model={llm.model}",
        flush=True,
    )

    def _on_signal(_signum, _frame) -> None:
        QTimer.singleShot(0, app.quit)

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    QTimer.singleShot(
        200,
        lambda: threading.Thread(
            target=_warm_ocr, args=(window,), name="vega-ocr-warm", daemon=True
        ).start(),
    )
    QTimer.singleShot(
        250,
        lambda: threading.Thread(
            target=_warm_indexes,
            args=(app_index, file_index),
            name="vega-index-warm",
            daemon=True,
        ).start(),
    )

    code = app.exec()
    httpd.shutdown()
    return int(code)


if __name__ == "__main__":
    raise SystemExit(main())
