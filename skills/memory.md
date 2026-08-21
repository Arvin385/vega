---
summary: Store and search durable facts about the user, a project, or this session.
why: Preferences and paths should survive Esc, unlike the live transcript.
applies_to: Remembering names, paths, preferences, and project notes.
---

# memory

Durable notes under `~/.local/share/vega-v2/memory/`. Not a substitute for
`search_chats` (archived transcripts).

- Scopes: `user`, `project`, `session` (session survives Esc until cleared).
- `store` only when the user asked to remember, or after they accept a
  learned skill.
- Stored notes can be rolled back with `undo` this session.
