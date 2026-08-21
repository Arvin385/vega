"""OpenAI-compatible TTS plus a sequential play queue."""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from typing import Callable, Optional

from settings.config import TTS_API_KEY, TTS_BASE_URL, TTS_MODEL, TTS_TIMEOUT, TTS_VOICE

_MD_FENCE = re.compile(r"```[\s\S]*?```")
_MD_HEADING = re.compile(r"^#{1,6}\s*", re.M)
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_BOLD = re.compile(r"[*]{1,2}([^*]+)[*]{1,2}")
_MD_CODE = re.compile(r"`([^`]+)`")
_COT_SENTENCE = re.compile(
    r"^(the user\s+(says|said|asked|wants)\b.*|"
    r"i need to\b.*|"
    r"i should (respond|be|make sure)\b.*|"
    r"let me think\b.*)$",
    re.I,
)


class SpeechError(RuntimeError):
    """TTS request or playback failed."""


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def collapse_repeated_sentences(text: str) -> str:
    """Keep one copy when the model repeats the same sentence."""
    out: list[str] = []
    prev = ""
    for part in _sentences(text):
        key = re.sub(r"\s+", " ", part.lower()).strip(" .!?")
        if not key or key == prev:
            continue
        prev = key
        out.append(part)
    return " ".join(out)


def drop_thinking_aloud(text: str) -> str:
    """Drop chain-of-thought lines; keep the user-facing sentences."""
    kept = [p for p in _sentences(text) if not _COT_SENTENCE.match(p)]
    return " ".join(kept)


def strip_for_speech(text: str, *, reply: bool = False) -> str:
    """Drop markdown noise so the speaker reads prose."""
    body = (text or "").strip()
    if not body or body == "(no reply)":
        return ""
    body = _MD_FENCE.sub(" ", body)
    body = _MD_LINK.sub(r"\1", body)
    body = _MD_CODE.sub(r"\1", body)
    body = _MD_BOLD.sub(r"\1", body)
    body = _MD_HEADING.sub("", body)
    body = re.sub(r"[#*_>]+", " ", body)
    body = " ".join(body.split()).strip()
    body = collapse_repeated_sentences(body)
    if reply:
        body = drop_thinking_aloud(body)
    return body.strip()


def _speech_url(base: str) -> str:
    root = (base or "").rstrip("/")
    if root.endswith("/v1"):
        return f"{root}/audio/speech"
    return f"{root}/v1/audio/speech"


def _player_cmd(path: str) -> Optional[list[str]]:
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]
    if shutil.which("mpv"):
        return ["mpv", "--really-quiet", "--no-video", "--audio-display=no", path]
    return None


def synthesize(
    text: str,
    *,
    base_url: str = TTS_BASE_URL,
    model: str = TTS_MODEL,
    voice: str = TTS_VOICE,
    api_key: str = TTS_API_KEY,
    timeout: float = TTS_TIMEOUT,
) -> bytes:
    spoken = strip_for_speech(text)
    if not spoken:
        return b""
    payload = json.dumps(
        {
            "model": model,
            "voice": voice,
            "input": spoken,
            "response_format": "mp3",
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "audio/mpeg"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        _speech_url(base_url),
        data=payload,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except TimeoutError as exc:
        raise SpeechError(f"Timed out talking to TTS at {base_url}") from exc
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SpeechError(f"TTS HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise SpeechError(f"Cannot reach TTS at {base_url}: {exc.reason}") from exc


class SpeechQueue:
    """One utterance at a time. Safe to call speak/stop from the UI thread."""

    def __init__(self, *, on_playing: Optional[Callable[[bool], None]] = None):
        self._queue: queue.Queue[Optional[str]] = queue.Queue()
        self._stop = threading.Event()
        self._playing = threading.Event()
        self._proc_lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._on_playing = on_playing
        self._thread = threading.Thread(
            target=self._run, name="vega-tts", daemon=True
        )
        self._thread.start()

    @property
    def playing(self) -> bool:
        return self._playing.is_set()

    def speak(self, text: str) -> None:
        spoken = strip_for_speech(text)
        if not spoken:
            return
        self._queue.put(spoken)
        # Pause the mic as soon as speech is queued, not after the HTTP round-trip.
        self._set_playing(True)

    @property
    def busy(self) -> bool:
        return self._playing.is_set() or not self._queue.empty()

    def stop(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._kill_player()
        self._set_playing(False)

    def close(self) -> None:
        self.stop()
        self._stop.set()
        self._queue.put(None)

    def _set_playing(self, value: bool) -> None:
        was = self._playing.is_set()
        if value:
            self._playing.set()
        else:
            self._playing.clear()
        if value != was and self._on_playing is not None:
            self._on_playing(value)

    def _kill_player(self) -> None:
        with self._proc_lock:
            proc = self._proc
            self._proc = None
        if proc is None or proc.poll() is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def _play_bytes(self, audio: bytes) -> None:
        cmd_probe = _player_cmd("/dev/null")
        if cmd_probe is None:
            raise SpeechError("No audio player (install ffplay or mpv)")
        handle = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        try:
            handle.write(audio)
            handle.flush()
            handle.close()
            cmd = _player_cmd(handle.name)
            if cmd is None:
                raise SpeechError("No audio player (install ffplay or mpv)")
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            with self._proc_lock:
                self._proc = proc
            proc.wait()
        finally:
            with self._proc_lock:
                self._proc = None
            try:
                os.unlink(handle.name)
            except OSError:
                pass

    def _run(self) -> None:
        while not self._stop.is_set():
            item = self._queue.get()
            if item is None or self._stop.is_set():
                break
            try:
                audio = synthesize(item)
                if not audio:
                    continue
                self._set_playing(True)
                self._play_bytes(audio)
            except Exception:
                pass
            finally:
                if self._queue.empty():
                    self._set_playing(False)
        self._set_playing(False)
