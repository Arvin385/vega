"""Explicit list of tools the model may call this turn."""

from __future__ import annotations

from typing import Optional

from agent.memory.chat_archive import search_chats
from agent.runtime.registry import ToolContext, ToolResult, ToolSpec
from agent.skills.catalog import SkillCatalog, format_injected, format_summaries
from settings.config import SCREEN_TOOL_CHARS, SKILL_INJECT_MAX
from tools.automation.automation_tool import display_automation, run_automation
from tools.browser.browser_tool import display_browser, run_browser
from tools.context.context_tool import display_context, run_context
from tools.files.files_tool import display_files, run_files
from tools.memory.memory_tool import display_memory, run_memory
from tools.screen.screen_interact import screen_interact
from tools.terminal.local_terminal import run_terminal
from tools.undo.undo_tool import display_undo, run_undo


def _display_terminal(args: dict) -> str:
    command = str(args.get("command") or args.get("_raw") or "").strip()
    extra: list[str] = []
    cwd = str(args.get("cwd") or "").strip()
    if cwd:
        extra.append(f"in {cwd}")
    if args.get("background"):
        extra.append("in the background")
    if extra:
        return f"{command}  ({', '.join(extra)})"
    return command


def _run_terminal(args: dict, ctx: ToolContext) -> str:
    command = str(args.get("command") or args.get("_raw") or "").strip()
    cwd = args.get("cwd")
    background = bool(args.get("background") or False)
    timeout = args.get("timeout")
    result = run_terminal(
        command,
        cwd=str(cwd) if cwd else None,
        background=background,
        timeout=float(timeout) if timeout is not None else None,
        cancel=ctx.cancel,
    )
    if ctx.journal:
        ctx.journal.record(
            tool="local_terminal",
            summary=command[:80],
            reversible=False,
        )
    return result


_SCREEN_CAPTURE = {"screenshot", "ocr", "read", "tree", "locate"}
_SCREEN_INPUT = {
    "click",
    "double_click",
    "right_click",
    "click_text",
    "click_element",
    "move",
    "scroll",
    "type",
    "key",
    "hotkey",
    "focus",
    "set_text",
}


def _display_screen(args: dict) -> str:
    action = str(args.get("action") or "").strip()
    x, y = args.get("x"), args.get("y")
    text = str(args.get("text") or args.get("name") or "").strip()
    keys = str(args.get("keys") or "").strip()
    ref = str(args.get("ref") or "").strip()
    if action == "screenshot":
        return "screenshot"
    if action in {"ocr", "read"}:
        return "read the screen"
    if action == "tree":
        return "inspect accessibility tree"
    if action == "locate":
        return f"locate “{args.get('query') or text}”" if (args.get("query") or text) else "locate on screen"
    if action == "click_element":
        return f"click {ref or text or 'element'}"
    if action == "focus":
        return f"focus {ref or text or 'element'}"
    if action == "set_text":
        return f"set text in {ref or text or 'field'}"
    if action == "click":
        return f"click ({x}, {y})" if x is not None else "click"
    if action == "double_click":
        return f"double-click ({x}, {y})" if x is not None else "double-click"
    if action == "right_click":
        return f"right-click ({x}, {y})" if x is not None else "right-click"
    if action == "click_text":
        return f"click “{text}”" if text else "click text"
    if action == "move":
        return f"move to ({x}, {y})" if x is not None else "move"
    if action == "scroll":
        return "scroll"
    if action == "type":
        return f"type “{text}”" if text else "type"
    if action in {"key", "hotkey"}:
        return f"press {keys}" if keys else "press key"
    return action or "screen"


def _run_screen(args: dict, ctx: ToolContext) -> ToolResult:
    action = str(args.get("action") or "").strip()
    text, image = screen_interact(
        action,
        x=args.get("x"),
        y=args.get("y"),
        text=args.get("text"),
        button=str(args.get("button") or "left"),
        clicks=int(args.get("clicks") or 1),
        dy=int(args.get("dy") or 0),
        dx=int(args.get("dx") or 0),
        keys=args.get("keys"),
        name=args.get("name"),
        role=args.get("role"),
        ref=args.get("ref"),
        query=args.get("query"),
        cancel=ctx.cancel,
    )
    if ctx.journal and action in _SCREEN_INPUT:
        ctx.journal.record(
            tool="screen_interact",
            summary=_display_screen(args),
            reversible=False,
        )
    return ToolResult(text=text, image_b64=image)


def _hide_screen(args: dict, stay_visible: bool) -> bool:
    action = str(args.get("action") or "").strip().lower()
    if action in _SCREEN_CAPTURE:
        return True
    if stay_visible:
        return False
    return action in _SCREEN_INPUT or not action


def _display_search_chats(args: dict) -> str:
    query = str(args.get("query") or args.get("_raw") or "").strip()
    if not query:
        return "list recent chats"
    return f"search chats for “{query}”"


def _run_search_chats(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query") or args.get("_raw") or "")
    return search_chats(query)


def _run_review(args: dict, ctx: ToolContext) -> str:
    store = ctx.catalog or SkillCatalog()
    store.refresh()
    names = args.get("names")
    if not names:
        return format_summaries(store.skills)
    slugs = names if isinstance(names, list) else [names]
    slugs = [str(s).strip() for s in slugs if str(s).strip()][:SKILL_INJECT_MAX]
    picked = store.by_slugs(slugs)
    missing = [s for s in slugs if store.by_slug(s) is None]
    if ctx.skill_session is not None:
        ctx.skill_session.adopt([skill.slug for skill in picked])
    note = ""
    if missing:
        note = "\nUnknown slugs: " + ", ".join(missing)
    if not picked:
        return "No matching skills." + note
    return format_injected(picked) + note


def _display_review(args: dict) -> str:
    names = args.get("names")
    if not names:
        return "list skill summaries"
    if isinstance(names, list):
        return "load skills " + ", ".join(str(n) for n in names)
    return f"load skill {names}"


def _run_propose(args: dict, ctx: ToolContext) -> str:
    store = ctx.catalog or SkillCatalog()
    skill = store.write(
        title=str(args.get("title") or "Untitled skill"),
        summary=str(args.get("summary") or ""),
        why=str(args.get("why") or ""),
        applies_to=str(args.get("applies_to") or ""),
        body=str(args.get("body") or ""),
    )
    return f"SKILL_SAVED:{skill.slug}"


def _display_propose(args: dict) -> str:
    title = str(args.get("title") or "").strip()
    return f"write skill “{title}”" if title else "write skill"


CONTEXT = ToolSpec(
    name="context",
    description=(
        "Read the focused app/window, selection, clipboard, and inferred project. "
        "Call snapshot before guessing which GUI tool to use. "
        "If browser_front is yes, prefer the browser tool over pixel clicks."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": ["snapshot", "clipboard", "selection"],
            "description": "Default snapshot.",
        }
    },
    run=run_context,
    display=display_context,
)

FILES = ToolSpec(
    name="files",
    description=(
        "Structured file operations under $HOME: search, list, read, write, patch, "
        "mkdir, move, copy, delete (trash). Prefer this over local_terminal for files. "
        "Mutating calls are undoable this session."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": [
                "search",
                "list",
                "read",
                "write",
                "patch",
                "mkdir",
                "move",
                "copy",
                "delete",
            ],
        },
        "path": {"type": "string"},
        "dest": {"type": "string", "description": "Destination for move/copy."},
        "query": {"type": "string", "description": "For search."},
        "content": {"type": "string", "description": "For write."},
        "text": {"type": "string"},
        "old": {"type": "string", "description": "Unique span to replace for patch."},
        "new": {"type": "string"},
        "replace_all": {"type": "boolean"},
        "start": {"type": "integer", "description": "Read start line (1-based)."},
        "end": {"type": "integer"},
        "confirm": {"type": "boolean", "description": "Required for permanent delete without trash."},
    },
    required=["action"],
    run=run_files,
    display=display_files,
)

TERMINAL = ToolSpec(
    name="local_terminal",
    description=(
        "Run an allowlisted shell command on this Linux machine. "
        "Use for headless work the user does not need to watch. "
        "Do not use this for visible GUI actions. Prefer the files tool for read/write/move."
    ),
    parameters={
        "command": {
            "type": "string",
            "description": "Shell command. Each binary must be on the allowlist.",
        },
        "cwd": {"type": "string"},
        "background": {
            "type": "boolean",
            "description": "If true, start detached and return pid + log path.",
        },
        "timeout": {"type": "number"},
    },
    required=["command"],
    run=_run_terminal,
    display=_display_terminal,
)

SCREEN = ToolSpec(
    name="screen_interact",
    description=(
        "See and control the desktop. Inspect with screenshot (AT-SPI tree + OCR boxes) "
        "or action=tree. Click with click_element (name/role/ref) or set_text on fields. "
        "Use locate for icons when AT-SPI has no node. Do not guess pixels. "
        "Prefer browser when a browser is focused."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": [
                "screenshot",
                "tree",
                "locate",
                "ocr",
                "click_element",
                "focus",
                "set_text",
                "click",
                "double_click",
                "right_click",
                "click_text",
                "move",
                "scroll",
                "type",
                "key",
            ],
        },
        "x": {"type": "integer", "description": "Logical / xdotool pixel X."},
        "y": {"type": "integer", "description": "Logical / xdotool pixel Y."},
        "text": {"type": "string"},
        "name": {"type": "string", "description": "Accessible name for click_element/set_text."},
        "role": {"type": "string", "description": "Accessible role, e.g. text, push button."},
        "ref": {"type": "string", "description": "AT-SPI ref from tree/screenshot (a1, a2, …)."},
        "query": {"type": "string", "description": "What to find for locate."},
        "button": {"type": "string", "enum": ["left", "middle", "right"]},
        "clicks": {"type": "integer"},
        "dy": {"type": "integer", "description": "Scroll steps; positive = up."},
        "dx": {"type": "integer"},
        "keys": {"type": "string", "description": "Key or chord, e.g. Return, ctrl+c."},
    },
    required=["action"],
    run=_run_screen,
    display=_display_screen,
    hide_for=_hide_screen,
    clip_limit=SCREEN_TOOL_CHARS,
)

BROWSER = ToolSpec(
    name="browser",
    description=(
        "DOM/accessibility control of Brave/Chromium via CDP. "
        "snapshot then click/type by ref. No JavaScript evaluate. "
        "If CDP is down, say so and use screen_interact."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": [
                "status",
                "tabs",
                "navigate",
                "snapshot",
                "click",
                "type",
                "press",
                "wait",
                "back",
            ],
        },
        "url": {"type": "string"},
        "ref": {"type": "string", "description": "AX ref from snapshot (b1, b2, …)."},
        "name": {"type": "string"},
        "role": {"type": "string"},
        "text": {"type": "string", "description": "Text to type, or name fallback."},
        "keys": {"type": "string"},
        "ms": {"type": "integer"},
    },
    required=["action"],
    run=run_browser,
    display=display_browser,
)

MEMORY = ToolSpec(
    name="memory",
    description=(
        "Store and search durable facts (user / project / session). "
        "Not a substitute for search_chats (archived transcripts). "
        "Store only when the user asked to remember, or after they accept a learned skill."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": ["search", "list", "store", "clear_session"],
        },
        "query": {"type": "string"},
        "text": {"type": "string", "description": "Fact to store."},
        "scope": {
            "type": "string",
            "enum": ["user", "project", "session"],
        },
        "project": {"type": "string"},
        "tags": {"type": "string"},
    },
    run=run_memory,
    display=display_memory,
)

SEARCH_CHATS = ToolSpec(
    name="search_chats",
    description=(
        "Search archived Vega chats (sessions already closed with Esc). "
        "The current open session is already in the messages."
    ),
    parameters={
        "query": {
            "type": "string",
            "description": "Keywords to find. Empty lists recent archives.",
        }
    },
    run=_run_search_chats,
    display=_display_search_chats,
    clip_limit=6000,
)

AUTOMATION = ToolSpec(
    name="automation",
    description=(
        "Timers, one-shot clock times, file watches, and window-title watches. "
        "When a job fires, Vega shows the overlay and starts a turn with the prompt."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": ["list", "timer", "at", "watch_file", "watch_window", "cancel"],
        },
        "seconds": {"type": "number"},
        "minutes": {"type": "number"},
        "when": {"type": "string", "description": "ISO datetime for action=at."},
        "path": {"type": "string"},
        "match": {"type": "string", "description": "Window title/class substring."},
        "prompt": {"type": "string", "description": "What Vega should do when it fires."},
        "text": {"type": "string"},
        "id": {"type": "string", "description": "Job id to cancel."},
        "cooldown": {"type": "number"},
    },
    required=["action"],
    run=run_automation,
    display=display_automation,
)

UNDO = ToolSpec(
    name="undo",
    description=(
        "Roll back reversible actions from this session (file writes/moves, memory stores, "
        "browser navigations, automation creates). Clicks, typing, and sends cannot be undone."
    ),
    parameters={
        "action": {"type": "string", "enum": ["undo", "history"]},
        "n": {"type": "integer", "description": "How many reversible actions to undo."},
    },
    run=run_undo,
    display=display_undo,
)

REVIEW_SKILLS = ToolSpec(
    name="review_skills",
    description=(
        "Only on a follow-up turn, and only if the already-loaded skills "
        "are missing something crucial. Call with no names to read every "
        "skill summary. Call with names (max 3 slugs) to replace the "
        "loaded skills for the rest of this session."
    ),
    parameters={
        "names": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Up to 3 skill slugs to load. Omit to list summaries.",
        }
    },
    run=_run_review,
    display=_display_review,
    meta=True,
)

PROPOSE_SKILL = ToolSpec(
    name="propose_skill",
    description=(
        "Save a new skill file after the user has explained the procedure "
        "or after a watch-and-learn trace. Only while authoring a skill."
    ),
    parameters={
        "title": {"type": "string"},
        "summary": {"type": "string", "description": "One or two sentences."},
        "why": {"type": "string", "description": "When to use this skill."},
        "applies_to": {"type": "string"},
        "body": {
            "type": "string",
            "description": "Full markdown procedure the agent should follow.",
        },
    },
    required=["title", "summary", "why", "applies_to", "body"],
    run=_run_propose,
    display=_display_propose,
    meta=True,
)

DESKTOP_TOOLS: list[ToolSpec] = [
    CONTEXT,
    FILES,
    TERMINAL,
    SCREEN,
    BROWSER,
    MEMORY,
    SEARCH_CHATS,
    AUTOMATION,
    UNDO,
]

META_BY_NAME = {
    REVIEW_SKILLS.name: REVIEW_SKILLS,
    PROPOSE_SKILL.name: PROPOSE_SKILL,
}

BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in DESKTOP_TOOLS}
BY_NAME.update(META_BY_NAME)


def get_spec(name: str) -> Optional[ToolSpec]:
    return BY_NAME.get(name)


def tools_for_turn(*, user_turn: int = 1, authoring: bool = False) -> list[dict]:
    if authoring:
        return [PROPOSE_SKILL.schema()]
    schemas = [spec.schema() for spec in DESKTOP_TOOLS]
    if user_turn >= 2:
        schemas.append(REVIEW_SKILLS.schema())
    return schemas


def tool_names_blurb() -> str:
    return (
        "context (focused app/window/selection/clipboard/project), "
        "files (structured FS under $HOME), "
        "local_terminal (allowlisted shell), "
        "screen_interact (AT-SPI / locate / OCR GUI), "
        "browser (DOM/AX for Brave/Chromium), "
        "memory (durable facts), "
        "search_chats (old sessions closed with Esc), "
        "automation (timers and watches), "
        "undo (session rollback of reversible actions)"
    )
