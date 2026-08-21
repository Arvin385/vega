"""Undo / history over the session action journal."""

from __future__ import annotations

from agent.runtime.journal import ActionJournal
from agent.runtime.registry import ToolContext, ToolError


class UndoError(ToolError):
    """Raised when undo cannot run."""


def run_undo(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action") or "undo").strip().lower()
    journal = ctx.journal or ActionJournal()
    if action in {"history", "list"}:
        return journal.history_text(limit=int(args.get("limit") or 20))
    if action in {"undo", "rollback"}:
        n = args.get("n") or args.get("count") or 1
        try:
            count = int(n)
        except (TypeError, ValueError):
            count = 1
        return journal.undo(count)
    raise UndoError("unknown action. Use undo or history.")


def display_undo(args: dict) -> str:
    action = str(args.get("action") or "undo").strip()
    if action in {"history", "list"}:
        return "action history"
    n = args.get("n") or args.get("count") or 1
    try:
        count = int(n)
    except (TypeError, ValueError):
        count = 1
    if count == 1:
        return "undo last action"
    return f"undo last {count} actions"
