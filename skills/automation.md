---
summary: Timers, clock times, file watches, and window-title watches.
why: Persistent tasks should outlive a single overlay session.
applies_to: Reminders, waiting for a download, noticing when an app appears.
---

# automation

Schedule work on the persistent Vega server. When a job fires, the overlay
shows and a new agent turn starts with the job prompt.

- `timer` — once after N seconds/minutes.
- `at` — once at an ISO local datetime.
- `watch_file` — path mtime changes.
- `watch_window` — title/class substring appears.
- `list` / `cancel` with the job id. Creating a job is undoable; clicks are not.
