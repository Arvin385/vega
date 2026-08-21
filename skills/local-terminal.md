---
summary: Run allowlisted shell commands headless, in the background, or disowned.
why: Intermediary steps the user does not need to watch — inspect files, start a server, background jobs.
applies_to: Headless Linux work that should not happen in a visible GUI.
---

# local_terminal

Run allowlisted shell commands headless, in the background, or disowned.
Use this for intermediary steps the user does not need to watch: inspecting
files, starting a server, background jobs, anything that does not belong on
the visible desktop.

- Prefer the `files` tool for reading, writing, moving, and searching files.
- First token of each command (and each pipe/`&&`/`||`/`;` segment) must be
  in `allowlist.txt`.
- Prefer `background=true` for long-running or server processes. The tool
  returns a pid and a log path.
- Do not use this for work the user should see happen.
- Tools run on the real machine and cannot be undone from Vega.
- If the user types Stop, clicks X on a tool, or cancels, halt. Do not retry
  unless they ask again.
