"""LLM tool wrapper around the durable memory store."""

from __future__ import annotations

from agent.runtime.registry import ToolContext, ToolError
from tools.memory import memory_store


class MemoryError(ToolError):
    """Raised when a memory action fails."""


def run_memory(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action") or "search").strip().lower()
    scope = str(args.get("scope") or "").strip().lower()
    project = str(args.get("project") or "").strip()
    query = str(args.get("query") or args.get("text") or "").strip()

    if action in {"search", "find"}:
        return memory_store.search_notes(query, scope=scope, project=project)

    if action == "list":
        return memory_store.list_notes(scope=scope, project=project)

    if action == "store":
        text = str(args.get("text") or args.get("content") or query).strip()
        if not text:
            raise MemoryError("store requires text")
        asked = "remember" in (ctx.user_message or "").lower() or "store" in (
            ctx.user_message or ""
        ).lower()
        source = "user" if asked else "agent"
        note = memory_store.store(
            text,
            scope=scope or "user",
            tags=str(args.get("tags") or ""),
            source=source,
            project=project,
        )
        nid = note["id"]
        if ctx.journal:
            ctx.journal.record(
                tool="memory",
                summary=f"store {nid}",
                reversible=True,
                inverse=(lambda i=nid: memory_store.delete_note(i)),
            )
        return f"stored memory {nid} ({note['scope']})"

    if action == "clear_session":
        return memory_store.clear_session()

    raise MemoryError("unknown action. Use search, list, store, or clear_session.")


def display_memory(args: dict) -> str:
    action = str(args.get("action") or "search").strip()
    query = str(args.get("query") or args.get("text") or "").strip()
    if action == "store":
        preview = query or str(args.get("content") or "")
        return f"remember “{preview[:60]}”" if preview else "store memory"
    if action == "list":
        return "list memories"
    if action == "clear_session":
        return "clear session memory"
    return f"search memory for “{query}”" if query else "search memory"
