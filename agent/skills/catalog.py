"""Load and rank skill markdown files. Search is BM25-only so the UI never waits on Ollama."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from rank_bm25 import BM25Okapi

from agent.skills.format import (
    parse_frontmatter,
    render_skill,
    slugify,
    title_from_body,
    unique_path,
)
from settings.config import SKILL_INJECT_MAX, SKILLS_DIR

_WORD = re.compile(r"[a-z0-9]+", re.I)


@dataclass
class Skill:
    slug: str
    path: Path
    title: str
    summary: str
    why: str
    applies_to: str
    body: str
    mtime: float

    def embed_text(self) -> str:
        return "\n".join(
            part for part in (self.title, self.summary, self.why, self.applies_to) if part
        )

    def inject_text(self) -> str:
        return f"### {self.title} (`{self.slug}`)\n\n{self.body.strip()}"

    def summary_card(self) -> str:
        lines = [f"- `{self.slug}` — {self.summary or self.title}"]
        if self.why:
            lines.append(f"  Why: {self.why}")
        if self.applies_to:
            lines.append(f"  Applies to: {self.applies_to}")
        return "\n".join(lines)


def cap_skills(skills: Sequence[Skill], limit: int = SKILL_INJECT_MAX) -> list[Skill]:
    seen: set[str] = set()
    out: list[Skill] = []
    for skill in skills:
        if skill.slug in seen:
            continue
        seen.add(skill.slug)
        out.append(skill)
        if len(out) >= limit:
            break
    return out


def format_injected(skills: Sequence[Skill]) -> str:
    if not skills:
        return ""
    parts = [
        "Loaded skills (procedures, not extra tools). Follow them when they apply. "
        f"At most {SKILL_INJECT_MAX} are loaded.",
        "",
    ]
    for skill in skills:
        parts.append(skill.inject_text())
        parts.append("")
    return "\n".join(parts).strip()


def format_summaries(skills: Sequence[Skill]) -> str:
    if not skills:
        return "(no skills in the catalog)"
    cards = "\n".join(skill.summary_card() for skill in skills)
    return (
        "Skill summaries. Pick up to "
        f"{SKILL_INJECT_MAX} slugs with review_skills names=[...] if needed.\n\n"
        f"{cards}"
    )


class SkillCatalog:
    """Filesystem catalog ranked with BM25 on summary / why / applies_to."""

    def __init__(self, directory: Path = SKILLS_DIR):
        self.directory = Path(directory)
        self.skills: list[Skill] = []
        self._signature: tuple[tuple[str, float], ...] = ()
        self._bm25: Optional[BM25Okapi] = None
        self._tokens: list[list[str]] = []
        self._lock = threading.Lock()
        self.refresh(force=True)

    def refresh(self, *, force: bool = False) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        files = sorted(self.directory.glob("*.md"))
        signature = tuple((str(path), path.stat().st_mtime) for path in files)
        with self._lock:
            if not force and signature == self._signature:
                return
            self.skills = [skill for path in files if (skill := self._load(path)) is not None]
            self._signature = signature
            self._tokens = [_tokenize(skill.embed_text()) or ["skill"] for skill in self.skills]
            self._bm25 = BM25Okapi(self._tokens) if self._tokens else None

    def _load(self, path: Path) -> Optional[Skill]:
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return None
        meta, body = parse_frontmatter(raw)
        slug = path.stem
        title = title_from_body(body, slug.replace("-", " ").title())
        return Skill(
            slug=slug,
            path=path,
            title=title,
            summary=meta.get("summary") or title,
            why=meta.get("why") or "",
            applies_to=meta.get("applies_to") or meta.get("applies-to") or "",
            body=body or raw.strip(),
            mtime=path.stat().st_mtime,
        )

    def by_slug(self, slug: str) -> Optional[Skill]:
        key = (slug or "").strip()
        with self._lock:
            for skill in self.skills:
                if skill.slug == key:
                    return skill
        return None

    def by_slugs(self, slugs: Sequence[str]) -> list[Skill]:
        out: list[Skill] = []
        for slug in slugs:
            skill = self.by_slug(slug)
            if skill is not None:
                out.append(skill)
        return out

    def search(self, query: str, *, k: int = SKILL_INJECT_MAX) -> list[Skill]:
        self.refresh()
        limit = max(1, min(k, SKILL_INJECT_MAX))
        with self._lock:
            if not self.skills:
                return []
            q = (query or "").strip()
            if not q or self._bm25 is None:
                return list(self.skills[:limit])
            tokens = _tokenize(q)
            if not tokens:
                return list(self.skills[:limit])
            scores = self._bm25.get_scores(tokens)
            order = sorted(range(len(self.skills)), key=lambda i: scores[i], reverse=True)
            return [self.skills[i] for i in order[:limit]]

    def write(
        self,
        *,
        title: str,
        summary: str,
        why: str,
        applies_to: str,
        body: str,
        slug: Optional[str] = None,
    ) -> Skill:
        self.directory.mkdir(parents=True, exist_ok=True)
        name = slugify(slug or title)
        path = unique_path(self.directory, name)
        path.write_text(
            render_skill(
                title=title,
                summary=summary,
                why=why,
                applies_to=applies_to,
                body=body,
            ),
            encoding="utf-8",
        )
        self.refresh(force=True)
        skill = self.by_slug(path.stem)
        if skill is None:
            raise RuntimeError(f"failed to load written skill {path}")
        return skill

    def delete(self, slug: str) -> bool:
        skill = self.by_slug(slug)
        if skill is None:
            return False
        try:
            skill.path.unlink()
        except OSError:
            return False
        self.refresh(force=True)
        return True


def _tokenize(text: str) -> list[str]:
    return _WORD.findall((text or "").lower())
