# Vega v2

Desktop overlay assistant. Same glass bar as Vega v1, running as a persistent
local server. A keybind runs `show_overlay.sh`, which POSTs to the server and
shows the prompt.

Default LLM mode is **private** (yellow) — any OpenAI-compatible `/v1` host you
configure. `/mode` switches to local Ollama (neon red). Replies render as
markdown in the compact bubble and the expanded activity panel.

Personal hosts, model names, and API keys live in `settings/local.env`
(gitignored). They never ship with the repo.

---

## Setup

```bash
python3 setup.py
# or: make setup
```

The Rich wizard creates `.venv`, installs `requirements.txt`, and writes
`settings/local.env` (mode `600`). Re-run anytime to edit. You can also copy
`settings/local.env.example` manually.

Then pull Ollama models if you use local mode:

```bash
ollama pull qwen3.5:9b
ollama pull qwen3.5:0.8b
ollama pull nomic-embed-text   # optional — /screen OCR ranking and skills
```

Needs Python 3.11+, Ollama (for local mode), an OpenAI-compatible chat server
(for private mode — LM Studio, vLLM, llama.cpp, …), Tesseract, Spectacle,
`xdotool`, `wmctrl`, `at-spi2-core`, and `python3-gi` with Atspi. Voice needs
a microphone, `ffplay` or `mpv`, and (first STT use) a Whisper download.
Browser control: `playwright` is in requirements; run `playwright install chromium`
if you want the dedicated-profile fallback.

---

## Run

```bash
make serve      # start the server in the background
make stop       # stop it
make restart    # stop, then serve
./show_overlay.sh    # keybind target — opens the overlay
```

`Esc` hides Vega (server stays alive) and archives the session under
`~/.local/share/vega-v2/chats/` (JSON + markdown). `show_overlay.sh` brings
it back with a fresh session.

The server is started with `systemd-run --user --unit=vega-v2` so KDE cannot
kill it when the shortcut command returns. Logs go to `.vega.log`.

If you are inside Cursor / VS Code, do **not** run Python files directly —
those editors inject a Python shim that skips `.venv`. Always use `make serve`.

### Keybinds (KDE Custom Shortcut)

Command, no arguments, do not tick “Run in terminal”. Use **absolute** paths
to the scripts in your clone (examples below assume the repo is at
`$HOME/vega_v2`):

| Action | Script |
|--------|--------|
| Show overlay | `$HOME/vega_v2/show_overlay.sh` |
| Nuclear kill (Ctrl+Esc) | `$HOME/vega_v2/emergency_stop.sh` |
| Watch-and-learn mark step | `$HOME/vega_v2/learn_mark.sh` |
| Watch-and-learn stop | `$HOME/vega_v2/learn_stop.sh` |

`run.sh` and `trigger.sh` are leftover names for old Command shortcuts; both
call `show_overlay.sh`.

Nuclear kill aborts the agent, kills processes this session started, hides
the overlay, and shuts down Vega. Next show-overlay starts it again.

If Ctrl+Esc opens System Monitor instead, unbind “System Activity” in
System Settings → Shortcuts.

While the agent is running you can type **Stop** in the prompt (or click the
small × on the active tool) to halt without shutting Vega down.

---

## Layout

```
Makefile
setup.py                 Rich wizard → .venv + settings/local.env
show_overlay.sh          keybind: ensure server + POST /trigger
emergency_stop.sh        keybind: POST /kill  (Ctrl+Esc)
learn_mark.sh            keybind: POST /learn/mark
learn_stop.sh            keybind: POST /learn/stop
run.sh  trigger.sh       back-compat → show_overlay.sh
skills/                  procedure files (frontmatter + body)
allowlist.txt            binaries local_terminal may run
overlay/
  overlay_server.py      process entry (`python -m overlay.overlay_server`)
  look/                  theme, colors, glass, wake animation, markdown, styles
  widgets/               prompt, slash menu, launcher, expand, minimize, orb
  window/                VegaWindow, mixins, agent worker
agent/
  skills/                catalog, embeddings, session pin / adopt
  runtime/               loop, registry, journal, cancel, transcript
  model/                 language model, Ollama, thinking split, HTTP
  memory/                chat archive + search
voice/                   STT (local Whisper or OpenAI-style), TTS, mic listener
tools/
  terminal/              local terminal, session process registry
  screen/                screenshot / OCR / AT-SPI / click
  context/               focused window, clipboard, project
  files/                 structured filesystem
  browser/               Playwright CDP
  memory/                durable notes
  automation/            timers and watches
  undo/                  session rollback
  learn/                 watch-and-learn recorder
desktop/
  applications/          installed applications
  files/                 home file search
settings/
  config.py              tunables (VEGA_* / local.env)
  local.env.example      committed template
  local.env              your machine only (gitignored)
```

Tunables live in `settings/config.py`. Prefer `settings/local.env` or the
setup wizard; process env vars always win over the file.

---

## LLM modes

| Mode | Color | Backend | Config |
|------|-------|---------|--------|
| **private** (default) | yellow | OpenAI-style `/v1` | `VEGA_PRIVATE_BASE_URL`, `VEGA_PRIVATE_MODEL`, `VEGA_PRIVATE_API_KEY` |
| **local** | neon red | Ollama | `OLLAMA_HOST`, `VEGA_MODEL` |

Defaults without a `local.env` point at local LM Studio (`http://127.0.0.1:1234/v1`)
and local Ollama (`http://localhost:11434`). Set your real hosts via
`python3 setup.py`.

Mode, `/thinking`, and `/voice` persist in `~/.config/vega/vega-v2.conf`.

While typing a short question, a muted **Quick** preview may appear from
`VEGA_QUICK_MODEL` (default `qwen3.5:0.8b`). Enter always runs the full chat
model (or the slash command).

---

## Slash commands

| Command | Action |
|---------|--------|
| `/mode` | Toggle private / local |
| `/mode private` | Private server (yellow) |
| `/mode local` | Local Ollama (neon red) |
| `/open [query]` | Find and launch an app |
| `/search [query]` | Find files and folders under `$HOME` |
| `/screen [question]` | Screenshot + OCR + vision |
| `/skill` | Write a reusable skill with Vega, then test it |
| `/learn [topic]` | Watch you work, then write a skill. `/learn mark` and `/learn stop`. |
| `/thinking` | Toggle model thinking (saved) |
| `/voice` | Toggle voice (saved) |
| `/voice tts [on\|off]` | Spoken notes and replies |
| `/voice stt [on\|off]` | Speech-to-text |
| `/voice wake [on\|off]` | “Hey Vega” while the overlay is hidden |
| `/voice concise` / `/voice verbose` | How much to speak |
| `/anim [long\|short\|none]` | Boot animation |

The bottom-right **−** minimizes Vega to a draggable neon **V** orb (click
restores the bar; the keybind does the same). Diagonal arrows expand a
rectangular activity panel with scrollable turns, thinking (click to expand
grey text), and tool calls. Assistant text is rendered as markdown (headings,
lists, code fences, links).

---

## Voice

`/voice` turns on speech. Settings persist with the rest of Vega.

- **STT** — local faster-whisper (`tiny.en`) by default, or an OpenAI-style
  `/v1/audio/transcriptions` server (`VEGA_STT_BACKEND=openai`).
- **TTS** — OpenAI-compatible `POST /v1/audio/speech` at `VEGA_TTS_BASE_URL`
  (empty until you set it in `local.env`), model `tts-1-hd`, voice `af_heart`.
  Needs `ffplay` or `mpv` to play audio.
- **Wake** — while the overlay is hidden, say **Hey Vega** to show it (if
  wake is on). While it is visible, pause-to-end speech submits like Enter.
- **concise** speaks the first tool note plus the final reply; **verbose**
  speaks every tool note plus the final reply.

---

## Tools

The model has these primitives (plus retrieved skills from `skills/`):

1. **context** — focused app/window, selection, clipboard, inferred project.
2. **files** — structured search/read/write/patch/move/trash under `$HOME`.
3. **local_terminal** — allowlisted shell, including background/disowned jobs.
4. **screen_interact** — AT-SPI tree / click_element / set_text, optional vision
   `locate`, then OCR boxes. Vega hides itself for capture and clicks.
5. **browser** — DOM/AX control of Brave or Chromium over CDP (no `evaluate`).
6. **memory** — durable user/project/session facts.
7. **search_chats** — look through sessions already closed with Esc.
8. **automation** — timers, clock times, file watches, window watches.
9. **undo** — roll back reversible file/memory/navigation/job-create actions.

The **open** session stays in the prompt until you press Esc. `/learn` records
a demo (AT-SPI + marked steps) and writes a skill through the same test/accept
UI as `/skill`.

Edit `allowlist.txt` to permit more binaries. Add markdown files under
`skills/` to teach workflows; Vega injects the top matches into the prompt.

Brave attach: start the browser with `--remote-debugging-port=9222` (override
with `VEGA_BRAVE_CDP_URL`). Icon locate needs `VEGA_VISION_MODEL` pointing at a
vision-language endpoint. Qt apps may need `QT_ACCESSIBILITY=1` for AT-SPI.
