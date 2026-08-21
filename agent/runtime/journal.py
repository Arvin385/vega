"""Session action journal — reversible ops plus an irreversible log."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional
from uuid import uuid4


@dataclass
class JournalEntry:
    id: str
    tool: str
    summary: str
    reversible: bool
    inverse: Optional[Callable[[], str]] = None
    undone: bool = False


@dataclass
class ActionJournal:
    entries: list[JournalEntry] = field(default_factory=list)

    def record(
        self,
        *,
        tool: str,
        summary: str,
        reversible: bool = False,
        inverse: Optional[Callable[[], str]] = None,
    ) -> JournalEntry:
        entry = JournalEntry(
            id=uuid4().hex[:10],
            tool=tool,
            summary=summary,
            reversible=bool(reversible and inverse is not None),
            inverse=inverse if reversible else None,
        )
        self.entries.append(entry)
        return entry

    def clear(self) -> None:
        self.entries.clear()

    def history_text(self, *, limit: int = 20) -> str:
        if not self.entries:
            return "No actions recorded this session."
        rows: list[str] = []
        start = max(0, len(self.entries) - max(1, limit))
        for i, entry in enumerate(self.entries[start:], start=start + 1):
            flag = "reversible" if entry.reversible and not entry.undone else (
                "undone" if entry.undone else "irreversible"
            )
            rows.append(f"{i}. [{entry.tool}] {entry.summary} ({flag})")
        return "\n".join(rows)

    def undo(self, n: int = 1) -> str:
        count = max(1, min(int(n), 20))
        undone: list[str] = []
        skipped: list[str] = []
        remaining = count
        for entry in reversed(self.entries):
            if remaining <= 0:
                break
            if entry.undone:
                continue
            remaining -= 1
            if not entry.reversible or entry.inverse is None:
                skipped.append(f"{entry.tool}: {entry.summary} (cannot undo)")
                continue
            try:
                detail = entry.inverse()
            except Exception as exc:  # noqa: BLE001
                skipped.append(f"{entry.tool}: undo failed: {exc}")
                continue
            entry.undone = True
            undone.append(f"{entry.tool}: {entry.summary}" + (f" — {detail}" if detail else ""))
        if not undone and not skipped:
            return "Nothing to undo."
        parts: list[str] = []
        if undone:
            parts.append("Undid:\n" + "\n".join(f"- {line}" for line in undone))
        if skipped:
            parts.append("Skipped:\n" + "\n".join(f"- {line}" for line in skipped))
        return "\n".join(parts)
