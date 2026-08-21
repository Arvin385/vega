"""Screen interaction — AT-SPI, screenshot, OCR boxes, click, scroll, type, keys."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from agent.runtime.cancel import AgentCancel
from agent.runtime.registry import ToolError
from tools.screen.screen_text import (
    ScreenOCRError,
    capture_all_monitors,
    prepare_image_for_vision,
    run_tesseract,
)

_LAST_IMG_W = 0
_LAST_IMG_H = 0
_LAST_DISP_W = 0
_LAST_DISP_H = 0


class ScreenInteractError(ToolError):
    """Raised when a screen action fails."""


def _which_xdotool() -> str:
    path = shutil.which("xdotool")
    if not path:
        raise ScreenInteractError("xdotool not found — install xdotool for mouse/keyboard")
    return path


def _run_xdotool(
    args: list[str],
    *,
    timeout: float = 8.0,
    cancel: Optional[AgentCancel] = None,
) -> str:
    if cancel is not None and cancel.requested:
        raise ScreenInteractError("Cancelled by the user.")
    binary = _which_xdotool()
    try:
        completed = subprocess.run(
            [binary, *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ScreenInteractError("xdotool timed out") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise ScreenInteractError(
            f"xdotool failed (code {completed.returncode}): {detail}"
        )
    return (completed.stdout or "").strip()


def display_size() -> tuple[int, int]:
    try:
        out = _run_xdotool(["getdisplaygeometry"])
        parts = out.split()
        if len(parts) >= 2:
            return int(parts[0]), int(parts[1])
    except (ScreenInteractError, ValueError):
        pass
    return 0, 0


def _png_size(image_path: Path) -> tuple[int, int]:
    try:
        from PIL import Image

        with Image.open(image_path) as img:
            return int(img.size[0]), int(img.size[1])
    except Exception:
        return 0, 0


def _scale() -> tuple[float, float]:
    if _LAST_IMG_W and _LAST_DISP_W:
        return _LAST_DISP_W / _LAST_IMG_W, _LAST_DISP_H / max(1, _LAST_IMG_H)
    return 1.0, 1.0


def to_logical(x: int, y: int) -> tuple[int, int]:
    sx, sy = _scale()
    return int(round(x * sx)), int(round(y * sy))


def maybe_to_logical(x: int, y: int) -> tuple[int, int]:
    """If coords look like screenshot pixels on a HiDPI capture, scale them."""
    if _LAST_IMG_W and _LAST_DISP_W and _LAST_IMG_W > _LAST_DISP_W * 1.15:
        if x > _LAST_DISP_W or y > _LAST_DISP_H:
            return to_logical(x, y)
    return x, y


def screenshot(output_path: Optional[Path] = None) -> Path:
    global _LAST_IMG_W, _LAST_IMG_H, _LAST_DISP_W, _LAST_DISP_H
    try:
        path = capture_all_monitors(output_path)
    except ScreenOCRError as exc:
        raise ScreenInteractError(str(exc)) from exc
    _LAST_IMG_W, _LAST_IMG_H = _png_size(path)
    _LAST_DISP_W, _LAST_DISP_H = display_size()
    return path


def ocr_plain(image_path: Path) -> str:
    try:
        return run_tesseract(image_path)
    except ScreenOCRError as exc:
        raise ScreenInteractError(str(exc)) from exc


def ocr_words(image_path: Path, *, min_conf: float = 25.0) -> list[dict]:
    """Word boxes from Tesseract TSV (image pixel coords)."""
    cmd = [
        "tesseract",
        str(image_path),
        "stdout",
        "-l",
        "eng",
        "--psm",
        "11",
        "tsv",
    ]
    try:
        completed = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except FileNotFoundError as exc:
        raise ScreenInteractError("tesseract not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise ScreenInteractError("tesseract timed out") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise ScreenInteractError(f"tesseract tsv failed: {detail}")

    lines = (completed.stdout or "").splitlines()
    if not lines:
        return []
    header = lines[0].split("\t")
    try:
        i_level = header.index("level")
        i_left = header.index("left")
        i_top = header.index("top")
        i_w = header.index("width")
        i_h = header.index("height")
        i_conf = header.index("conf")
        i_text = header.index("text")
    except ValueError as exc:
        raise ScreenInteractError("unexpected tesseract tsv header") from exc

    words: list[dict] = []
    for line in lines[1:]:
        cols = line.split("\t")
        if len(cols) <= max(i_level, i_text, i_conf):
            continue
        try:
            if int(cols[i_level]) != 5:
                continue
        except ValueError:
            continue
        text = (cols[i_text] or "").strip()
        if not text:
            continue
        try:
            conf = float(cols[i_conf])
        except ValueError:
            conf = 0.0
        if conf < min_conf:
            continue
        try:
            left = int(cols[i_left])
            top = int(cols[i_top])
            width = int(cols[i_w])
            height = int(cols[i_h])
        except ValueError:
            continue
        cx, cy = left + width // 2, top + height // 2
        lx, ly = to_logical(cx, cy)
        words.append(
            {
                "text": text,
                "x": left,
                "y": top,
                "w": width,
                "h": height,
                "cx": lx,
                "cy": ly,
                "conf": int(conf),
            }
        )
    return words


def format_ocr_report(image_path: Path, *, max_words: int = 80) -> str:
    from tools.screen.atspi_tree import format_tree

    words = ocr_words(image_path)
    text = ocr_plain(image_path)
    disp = f"{_LAST_DISP_W}x{_LAST_DISP_H}" if _LAST_DISP_W else "unknown"
    img = f"{_LAST_IMG_W}x{_LAST_IMG_H}" if _LAST_IMG_W else "unknown"
    sx, sy = _scale()
    lines = [
        f"screenshot: {image_path}",
        f"image: {img}",
        f"display: {disp}",
        f"scale: {sx:.3f}, {sy:.3f} (image → xdotool logical)",
        "",
        format_tree(),
        "",
        "WORD BOXES (cx,cy is xdotool / logical click target):",
    ]
    shown = words[:max_words]
    if not shown:
        lines.append("(none)")
    else:
        for word in shown:
            lines.append(
                f'{word["cx"]},{word["cy"]}  "{word["text"]}"  '
                f'{word["w"]}x{word["h"]} conf={word["conf"]}'
            )
        if len(words) > max_words:
            lines.append(f"… {len(words) - max_words} more words omitted")
    ocr = (text.strip() or "(none)")
    if len(ocr) > 2500:
        ocr = ocr[:2500] + f"\n… OCR truncated ({len(text) - 2500} more chars)"
    lines.extend(["", "OCR TEXT:", ocr])
    lines.append(
        "Prefer AT-SPI refs (click_element). Use locate for icons. "
        "Do not guess pixels."
    )
    return "\n".join(lines)


def _best_text_hit(needle: str, words: list[dict]) -> Optional[dict]:
    q = " ".join(needle.lower().split())
    if not q or not words:
        return None
    # Join nearby words into a haystack with positions.
    joined = " ".join(w["text"] for w in words)
    low = joined.lower()
    if q in low:
        # Click the first word of the match.
        acc = 0
        for i, w in enumerate(words):
            piece = w["text"]
            # +1 for spaces except last handled loosely
            start = acc
            end = acc + len(piece)
            window = low[start : start + len(q) + 24]
            if window.startswith(q) or q.split()[0] == piece.lower():
                if q.startswith(piece.lower()) or piece.lower() in q:
                    span = [w]
                    built = piece.lower()
                    j = i + 1
                    while built != q and j < len(words):
                        built = (built + " " + words[j]["text"]).lower()
                        span.append(words[j])
                        j += 1
                        if len(built) > len(q) + 8:
                            break
                    if q in built or built in q:
                        xs = [s["cx"] for s in span]
                        ys = [s["cy"] for s in span]
                        return {
                            "cx": sum(xs) // len(xs),
                            "cy": sum(ys) // len(ys),
                            "text": " ".join(s["text"] for s in span),
                        }
            acc = end + 1
    # Fallback: highest-confidence exact / prefix word.
    scored: list[tuple[float, dict]] = []
    for w in words:
        t = w["text"].lower()
        score = 0.0
        if t == q:
            score = 100 + w["conf"]
        elif t.startswith(q) or q.startswith(t):
            score = 70 + w["conf"]
        elif q in t:
            score = 50 + w["conf"]
        if score:
            scored.append((score, w))
    if not scored:
        return None
    scored.sort(key=lambda p: -p[0])
    hit = scored[0][1]
    return {"cx": hit["cx"], "cy": hit["cy"], "text": hit["text"]}


def move(x: int, y: int) -> None:
    _run_xdotool(["mousemove", "--sync", str(int(x)), str(int(y))])


def click(
    x: Optional[int] = None,
    y: Optional[int] = None,
    *,
    button: str = "left",
    count: int = 1,
) -> str:
    buttons = {"left": "1", "middle": "2", "right": "3"}
    b = buttons.get((button or "left").lower())
    if b is None:
        raise ScreenInteractError(f"unknown button: {button}")
    if x is not None and y is not None:
        lx, ly = maybe_to_logical(int(x), int(y))
        move(lx, ly)
        x, y = lx, ly
    n = max(1, min(int(count), 5))
    for _ in range(n):
        _run_xdotool(["click", "--clearmodifiers", b])
    where = f" at {int(x)},{int(y)}" if x is not None and y is not None else ""
    return f"{button} click x{n}{where}"


def scroll(
    *,
    x: Optional[int] = None,
    y: Optional[int] = None,
    dy: int = 0,
    dx: int = 0,
) -> str:
    if x is not None and y is not None:
        move(int(x), int(y))
    # X11: 4=up, 5=down, 6=left, 7=right
    steps = []
    if dy:
        button = "4" if dy > 0 else "5"
        for _ in range(min(abs(int(dy)), 40)):
            _run_xdotool(["click", button])
        steps.append(f"dy={int(dy)}")
    if dx:
        button = "7" if dx > 0 else "6"
        for _ in range(min(abs(int(dx)), 40)):
            _run_xdotool(["click", button])
        steps.append(f"dx={int(dx)}")
    if not steps:
        return "scroll: nothing to do (pass dy and/or dx)"
    return "scrolled " + ", ".join(steps)


def type_text(text: str, *, delay_ms: int = 8) -> str:
    if not text:
        return "typed nothing"
    _run_xdotool(
        ["type", "--clearmodifiers", "--delay", str(max(0, int(delay_ms))), "--", text],
        timeout=60.0,
    )
    return f"typed {len(text)} chars"


def press_key(keys: str) -> str:
    chord = (keys or "").strip()
    if not chord:
        raise ScreenInteractError("key is empty")
    # Allow "ctrl+c" or "Return"
    _run_xdotool(["key", "--clearmodifiers", chord])
    return f"key {chord}"


def click_text(needle: str, image_path: Optional[Path] = None) -> str:
    from tools.screen.atspi_tree import find_node

    node = find_node(name=needle)
    if node is not None:
        return click_element(name=needle)
    path = image_path or screenshot()
    words = ocr_words(path)
    hit = _best_text_hit(needle, words)
    if hit is None:
        raise ScreenInteractError(f"could not find on-screen text: {needle!r}")
    # Labels sit above empty fields — nudge into the control when the box is short.
    cx, cy = int(hit["cx"]), int(hit["cy"])
    h = int(hit.get("h") or 0)
    if h and h < 28:
        cy = cy + max(12, h)
    click(cx, cy)
    return f'clicked "{hit["text"]}" at {cx},{cy}'


def click_element(
    *,
    name: str = "",
    role: str = "",
    ref: str = "",
    button: str = "left",
) -> str:
    from tools.screen.atspi_tree import click_node, find_node

    node = find_node(ref=ref, name=name, role=role)
    if node is None:
        raise ScreenInteractError(
            f"no AT-SPI node matching ref={ref!r} name={name!r} role={role!r}"
        )
    if click_node(node):
        return f"clicked {node.ref} {node.role} “{node.name}” via AT-SPI"
    click(node.cx, node.cy, button=button)
    return f"clicked {node.ref} {node.role} “{node.name}” at {node.cx},{node.cy}"


def focus_element(*, name: str = "", role: str = "", ref: str = "") -> str:
    from tools.screen.atspi_tree import click_node, find_node

    node = find_node(ref=ref, name=name, role=role)
    if node is None:
        raise ScreenInteractError("no AT-SPI node to focus")
    click_node(node)
    click(node.cx, node.cy)
    return f"focused {node.ref} {node.role} “{node.name}”"


def set_element_text(
    text: str,
    *,
    name: str = "",
    role: str = "",
    ref: str = "",
) -> str:
    from tools.screen.atspi_tree import find_node, set_node_text

    node = find_node(ref=ref, name=name, role=role or "text")
    if node is None:
        raise ScreenInteractError("no AT-SPI editable to set_text")
    if node.password:
        raise ScreenInteractError("refusing to set text on a password field")
    if set_node_text(node, text):
        return f"set_text on {node.ref} “{node.name}” ({len(text)} chars)"
    click(node.cx, node.cy)
    press_key("ctrl+a")
    type_text(text)
    return f"typed into {node.ref} “{node.name}” ({len(text)} chars)"


def take_screenshot_bundle() -> tuple[str, Optional[str]]:
    """Capture + OCR report + optional vision JPEG (base64)."""
    path = screenshot()
    report = format_ocr_report(path)
    try:
        image_b64 = prepare_image_for_vision(path)
    except Exception:
        image_b64 = None
    return report, image_b64


def screen_interact(
    action: str,
    *,
    x: Optional[int] = None,
    y: Optional[int] = None,
    text: Optional[str] = None,
    button: str = "left",
    clicks: int = 1,
    dy: int = 0,
    dx: int = 0,
    keys: Optional[str] = None,
    name: Optional[str] = None,
    role: Optional[str] = None,
    ref: Optional[str] = None,
    query: Optional[str] = None,
    delay_ms: int = 8,
    cancel: Optional[AgentCancel] = None,
) -> tuple[str, Optional[str]]:
    """Dispatch a screen action. Returns (text, optional vision jpeg b64)."""
    if cancel is not None and cancel.requested:
        raise ScreenInteractError("Cancelled by the user.")
    act = (action or "").strip().lower()
    image_b64: Optional[str] = None

    if act in {"screenshot", "ocr", "read"}:
        path = screenshot()
        return format_ocr_report(path), None

    if act == "tree":
        from tools.screen.atspi_tree import format_tree

        return format_tree(), None

    if act == "locate":
        path = screenshot()
        try:
            image_b64 = prepare_image_for_vision(path)
        except Exception:
            image_b64 = None
        from tools.screen.vision_locate import locate

        report = locate(query or text or "", image_b64 or "")
        return report + "\n\n" + format_ocr_report(path), None

    if act == "click_element":
        return click_element(
            name=name or text or "",
            role=role or "",
            ref=ref or "",
            button=button,
        ), None

    if act == "focus":
        return focus_element(name=name or text or "", role=role or "", ref=ref or ""), None

    if act == "set_text":
        if text is None:
            raise ScreenInteractError("set_text requires text")
        return set_element_text(
            text, name=name or "", role=role or "", ref=ref or ""
        ), None

    if act == "move":
        if x is None or y is None:
            raise ScreenInteractError("move requires x and y")
        lx, ly = maybe_to_logical(int(x), int(y))
        move(lx, ly)
        return f"moved to {lx},{ly}", None

    if act in {"click", "double_click", "right_click"}:
        if act == "double_click":
            button, clicks = "left", 2
        elif act == "right_click":
            button, clicks = "right", max(1, clicks)
        result = click(x, y, button=button, count=clicks)
        return result, None

    if act == "click_text":
        if not (text or "").strip():
            raise ScreenInteractError("click_text requires text")
        return click_text(text.strip()), None

    if act == "scroll":
        return scroll(x=x, y=y, dy=dy, dx=dx), None

    if act == "type":
        if text is None:
            raise ScreenInteractError("type requires text")
        return type_text(text, delay_ms=delay_ms), None

    if act in {"key", "hotkey"}:
        chord = (keys or text or "").strip()
        return press_key(chord), None

    raise ScreenInteractError(
        f"unknown action {action!r}. "
        "Use screenshot, tree, locate, click_element, focus, set_text, "
        "ocr, click, double_click, right_click, click_text, move, scroll, type, or key."
    )
