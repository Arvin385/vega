"""DOM-level browser control via Playwright CDP (Brave/Chromium)."""

from __future__ import annotations

import urllib.error
import urllib.request

from agent.runtime.registry import ToolContext, ToolError
from settings.config import BRAVE_CDP_URL, BROWSER_PROFILE_DIR

_REFS: dict[str, dict] = {}
_STATE: dict = {
    "playwright": None,
    "browser": None,
    "context": None,
    "page": None,
    "mode": None,  # attach | launch
}


class BrowserError(ToolError):
    """Raised when browser automation fails."""


def _playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserError(
            "playwright is not installed. pip install playwright && playwright install chromium"
        ) from exc
    return sync_playwright


def _cdp_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/json/version", timeout=1.5) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return False


def _ensure(*, launch_ok: bool = True):
    if _STATE["page"] is not None:
        try:
            _STATE["page"].title()
            return _STATE["page"]
        except Exception:
            _reset()
    pw_cm = _playwright()
    pw = pw_cm().start()
    _STATE["playwright"] = pw
    if _cdp_up(BRAVE_CDP_URL):
        browser = pw.chromium.connect_over_cdp(BRAVE_CDP_URL)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()
        _STATE.update(browser=browser, context=context, page=page, mode="attach")
        return page
    if not launch_ok:
        raise BrowserError(
            f"No browser at {BRAVE_CDP_URL}. Start Brave with "
            f"--remote-debugging-port={BRAVE_CDP_URL.rsplit(':', 1)[-1]} "
            "or let Vega launch a dedicated profile."
        )
    BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    context = pw.chromium.launch_persistent_context(
        user_data_dir=str(BROWSER_PROFILE_DIR),
        headless=False,
        args=["--disable-blink-features=AutomationControlled"],
    )
    page = context.pages[0] if context.pages else context.new_page()
    _STATE.update(browser=None, context=context, page=page, mode="launch")
    return page


def _reset() -> None:
    ctx = _STATE.get("context")
    pw = _STATE.get("playwright")
    try:
        if _STATE.get("mode") == "launch" and ctx is not None:
            ctx.close()
    except Exception:
        pass
    try:
        if pw is not None:
            pw.stop()
    except Exception:
        pass
    _STATE.update(playwright=None, browser=None, context=None, page=None, mode=None)
    _REFS.clear()


def _page():
    return _ensure()


def _walk_ax(node: Optional[dict], acc: list, *, depth: int) -> None:
    if not node or len(acc) >= 80 or depth > 12:
        return
    role = str(node.get("role") or "")
    name = str(node.get("name") or "")
    if role and role not in {"generic", "none", "InlineTextBox"}:
        ref = f"b{len(acc) + 1}"
        item = {"ref": ref, "role": role, "name": name, "depth": depth}
        acc.append(item)
        _REFS[ref] = item
    for child in node.get("children") or []:
        _walk_ax(child, acc, depth=depth + 1)


def _snapshot() -> str:
    page = _page()
    _REFS.clear()
    try:
        tree = page.accessibility.snapshot(interesting_only=True)
    except Exception as exc:
        raise BrowserError(f"accessibility snapshot failed: {exc}") from exc
    nodes: list[dict] = []
    _walk_ax(tree, nodes, depth=0)
    title = ""
    url = ""
    try:
        title = page.title()
        url = page.url
    except Exception:
        pass
    lines = [
        f"mode: {_STATE.get('mode') or 'unknown'}",
        f"title: {title}",
        f"url: {url}",
        "AX TREE (click/type with ref):",
    ]
    if not nodes:
        lines.append("(empty)")
    for node in nodes:
        pad = "  " * min(int(node["depth"]), 6)
        label = node["name"]
        lines.append(f'{pad}{node["ref"]}  {node["role"]}  "{label}"')
    return "\n".join(lines)


def _locator(page, spec: dict):
    role = spec.get("role") or ""
    name = spec.get("name") or ""
    if role and name:
        return page.get_by_role(role, name=name, exact=False)
    if name:
        return page.get_by_label(name).or_(page.get_by_text(name, exact=False))
    if role:
        return page.get_by_role(role)
    raise BrowserError("need ref, name, or role")


def run_browser(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action") or "snapshot").strip().lower()
    ref = str(args.get("ref") or "").strip()
    name = str(args.get("name") or args.get("text") or "").strip()
    role = str(args.get("role") or "").strip()
    url = str(args.get("url") or "").strip()

    if action == "status":
        up = _cdp_up(BRAVE_CDP_URL)
        mode = _STATE.get("mode") or "disconnected"
        hint = ""
        if not up and mode != "launch":
            hint = (
                f"\nBrave CDP is down at {BRAVE_CDP_URL}. "
                "Fall back to screen_interact, or start Brave with remote debugging."
            )
        return f"cdp: {'up' if up else 'down'}\nsession: {mode}{hint}"

    page = _page()

    if action == "tabs":
        ctx_obj = _STATE.get("context")
        pages = list(ctx_obj.pages) if ctx_obj is not None else [page]
        lines = []
        for i, p in enumerate(pages):
            mark = "*" if p is page else " "
            try:
                lines.append(f"{mark} {i} {p.url}  {p.title()}")
            except Exception:
                lines.append(f"{mark} {i} (closed)")
        return "\n".join(lines) or "(no tabs)"

    if action == "navigate":
        if not url:
            raise BrowserError("navigate requires url")
        before = page.url
        page.goto(url, wait_until="domcontentloaded")
        if ctx.journal:
            ctx.journal.record(
                tool="browser",
                summary=f"navigate {url}",
                reversible=True,
                inverse=(lambda u=before: _go(u)),
            )
        return f"navigated to {page.url}"

    if action == "back":
        page.go_back(wait_until="domcontentloaded")
        return f"back to {page.url}"

    if action == "snapshot":
        return _snapshot()

    spec = _REFS.get(ref) if ref else None
    if spec is None and (name or role):
        spec = {"role": role, "name": name}
    if action in {"click", "type", "press"} and spec is None and not (name or role):
        raise BrowserError("click/type/press need a snapshot ref (or name/role)")

    if action == "click":
        _locator(page, spec or {"name": name, "role": role}).first.click(timeout=8000)
        if ctx.journal:
            ctx.journal.record(
                tool="browser",
                summary=f"click {ref or name}",
                reversible=False,
            )
        return f"clicked {ref or name or role}"

    if action == "type":
        value = str(args.get("text") or args.get("value") or "")
        loc = _locator(page, spec or {"name": name, "role": role or "textbox"}).first
        loc.click(timeout=8000)
        loc.fill(value, timeout=8000)
        if ctx.journal:
            ctx.journal.record(
                tool="browser",
                summary=f"type into {ref or name}",
                reversible=False,
            )
        return f"typed {len(value)} chars into {ref or name}"

    if action == "press":
        keys = str(args.get("keys") or args.get("text") or "Enter")
        page.keyboard.press(keys)
        return f"pressed {keys}"

    if action == "wait":
        ms = int(args.get("ms") or 1000)
        page.wait_for_timeout(max(50, min(ms, 15000)))
        return f"waited {ms}ms"

    raise BrowserError(
        "unknown action. Use status, tabs, navigate, snapshot, click, type, press, wait, back."
    )


def _go(url: str) -> str:
    page = _page()
    page.goto(url, wait_until="domcontentloaded")
    return f"restored {page.url}"


def display_browser(args: dict) -> str:
    action = str(args.get("action") or "snapshot").strip()
    url = str(args.get("url") or "").strip()
    ref = str(args.get("ref") or args.get("name") or "").strip()
    if action == "navigate":
        return f"open {url}" if url else "navigate"
    if action in {"click", "type"} and ref:
        return f"{action} {ref}"
    return action or "browser"
