"""Archive Vega sessions on Esc, and search them later."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

from settings.config import CHATS_DIR

_WORD_RE = re.compile(r"[a-z0-9]+", re.I)


def _ensure_dir() -> Path:
    CHATS_DIR.mkdir(parents=True, exist_ok=True)
    return CHATS_DIR


def _stamp() -> str:
    return datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")


def _title_from_messages(messages: Sequence[dict]) -> str:
    for msg in messages:
        if msg.get("role") != "user":
            continue
        text = " ".join(str(msg.get("content") or "").split())
        if text:
            return text[:80]
    return "untitled"


def _to_markdown(payload: dict) -> str:
    lines = [
        f"# {payload.get('title') or 'Vega chat'}",
        "",
        f"- id: `{payload.get('id')}`",
        f"- ended: {payload.get('ended')}",
        f"- mode: {payload.get('mode') or 'unknown'}",
        "",
    ]
    transcript = payload.get("transcript") or []
    if transcript:
        for block in transcript:
            kind = block.get("kind") or "user"
            if kind == "user":
                heading = "User"
            elif kind == "assistant":
                heading = "Vega"
            elif kind == "thinking":
                heading = "Thinking"
            elif kind == "tool":
                heading = f"Tool `{block.get('tool_name') or ''}`"
            elif kind == "tool_result":
                heading = "Tool result"
            elif kind == "error":
                heading = "Error"
            else:
                heading = kind
            lines.append(f"## {heading}")
            lines.append("")
            if kind == "tool" and block.get("tool_args"):
                lines.append("```")
                lines.append(str(block.get("tool_args") or ""))
                lines.append("```")
                lines.append("")
            body = str(block.get("text") or "").rstrip()
            if body:
                lines.append(body)
                lines.append("")
        return "\n".join(lines)

    for msg in payload.get("messages") or []:
        role = msg.get("role") or "user"
        heading = "User" if role == "user" else "Vega"
        body = str(msg.get("content") or "").rstrip()
        lines.append(f"## {heading}")
        lines.append("")
        lines.append(body or "(empty)")
        lines.append("")
    return "\n".join(lines)


def archive_session(
    messages: Sequence[dict],
    *,
    mode: str = "",
    transcript: Optional[Sequence[dict]] = None,
) -> Optional[Path]:
    """Write a closed session to disk. Returns the JSON path, or None if empty."""
    cleaned: list[dict] = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        text = content.strip()
        if not text:
            continue
        cleaned.append({"role": role, "content": text})
    blocks = [dict(b) for b in (transcript or ())]
    if not cleaned and not blocks:
        return None

    folder = _ensure_dir()
    sid = _stamp()
    title_source = cleaned or [
        {"role": "user", "content": str(b.get("text") or "")}
        for b in blocks
        if b.get("kind") == "user"
    ]
    payload = {
        "id": sid,
        "ended": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "title": _title_from_messages(title_source),
        "messages": cleaned,
        "transcript": blocks,
    }
    json_path = folder / f"{sid}.json"
    md_path = folder / f"{sid}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(_to_markdown(payload), encoding="utf-8")
    return json_path


def _score(query: str, blob: str) -> float:
    q_tokens = [t.lower() for t in _WORD_RE.findall(query)]
    if not q_tokens:
        return 0.0
    hay = blob.lower()
    score = 0.0
    if query.strip().lower() in hay:
        score += 50.0
    for tok in q_tokens:
        count = hay.count(tok)
        if count:
            score += min(12.0, 3.0 * count)
    return score


def _snippet(blob: str, query: str, *, radius: int = 140) -> str:
    hay = blob.lower()
    q = query.strip().lower()
    idx = hay.find(q) if q else -1
    if idx < 0:
        for tok in _WORD_RE.findall(q):
            idx = hay.find(tok.lower())
            if idx >= 0:
                break
    if idx < 0:
        compact = " ".join(blob.split())
        return compact[: radius * 2]
    start = max(0, idx - radius)
    end = min(len(blob), idx + len(q) + radius)
    piece = blob[start:end].replace("\n", " ")
    if start > 0:
        piece = "…" + piece
    if end < len(blob):
        piece = piece + "…"
    return piece


def search_chats(query: str, *, limit: int = 6) -> str:
    """Search archived sessions (not the current live chat)."""
    folder = _ensure_dir()
    files = sorted(folder.glob("*.json"), reverse=True)
    if not files:
        return "No archived chats yet. Sessions are saved when you press Esc."

    q = (query or "").strip()
    if not q:
        lines = [f"{len(files)} archived chat(s). Most recent:"]
        for path in files[:12]:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            title = data.get("title") or path.stem
            lines.append(f"- {path.stem}: {title}")
        return "\n".join(lines)

    scored: list[tuple[float, dict, Path]] = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        parts = [str(data.get("title") or "")]
        for msg in data.get("messages") or []:
            parts.append(str(msg.get("content") or ""))
        for block in data.get("transcript") or []:
            parts.append(str(block.get("text") or ""))
            parts.append(str(block.get("tool_name") or ""))
            parts.append(str(block.get("tool_args") or ""))
        blob = "\n".join(parts)
        score = _score(q, blob)
        if score > 0:
            scored.append((score, data, path))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return f"No archived chats matched {q!r}."

    blocks = [f"Matches for {q!r} (older sessions closed with Esc):"]
    for score, data, path in scored[: max(1, limit)]:
        blob = "\n".join(str(m.get("content") or "") for m in (data.get("messages") or []))
        blocks.append(
            f"[{path.stem}] {data.get('title') or 'untitled'}\n{_snippet(blob, q)}"
        )
    return "\n\n".join(blocks)


def history_for_model(
    messages: Sequence[dict],
    *,
    max_chars: int,
) -> list[dict]:
    """Newest user/assistant turns that fit in max_chars (full session still archived)."""
    turns: list[dict] = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        text = content.strip()
        if not text:
            continue
        item = {"role": role, "content": text}
        item.pop("images", None)
        turns.append(item)
    if not turns:
        return []
    kept: list[dict] = []
    total = 0
    for msg in reversed(turns):
        n = len(msg["content"])
        if kept and total + n > max_chars:
            break
        kept.append(msg)
        total += n
    kept.reverse()
    return kept
