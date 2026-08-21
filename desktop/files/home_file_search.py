"""Home-directory file index for Vega /search."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class FileEntry:
    path: str
    name: str
    name_lower: str
    is_dir: bool
    parent_name: str


_EXCLUDE_DIR_NAMES = frozenset(
    {
        ".cache",
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".tox",
        ".cargo",
        ".npm",
        ".local",  # often huge; XDG dirs added explicitly below
        "Trash",
        ".Trash",
        ".thumbnails",
        ".steam",
        "Steam",
        ".wine",
        "snap",
        ".var",  # flatpak app data
        "proc",
        "sys",
        "dev",
        "Android",  # SDK trees dominate home indexes
        "android-sdk",
        "Sdk",
        ".gradle",
        ".android",
        "go",
        "Library",
        ".npm-global",
        ".nvm",
        ".pyenv",
        ".rustup",
        "target",
        "dist",
        "build",
        "site-packages",
        "lib64",
    }
)

_MAX_ENTRIES = 100_000
_MAX_DEPTH = 10


def _xdg_user_dirs() -> list[Path]:
    """Index personal dirs first, then the rest of $HOME."""
    home = Path.home()
    prioritized: list[Path] = []
    names = (
        "Desktop",
        "Documents",
        "Downloads",
        "Pictures",
        "Music",
        "Videos",
        "Projects",
        "Code",
        "src",
        "bin",
    )
    for name in names:
        p = home / name
        if p.is_dir():
            prioritized.append(p)
    # XDG user-dirs.dirs
    config = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "user-dirs.dirs"
    if config.is_file():
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            _, _, raw = line.partition("=")
            raw = raw.strip().strip('"')
            raw = raw.replace("$HOME", str(home)).replace("${HOME}", str(home))
            p = Path(raw)
            if p.is_dir() and p not in prioritized:
                prioritized.append(p)
    # Home last so Documents/Downloads fill the index before huge trees.
    out = list(prioritized)
    if home not in out:
        out.append(home)
    return out


def _score_file(entry: FileEntry, query: str) -> float:
    q = query.lower().strip()
    if not q:
        return 0.0
    name = entry.name_lower
    score = 0.0
    if name == q:
        score += 100.0
    elif name.startswith(q):
        score += 80.0
    elif q in name:
        score += 55.0

    tokens = [t for t in q.split() if t]
    path_low = entry.path.lower()
    if tokens and all(t in path_low for t in tokens):
        score += 30.0 + 4.0 * len(tokens)
    elif q in path_low:
        score += 18.0

    if entry.parent_name and q in entry.parent_name.lower():
        score += 8.0
    if score <= 0:
        return 0.0
    # Mild preference for shallow paths / directories for navigation.
    depth = path_low.count(os.sep)
    score += max(0.0, 10.0 - depth * 0.35)
    if entry.is_dir:
        score += 1.5
    return score


class FileIndex:
    """Background flat list of files/folders under $HOME (+ XDG user dirs)."""

    MAX_RESULTS = 12

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: list[FileEntry] = []
        self._ready = threading.Event()
        self._building = False
        self._on_ready: list[Callable[[], None]] = []

    @property
    def ready(self) -> bool:
        return self._ready.is_set()

    def start(self) -> None:
        with self._lock:
            if self._ready.is_set() or self._building:
                return
            self._building = True
        threading.Thread(
            target=self._build,
            name="vega-file-index",
            daemon=True,
        ).start()

    def when_ready(self, callback: Callable[[], None]) -> None:
        if self._ready.is_set():
            callback()
            return
        with self._lock:
            self._on_ready.append(callback)
            if self._ready.is_set():
                cbs = list(self._on_ready)
                self._on_ready.clear()
            else:
                cbs = []
        for cb in cbs:
            cb()

    def _build(self) -> None:
        entries: list[FileEntry] = []
        seen: set[str] = set()

        roots = _xdg_user_dirs()
        for root in roots:
            if len(entries) >= _MAX_ENTRIES:
                break
            self._walk(root, entries, seen, depth=0)

        with self._lock:
            self._entries = entries
            self._building = False
            cbs = list(self._on_ready)
            self._on_ready.clear()
        self._ready.set()
        for cb in cbs:
            try:
                cb()
            except Exception:  # noqa: BLE001
                pass

    def _walk(
        self,
        root: Path,
        entries: list[FileEntry],
        seen: set[str],
        *,
        depth: int,
    ) -> None:
        if depth > _MAX_DEPTH or len(entries) >= _MAX_ENTRIES:
            return
        try:
            with os.scandir(root) as it:
                children = list(it)
        except OSError:
            return

        for child in children:
            if len(entries) >= _MAX_ENTRIES:
                return
            name = child.name
            if name in _EXCLUDE_DIR_NAMES:
                continue
            # Skip most other dot dirs at home root to avoid huge trees.
            if name.startswith(".") and depth == 0 and child.is_dir(follow_symlinks=False):
                continue
            try:
                is_dir = child.is_dir(follow_symlinks=False)
                is_file = child.is_file(follow_symlinks=False)
            except OSError:
                continue
            if not is_dir and not is_file:
                continue
            try:
                path = child.path
            except OSError:
                continue
            real = path
            try:
                # Avoid indexing symlink loops; still allow symlink files once.
                if child.is_symlink():
                    real = str(Path(path).resolve())
            except OSError:
                continue
            if real in seen:
                continue
            seen.add(real)

            parent_name = Path(path).parent.name
            entries.append(
                FileEntry(
                    path=path,
                    name=name,
                    name_lower=name.lower(),
                    is_dir=is_dir,
                    parent_name=parent_name,
                )
            )
            if is_dir and not child.is_symlink():
                self._walk(Path(path), entries, seen, depth=depth + 1)

    def search(self, query: str, *, limit: int = MAX_RESULTS) -> list[FileEntry]:
        q = query.strip()
        if not q:
            return []
        with self._lock:
            scored: list[tuple[float, FileEntry]] = []
            for e in self._entries:
                s = _score_file(e, q)
                if s > 0:
                    scored.append((s, e))
        scored.sort(key=lambda pair: (-pair[0], pair[1].name_lower))
        return [e for _, e in scored[:limit]]

    def remove(self, entry: FileEntry) -> None:
        with self._lock:
            self._entries = [e for e in self._entries if e.path != entry.path]

    def open_path(self, entry: FileEntry) -> bool:
        """Open with xdg-open. Returns False only if path is gone / spawn failed."""
        path = entry.path
        if not os.path.exists(path):
            return False
        return self._xdg_open(path)

    @staticmethod
    def _xdg_open(path: str) -> bool:
        if not shutil.which("xdg-open"):
            return False
        try:
            subprocess.Popen(  # noqa: S603
                ["xdg-open", path],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
            return True
        except OSError:
            return False
