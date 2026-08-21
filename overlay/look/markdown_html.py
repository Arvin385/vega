"""Markdown → Qt RichText HTML for overlay labels and the compact bubble."""

from __future__ import annotations

import html
import re
from typing import Optional

from overlay.look import theme
from overlay.look.colors import RESPONSE, TEXT_MUTED

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_UL = re.compile(r"^([-*+])\s+(.*)$")
_OL = re.compile(r"^(\d+)[.)]\s+(.*)$")
_QUOTE = re.compile(r"^>\s?(.*)$")
_HR = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")
_INLINE_CODE = re.compile(r"`([^`]+)`")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)|(?<!_)_(?!_)(.+?)(?<!_)_(?!_)")
_STRIKE = re.compile(r"~~(.+?)~~")


def markdown_to_qt_html(text: str, *, color: Optional[str] = None) -> str:
    """Convert a markdown fragment to Qt-safe HTML. Incomplete tokens stay visible."""
    body = _blocks((text or "").replace("\r\n", "\n"))
    tint = color or RESPONSE.name()
    return f'<div style="color:{tint};">{body}</div>'


def _styles() -> dict[str, str]:
    r, g, b = theme.rgb()
    neon = theme.neon().name()
    muted = TEXT_MUTED.name()
    code = (
        "font-family:'JetBrains Mono','Source Code Pro',monospace;font-size:12px;"
        f"background:rgba({r},{g},{b},0.16);color:{neon};padding:1px 5px;"
        "border-radius:4px;"
    )
    pre = (
        "font-family:'JetBrains Mono','Source Code Pro',monospace;font-size:12px;"
        f"background:rgba({r},{g},{b},0.10);color:{RESPONSE.name()};"
        "padding:8px 10px;border-radius:8px;white-space:pre-wrap;"
    )
    return {
        "code": code,
        "pre": pre,
        "h": "font-weight:700;margin:10px 0 4px 0;",
        "p": "margin:0 0 8px 0;",
        "quote": (
            f"color:{muted};border-left:2px solid rgba({r},{g},{b},0.5);"
            "padding-left:10px;margin:6px 0;"
        ),
        "a": f"color:{neon};text-decoration:none;",
        "li": "margin:1px 0;",
    }


def _blocks(text: str) -> str:
    if not text:
        return ""
    styles = _styles()
    chunks: list[str] = []
    i = 0
    lines = text.split("\n")
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            html_block, i = _fence(lines, i, styles)
            chunks.append(html_block)
            continue
        if _HR.match(stripped):
            r, g, b = theme.rgb()
            chunks.append(
                f'<hr style="border:none;border-top:1px solid rgba({r},{g},{b},0.28);'
                'margin:10px 0;"/>'
            )
            i += 1
            continue
        heading = _HEADING.match(line)
        if heading:
            level = min(len(heading.group(1)), 4)
            size = {1: 18, 2: 16, 3: 14, 4: 13}[level]
            inner = _inline(heading.group(2), styles)
            chunks.append(
                f'<p style="{styles["h"]}font-size:{size}px;">{inner}</p>'
            )
            i += 1
            continue
        if _UL.match(line):
            html_block, i = _list(lines, i, ordered=False, styles=styles)
            chunks.append(html_block)
            continue
        if _OL.match(line):
            html_block, i = _list(lines, i, ordered=True, styles=styles)
            chunks.append(html_block)
            continue
        if _QUOTE.match(line):
            html_block, i = _blockquote(lines, i, styles)
            chunks.append(html_block)
            continue
        if stripped == "":
            i += 1
            continue
        para, i = _paragraph(lines, i, styles)
        chunks.append(para)
    return "".join(chunks) or _inline(text, styles)


def _fence(lines: list[str], start: int, styles: dict[str, str]) -> tuple[str, int]:
    lang = lines[start].strip()[3:].strip()
    body_lines: list[str] = []
    i = start + 1
    while i < len(lines):
        if lines[i].strip().startswith("```"):
            i += 1
            break
        body_lines.append(lines[i])
        i += 1
    code = html.escape("\n".join(body_lines).rstrip("\n"))
    lang_html = (
        f'<div style="color:{TEXT_MUTED.name()};font-size:11px;margin-bottom:4px;">'
        f"{html.escape(lang)}</div>"
        if lang
        else ""
    )
    return f'{lang_html}<pre style="{styles["pre"]}">{code}</pre>', i


def _list(
    lines: list[str], start: int, *, ordered: bool, styles: dict[str, str]
) -> tuple[str, int]:
    matcher = _OL if ordered else _UL
    items: list[str] = []
    i = start
    while i < len(lines):
        match = matcher.match(lines[i])
        if not match:
            if lines[i].strip() == "" and i + 1 < len(lines) and matcher.match(lines[i + 1]):
                i += 1
                continue
            break
        items.append(f'<li style="{styles["li"]}">{_inline(match.group(2), styles)}</li>')
        i += 1
    tag = "ol" if ordered else "ul"
    return f'<{tag} style="margin:4px 0 8px 1.2em;padding:0;">{"".join(items)}</{tag}>', i


def _blockquote(lines: list[str], start: int, styles: dict[str, str]) -> tuple[str, int]:
    parts: list[str] = []
    i = start
    while i < len(lines):
        match = _QUOTE.match(lines[i])
        if not match:
            break
        parts.append(_inline(match.group(1), styles) if match.group(1) else "<br/>")
        i += 1
    inner = "<br/>".join(parts)
    return f'<div style="{styles["quote"]}">{inner}</div>', i


def _paragraph(lines: list[str], start: int, styles: dict[str, str]) -> tuple[str, int]:
    parts: list[str] = []
    i = start
    while i < len(lines):
        line = lines[i]
        if (
            line.strip() == ""
            or line.strip().startswith("```")
            or _HEADING.match(line)
            or _UL.match(line)
            or _OL.match(line)
            or _QUOTE.match(line)
            or _HR.match(line.strip())
        ):
            break
        parts.append(_inline(line, styles))
        i += 1
    inner = "<br/>".join(parts)
    return f'<p style="{styles["p"]}">{inner}</p>', i


def _inline(text: str, styles: dict[str, str]) -> str:
    placeholders: list[str] = []

    def hold(chunk: str) -> str:
        placeholders.append(chunk)
        return f"\x00{len(placeholders) - 1}\x00"

    def codes(match: re.Match) -> str:
        return hold(
            f'<code style="{styles["code"]}">{html.escape(match.group(1))}</code>'
        )

    work = _INLINE_CODE.sub(codes, text)

    def links(match: re.Match) -> str:
        label = html.escape(match.group(1))
        href = html.escape(match.group(2), quote=True)
        return hold(f'<a href="{href}" style="{styles["a"]}">{label}</a>')

    work = _LINK.sub(links, work)
    work = html.escape(work)

    def bold(match: re.Match) -> str:
        inner = match.group(1) or match.group(2) or ""
        return f"<b>{inner}</b>"

    def italic(match: re.Match) -> str:
        inner = match.group(1) or match.group(2) or ""
        return f"<i>{inner}</i>"

    def strike(match: re.Match) -> str:
        return f"<s>{match.group(1)}</s>"

    work = _BOLD.sub(bold, work)
    work = _STRIKE.sub(strike, work)
    work = _ITALIC.sub(italic, work)
    for index, chunk in enumerate(placeholders):
        work = work.replace(f"\x00{index}\x00", chunk)
    return work
