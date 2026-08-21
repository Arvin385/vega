"""Active window, selection, clipboard, and inferred project."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from agent.runtime.registry import ToolContext, ToolError

_SECRET_RE = re.compile(
    r"(?i)(api[_-]?key|secret|token|password|passwd|bearer|authorization)"
    r"\s*[:=]\s*\S+"
)
_LONG_TOKEN_RE = re.compile(r"\b[A-Za-z0-9_\-+/=]{40,}\b")
_BROWSER_HINTS = (
    "brave",
    "firefox",
    "chrom",
    "chromium",
    "vivaldi",
    "opera",
    "librewolf",
    "zen",
)


class ContextError(ToolError):
    """Raised when context capture fails."""


def _run(args: list[str], *, timeout: float = 4.0) -> str:
    try:
        completed = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    if completed.returncode != 0:
        return ""
    return (completed.stdout or "").strip()


def _redact(text: str, *, limit: int = 400) -> str:
    raw = text.replace("\x00", "")
    if _SECRET_RE.search(raw) or _LONG_TOKEN_RE.search(raw):
        return "[redacted]"
    compact = " ".join(raw.split())
    if len(compact) > limit:
        return compact[: limit - 1] + "…"
    return compact


def _clipboard(selection: str = "clipboard") -> str:
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    if wayland and shutil.which("wl-paste"):
        args = ["wl-paste", "-n"]
        if selection == "primary":
            args.append("-p")
        return _run(args)
    if shutil.which("xclip"):
        return _run(["xclip", "-selection", selection, "-o"])
    if shutil.which("xsel"):
        flag = "-b" if selection == "clipboard" else "-p"
        return _run(["xsel", flag, "-o"])
    return ""


def _git_root(start: Path) -> Optional[Path]:
    cur = start if start.is_dir() else start.parent
    for parent in [cur, *cur.parents]:
        if (parent / ".git").exists():
            return parent
        if parent == parent.parent:
            break
    return None


def _proc_cwd(pid: int) -> Optional[Path]:
    try:
        return Path(f"/proc/{pid}/cwd").resolve()
    except OSError:
        return None


def _project_from_title(title: str) -> str:
    # Cursor / VS Code / Kate: "file — folder — Editor"
    parts = re.split(r"\s+[—–\-|]\s+", title)
    if len(parts) >= 2:
        candidate = parts[-2].strip() if len(parts) >= 3 else parts[-1].strip()
        if candidate and candidate.lower() not in {"visual studio code", "cursor", "kate"}:
            return candidate
    return ""


def _is_browser(wm_class: str, title: str) -> bool:
    hay = f"{wm_class} {title}".lower()
    return any(h in hay for h in _BROWSER_HINTS)


def snapshot() -> str:
    wid = _run(["xdotool", "getactivewindow"])
    title = _run(["xdotool", "getwindowname", wid]) if wid else ""
    pid_s = _run(["xdotool", "getwindowpid", wid]) if wid else ""
    geom = _run(["xdotool", "getwindowgeometry", "--shell", wid]) if wid else ""
    wm_class = ""
    if wid and shutil.which("xprop"):
        raw = _run(["xprop", "-id", wid, "WM_CLASS"])
        match = re.search(r"=\s*(.+)$", raw)
        if match:
            wm_class = match.group(1).strip()

    pid = 0
    try:
        pid = int(pid_s)
    except ValueError:
        pid = 0

    geo_bits = {}
    for line in geom.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            geo_bits[k.strip()] = v.strip()
    geometry = ""
    if geo_bits:
        geometry = (
            f"{geo_bits.get('X', '?')},{geo_bits.get('Y', '?')} "
            f"{geo_bits.get('WIDTH', '?')}x{geo_bits.get('HEIGHT', '?')}"
        )

    cwd = _proc_cwd(pid) if pid else None
    git = _git_root(cwd) if cwd else None
    project = str(git) if git else ""
    if not project:
        project = _project_from_title(title)

    selection = ""
    try:
        from tools.screen.atspi_tree import focused_text

        selection = focused_text() or ""
    except Exception:
        selection = ""
    if not selection:
        selection = _clipboard("primary")

    clip = _clipboard("clipboard")
    browser_front = _is_browser(wm_class, title)

    lines = [
        f"window_id: {wid or 'unknown'}",
        f"title: {title or '(none)'}",
        f"class: {wm_class or '(unknown)'}",
        f"pid: {pid or 'unknown'}",
        f"geometry: {geometry or '(unknown)'}",
        f"browser_front: {'yes' if browser_front else 'no'}",
        f"cwd: {cwd if cwd else '(unknown)'}",
        f"project: {project or '(unknown)'}",
        f"selection: {_redact(selection) or '(empty)'}",
        f"clipboard: {_redact(clip) or '(empty)'}",
    ]
    if browser_front:
        lines.append(
            "hint: a browser is focused — prefer the browser tool over pixel clicks."
        )
    return "\n".join(lines)


def run_context(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action") or "snapshot").strip().lower()
    if action in {"", "snapshot"}:
        return snapshot()
    if action == "clipboard":
        return _redact(_clipboard("clipboard"), limit=2000) or "(empty clipboard)"
    if action == "selection":
        text = ""
        try:
            from tools.screen.atspi_tree import focused_text

            text = focused_text() or ""
        except Exception:
            text = ""
        if not text:
            text = _clipboard("primary")
        return _redact(text, limit=2000) or "(empty selection)"
    raise ContextError(f"unknown action {action!r}. Use snapshot, clipboard, or selection.")


def display_context(args: dict) -> str:
    action = str(args.get("action") or "snapshot").strip().lower()
    if action == "clipboard":
        return "read clipboard"
    if action == "selection":
        return "read selection"
    return "snapshot desktop context"
