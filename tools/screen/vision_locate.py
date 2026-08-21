"""Optional vision-model locate: return labeled boxes, not a caption dump."""

from __future__ import annotations

import json
import re

from agent.model.http_json import VegaLLMError, post_json
from settings.config import (
    PRIVATE_API_KEY,
    PRIVATE_BASE_URL,
    VISION_BASE_URL,
    VISION_MODEL,
    VISION_TIMEOUT,
)

_JSON_RE = re.compile(r"\[.*\]", re.DOTALL)


def locate(query: str, image_b64: str) -> str:
    q = (query or "").strip()
    if not q:
        return "locate requires query (what to find on screen)."
    if not VISION_MODEL:
        return (
            "No VEGA_VISION_MODEL set. AT-SPI/OCR boxes are in the screenshot report. "
            "Point VEGA_VISION_MODEL at a VL endpoint to locate icons and empty fields."
        )
    prompt = (
        "You locate UI targets on a desktop screenshot.\n"
        f"Find: {q}\n"
        "Reply with JSON only: a list of objects "
        '{"label": str, "x": int, "y": int, "w": int, "h": int} '
        "in screenshot pixel coordinates. Empty list if nothing matches. No markdown."
    )
    try:
        raw = _complete(prompt, image_b64)
    except VegaLLMError as exc:
        return f"vision locate failed: {exc}"
    boxes = _parse_boxes(raw)
    if not boxes:
        return f"vision locate: no boxes for {q!r}\nraw: {raw[:400]}"
    lines = ["VISION BOXES (screenshot pixels; convert with the report scale before clicking):"]
    for box in boxes[:12]:
        cx = int(box["x"] + box["w"] / 2)
        cy = int(box["y"] + box["h"] / 2)
        lines.append(
            f'{cx},{cy}  "{box["label"]}"  {box["w"]}x{box["h"]}  origin={box["x"]},{box["y"]}'
        )
    return "\n".join(lines)


def _complete(prompt: str, image_b64: str) -> str:
    base = VISION_BASE_URL or PRIVATE_BASE_URL
    model = VISION_MODEL
    if base.rstrip("/").endswith("11434") or "11434" in base:
        return _ollama(prompt, image_b64, host=base, model=model)
    return _openai(prompt, image_b64, base=base, model=model)


def _openai(prompt: str, image_b64: str, *, base: str, model: str) -> str:
    url = base.rstrip("/") + "/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "max_tokens": 512,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{image_b64}"
                            },
                        },
                    ],
                }
            ],
        }
    ).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {PRIVATE_API_KEY}",
    }
    with post_json(url, payload, timeout=VISION_TIMEOUT, headers=headers) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    choices = data.get("choices") or []
    if not choices:
        return ""
    msg = (choices[0].get("message") or {}).get("content") or ""
    return str(msg)


def _ollama(prompt: str, image_b64: str, *, host: str, model: str) -> str:
    url = host.rstrip("/") + "/api/chat"
    payload = json.dumps(
        {
            "model": model,
            "stream": False,
            "messages": [
                {"role": "user", "content": prompt, "images": [image_b64]},
            ],
        }
    ).encode("utf-8")
    with post_json(url, payload, timeout=VISION_TIMEOUT) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    msg = data.get("message") or {}
    return str(msg.get("content") or "")


def _parse_boxes(raw: str) -> list[dict]:
    text = (raw or "").strip()
    if not text:
        return []
    blob = text
    match = _JSON_RE.search(text)
    if match:
        blob = match.group(0)
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict) and "boxes" in data:
        data = data["boxes"]
    if not isinstance(data, list):
        return []
    out: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            out.append(
                {
                    "label": str(item.get("label") or item.get("name") or ""),
                    "x": int(item.get("x") or 0),
                    "y": int(item.get("y") or 0),
                    "w": int(item.get("w") or item.get("width") or 0),
                    "h": int(item.get("h") or item.get("height") or 0),
                }
            )
        except (TypeError, ValueError):
            continue
    return out
