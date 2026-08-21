"""Parse slash commands typed into the prompt."""

from __future__ import annotations

from typing import Optional

from settings.config import MODE_LOCAL, MODE_PRIVATE
from settings.user_preferences import VegaPrefs


def parse_screen_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/screen":
        return ""
    if lower.startswith("/screen:") or lower.startswith("/screen ") or lower.startswith(
        "/screen\t"
    ):
        rest = stripped[len("/screen") :].lstrip()
        if rest.startswith(":"):
            rest = rest[1:].lstrip()
        return rest
    return None


def parse_learn_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/learn" or lower == "/watch":
        return ""
    for prefix in ("/learn", "/watch"):
        if (
            lower.startswith(prefix + ":")
            or lower.startswith(prefix + " ")
            or lower.startswith(prefix + "\t")
        ):
            rest = stripped[len(prefix) :].lstrip()
            if rest.startswith(":"):
                rest = rest[1:].lstrip()
            return rest
    return None


def parse_skill_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/skill":
        return ""
    if (
        lower.startswith("/skill:")
        or lower.startswith("/skill ")
        or lower.startswith("/skill\t")
    ):
        rest = stripped[len("/skill") :].lstrip()
        if rest.startswith(":"):
            rest = rest[1:].lstrip()
        return rest
    return None


def parse_open_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/open":
        return ""
    if lower.startswith("/open:") or lower.startswith("/open ") or lower.startswith(
        "/open\t"
    ):
        rest = stripped[5:].lstrip()
        if rest.startswith(":"):
            rest = rest[1:].lstrip()
        return rest
    return None


def parse_search_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/search":
        return ""
    if (
        lower.startswith("/search:")
        or lower.startswith("/search ")
        or lower.startswith("/search\t")
    ):
        rest = stripped[7:].lstrip()
        if rest.startswith(":"):
            rest = rest[1:].lstrip()
        return rest
    return None


def parse_anim_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/anim":
        return ""
    if not (
        lower.startswith("/anim ")
        or lower.startswith("/anim:")
        or lower.startswith("/anim\t")
    ):
        return None
    rest = stripped[5:].lstrip()
    if rest.startswith(":"):
        rest = rest[1:].lstrip()
    token = rest.split()[0].lower() if rest else ""
    aliases = {
        "off": VegaPrefs.ANIM_NONE,
        "disable": VegaPrefs.ANIM_NONE,
        "disabled": VegaPrefs.ANIM_NONE,
        "0": VegaPrefs.ANIM_NONE,
    }
    token = aliases.get(token, token)
    if token in VegaPrefs.ANIM_CHOICES:
        return token
    return "__invalid__"


def parse_mode_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/mode":
        return "__toggle__"
    if not (
        lower.startswith("/mode ")
        or lower.startswith("/mode:")
        or lower.startswith("/mode\t")
    ):
        return None
    rest = stripped[5:].lstrip()
    if rest.startswith(":"):
        rest = rest[1:].lstrip()
    token = rest.split()[0].lower() if rest else ""
    aliases = {
        "private": MODE_PRIVATE,
        "server": MODE_PRIVATE,
        "yellow": MODE_PRIVATE,
        "local": MODE_LOCAL,
        "ollama": MODE_LOCAL,
        "red": MODE_LOCAL,
    }
    if token in aliases:
        return aliases[token]
    if not token:
        return "__toggle__"
    return "__invalid__"


def _voice_on_off(token: str, prefix: str) -> Optional[str]:
    if not token or token in {"toggle"}:
        return prefix
    if token in {"on", "1", "true", "enable", "enabled"}:
        return f"{prefix}_on"
    if token in {"off", "0", "false", "disable", "disabled"}:
        return f"{prefix}_off"
    return None


def parse_voice_command(text: str) -> Optional[str]:
    stripped = text.strip()
    lower = stripped.lower()
    if lower == "/voice":
        return "__toggle__"
    if not (
        lower.startswith("/voice ")
        or lower.startswith("/voice:")
        or lower.startswith("/voice\t")
    ):
        return None
    rest = stripped[6:].lstrip()
    if rest.startswith(":"):
        rest = rest[1:].lstrip()
    parts = rest.lower().split()
    if not parts:
        return "__toggle__"
    head, tail = parts[0], parts[1] if len(parts) > 1 else ""
    if head in {"on", "enable", "enabled"}:
        return "on"
    if head in {"off", "disable", "disabled"}:
        return "off"
    if head == "tts":
        got = _voice_on_off(tail, "tts")
        return got if got is not None else "__invalid__"
    if head == "stt":
        got = _voice_on_off(tail, "stt")
        return got if got is not None else "__invalid__"
    if head in {"wake", "wakeword", "wake-word"}:
        got = _voice_on_off(tail, "wake")
        return got if got is not None else "__invalid__"
    if head in {"concise", "short"}:
        return VegaPrefs.STYLE_CONCISE
    if head in {"verbose", "long"}:
        return VegaPrefs.STYLE_VERBOSE
    return "__invalid__"
