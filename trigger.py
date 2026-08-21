#!/usr/bin/env python3
"""Open the Vega v2 overlay by POSTing to the local server.

Bind a key to this file. If the server is not up yet, it will be started.
Stdlib only — safe to run with system python3.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST = os.environ.get("VEGA_V2_HOST", "127.0.0.1")
PORT = int(os.environ.get("VEGA_V2_PORT", "8472"))
BASE = f"http://{HOST}:{PORT}"


def _request(path: str, method: str = "GET", timeout: float = 2.0) -> int:
    req = urllib.request.Request(
        BASE + path,
        data=b"{}" if method == "POST" else None,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return int(response.status)


def healthy() -> bool:
    try:
        return _request("/health", "GET") == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def trigger() -> None:
    _request("/trigger", "POST", timeout=3.0)


def start_server() -> None:
    script = ROOT / "show_overlay.sh"
    if not script.is_file():
        raise SystemExit(f"missing {script}")
    subprocess.Popen(  # noqa: S603
        ["/bin/bash", str(script), "--serve"],
        cwd=str(ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )


def main() -> int:
    if not healthy():
        start_server()
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            if healthy():
                break
            time.sleep(0.2)
        else:
            print("Vega v2 server did not become ready.", file=sys.stderr)
            print("Start it with: make serve", file=sys.stderr)
            return 1
    try:
        trigger()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"trigger failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
