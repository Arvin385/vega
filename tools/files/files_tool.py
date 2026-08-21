"""Sandboxed file operations under $HOME."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from agent.runtime.registry import ToolContext, ToolError

_MAX_READ = 80_000
_MAX_WRITE = 400_000
_BLOCKED_NAMES = frozenset({".ssh", ".gnupg", ".netrc", ".gpg"})
_BLOCKED_SUFFIXES = (".pem", ".key")


class FilesError(ToolError):
    """Raised when a files action is blocked or fails."""


def _home() -> Path:
    return Path.home().resolve()


def _resolve(path: str) -> Path:
    raw = (path or "").strip()
    if not raw:
        raise FilesError("path is required")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = _home() / p
    try:
        return p.resolve()
    except OSError as exc:
        raise FilesError(f"cannot resolve {raw}: {exc}") from exc


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _check(path: Path, *, write: bool = False, user_message: str = "") -> Path:
    home = _home()
    if not _is_under(path, home) and path != home:
        raise FilesError(f"path must be under $HOME: {path}")
    parts = set(path.parts)
    if parts & _BLOCKED_NAMES:
        raise FilesError(f"blocked path: {path}")
    if path.suffix.lower() in _BLOCKED_SUFFIXES and write:
        raise FilesError(f"refusing to write key material: {path}")
    vega_conf = Path.home() / ".config" / "vega"
    if write and (_is_under(path, vega_conf) or path == vega_conf):
        raise FilesError("refusing to write Vega config")
    if write and path.name == ".env" and ".env" not in (user_message or ""):
        raise FilesError("name the .env file in your request before writing it")
    return path


def _trash(path: Path) -> str:
    if shutil.which("kioclient"):
        cmd = ["kioclient", "move", str(path), "trash:/"]
    elif shutil.which("gio"):
        cmd = ["gio", "trash", str(path)]
    elif shutil.which("trash-put"):
        cmd = ["trash-put", str(path)]
    else:
        return ""
    completed = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise FilesError(f"trash failed: {detail}")
    return f"moved {path} to trash"


def _read_text(path: Path, start: int | None, end: int | None) -> str:
    if path.is_dir():
        names = sorted(p.name + ("/" if p.is_dir() else "") for p in path.iterdir())
        return f"{path}/ ({len(names)} entries)\n" + "\n".join(names[:200])
    data = path.read_bytes()
    if b"\x00" in data[:4096]:
        raise FilesError(f"refusing to read binary file: {path}")
    text = data.decode("utf-8", errors="replace")
    if len(text) > _MAX_READ:
        text = text[:_MAX_READ] + f"\n… truncated ({len(text) - _MAX_READ} more chars)"
    lines = text.splitlines()
    lo = 1 if start is None else max(1, int(start))
    hi = len(lines) if end is None else min(len(lines), int(end))
    if lo > hi:
        return f"{path}: no lines in range {lo}-{hi}"
    numbered = [f"{i:>5}| {lines[i - 1]}" for i in range(lo, hi + 1)]
    return f"{path} lines {lo}-{hi} of {len(lines)}\n" + "\n".join(numbered)


def run_files(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action") or "").strip().lower()
    user_message = ctx.user_message or ""
    journal = ctx.journal

    if action == "search":
        query = str(args.get("query") or args.get("text") or "").strip()
        if not query:
            raise FilesError("search requires query")
        index = ctx.file_index
        if index is None:
            from desktop.files.home_file_search import FileIndex

            index = FileIndex()
            index.start()
        hits = index.search(query, limit=int(args.get("limit") or 12))
        if not hits:
            return f"No indexed files matched {query!r}."
        return "\n".join(
            f"{'dir' if h.is_dir else 'file'}  {h.path}" for h in hits
        )

    path_s = str(args.get("path") or "").strip()
    dest_s = str(args.get("dest") or args.get("to") or "").strip()

    if action == "list":
        path = _check(_resolve(path_s or str(_home())), write=False)
        if not path.exists():
            raise FilesError(f"not found: {path}")
        return _read_text(path if path.is_dir() else path.parent, None, None)

    if action == "read":
        path = _check(_resolve(path_s), write=False)
        if not path.exists():
            raise FilesError(f"not found: {path}")
        start = args.get("start") or args.get("line_start")
        end = args.get("end") or args.get("line_end")
        return _read_text(
            path,
            int(start) if start not in (None, "") else None,
            int(end) if end not in (None, "") else None,
        )

    if action == "mkdir":
        path = _check(_resolve(path_s), write=True, user_message=user_message)
        path.mkdir(parents=True, exist_ok=True)
        if journal:
            journal.record(
                tool="files",
                summary=f"mkdir {path}",
                reversible=path.exists(),
                inverse=(lambda p=path: _rmdir_if_empty(p)),
            )
        return f"created directory {path}"

    if action == "write":
        path = _check(_resolve(path_s), write=True, user_message=user_message)
        content = args.get("content")
        if content is None:
            content = args.get("text")
        if content is None:
            raise FilesError("write requires content")
        text = str(content)
        if len(text) > _MAX_WRITE:
            raise FilesError("content too large")
        previous = path.read_bytes() if path.exists() and path.is_file() else None
        existed = previous is not None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if journal:
            if existed:
                journal.record(
                    tool="files",
                    summary=f"write {path}",
                    reversible=True,
                    inverse=(lambda p=path, b=previous: _restore_bytes(p, b)),
                )
            else:
                journal.record(
                    tool="files",
                    summary=f"create {path}",
                    reversible=True,
                    inverse=(lambda p=path: _unlink(p)),
                )
        return f"wrote {len(text)} chars to {path}"

    if action == "patch":
        path = _check(_resolve(path_s), write=True, user_message=user_message)
        old = str(args.get("old") or args.get("find") or "")
        new = str(args.get("new") or args.get("replace") or "")
        if not old:
            raise FilesError("patch requires old")
        if not path.is_file():
            raise FilesError(f"not a file: {path}")
        original = path.read_text(encoding="utf-8")
        count = original.count(old)
        if count == 0:
            raise FilesError("old span not found")
        replace_all = bool(args.get("replace_all"))
        if count > 1 and not replace_all:
            raise FilesError(f"old span matches {count} times; pass replace_all=true or a unique span")
        updated = original.replace(old, new) if replace_all else original.replace(old, new, 1)
        path.write_text(updated, encoding="utf-8")
        if journal:
            journal.record(
                tool="files",
                summary=f"patch {path}",
                reversible=True,
                inverse=(lambda p=path, t=original: _restore_text(p, t)),
            )
        return f"patched {path} ({count if replace_all else 1} replacement)"

    if action in {"move", "copy"}:
        src = _check(_resolve(path_s), write=True, user_message=user_message)
        dest = _check(_resolve(dest_s), write=True, user_message=user_message)
        if not src.exists():
            raise FilesError(f"not found: {src}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if action == "move":
            shutil.move(str(src), str(dest))
            if journal:
                journal.record(
                    tool="files",
                    summary=f"move {src} -> {dest}",
                    reversible=True,
                    inverse=(lambda a=dest, b=src: _move_back(a, b)),
                )
            return f"moved {src} -> {dest}"
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest)
        if journal:
            journal.record(
                tool="files",
                summary=f"copy {src} -> {dest}",
                reversible=True,
                inverse=(lambda p=dest: _unlink(p)),
            )
        return f"copied {src} -> {dest}"

    if action == "delete":
        path = _check(_resolve(path_s), write=True, user_message=user_message)
        if not path.exists():
            raise FilesError(f"not found: {path}")
        confirm = bool(args.get("confirm"))
        previous = None
        is_file = path.is_file()
        if is_file:
            previous = path.read_bytes()
        trashed = ""
        try:
            trashed = _trash(path)
        except FilesError:
            trashed = ""
        if not trashed:
            if not confirm:
                raise FilesError("no trash helper; pass confirm=true to delete permanently")
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
            note = f"deleted {path}"
        else:
            note = trashed
        if journal and is_file and previous is not None:
            journal.record(
                tool="files",
                summary=note,
                reversible=True,
                inverse=(lambda p=path, b=previous: _restore_bytes(p, b)),
            )
        elif journal:
            journal.record(tool="files", summary=note, reversible=False)
        return note

    raise FilesError(
        "unknown action. Use search, list, read, write, patch, mkdir, move, copy, delete."
    )


def _restore_bytes(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return f"restored {path}"


def _restore_text(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    return f"restored {path}"


def _unlink(path: Path) -> str:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    elif path.exists():
        path.unlink()
    return f"removed {path}"


def _rmdir_if_empty(path: Path) -> str:
    try:
        path.rmdir()
        return f"removed empty dir {path}"
    except OSError:
        return f"left {path} (not empty)"


def _move_back(src: Path, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    return f"moved {src} -> {dest}"


def display_files(args: dict) -> str:
    action = str(args.get("action") or "").strip()
    path = str(args.get("path") or "").strip()
    if action == "search":
        q = str(args.get("query") or args.get("text") or "").strip()
        return f"search files for “{q}”" if q else "search files"
    if path:
        return f"{action} {path}".strip()
    return action or "files"
