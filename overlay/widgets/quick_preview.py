"""Quick preview: local math and a tiny local model for short factoids."""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QWidget

from agent.model.language_model import VegaLLM

QUICK_MAX_CHARS = 80
QUICK_DEBOUNCE_MS = 350

_COMPLEX_QUICK_RE = None
_MATH_QUICK_RE = None
_FACTOID_QUICK_RE = None


def _strip_quick_commentary(body: str) -> str:
    text = body.strip()
    if not text:
        return ""
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    text = re.sub(
        r"\s*[—–-]\s*(as a|this is|simple|quick|arithmetic|math).*$",
        "",
        text,
        flags=re.I,
    ).strip()
    text = re.sub(
        r"\s*\((?:as a |a )?(?:simple |quick )?(?:arithmetic |math |factual )?"
        r"(?:response|answer|factoid|calculation)[^)]*\)\s*",
        "",
        text,
        flags=re.I,
    ).strip()
    return text


def parse_quick_reply(raw: str) -> Optional[str]:
    text = raw.strip()
    if not text:
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None
    first = lines[0]
    upper = first.upper()
    if upper == "SKIP" or upper.startswith("SKIP"):
        return None
    if upper.startswith("ANSWER:"):
        body = first.split(":", 1)[1].strip()
    elif len(text) <= 120 and "SKIP" not in upper:
        body = first
    else:
        return None
    body = _strip_quick_commentary(body)
    if not body:
        return None
    return body[:200]


def _quick_regexes():
    global _COMPLEX_QUICK_RE, _MATH_QUICK_RE, _FACTOID_QUICK_RE
    if _COMPLEX_QUICK_RE is None:
        _COMPLEX_QUICK_RE = re.compile(
            r"\b(write|explain|help me|implement|refactor|debug|how do i|"
            r"step by step|code|script|please)\b",
            re.I,
        )
        _MATH_QUICK_RE = re.compile(
            r"^[\d\s.+\-*/^()%√πeE,]+$"
            r"|^what('s| is)\s+.+\??$"
            r"|\d+\s*[\+\-\*/^]\s*\d+"
            r"|\b(sqrt|sin|cos|tan|log|ln)\b"
            r"|\b\d+(\.\d+)?\s*(km|mi|kg|lb|cm|mm|m|ft|in|c|f|°c|°f)\b",
            re.I,
        )
        _FACTOID_QUICK_RE = re.compile(
            r"^(what|who|when|where|which|how many|how much)\b"
            r"|^(capital of|convert|definition of|currency of)\b"
            r"|\b(in (usd|eur|gbp)|to (celsius|fahrenheit|km|miles))\b",
            re.I,
        )
    return _COMPLEX_QUICK_RE, _MATH_QUICK_RE, _FACTOID_QUICK_RE


def is_quick_candidate(text: str) -> bool:
    stripped = text.strip()
    if not stripped or stripped.startswith("/"):
        return False
    if len(stripped) > QUICK_MAX_CHARS:
        return False
    if "\n" in stripped or stripped.count("?") > 1:
        return False
    if "/" in stripped and " " not in stripped:
        return False
    if "://" in stripped:
        return False
    if try_eval_math(stripped) is not None:
        return True
    complex_re, math_re, factoid_re = _quick_regexes()
    if complex_re.search(stripped):
        return False
    if math_re.search(stripped) or factoid_re.search(stripped):
        return True
    words = stripped.split()
    if len(words) <= 8 and stripped.endswith("?"):
        return True
    return False


def try_eval_math(text: str) -> Optional[str]:
    raw = text.strip()
    if not raw:
        return None
    s = raw.rstrip("?!. ").strip()
    s = re.sub(
        r"^(what(?:'s| is)|whats|calculate|compute|solve|eval(?:uate)?)\s+",
        "",
        s,
        flags=re.I,
    ).strip()
    s = (
        s.replace("×", "*")
        .replace("·", "*")
        .replace("÷", "/")
        .replace("^", "**")
        .replace("√", "sqrt")
    )
    pct = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", s, flags=re.I)
    if pct:
        s = f"({pct.group(1)}/100)*{pct.group(2)}"
    if not re.search(r"\d", s):
        return None
    cleaned = s.replace(",", "")
    if re.search(r"[^0-9a-zA-Z_\s.+\-*/%()]", cleaned):
        return None
    allowed_names = {
        "pi": math.pi,
        "e": math.e,
        "sqrt": math.sqrt,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "log": math.log10,
        "ln": math.log,
        "abs": abs,
    }
    for ident in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", cleaned):
        if ident.lower() not in allowed_names:
            return None
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
            return ops[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow):
                if isinstance(right, float) and abs(right) > 10000:
                    raise ValueError("exponent too large")
                if isinstance(right, int) and abs(right) > 100_000:
                    raise ValueError("exponent too large")
            return ops[type(node.op)](left, right)
        if isinstance(node, ast.Name):
            val = allowed_names[node.id.lower()]
            if callable(val):
                raise ValueError("bare function")
            return val
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("bad call")
            fn = allowed_names.get(node.func.id.lower())
            if not callable(fn) or len(node.args) != 1 or node.keywords:
                raise ValueError("bad call")
            return fn(_eval(node.args[0]))
        raise ValueError("unsupported")

    try:
        tree = ast.parse(cleaned, mode="eval")
        value = _eval(tree)
    except Exception:
        return None
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return f"{value:.12g}"
    if isinstance(value, int):
        return str(value)
    return None


class QuickWorker(QThread):
    answered = Signal(int, str)
    skipped = Signal(int)

    def __init__(
        self,
        llm: VegaLLM,
        message: str,
        generation_id: int,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._llm = llm
        self._message = message
        self._generation_id = generation_id

    def run(self):
        try:
            raw = self._llm.quick_chat(self._message).strip()
        except Exception:
            self.skipped.emit(self._generation_id)
            return
        answer = parse_quick_reply(raw)
        if answer:
            self.answered.emit(self._generation_id, answer)
        else:
            self.skipped.emit(self._generation_id)
