"""Allowlisted local terminal — headless, background, or disowned commands."""

from __future__ import annotations

import os
import re
import shlex
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from agent.runtime.cancel import AgentCancel
from agent.runtime.registry import ToolError
from settings.config import ALLOWLIST_PATH, TERMINAL_OUTPUT_LIMIT, TERMINAL_TIMEOUT
from tools.terminal import session_processes

_COMMENT_RE = re.compile(r"^\s*#")
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SEGMENT_RE = re.compile(r"(?:&&|\|\||;|\|)")


class TerminalError(ToolError):
    """Raised when a command is blocked or fails to start."""


def load_allowlist(path: Path = ALLOWLIST_PATH) -> set[str]:
    names: set[str] = set()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return names
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _COMMENT_RE.match(line):
            continue
        names.add(Path(line.split()[0]).name.lower())
    return names


def _primary_token(segment: str) -> Optional[str]:
    try:
        parts = shlex.split(segment, posix=True)
    except ValueError:
        parts = segment.split()
    if not parts:
        return None
    i = 0
    while i < len(parts) and _ASSIGN_RE.match(parts[i]) and "=" in parts[i]:
        i += 1
    if i >= len(parts):
        return None
    token = parts[i]
    if token in {"sudo", "doas"}:
        raise TerminalError(f"{token} is not allowed")
    return Path(token).name.lower()


def check_allowed(command: str, allowlist: Optional[set[str]] = None) -> None:
    cmd = command.strip()
    if not cmd:
        raise TerminalError("empty command")
    allowed = allowlist if allowlist is not None else load_allowlist()
    if not allowed:
        raise TerminalError(f"allowlist is empty or missing: {ALLOWLIST_PATH}")

    stripped = re.sub(r"[<>]+[^\s|&;]+", " ", cmd)
    parts = [p.strip() for p in _SEGMENT_RE.split(stripped) if p.strip()]
    if not parts:
        raise TerminalError("could not parse command")
    blocked: list[str] = []
    for part in parts:
        token = _primary_token(part)
        if not token:
            continue
        if token not in allowed:
            blocked.append(token)
    if blocked:
        raise TerminalError(
            "not on allowlist: "
            + ", ".join(dict.fromkeys(blocked))
            + f"\nEdit {ALLOWLIST_PATH} to permit a binary."
        )


def _truncate(text: str, limit: int = TERMINAL_OUTPUT_LIMIT) -> str:
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    return text[:limit] + f"\n… truncated ({omitted} more chars)"


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            return
    time.sleep(0.05)
    try:
        os.killpg(pid, signal.SIGKILL)
    except Exception:
        pass


def run_terminal(
    command: str,
    *,
    cwd: Optional[str] = None,
    background: bool = False,
    timeout: Optional[float] = None,
    allowlist: Optional[set[str]] = None,
    cancel: Optional[AgentCancel] = None,
) -> str:
    """Run an allowlisted command. background=True starts a detached process."""
    check_allowed(command, allowlist=allowlist)

    workdir = os.path.expanduser(cwd) if cwd else None
    if workdir and not os.path.isdir(workdir):
        raise TerminalError(f"cwd does not exist: {workdir}")

    env = os.environ.copy()
    shell = os.environ.get("SHELL") or "/bin/bash"

    if background:
        log = tempfile.NamedTemporaryFile(
            prefix="vega-job-",
            suffix=".log",
            delete=False,
        )
        log_path = log.name
        log.close()
        with open(log_path, "ab") as handle:
            try:
                proc = subprocess.Popen(
                    [shell, "-lc", command],
                    cwd=workdir,
                    stdin=subprocess.DEVNULL,
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    close_fds=True,
                    env=env,
                )
            except OSError as exc:
                raise TerminalError(f"failed to start: {exc}") from exc
        session_processes.register(proc.pid)
        time.sleep(0.35)
        code = proc.poll()
        snippet = ""
        try:
            snippet = Path(log_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            snippet = ""
        snippet = _truncate(snippet, 1500)
        if code is not None:
            session_processes.unregister(proc.pid)
            return (
                f"Process exited immediately (pid {proc.pid}, code {code}).\n"
                f"log: {log_path}\n"
                f"{snippet}".rstrip()
            )
        return (
            f"Started in background (disowned).\n"
            f"pid: {proc.pid}\n"
            f"log: {log_path}\n"
            f"{snippet}".rstrip()
        )

    wait = TERMINAL_TIMEOUT if timeout is None else float(timeout)
    try:
        proc = subprocess.Popen(
            [shell, "-lc", command],
            cwd=workdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            env=env,
        )
    except OSError as exc:
        raise TerminalError(f"failed to run: {exc}") from exc

    session_processes.register(proc.pid)
    if cancel is not None:
        cancel.attach_process(proc)
    try:
        stdout, stderr = proc.communicate(timeout=wait)
    except subprocess.TimeoutExpired:
        _kill_group(proc.pid)
        out, err = proc.communicate()
        session_processes.unregister(proc.pid)
        blob = (out or "") + (err or "")
        return f"Timed out after {wait:.0f}s.\n{_truncate(blob)}".rstrip()
    finally:
        if cancel is not None:
            cancel.detach_process()

    session_processes.unregister(proc.pid)
    if cancel is not None and cancel.requested:
        return "Cancelled by the user."

    parts = [f"exit {proc.returncode}"]
    stdout = (stdout or "").rstrip()
    stderr = (stderr or "").rstrip()
    if stdout:
        parts.append(stdout)
    if stderr:
        parts.append(("stderr:\n" if stdout else "") + stderr)
    return _truncate("\n".join(parts) if len(parts) > 1 else parts[0])
