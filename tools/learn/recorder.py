"""Watch-and-learn recorder: AT-SPI + window snapshots, plus marked steps."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from settings.config import LEARN_DIR


def _now() -> float:
    return time.time()


class LearnRecorder:
    def __init__(self) -> None:
        self.topic = ""
        self.active = False
        self.events: list[dict] = []
        self.steps: list[dict] = []
        self.started = 0.0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_sig = ""
        self.path: Optional[Path] = None

    def start(self, topic: str) -> None:
        self.stop()
        self.topic = (topic or "").strip()
        self.active = True
        self.events = []
        self.steps = []
        self.started = _now()
        self._last_sig = ""
        LEARN_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        self.path = LEARN_DIR / f"{stamp}.json"
        self._append(
            {
                "t": 0,
                "kind": "start",
                "topic": self.topic,
            }
        )
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="vega-learn", daemon=True)
        self._thread.start()

    def mark(self, note: str = "", voice: str = "") -> dict:
        snap = self._snapshot()
        step = {
            "t": round(_now() - self.started, 2),
            "kind": "mark",
            "note": (note or "").strip(),
            "voice": (voice or "").strip(),
            **snap,
        }
        self.steps.append(step)
        self._append(step)
        return step

    def stop(self) -> dict:
        self.active = False
        self._stop.set()
        payload = self.as_dict()
        if self.path is not None:
            try:
                self.path.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except OSError:
                pass
        return payload

    def as_dict(self) -> dict:
        return {
            "topic": self.topic,
            "started": self.started,
            "events": list(self.events),
            "steps": list(self.steps),
        }

    def format_trace(self, *, max_chars: int = 12000) -> str:
        lines = [
            f"Watch-and-learn trace. Topic: {self.topic or '(untitled)'}",
            "Write a Vega skill from this demonstration.",
            "Prefer named tools (context, files, browser, screen_interact click_element / set_text).",
            "Do not use raw pixel coordinates unless a step has no accessible/DOM target.",
            "Skip password fields. Do not store clipboard.",
            "",
            "## Marked steps (skeleton)",
        ]
        if not self.steps:
            lines.append("(none — infer from the event trace)")
        for i, step in enumerate(self.steps, start=1):
            lines.append(
                f"{i}. t={step.get('t')}s  {step.get('app') or ''}  "
                f"{step.get('role') or ''} “{step.get('name') or ''}”"
            )
            if step.get("note"):
                lines.append(f"   note: {step['note']}")
            if step.get("voice"):
                lines.append(f"   said: {step['voice']}")
            if step.get("title"):
                lines.append(f"   window: {step['title']}")
        lines.append("")
        lines.append("## Event trace")
        for ev in self.events[-200:]:
            if ev.get("kind") == "mark":
                continue
            bit = (
                f"- t={ev.get('t')}s {ev.get('kind')}  "
                f"{ev.get('app') or ''} {ev.get('role') or ''} "
                f"“{ev.get('name') or ''}” {ev.get('title') or ''}"
            )
            lines.append(bit.strip())
        text = "\n".join(lines)
        if len(text) > max_chars:
            return text[:max_chars] + "\n… truncated"
        return text

    def _loop(self) -> None:
        while not self._stop.wait(0.35):
            if not self.active:
                return
            try:
                snap = self._snapshot()
            except Exception:
                continue
            sig = f"{snap.get('title')}|{snap.get('role')}|{snap.get('name')}|{snap.get('app')}"
            if sig == self._last_sig:
                continue
            self._last_sig = sig
            event = {"t": round(_now() - self.started, 2), "kind": "focus", **snap}
            if event.get("password"):
                event["name"] = "[password]"
                event["text"] = ""
            self._append(event)

    def _snapshot(self) -> dict:
        from tools.screen.atspi_tree import focused_summary
        from tools.context.context_tool import snapshot as context_snapshot

        summary = focused_summary()
        ctx = context_snapshot()
        title = ""
        wm_class = ""
        for line in ctx.splitlines():
            if line.startswith("title:"):
                title = line.split(":", 1)[1].strip()
            elif line.startswith("class:"):
                wm_class = line.split(":", 1)[1].strip()
        return {
            "title": title,
            "app": wm_class,
            "role": summary.get("role") or "",
            "name": "" if summary.get("password") else (summary.get("name") or ""),
            "ref": summary.get("ref") or "",
            "password": bool(summary.get("password")),
            "x": summary.get("x"),
            "y": summary.get("y"),
            "w": summary.get("w"),
            "h": summary.get("h"),
        }

    def _append(self, event: dict) -> None:
        self.events.append(event)
        if self.path is None:
            return
        try:
            self.path.write_text(
                json.dumps(self.as_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass
