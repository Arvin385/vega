"""Track processes started by this Vega session so nuclear kill can stop them."""

from __future__ import annotations

import os
import signal
import threading

_lock = threading.Lock()
_pids: set[int] = set()


def register(pid: int) -> None:
    if pid <= 0:
        return
    with _lock:
        _pids.add(int(pid))


def unregister(pid: int) -> None:
    with _lock:
        _pids.discard(int(pid))


def snapshot() -> list[int]:
    with _lock:
        return sorted(_pids)


def kill_all() -> list[int]:
    """SIGTERM then SIGKILL each session process group. Returns pids touched."""
    pids = snapshot()
    touched: list[int] = []
    for pid in pids:
        try:
            os.killpg(pid, signal.SIGTERM)
            touched.append(pid)
        except ProcessLookupError:
            unregister(pid)
        except Exception:
            try:
                os.kill(pid, signal.SIGTERM)
                touched.append(pid)
            except Exception:
                unregister(pid)
    # Give them a moment, then force.
    import time

    time.sleep(0.15)
    for pid in snapshot():
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception:
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass
        unregister(pid)
    return touched
