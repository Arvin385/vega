"""Parse and render skill markdown with YAML-like frontmatter."""

from __future__ import annotations

import re
from pathlib import Path

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
_KEY = re.compile(r"^([A-Za-z][\w-]*)\s*:\s*(.*)$")


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    raw = text.replace("\r\n", "\n")
    match = _FRONT.match(raw)
    if not match:
        return {}, raw.strip()
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        found = _KEY.match(line.strip())
        if not found:
            continue
        meta[found.group(1).strip().lower()] = found.group(2).strip().strip("\"'")
    body = raw[match.end() :].strip()
    return meta, body


def title_from_body(body: str, fallback: str) -> str:
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip() or fallback
    return fallback


def render_skill(
    *,
    title: str,
    summary: str,
    why: str,
    applies_to: str,
    body: str,
) -> str:
    heading = title.strip() or "Untitled skill"
    rest = body.strip()
    if rest.startswith("# "):
        content = rest
    else:
        content = f"# {heading}\n\n{rest}".strip()
    return (
        "---\n"
        f"summary: {summary.strip()}\n"
        f"why: {why.strip()}\n"
        f"applies_to: {applies_to.strip()}\n"
        "---\n\n"
        f"{content}\n"
    )


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return slug or "skill"


def unique_path(directory: Path, slug: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{slug}.md"
    if not candidate.exists():
        return candidate
    for index in range(2, 80):
        extra = directory / f"{slug}-{index}.md"
        if not extra.exists():
            return extra
    return directory / f"{slug}-new.md"
