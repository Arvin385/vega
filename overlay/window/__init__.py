"""Overlay window package. Import VegaWindow lazily to avoid circular imports."""

from __future__ import annotations

__all__ = ["VegaWindow"]


def __getattr__(name: str):
    if name == "VegaWindow":
        from overlay.window.window import VegaWindow

        return VegaWindow
    raise AttributeError(name)
