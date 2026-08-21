"""AT-SPI accessibility tree for native GTK/Qt widgets."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

LOGGER = logging.getLogger("vega.atspi")

_ROLE_ALIASES = {
    "button": "push button",
    "pushbutton": "push button",
    "entry": "text",
    "textbox": "text",
    "input": "text",
    "field": "text",
    "edit": "text",
    "password": "password text",
    "checkbox": "check box",
    "radio": "radio button",
    "link": "link",
    "tab": "page tab",
    "menu": "menu",
    "menuitem": "menu item",
    "image": "image",
    "icon": "icon",
    "label": "label",
    "combo": "combo box",
    "combobox": "combo box",
    "slider": "slider",
    "heading": "heading",
}

_EDIT_ROLES = frozenset(
    {"text", "entry", "password text", "terminal", "edit bar", "combo box"}
)
_PASSWORD_ROLES = frozenset({"password text", "passwordtext"})

_REFS: dict[str, "AtspiNode"] = {}


@dataclass
class AtspiNode:
    ref: str
    role: str
    name: str
    x: int
    y: int
    w: int
    h: int
    states: list[str] = field(default_factory=list)
    text: str = ""

    @property
    def cx(self) -> int:
        return self.x + self.w // 2

    @property
    def cy(self) -> int:
        return self.y + self.h // 2

    @property
    def editable(self) -> bool:
        role = self.role.lower()
        return role in _EDIT_ROLES or "editable" in self.states

    @property
    def password(self) -> bool:
        return self.role.lower() in _PASSWORD_ROLES or "protected" in self.states


def _ensure_gi_path() -> None:
    import sys

    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    extras = (
        f"/usr/lib/python{ver}/site-packages",
        "/usr/lib/python3/dist-packages",
    )
    for extra in extras:
        if extra not in sys.path:
            sys.path.append(extra)


def _session_ready() -> bool:
    import os

    return bool(
        os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        or os.environ.get("AT_SPI_BUS_ADDRESS")
    )


_ATSPI = None
_ATSPI_TRIED = False


def _gi():
    global _ATSPI, _ATSPI_TRIED
    if _ATSPI_TRIED:
        return _ATSPI
    _ATSPI_TRIED = True
    if not _session_ready():
        LOGGER.debug("AT-SPI skipped: no session bus")
        return None
    try:
        _ensure_gi_path()
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi

        try:
            Atspi.init()
        except Exception:
            pass
        _ATSPI = Atspi
        return Atspi
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("AT-SPI unavailable: %s", exc)
        _ATSPI = None
        return None


def available() -> bool:
    return _gi() is not None


def _role_name(Atspi, obj) -> str:
    try:
        role = obj.get_role_name()
        if role:
            return str(role).lower()
    except Exception:
        pass
    try:
        return str(obj.get_role()).lower().replace("role_", "").replace("_", " ")
    except Exception:
        return ""


def _states(obj) -> list[str]:
    out: list[str] = []
    try:
        sset = obj.get_state_set()
        for name in (
            "FOCUSED",
            "SELECTED",
            "EDITABLE",
            "VISIBLE",
            "SHOWING",
            "ENABLED",
            "ACTIVE",
            "PROTECTED",
            "CHECKED",
            "EXPANDABLE",
            "EXPANDED",
        ):
            try:
                from gi.repository import Atspi

                st = getattr(Atspi.StateType, name)
                if sset.contains(st):
                    out.append(name.lower())
            except Exception:
                continue
    except Exception:
        return out
    return out


def _extents(obj) -> tuple[int, int, int, int]:
    try:
        from gi.repository import Atspi

        ext = obj.get_extents(Atspi.CoordType.SCREEN)
        return int(ext.x), int(ext.y), int(ext.width), int(ext.height)
    except Exception:
        return 0, 0, 0, 0


def _name(obj) -> str:
    try:
        return (obj.get_name() or "").strip()
    except Exception:
        return ""


def _text_of(obj, *, password: bool = False) -> str:
    if password:
        return ""
    try:
        iface = obj.get_text_iface() if hasattr(obj, "get_text_iface") else None
        if iface is not None:
            n = iface.get_character_count()
            if n and n < 4000:
                return (iface.get_text(0, n) or "").strip()
    except Exception:
        pass
    try:
        n = obj.get_character_count()
        if n and n < 4000:
            return (obj.get_text(0, n) or "").strip()
    except Exception:
        pass
    return ""


def _active_window(Atspi):
    try:
        desktop = Atspi.get_desktop(0)
    except Exception:
        return None, None
    try:
        n_apps = desktop.get_child_count()
    except Exception:
        return None, None
    for i in range(n_apps):
        try:
            app = desktop.get_child_at_index(i)
        except Exception:
            continue
        if app is None:
            continue
        try:
            n_win = app.get_child_count()
        except Exception:
            continue
        for j in range(n_win):
            try:
                win = app.get_child_at_index(j)
            except Exception:
                continue
            if win is None:
                continue
            states = _states(win)
            if "active" in states or "focused" in states:
                return app, win
    return None, None


def _walk(Atspi, node, acc: list, *, depth: int, max_nodes: int, max_depth: int) -> None:
    if len(acc) >= max_nodes or depth > max_depth or node is None:
        return
    try:
        states = _states(node)
        if depth > 0 and states and "showing" not in states and "visible" not in states:
            return
    except Exception:
        states = []
    role = _role_name(Atspi, node)
    name = _name(node)
    x, y, w, h = _extents(node)
    password = role in _PASSWORD_ROLES or "protected" in states
    useful = bool(name or role in _EDIT_ROLES or role in {"push button", "image", "icon", "link"})
    if useful and (w > 1 or h > 1 or name):
        ref = f"a{len(acc) + 1}"
        item = AtspiNode(
            ref=ref,
            role=role or "unknown",
            name=name,
            x=x,
            y=y,
            w=w,
            h=h,
            states=states,
            text="" if password else _text_of(node, password=password)[:120],
        )
        item._obj = node  # type: ignore[attr-defined]
        acc.append(item)
    try:
        n = node.get_child_count()
    except Exception:
        n = 0
    for i in range(min(n, 80)):
        try:
            child = node.get_child_at_index(i)
        except Exception:
            continue
        _walk(Atspi, child, acc, depth=depth + 1, max_nodes=max_nodes, max_depth=max_depth)


def dump_tree(*, max_nodes: int = 80) -> list[AtspiNode]:
    Atspi = _gi()
    _REFS.clear()
    if Atspi is None:
        return []
    _app, win = _active_window(Atspi)
    if win is None:
        return []
    nodes: list[AtspiNode] = []
    _walk(Atspi, win, nodes, depth=0, max_nodes=max_nodes, max_depth=8)
    for node in nodes:
        _REFS[node.ref] = node
    return nodes


def format_tree(nodes: Optional[list[AtspiNode]] = None) -> str:
    items = nodes if nodes is not None else dump_tree()
    if not items:
        return "AT-SPI tree: (unavailable or empty — install at-spi2-core / python3-gi)"
    lines = ["AT-SPI TREE (ref, role, name, x,y,w,h — click with click_element):"]
    for node in items:
        flags = []
        if node.editable:
            flags.append("edit")
        if "focused" in node.states:
            flags.append("focused")
        extra = f"  {' '.join(flags)}" if flags else ""
        label = node.name or node.text or ""
        lines.append(
            f'{node.ref}  {node.role}  "{label}"  '
            f"{node.x},{node.y} {node.w}x{node.h}{extra}"
        )
    return "\n".join(lines)


def find_node(
    *,
    ref: str = "",
    name: str = "",
    role: str = "",
) -> Optional[AtspiNode]:
    if not _REFS:
        dump_tree()
    if ref and ref in _REFS:
        return _REFS[ref]
    want_name = " ".join(name.lower().split())
    want_role = _ROLE_ALIASES.get(role.lower(), role.lower()) if role else ""
    scored: list[tuple[int, AtspiNode]] = []
    for node in _REFS.values():
        score = 0
        n = (node.name or node.text or "").lower()
        if want_name:
            if n == want_name:
                score += 100
            elif want_name in n or n in want_name:
                score += 70
            else:
                continue
        if want_role:
            if node.role == want_role or want_role in node.role:
                score += 40
            elif want_role in _EDIT_ROLES and node.editable:
                score += 30
            else:
                if want_name:
                    score += 0
                else:
                    continue
        if score:
            scored.append((score, node))
    if not scored:
        return None
    scored.sort(key=lambda p: -p[0])
    # Prefer editable when looking for a field.
    if want_role in _EDIT_ROLES or (want_name and not want_role):
        for score, node in scored:
            if node.editable:
                return node
    return scored[0][1]


def click_node(node: AtspiNode) -> bool:
    obj = getattr(node, "_obj", None)
    if obj is None:
        return False
    try:
        if hasattr(obj, "do_action"):
            n = obj.get_n_actions() if hasattr(obj, "get_n_actions") else 0
            for i in range(n):
                try:
                    an = (obj.get_action_name(i) or "").lower()
                except Exception:
                    an = ""
                if an in {"click", "press", "activate", "grabfocus", "grab-focus"}:
                    obj.do_action(i)
                    return True
            if n:
                obj.do_action(0)
                return True
    except Exception as exc:
        LOGGER.debug("AT-SPI click failed: %s", exc)
    try:
        obj.grab_focus()
        return True
    except Exception:
        return False


def set_node_text(node: AtspiNode, text: str) -> bool:
    obj = getattr(node, "_obj", None)
    if obj is None or node.password:
        return False
    try:
        obj.grab_focus()
    except Exception:
        pass
    try:
        if hasattr(obj, "set_text_contents"):
            obj.set_text_contents(text)
            return True
    except Exception:
        pass
    try:
        iface = obj.query_editable_text() if hasattr(obj, "query_editable_text") else None
        if iface is not None:
            n = 0
            try:
                n = obj.get_character_count()
            except Exception:
                n = 0
            iface.delete_text(0, n)
            iface.insert_text(0, text, len(text))
            return True
    except Exception:
        pass
    return False


def focused_text() -> str:
    Atspi = _gi()
    if Atspi is None:
        return ""
    try:
        focus = Atspi.get_focus() if hasattr(Atspi, "get_focus") else None
    except Exception:
        focus = None
    if focus is None:
        nodes = dump_tree()
        for node in nodes:
            if "focused" in node.states:
                return node.text or node.name
        return ""
    role = _role_name(Atspi, focus)
    if role in _PASSWORD_ROLES:
        return ""
    return _text_of(focus)


def focused_summary() -> dict:
    nodes = dump_tree()
    for node in nodes:
        if "focused" in node.states:
            return {
                "ref": node.ref,
                "role": node.role,
                "name": node.name,
                "password": node.password,
                "x": node.x,
                "y": node.y,
                "w": node.w,
                "h": node.h,
            }
    return {}
