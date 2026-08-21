"""Per-overlay-session skill selection (search, adopt, test pin)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

from agent.skills.catalog import Skill, SkillCatalog, cap_skills
from settings.config import SKILL_INJECT_MAX


@dataclass
class SkillSession:
    """Selection state until Esc clears the overlay session."""

    user_turn: int = 0
    adopted: Optional[list[str]] = None
    pinned: Optional[list[str]] = None
    authoring: bool = False

    def reset(self) -> None:
        self.user_turn = 0
        self.adopted = None
        self.pinned = None
        self.authoring = False

    def bump_user_turn(self) -> int:
        self.user_turn += 1
        return self.user_turn

    def adopt(self, slugs: Sequence[str]) -> list[str]:
        names = [str(s).strip() for s in slugs if str(s).strip()]
        self.adopted = names[:SKILL_INJECT_MAX]
        return list(self.adopted)

    def pin(self, slugs: Sequence[str]) -> None:
        names = [str(s).strip() for s in slugs if str(s).strip()]
        self.pinned = names[:SKILL_INJECT_MAX] or None

    def resolve(self, catalog: SkillCatalog, query: str) -> list[Skill]:
        catalog.refresh()
        if self.pinned:
            return cap_skills(catalog.by_slugs(self.pinned))
        if self.adopted:
            return cap_skills(catalog.by_slugs(self.adopted))
        return catalog.search(query, k=SKILL_INJECT_MAX)
