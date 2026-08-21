"""Separate model thinking traces from visible assistant text."""

from __future__ import annotations

_THINK_OPEN = "<think>"
_THINK_CLOSE = "</think>"


def delta_text(delta: dict) -> str:
    content = delta.get("content") or ""
    if isinstance(content, list):
        return "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") in {"text", "output_text"}
        )
    return content if isinstance(content, str) else ""


def delta_reasoning(delta: dict) -> str:
    for key in ("reasoning_content", "reasoning", "reasoning_text"):
        val = delta.get(key)
        if isinstance(val, str) and val:
            return val
    return ""


def delta_increment(already: str, piece: str) -> str:
    """If the server sent a full snapshot, return only the new suffix.

    Some OpenAI-compat stacks (Qwen / LM Studio thinking) repeat the whole
    reasoning buffer in every SSE delta. Appending that looks like a CoT loop.
    """
    if not piece:
        return ""
    if not already:
        return piece
    if piece == already:
        return ""
    if len(piece) >= len(already) and piece.startswith(already):
        return piece[len(already) :]
    if already.endswith(piece):
        return ""
    max_k = min(len(already), len(piece))
    if max_k < 12:
        return piece
    for k in range(max_k, 11, -1):
        if already.endswith(piece[:k]):
            return piece[k:]
    return piece


class RepeatGuard:
    """Trip when the same phrase is emitted back-to-back.

    Short n-grams catch "with the tool with the tool…". Consecutive suffix
    copies catch paragraph loops (~200 chars) that used to slip past the
    72-char cap. A repeated 8-word window catches slightly paraphrased
    cycles ("Wait," / "Actually," / "Hmm,").
    """

    def __init__(self, *, times: int = 3, min_len: int = 10, max_phrase: int = 480):
        self._buf = ""
        self.tripped = False
        self.reason = ""
        self._times = times
        self._min_len = min_len
        self._max_phrase = max_phrase

    def _trip(self, reason: str) -> bool:
        self.tripped = True
        self.reason = reason
        return True

    def push(self, text: str) -> bool:
        if self.tripped or not text:
            return self.tripped
        self._buf += text
        if len(self._buf) > 4000:
            self._buf = self._buf[-2000:]
        blob = " ".join(self._buf.lower().split())
        words = blob.split()
        for k in (3, 4, 5, 8, 12, 16):
            copies = 2 if k >= 8 else self._times
            need = k * copies
            if len(words) < need:
                continue
            gram = words[-k:]
            if words[-need:] == gram * copies:
                return self._trip(f"word-{k}x{copies}")
        if len(words) >= 32:
            window = tuple(words[-8:])
            recent = words[-80:]
            hits = sum(
                1
                for i in range(len(recent) - 7)
                if tuple(recent[i : i + 8]) == window
            )
            if hits >= 4:
                return self._trip("word-window")
        limit = min(self._max_phrase, len(blob) // 2)
        for n in range(self._min_len, limit + 1):
            if blob[-2 * n : -n] == blob[-n:]:
                return self._trip(f"suffix-{n}")
        return False


def _partial_suffix(text: str, token: str) -> int:
    max_k = min(len(text), len(token) - 1)
    for k in range(max_k, 0, -1):
        if token.startswith(text[-k:]):
            return k
    return 0


class ThinkStripper:
    """Split Qwen <think>…</think> into visible reply vs thinking text."""

    def __init__(self) -> None:
        self.in_think = False
        self._tail = ""

    def feed(self, text: str) -> tuple[str, str]:
        """Return (visible_text, thinking_text)."""
        if not text:
            return "", ""
        buf = self._tail + text
        self._tail = ""
        visible: list[str] = []
        thinking: list[str] = []
        i = 0
        while i < len(buf):
            if self.in_think:
                end = buf.find(_THINK_CLOSE, i)
                if end < 0:
                    keep = _partial_suffix(buf[i:], _THINK_CLOSE)
                    if keep:
                        thinking.append(buf[i:-keep])
                        self._tail = buf[-keep:]
                    else:
                        thinking.append(buf[i:])
                    break
                thinking.append(buf[i:end])
                i = end + len(_THINK_CLOSE)
                self.in_think = False
                continue
            start = buf.find(_THINK_OPEN, i)
            if start < 0:
                chunk = buf[i:]
                keep = _partial_suffix(chunk, _THINK_OPEN)
                if keep:
                    visible.append(chunk[:-keep])
                    self._tail = chunk[-keep:]
                else:
                    visible.append(chunk)
                break
            visible.append(buf[i:start])
            i = start + len(_THINK_OPEN)
            self.in_think = True
        return "".join(visible), "".join(thinking)

    def flush(self) -> tuple[str, str]:
        leftover = self._tail
        self._tail = ""
        if self.in_think:
            return "", leftover
        return leftover, ""
