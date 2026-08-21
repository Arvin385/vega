"""Human-readable tool lines for the overlay (never dump raw JSON)."""

from __future__ import annotations

import json

from agent.runtime.tools_catalog import get_spec


def parse_tool_args(raw: str) -> dict:
    text = (raw or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return {"_raw": " ".join(text.split())}
    return data if isinstance(data, dict) else {"_raw": str(data)}


def tool_title(name: str, *, running: bool, cancelled: bool = False) -> str:
    label = (name or "tool").strip() or "tool"
    if cancelled:
        return label
    if running:
        return f"Running {label}…"
    return label


def human_tool_command(name: str, arguments: str) -> str:
    args = parse_tool_args(arguments)
    spec = get_spec(name)
    if spec is not None:
        try:
            return spec.display(args) or ""
        except Exception:
            pass
    return str(args.get("_raw") or "").strip()
