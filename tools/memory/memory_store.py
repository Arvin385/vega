"""Durable markdown notes: user / project / session scopes."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from rank_bm25 import BM25Okapi

from settings.config import MEMORY_DIR

_WORD_RE = re.compile(r"[a-z0-9]+", re.I)
_SCOPES = ("user", "project", "session")


def _ensure() -> Path:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    (MEMORY_DIR / "user").mkdir(parents=True, exist_ok=True)
    (MEMORY_DIR / "projects").mkdir(parents=True, exist_ok=True)
    return MEMORY_DIR


def _project_slug(project: str) -> str:
    raw = (project or "").strip() or "default"
    slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    return slug or "default"


def _scope_dir(scope: str, project: str = "") -> Path:
    _ensure()
    if scope == "user":
        return MEMORY_DIR / "user"
    if scope == "project":
        return MEMORY_DIR / "projects" / _project_slug(project)
    return MEMORY_DIR / "session"


def _session_path() -> Path:
    _ensure()
    return MEMORY_DIR / "session.jsonl"


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _WORD_RE.findall(text)]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def store(
    text: str,
    *,
    scope: str = "user",
    tags: str = "",
    source: str = "agent",
    project: str = "",
) -> dict:
    body = (text or "").strip()
    if not body:
        raise ValueError("memory text is empty")
    sc = (scope or "user").strip().lower()
    if sc not in _SCOPES:
        sc = "user"
    note = {
        "id": uuid4().hex[:12],
        "text": body,
        "tags": tags.strip(),
        "source": source,
        "scope": sc,
        "project": project.strip(),
        "created": _now(),
    }
    if sc == "session":
        path = _session_path()
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(note, ensure_ascii=False) + "\n")
        return note
    folder = _scope_dir(sc, project)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{note['id']}.md"
    header = (
        f"---\nid: {note['id']}\nscope: {sc}\nsource: {source}\n"
        f"tags: {tags}\ncreated: {note['created']}\n---\n\n{body}\n"
    )
    path.write_text(header, encoding="utf-8")
    note["path"] = str(path)
    return note


def delete_note(note_id: str) -> str:
    nid = (note_id or "").strip()
    if not nid:
        return "missing id"
    session = _session_path()
    if session.exists():
        kept: list[str] = []
        found = False
        for line in session.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                kept.append(line)
                continue
            if str(item.get("id")) == nid:
                found = True
                continue
            kept.append(line)
        if found:
            session.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
            return f"deleted session memory {nid}"
    for path in _ensure().rglob("*.md"):
        if path.stem == nid:
            path.unlink(missing_ok=True)
            return f"deleted {path}"
    return f"no memory {nid}"


def _load_all(scope: str = "", project: str = "") -> list[dict]:
    notes: list[dict] = []
    scopes = [scope] if scope in _SCOPES else list(_SCOPES)
    if "session" in scopes:
        path = _session_path()
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    notes.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    for sc in scopes:
        if sc == "session":
            continue
        folder = _scope_dir(sc, project)
        if not folder.exists():
            continue
        for path in folder.glob("*.md"):
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            notes.append(
                {
                    "id": path.stem,
                    "text": text,
                    "scope": sc,
                    "path": str(path),
                    "tags": "",
                    "source": "",
                    "created": "",
                }
            )
    return notes


def list_notes(scope: str = "", project: str = "", *, limit: int = 20) -> str:
    notes = _load_all(scope, project)
    if not notes:
        return "No memories stored yet."
    notes = notes[-max(1, limit) :]
    lines = []
    for note in notes:
        preview = " ".join(str(note.get("text") or "").split())[:120]
        lines.append(
            f"- {note.get('id')} [{note.get('scope') or '?'}] {preview}"
        )
    return "\n".join(lines)


def search_notes(query: str, *, scope: str = "", project: str = "", limit: int = 6) -> str:
    notes = _load_all(scope, project)
    if not notes:
        return "No memories stored yet."
    q = (query or "").strip()
    if not q:
        return list_notes(scope, project, limit=limit)
    corpus = [_tokenize(str(n.get("text") or "")) for n in notes]
    if not any(corpus):
        return f"No memories matched {q!r}."
    bm25 = BM25Okapi([c or ["_"] for c in corpus])
    scores = bm25.get_scores(_tokenize(q) or ["_"])
    ranked = sorted(enumerate(scores), key=lambda p: -p[1])
    hits = [(i, s) for i, s in ranked if s > 0][: max(1, limit)]
    if not hits:
        return f"No memories matched {q!r}."
    blocks = [f"Memories for {q!r}:"]
    for i, score in hits:
        note = notes[i]
        preview = " ".join(str(note.get("text") or "").split())[:240]
        blocks.append(
            f"[{note.get('id')}] ({note.get('scope')}, score={score:.2f}) {preview}"
        )
    return "\n".join(blocks)


def clear_session() -> str:
    path = _session_path()
    if path.exists():
        path.unlink()
        return "cleared session memory"
    return "session memory was already empty"
