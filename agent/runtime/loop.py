"""Tool-calling agent loop."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Generator, Optional, Sequence

from agent.runtime.cancel import AgentCancel
from agent.memory.chat_archive import history_for_model
from agent.model.language_model import ToolCall, TurnResult, VegaLLM, VegaLLMError
from agent.skills.catalog import SkillCatalog
from agent.skills.session import SkillSession
from agent.runtime.journal import ActionJournal
from agent.runtime.registry import ToolContext, ToolError, dispatch
from agent.runtime.tools_catalog import get_spec, tool_names_blurb, tools_for_turn
from settings.config import AGENT_MAX_ITERS, HISTORY_MODEL_CHARS, SKILL_INJECT_MAX


@dataclass
class AgentEvent:
    kind: str
    text: str = ""
    tool_name: str = ""
    tool_args: str = ""
    tool_id: str = ""


def load_skills(catalog: Optional[SkillCatalog] = None) -> str:
    store = catalog or SkillCatalog()
    store.refresh()
    return format_injected(store.skills[:SKILL_INJECT_MAX])


def build_system_prompt(
    skills: Optional[str] = None,
    *,
    authoring: bool = False,
    can_review: bool = False,
) -> str:
    if authoring:
        return (
            "You are helping the user write a Vega skill.\n"
            "A skill is a reusable procedure over Vega's desktop tools "
            f"({tool_names_blurb()}) — not a new tool.\n"
            "Prefer named tools (context, files, browser, click_element, set_text) "
            "over raw pixel clicks.\n"
            "Ask short questions until you can write a complete procedure.\n"
            "When you have enough, call propose_skill with title, summary, why, "
            "applies_to, and the full markdown body. Do not call desktop tools.\n"
            "When you call propose_skill, include a short user-facing note in the "
            "same message.\n"
        )
    body = (skills if skills is not None else "").strip()
    skills_block = f"\nLoaded skills:\n{body}\n" if body else "\nNo skills loaded for this turn.\n"
    review = ""
    if can_review:
        review = (
            "If those skills are missing something crucial, you may call "
            "review_skills with no names to read every summary, then "
            f"review_skills with up to {SKILL_INJECT_MAX} slugs to replace them. "
            "Do not do this unless you truly need it. Never load more than "
            f"{SKILL_INJECT_MAX} skills.\n"
        )
    return (
        "You are Vega, a desktop assistant on this Linux machine.\n"
        f"Tools: {tool_names_blurb()}.\n"
        "Skills are optional procedures over those tools, not extra tools.\n"
        "Call context when you need to know the focused app before acting.\n"
        "Prefer files for filesystem work; local_terminal for other headless shell; "
        "browser for web pages; screen_interact for native GUIs "
        "(AT-SPI click_element / set_text first, then locate, then OCR boxes).\n"
        "Never guess click pixels. Never claim actions you did not take.\n"
        "Answer greetings and general-knowledge questions directly in one short "
        "reply. Do not use a tool for that.\n"
        "When you do call a tool, include one short sentence for the user in that "
        "same message saying what you are doing.\n"
        "Do not repeat yourself.\n"
        "The user sees every tool call, argument, and result in the overlay.\n"
        "Actions on this computer are real and immediate. Do not repeat a GUI "
        "action that already succeeded (opening an app, clicking, typing).\n"
        "Before launching an app, check whether it is already open.\n"
        "If the user says Stop, or a tool is cancelled, halt immediately. "
        "Do not retry unless they ask again.\n"
        f"{review}"
        f"{skills_block}"
    )


def _parse_args(raw: str) -> dict:
    raw = (raw or "").strip() or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw}
    return data if isinstance(data, dict) else {"_raw": raw}


def execute_tool(
    call: ToolCall,
    *,
    cancel: Optional[AgentCancel] = None,
    catalog: Optional[SkillCatalog] = None,
    skill_session: Optional[SkillSession] = None,
    journal: Optional[ActionJournal] = None,
    user_message: str = "",
    file_index=None,
    stay_visible: bool = False,
) -> str:
    """Run a registered tool. Returns text (images are not attached by default)."""
    if cancel is not None and cancel.requested:
        return "Cancelled by the user."
    args = _parse_args(call.arguments)
    spec = get_spec(call.name.strip())
    if spec is None:
        return f"Unknown tool: {call.name}"
    ctx = ToolContext(
        cancel=cancel,
        catalog=catalog,
        skill_session=skill_session,
        journal=journal,
        user_message=user_message,
        file_index=file_index,
        stay_visible=stay_visible,
    )
    result = dispatch(spec, args, ctx)
    return result.text


def _tool_message(call: ToolCall, content: str) -> dict:
    return {
        "role": "tool",
        "tool_call_id": call.id,
        "name": call.name,
        "content": content,
        "tool_name": call.name,
    }


def _assistant_tool_message(content: str, calls: list[ToolCall]) -> dict:
    return {
        "role": "assistant",
        "content": content or "",
        "tool_calls": [
            {
                "id": c.id,
                "type": "function",
                "function": {"name": c.name, "arguments": c.arguments},
            }
            for c in calls
        ],
    }


def run_agent(
    llm: VegaLLM,
    message: str,
    *,
    history: Optional[Sequence[dict]] = None,
    system: Optional[str] = None,
    screen_hint: bool = False,
    cancel: Optional[AgentCancel] = None,
    stay_visible: bool = False,
    skills_text: str = "",
    user_turn: int = 1,
    authoring: bool = False,
    catalog: Optional[SkillCatalog] = None,
    skill_session: Optional[SkillSession] = None,
    journal: Optional[ActionJournal] = None,
    file_index=None,
) -> Generator[AgentEvent, None, None]:
    """Yield UI events while looping tools until a final text reply."""
    sys_prompt = system or build_system_prompt(
        skills_text,
        authoring=authoring,
        can_review=user_turn >= 2 and not authoring,
    )
    tool_list = tools_for_turn(user_turn=user_turn, authoring=authoring)
    user = message
    if screen_hint:
        user = (
            "Look at the current screen first (screenshot/OCR), then answer:\n"
            f"{message}"
        )

    messages: list[dict] = [{"role": "system", "content": sys_prompt}]
    messages.extend(history_for_model(history or (), max_chars=HISTORY_MODEL_CHARS))
    messages.append({"role": "user", "content": user})

    hidden = False
    cancel = cancel or AgentCancel()

    try:
        for _ in range(max(1, AGENT_MAX_ITERS)):
            if cancel.requested:
                if hidden:
                    yield AgentEvent("show")
                yield AgentEvent("cancelled", "Stopped.")
                return

            turn = TurnResult()
            for kind, payload in llm.iter_turn(
                messages, tools=tool_list, turn=turn, cancel=cancel
            ):
                if cancel.requested:
                    break
                if kind == "thinking_token":
                    yield AgentEvent("thinking_token", str(payload))
                elif kind == "token":
                    yield AgentEvent("assistant_token", str(payload))

            if cancel.requested:
                if hidden:
                    yield AgentEvent("show")
                    hidden = False
                yield AgentEvent("cancelled", "Stopped.")
                return

            if turn.tool_calls:
                note = (turn.content or "").strip()
                if note:
                    yield AgentEvent("tool_note", text=note)
                messages.append(_assistant_tool_message(turn.content, turn.tool_calls))
                for call in turn.tool_calls:
                    if cancel.requested:
                        break
                    args = _parse_args(call.arguments)
                    yield AgentEvent(
                        "tool_start",
                        tool_name=call.name,
                        tool_args=call.arguments,
                        tool_id=call.id,
                    )
                    spec = get_spec(call.name)
                    must_hide = False
                    if spec is not None and spec.hide_for is not None:
                        must_hide = spec.hide_for(args, stay_visible)
                    if must_hide and not hidden:
                        hidden = True
                        yield AgentEvent("hide")
                    try:
                        text = execute_tool(
                            call,
                            cancel=cancel,
                            catalog=catalog,
                            skill_session=skill_session,
                            journal=journal,
                            user_message=message,
                            file_index=file_index,
                            stay_visible=stay_visible,
                        )
                    except (ToolError, VegaLLMError) as exc:
                        text = str(exc)
                    except Exception as exc:  # noqa: BLE001
                        text = f"Tool error: {exc}"
                    cancelled = cancel.requested
                    yield AgentEvent(
                        "tool_result",
                        text=text,
                        tool_name=call.name,
                        tool_id=call.id,
                    )
                    if call.name == "propose_skill" and text.startswith("SKILL_SAVED:"):
                        yield AgentEvent("skill_proposed", text=text.split(":", 1)[1])
                    messages.append(_tool_message(call, text))
                    if cancelled:
                        break
                if cancel.requested:
                    if hidden:
                        yield AgentEvent("show")
                        hidden = False
                    yield AgentEvent("cancelled", "Stopped.")
                    return
                if authoring and any(c.name == "propose_skill" for c in turn.tool_calls):
                    if hidden:
                        yield AgentEvent("show")
                    return
                continue

            if hidden:
                yield AgentEvent("show")
                hidden = False
            if not turn.content:
                yield AgentEvent("assistant_token", "(no reply)")
            return

        if hidden:
            yield AgentEvent("show")
        yield AgentEvent("error", "Stopped: too many tool steps.")
    except VegaLLMError as exc:
        if hidden:
            yield AgentEvent("show")
        if cancel.requested:
            yield AgentEvent("cancelled", "Stopped.")
            return
        yield AgentEvent("error", str(exc))
    except Exception as exc:  # noqa: BLE001
        if hidden:
            yield AgentEvent("show")
        if cancel.requested:
            yield AgentEvent("cancelled", "Stopped.")
            return
        yield AgentEvent("error", f"Unexpected error: {exc}")
