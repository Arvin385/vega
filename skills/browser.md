---
summary: DOM and accessibility control of Brave/Chromium, not pixel clicks.
why: Web pages have a tree of named controls. Click those refs instead of OCR.
applies_to: Tabs, navigation, forms, and buttons in a Chromium-based browser.
---

# browser

Control Brave or Chromium through the accessibility tree. Snapshot, then
click or type by `ref` (`b1`, `b2`, …). Do not evaluate JavaScript.

- Prefer attach over CDP (`VEGA_BRAVE_CDP_URL`, default port 9222). If CDP
  is down, Vega may launch a dedicated profile — say so, because cookies
  will not match daily browsing.
- If a browser is focused but CDP is down, fall back to `screen_interact`.
- `navigate` can be undone with `undo` / `back` while the tab is current.
