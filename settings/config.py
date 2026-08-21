"""Tunables — models, hosts, timeouts, and the local trigger server.

Personal URLs and API keys live in ``settings/local.env`` (gitignored).
Run ``python3 setup.py`` to create that file. Process environment variables
always win over local.env.

    VEGA_LLM_MODE          private | local
    VEGA_PRIVATE_BASE_URL  OpenAI-style base, e.g. http://host:1234/v1
    VEGA_PRIVATE_MODEL
    VEGA_MODEL             local Ollama chat model
    VEGA_QUICK_MODEL, VEGA_EMBED_MODEL
    OLLAMA_HOST, VEGA_KEEP_ALIVE
    VEGA_CHAT_TIMEOUT, VEGA_QUICK_TIMEOUT, VEGA_PRIVATE_TIMEOUT
    VEGA_V2_HOST, VEGA_V2_PORT
    VEGA_TTS_BASE_URL, VEGA_TTS_MODEL, VEGA_TTS_VOICE, VEGA_TTS_API_KEY
    VEGA_STT_BACKEND, VEGA_STT_MODEL, VEGA_STT_BASE_URL, VEGA_STT_API_KEY
    VEGA_VISION_MODEL, VEGA_VISION_BASE_URL, VEGA_BRAVE_CDP_URL
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT
SKILLS_DIR = ROOT / "skills"
SKILLS_PATH = SKILLS_DIR  # back-compat alias
ALLOWLIST_PATH = ROOT / "allowlist.txt"
LOCAL_ENV_PATH = ROOT / "settings" / "local.env"
SKILL_INJECT_MAX = 3


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def load_local_env(path: Path = LOCAL_ENV_PATH) -> None:
    """Load KEY=value pairs into os.environ without overriding existing vars."""
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = _unquote(value)


load_local_env()


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


# Persistent overlay HTTP trigger (localhost only).
SERVER_HOST = _env("VEGA_V2_HOST", "127.0.0.1")
SERVER_PORT = int(_env("VEGA_V2_PORT", "8472"))

MODE_PRIVATE = "private"
MODE_LOCAL = "local"
DEFAULT_LLM_MODE = _env("VEGA_LLM_MODE", MODE_PRIVATE).strip().lower()
if DEFAULT_LLM_MODE not in {MODE_PRIVATE, MODE_LOCAL}:
    DEFAULT_LLM_MODE = MODE_PRIVATE

# Private server — OpenAI-compatible /v1 (LM Studio, vLLM, llama.cpp).
# Host and key come from settings/local.env — public default is local LM Studio.
PRIVATE_BASE_URL = _env("VEGA_PRIVATE_BASE_URL", "http://127.0.0.1:1234/v1").rstrip("/")
PRIVATE_MODEL = _env("VEGA_PRIVATE_MODEL", "local-model")
PRIVATE_API_KEY = _env("VEGA_PRIVATE_API_KEY", "lm-studio")
PRIVATE_TIMEOUT = float(_env("VEGA_PRIVATE_TIMEOUT", "180"))
# Thinking traces are unbounded unless capped. Keep replies short
# unless /thinking is on.
PRIVATE_MAX_TOKENS = int(_env("VEGA_PRIVATE_MAX_TOKENS", "2048"))
PRIVATE_THINK_MAX_TOKENS = int(_env("VEGA_PRIVATE_THINK_MAX_TOKENS", "8192"))
PRIVATE_IDLE_TIMEOUT = float(_env("VEGA_PRIVATE_IDLE_TIMEOUT", "45"))

# Local Ollama — native API (http://host:11434), not the OpenAI /v1 URL.
OLLAMA_HOST = _env("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
CHAT_MODEL = _env("VEGA_MODEL", "qwen3.5:9b")
QUICK_MODEL = _env("VEGA_QUICK_MODEL", "qwen3.5:0.8b")
EMBED_MODEL = _env("VEGA_EMBED_MODEL", "nomic-embed-text")

KEEP_ALIVE = _env("VEGA_KEEP_ALIVE", "8h")
CHAT_TIMEOUT = float(_env("VEGA_CHAT_TIMEOUT", "120"))
QUICK_TIMEOUT = float(_env("VEGA_QUICK_TIMEOUT", "20"))

_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
DATA_DIR = Path(_env("VEGA_DATA_DIR", str(_DATA_HOME / "vega-v2")))
CHATS_DIR = Path(_env("VEGA_CHATS_DIR", str(DATA_DIR / "chats")))
MEMORY_DIR = Path(_env("VEGA_MEMORY_DIR", str(DATA_DIR / "memory")))
JOBS_PATH = Path(_env("VEGA_JOBS_PATH", str(DATA_DIR / "jobs.json")))
LEARN_DIR = Path(_env("VEGA_LEARN_DIR", str(DATA_DIR / "learn")))
BROWSER_PROFILE_DIR = Path(
    _env("VEGA_BROWSER_PROFILE", str(DATA_DIR / "browser-profile"))
)
BRAVE_CDP_URL = _env("VEGA_BRAVE_CDP_URL", "http://127.0.0.1:9222").rstrip("/")
VISION_MODEL = _env("VEGA_VISION_MODEL", "").strip()
VISION_BASE_URL = _env("VEGA_VISION_BASE_URL", "").rstrip("/")
VISION_TIMEOUT = float(_env("VEGA_VISION_TIMEOUT", "60"))
SCREEN_HIDE_MS = int(_env("VEGA_SCREEN_HIDE_MS", "250"))
SCREEN_TOOL_CHARS = int(_env("VEGA_SCREEN_TOOL_CHARS", "8000"))

# Live session is kept in full until Esc. Only this many chars go to the model
# (newest turns kept) so prefill stays bounded.
HISTORY_MODEL_CHARS = int(_env("VEGA_HISTORY_MODEL_CHARS", "16000"))
TOOL_RESULT_CHARS = int(_env("VEGA_TOOL_RESULT_CHARS", "3000"))
AGENT_MAX_ITERS = int(_env("VEGA_AGENT_MAX_ITERS", "16"))
TERMINAL_TIMEOUT = float(_env("VEGA_TERMINAL_TIMEOUT", "30"))
TERMINAL_OUTPUT_LIMIT = int(_env("VEGA_TERMINAL_OUTPUT_LIMIT", "8000"))

# Voice — TTS (OpenAI-compatible /v1/audio/speech) and STT.
# TTS URL is empty until configured in settings/local.env.
TTS_BASE_URL = _env("VEGA_TTS_BASE_URL", "").rstrip("/")
TTS_MODEL = _env("VEGA_TTS_MODEL", "tts-1-hd")
TTS_VOICE = _env("VEGA_TTS_VOICE", "af_heart")
TTS_API_KEY = _env("VEGA_TTS_API_KEY", "").strip()
TTS_TIMEOUT = float(_env("VEGA_TTS_TIMEOUT", "60"))

STT_BACKEND = _env("VEGA_STT_BACKEND", "local").strip().lower()
if STT_BACKEND not in {"local", "openai"}:
    STT_BACKEND = "local"
STT_MODEL = _env("VEGA_STT_MODEL", "tiny.en")
STT_BASE_URL = _env("VEGA_STT_BASE_URL", "").rstrip("/")
STT_API_KEY = _env("VEGA_STT_API_KEY", "").strip()
STT_TIMEOUT = float(_env("VEGA_STT_TIMEOUT", "60"))
