---
summary: Structured search, read, write, patch, move, and trash under $HOME.
why: File work should not go through shell quoting and cannot always be undone via terminal.
applies_to: Reading and editing files, moving folders, searching the home directory.
---

# files

Structured filesystem operations under `$HOME`. Prefer this over
`local_terminal` for read/write/move/search.

- `search` uses the home file index.
- `read` returns numbered lines. `write` / `patch` / `move` / `copy` are
  undoable this session via `undo`.
- Delete goes to trash when `kioclient`, `gio`, or `trash-put` exists.
- Blocked: `~/.ssh`, `~/.gnupg`, Vega config, key material. `.env` writes
  only if the user named the file this turn.
