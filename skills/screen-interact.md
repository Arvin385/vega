---
summary: See and control the desktop via AT-SPI, vision locate, then OCR boxes.
why: When the user should watch a native GUI — not a browser page with a DOM.
applies_to: Screenshots, accessibility tree, named widgets, icons, mouse, typing.
---

# screen_interact

See and control the desktop. Prefer semantic targets over pixels.

1. `screenshot` or `tree` — AT-SPI refs (`a1`, …) plus scaled OCR boxes.
2. `click_element` / `focus` / `set_text` with `name`, `role`, or `ref`.
3. `locate` for icons and empty fields when AT-SPI has no node (needs
   `VEGA_VISION_MODEL`).
4. OCR `click_text` or boxed coordinates last. Coordinates are **logical /
   xdotool** pixels (already scaled from the screenshot).

- Use `browser` when a browser is focused.
- Vega hides itself before capture and clicks. One successful click is enough.
- Do not guess pixels. Do not repeat an action that already succeeded.
