"""Live neon palette — private = yellow, local = neon red."""

from __future__ import annotations

from PySide6.QtGui import QColor

from settings.config import MODE_LOCAL, MODE_PRIVATE

# Match Vega v1 yellow.
_PRIVATE_RGB = (236, 255, 64)
# Neon red for local Ollama.
_LOCAL_RGB = (255, 32, 64)

_mode = MODE_PRIVATE


def mode() -> str:
    return _mode


def is_local() -> bool:
    return _mode == MODE_LOCAL


def rgb() -> tuple[int, int, int]:
    return _LOCAL_RGB if is_local() else _PRIVATE_RGB


def set_mode(value: str) -> str:
    global _mode
    v = (value or "").strip().lower()
    if v not in {MODE_PRIVATE, MODE_LOCAL}:
        raise ValueError(value)
    _mode = v
    return _mode


def neon() -> QColor:
    r, g, b = rgb()
    return QColor(r, g, b)


def neon_alpha(alpha: int) -> QColor:
    r, g, b = rgb()
    return QColor(r, g, b, max(0, min(255, int(alpha))))


def neon_dim() -> QColor:
    return neon_alpha(72)


def neon_chip() -> QColor:
    return neon_alpha(48)


def panel_border() -> QColor:
    return neon_alpha(92)


def whisper() -> QColor:
    if is_local():
        return QColor(255, 90, 110, 32)
    return QColor(0, 212, 255, 28)


def hot_core(alpha: int = 230) -> QColor:
    if is_local():
        return QColor(255, 236, 238, alpha)
    return QColor(255, 255, 220, alpha)


def hot_bloom(alpha: int = 210) -> QColor:
    if is_local():
        return QColor(255, 230, 232, alpha)
    return QColor(255, 255, 230, alpha)


def mode_label(value: str | None = None) -> str:
    v = (value or _mode).strip().lower()
    if v == MODE_LOCAL:
        return "Local (neon red)"
    return "Private server (yellow)"
