"""Persistent jobs: timers, clock times, file watches, window watches."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from uuid import uuid4

from settings.config import JOBS_PATH

OnFire = Callable[[str], None]


def _now() -> float:
    return time.time()


def load_jobs() -> list[dict]:
    if not JOBS_PATH.exists():
        return []
    try:
        data = json.loads(JOBS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(data, list):
        return data
    return data.get("jobs") or []


def save_jobs(jobs: list[dict]) -> None:
    JOBS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = JOBS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
    tmp.replace(JOBS_PATH)


def add_job(kind: str, prompt: str, **extra) -> dict:
    job = {
        "id": uuid4().hex[:10],
        "kind": kind,
        "prompt": prompt,
        "created": _now(),
        "enabled": True,
        **extra,
    }
    jobs = load_jobs()
    jobs.append(job)
    save_jobs(jobs)
    return job


def remove_job(job_id: str) -> bool:
    jobs = load_jobs()
    kept = [j for j in jobs if str(j.get("id")) != job_id]
    if len(kept) == len(jobs):
        return False
    save_jobs(kept)
    return True


def get_job(job_id: str) -> Optional[dict]:
    for job in load_jobs():
        if str(job.get("id")) == job_id:
            return job
    return None


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _window_match(needle: str) -> bool:
    q = needle.lower()
    if not q:
        return False
    try:
        out = subprocess.run(
            ["wmctrl", "-lx"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        ).stdout or ""
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    for line in out.splitlines():
        if q in line.lower():
            return True
    return False


class JobScheduler:
    def __init__(self, on_fire: OnFire) -> None:
        self.on_fire = on_fire
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._in_flight = threading.Event()
        self._last_mtime: dict[str, float] = {}
        self._window_seen: dict[str, bool] = {}
        self._cooldown: dict[str, float] = {}

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="vega-jobs", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def cancel_in_flight(self) -> None:
        self._in_flight.clear()

    def _loop(self) -> None:
        while not self._stop.wait(1.0):
            try:
                self._tick()
            except Exception:
                continue

    def _tick(self) -> None:
        jobs = load_jobs()
        changed = False
        now = _now()
        for job in list(jobs):
            if not job.get("enabled", True):
                continue
            jid = str(job.get("id"))
            if self._cooldown.get(jid, 0) > now:
                continue
            kind = job.get("kind")
            fired = False
            if kind == "timer":
                due = float(job.get("created") or 0) + float(job.get("seconds") or 0)
                if now >= due:
                    fired = True
                    job["enabled"] = False
                    changed = True
            elif kind == "at":
                when = str(job.get("when") or "")
                try:
                    target = datetime.fromisoformat(when)
                    if datetime.now().astimezone() >= target.astimezone():
                        fired = True
                        job["enabled"] = False
                        changed = True
                except ValueError:
                    continue
            elif kind == "watch_file":
                path = str(job.get("path") or "")
                current = _mtime(path)
                prev = self._last_mtime.get(jid)
                if prev is None:
                    self._last_mtime[jid] = current
                elif current and current != prev:
                    self._last_mtime[jid] = current
                    fired = True
                    self._cooldown[jid] = now + float(job.get("cooldown") or 5)
            elif kind == "watch_window":
                needle = str(job.get("match") or job.get("title") or "")
                present = _window_match(needle)
                was = self._window_seen.get(jid, False)
                self._window_seen[jid] = present
                if present and not was:
                    fired = True
                    self._cooldown[jid] = now + float(job.get("cooldown") or 30)
            if fired:
                prompt = str(job.get("prompt") or f"Job {jid} fired.")
                message = f"Job {jid} ({kind}) fired: {prompt}"
                self._in_flight.set()
                try:
                    self.on_fire(message)
                finally:
                    self._in_flight.clear()
        if changed:
            save_jobs(jobs)
