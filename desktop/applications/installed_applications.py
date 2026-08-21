"""Application index for Vega /open — FreeDesktop .desktop entries + PATH binaries."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional


@dataclass
class AppEntry:
    """A launchable application or PATH binary."""

    app_id: str
    name: str
    generic_name: str = ""
    keywords: str = ""
    exec_cmd: str = ""
    desktop_path: Optional[str] = None
    icon_name: str = ""
    kind: str = "desktop"  # "desktop" | "path"
    # Precomputed lowercase haystack for scoring
    _hay: str = field(default="", repr=False, compare=False)

    def __post_init__(self) -> None:
        parts = [
            self.name,
            self.generic_name,
            self.keywords.replace(";", " "),
            self.app_id,
            Path(self.desktop_path).stem if self.desktop_path else "",
        ]
        self._hay = " ".join(p for p in parts if p).lower()


def _xdg_data_dirs() -> list[Path]:
    dirs: list[Path] = []
    home = Path.home()
    data_home = os.environ.get("XDG_DATA_HOME", str(home / ".local" / "share"))
    dirs.append(Path(data_home))
    raw = os.environ.get(
        "XDG_DATA_DIRS",
        "/usr/local/share:/usr/share",
    )
    for part in raw.split(":"):
        part = part.strip()
        if part:
            dirs.append(Path(part))
    # Flatpak exports (may already be on XDG_DATA_DIRS; Path.set will dedupe via resolve).
    for extra in (
        home / ".local" / "share" / "flatpak" / "exports" / "share",
        Path("/var/lib/flatpak/exports/share"),
    ):
        dirs.append(extra)
    seen: set[str] = set()
    out: list[Path] = []
    for d in dirs:
        key = str(d.resolve()) if d.exists() else str(d)
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out


def _application_dirs() -> list[Path]:
    return [d / "applications" for d in _xdg_data_dirs()]


def _parse_desktop_file(path: Path) -> Optional[dict[str, str]]:
    """Minimal .desktop parser for the [Desktop Entry] group."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    in_entry = False
    data: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            in_entry = section == "Desktop Entry"
            continue
        if not in_entry or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        # Prefer unlocalized keys; skip Name[xx] if base Name already set.
        if "[" in key:
            continue
        if key not in data:
            data[key] = value.strip()
    return data or None


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes"}


def _entry_from_desktop(path: Path, data: dict[str, str]) -> Optional[AppEntry]:
    if data.get("Type", "Application") != "Application":
        return None
    if _truthy(data.get("NoDisplay", "")) or _truthy(data.get("Hidden", "")):
        return None

    exec_cmd = data.get("Exec", "").strip()
    dbus = _truthy(data.get("DBusActivatable", ""))
    if not exec_cmd and not dbus:
        return None

    name = data.get("Name", "").strip() or path.stem
    app_id = path.name  # e.g. org.kde.konsole.desktop
    return AppEntry(
        app_id=app_id,
        name=name,
        generic_name=data.get("GenericName", "").strip(),
        keywords=data.get("Keywords", "").strip(),
        exec_cmd=exec_cmd,
        desktop_path=str(path),
        icon_name=data.get("Icon", "").strip(),
        kind="desktop",
    )


def _strip_field_codes(exec_cmd: str) -> list[str]:
    """Parse Exec= and drop FreeDesktop field codes (%u, %f, …)."""
    try:
        parts = shlex.split(exec_cmd, posix=True)
    except ValueError:
        parts = exec_cmd.split()
    cleaned: list[str] = []
    for part in parts:
        if part.startswith("%") and len(part) == 2:
            continue
        if part.startswith("%%"):
            cleaned.append(part[1:])
            continue
        cleaned.append(part)
    return cleaned


def _hay_tokens(hay: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", hay.lower()) if t}


def _score_app(entry: AppEntry, query: str) -> float:
    q = query.lower().strip()
    if not q:
        return 0.0
    name = entry.name.lower()
    score = 0.0
    if name == q:
        score += 100.0
    elif name.startswith(q):
        score += 80.0
    elif entry.kind == "desktop" and q in name:
        score += 55.0
    elif entry.kind == "path" and (f"-{q}" in name or name.endswith(f"-{q}")):
        score += 55.0

    tokens = [t for t in q.split() if t]
    words = _hay_tokens(entry._hay)
    if tokens and all(
        t in words or any(w.startswith(t) for w in words) for t in tokens
    ):
        score += 35.0 + 5.0 * len(tokens)

    stem = (
        Path(entry.desktop_path).stem.lower()
        if entry.desktop_path
        else entry.app_id.lower()
    )
    if stem == q or stem.startswith(q):
        score += 40.0
    elif entry.kind == "desktop" and q in stem:
        score += 20.0
    elif entry.kind == "path" and (stem.endswith(f"-{q}") or f"-{q}-" in f"-{stem}-"):
        score += 20.0
    if entry.generic_name and q in entry.generic_name.lower():
        score += 15.0
    kw = entry.keywords.lower().replace(";", " ") if entry.keywords else ""
    if kw:
        kw_words = _hay_tokens(kw)
        if q in kw_words or any(w.startswith(q) for w in kw_words):
            score += 12.0
    if score <= 0:
        return 0.0
    # Prefer .desktop apps strongly over PATH binaries for launcher feel.
    if entry.kind == "desktop":
        score += 25.0
    else:
        # PATH tools: keep exact/dash launches; bury snake_case tooling spam.
        if name == q or stem == q:
            score += 10.0
        elif name.startswith(q + "-") or stem.startswith(q + "-"):
            pass
        elif name.startswith(q) or stem.startswith(q):
            rest = name[len(q) :] if name.startswith(q) else stem[len(q) :]
            if rest[:1].isalnum() or rest.startswith("_"):
                score *= 0.12
        else:
            score *= 0.35
    return score


def raise_matching_window(hints: list[str]) -> bool:
    """Bring a matching X11 window to the foreground via wmctrl."""
    cleaned = [h.strip().lower() for h in hints if h and h.strip()]
    if not cleaned or not shutil.which("wmctrl"):
        return False
    try:
        listing = subprocess.check_output(
            ["wmctrl", "-lx"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return False

    best_id: Optional[str] = None
    best_score = 0
    for line in listing.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        wid, _desktop, wm_class, _host, title = parts
        blob = f"{wm_class} {title}".lower()
        score = 0
        for hint in cleaned:
            hint_tok = hint.replace(".desktop", "")
            if not hint_tok:
                continue
            if hint_tok == wm_class.lower() or hint_tok in wm_class.lower().split("."):
                score += 50
            if hint_tok in blob:
                score += 10 + min(len(hint_tok), 20)
        if score > best_score:
            best_score = score
            best_id = wid

    if not best_id or best_score < 10:
        # Fallback: title substring activate.
        for hint in cleaned:
            try:
                proc = subprocess.run(
                    ["wmctrl", "-a", hint],
                    check=False,
                    capture_output=True,
                    timeout=2,
                )
                if proc.returncode == 0:
                    return True
            except (OSError, subprocess.SubprocessError):
                continue
        return False

    try:
        subprocess.run(
            ["wmctrl", "-i", "-a", best_id],
            check=False,
            capture_output=True,
            timeout=2,
        )
        # Also unminimize / raise if the WM supports it.
        subprocess.run(
            ["wmctrl", "-i", "-R", best_id],
            check=False,
            capture_output=True,
            timeout=2,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


class AppIndex:
    """Background-built catalog of launchable apps."""

    MAX_RESULTS = 12

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: list[AppEntry] = []
        self._by_key: dict[str, AppEntry] = {}
        self._ready = threading.Event()
        self._building = False
        self._on_ready: list[Callable[[], None]] = []

    @property
    def ready(self) -> bool:
        return self._ready.is_set()

    def start(self) -> None:
        """Kick off a daemon build if not already running/done."""
        with self._lock:
            if self._ready.is_set() or self._building:
                return
            self._building = True
        thread = threading.Thread(
            target=self._build,
            name="vega-app-index",
            daemon=True,
        )
        thread.start()

    def when_ready(self, callback: Callable[[], None]) -> None:
        """Invoke callback on the caller thread when ready (or immediately)."""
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
        entries: list[AppEntry] = []
        by_key: dict[str, AppEntry] = {}
        desktop_bins: set[str] = set()

        for app_dir in _application_dirs():
            if not app_dir.is_dir():
                continue
            try:
                paths = sorted(app_dir.rglob("*.desktop"))
            except OSError:
                continue
            for path in paths:
                data = _parse_desktop_file(path)
                if data is None:
                    continue
                entry = _entry_from_desktop(path, data)
                if entry is None:
                    continue
                # Later dirs lose to earlier (XDG precedence).
                key = entry.app_id.lower()
                if key in by_key:
                    continue
                by_key[key] = entry
                entries.append(entry)
                argv = _strip_field_codes(entry.exec_cmd) if entry.exec_cmd else []
                if argv:
                    desktop_bins.add(Path(argv[0]).name.lower())

        # PATH binaries without a desktop counterpart.
        path_env = os.environ.get("PATH", "")
        seen_bins: set[str] = set()
        for directory in path_env.split(":"):
            if not directory:
                continue
            d = Path(directory)
            if not d.is_dir():
                continue
            try:
                names = os.listdir(d)
            except OSError:
                continue
            for name in names:
                low = name.lower()
                if low in seen_bins or low in desktop_bins:
                    continue
                full = d / name
                try:
                    if not full.is_file() or not os.access(full, os.X_OK):
                        continue
                except OSError:
                    continue
                # Skip obvious shell plumbing noise.
                if name.startswith(".") or name in {
                    "[",
                    "test",
                    "true",
                    "false",
                    "echo",
                    "printf",
                    ":",
                }:
                    continue
                seen_bins.add(low)
                entry = AppEntry(
                    app_id=name,
                    name=name,
                    exec_cmd=name,
                    icon_name="application-x-executable",
                    kind="path",
                )
                by_key[f"path:{low}"] = entry
                entries.append(entry)

        with self._lock:
            self._entries = entries
            self._by_key = by_key
            self._building = False
            cbs = list(self._on_ready)
            self._on_ready.clear()
        self._ready.set()
        for cb in cbs:
            try:
                cb()
            except Exception:  # noqa: BLE001 — never break index on UI callback
                pass

    def search(self, query: str, *, limit: int = MAX_RESULTS) -> list[AppEntry]:
        q = query.strip()
        if not q:
            return []
        with self._lock:
            scored: list[tuple[float, AppEntry]] = []
            for e in self._entries:
                s = _score_app(e, q)
                if s > 0:
                    scored.append((s, e))
        scored.sort(key=lambda pair: (-pair[0], pair[1].name.lower()))
        return [e for _, e in scored[:limit]]

    def remove(self, entry: AppEntry) -> None:
        """Drop an entry that failed to launch so it won't be offered again."""
        with self._lock:
            key = (
                entry.app_id.lower()
                if entry.kind == "desktop"
                else f"path:{entry.app_id.lower()}"
            )
            self._by_key.pop(key, None)
            self._entries = [
                e
                for e in self._entries
                if not (
                    e.kind == entry.kind
                    and e.app_id.lower() == entry.app_id.lower()
                )
            ]

    def launch(self, entry: AppEntry) -> bool:
        """Launch the app. Returns True if a launch was started."""
        if entry.kind == "path":
            return self._launch_argv([entry.exec_cmd or entry.app_id])

        desktop = entry.desktop_path
        if desktop and Path(desktop).is_file():
            if shutil.which("gio"):
                if self._run_detached(["gio", "launch", desktop]):
                    return True
            if shutil.which("gtk-launch"):
                desktop_id = Path(desktop).name
                if desktop_id.endswith(".desktop"):
                    desktop_id = desktop_id[: -len(".desktop")]
                if self._run_detached(["gtk-launch", desktop_id]):
                    return True

        argv = _strip_field_codes(entry.exec_cmd) if entry.exec_cmd else []
        if argv:
            return self._launch_argv(argv)
        return False

    def _launch_argv(self, argv: list[str]) -> bool:
        if not argv:
            return False
        bin_name = argv[0]
        resolved = shutil.which(bin_name) if not os.path.isabs(bin_name) else bin_name
        if not resolved or (os.path.isabs(resolved) and not os.path.isfile(resolved)):
            return False
        argv = [resolved, *argv[1:]]
        return self._run_detached(argv)

    @staticmethod
    def _run_detached(argv: list[str]) -> bool:
        try:
            subprocess.Popen(  # noqa: S603 — intentional app launch
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
            return True
        except OSError:
            return False
