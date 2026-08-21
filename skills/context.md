---
summary: Read the focused app, window, selection, clipboard, and project.
why: Know where the user is before choosing browser vs screen vs files.
applies_to: Desktop context, clipboard, selection, git project, which GUI tool to use.
---

# context

Snapshot the focused window, app class, selection, clipboard, and inferred
project. Call this before guessing which GUI tool to use.

- Default action is `snapshot`.
- If `browser_front` is yes, prefer the `browser` tool over pixel clicks.
- Clipboard and selection are redacted when they look like secrets.
- Do not use this to change anything.
