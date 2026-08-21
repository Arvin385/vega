---
summary: Roll back reversible file, memory, browser-navigation, and job-create actions.
why: Mutating tools should not be one-way when an inverse exists.
applies_to: Undoing a write, move, memory store, navigation, or timer you just created.
---

# undo

Session journal of tool actions. `history` lists them. `undo` walks backward
through reversible entries.

- Reversible: files write/patch/move/copy, memory store, browser navigate,
  automation create.
- Irreversible: clicks, typing, sends, `local_terminal`. Do not pretend those
  can be undone.
