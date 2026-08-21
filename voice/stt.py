"""Speech-to-text: local faster-whisper or an OpenAI-style transcriptions API."""

from __future__ import annotations

import io
import json
import threading
import wave
from typing import Optional
from urllib.parse import urljoin
import urllib.error
import urllib.request

import numpy as np

from settings.config import (
    STT_API_KEY,
    STT_BACKEND,
    STT_BASE_URL,
    STT_MODEL,
    STT_TIMEOUT,
)

SAMPLE_RATE = 16000

_model_lock = threading.Lock()
_whisper_model = None
_whisper_name = ""


class STTError(RuntimeError):
    """Transcription failed."""


def _pcm16_wav(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> bytes:
    clipped = np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm.tobytes())
    return buf.getvalue()


def _load_whisper(model_name: str):
    global _whisper_model, _whisper_name
    with _model_lock:
        if _whisper_model is not None and _whisper_name == model_name:
            return _whisper_model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise STTError(
                "faster-whisper is not installed. pip install faster-whisper"
            ) from exc
        _whisper_model = WhisperModel(model_name, device="cpu", compute_type="int8")
        _whisper_name = model_name
        return _whisper_model


def _transcribe_local(audio: np.ndarray, *, model_name: str) -> str:
    model = _load_whisper(model_name)
    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    segments, _info = model.transcribe(
        samples,
        language="en",
        beam_size=1,
        vad_filter=False,
        condition_on_previous_text=False,
        without_timestamps=True,
    )
    parts = [seg.text for seg in segments if getattr(seg, "text", None)]
    return " ".join(parts).strip()


def _transcriptions_url(base: str) -> str:
    root = (base or "").rstrip("/")
    if root.endswith("/v1"):
        return f"{root}/audio/transcriptions"
    if "/audio/transcriptions" in root:
        return root
    return urljoin(root + "/", "v1/audio/transcriptions")


def _transcribe_openai(
    audio: np.ndarray,
    *,
    base_url: str,
    model_name: str,
    api_key: str,
    timeout: float,
) -> str:
    if not base_url:
        raise STTError("VEGA_STT_BASE_URL is required for openai STT")
    wav = _pcm16_wav(audio)
    boundary = "----VegaSTTBoundary"
    filename = "speech.wav"
    chunks = [
        f"--{boundary}\r\n".encode("utf-8"),
        (
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode("utf-8"),
        wav,
        b"\r\n",
        f"--{boundary}\r\n".encode("utf-8"),
        (
            'Content-Disposition: form-data; name="model"\r\n\r\n'
            f"{model_name}\r\n"
        ).encode("utf-8"),
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(chunks)
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(body)),
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        _transcriptions_url(base_url),
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except TimeoutError as exc:
        raise STTError(f"Timed out talking to STT at {base_url}") from exc
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise STTError(f"STT HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise STTError(f"Cannot reach STT at {base_url}: {exc.reason}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return raw.strip()
    text = data.get("text") if isinstance(data, dict) else None
    return str(text or "").strip()


def transcribe(
    audio: np.ndarray,
    *,
    backend: Optional[str] = None,
    model_name: Optional[str] = None,
    sample_rate: int = SAMPLE_RATE,
) -> str:
    """Return transcript text for mono float32 audio at sample_rate."""
    del sample_rate  # callers already resample to 16 kHz
    kind = (backend or STT_BACKEND).strip().lower()
    name = model_name or STT_MODEL
    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    if samples.size < SAMPLE_RATE * 0.15:
        return ""
    if kind == "openai":
        return _transcribe_openai(
            samples,
            base_url=STT_BASE_URL,
            model_name=name if name != "tiny.en" else "whisper-1",
            api_key=STT_API_KEY,
            timeout=STT_TIMEOUT,
        )
    return _transcribe_local(samples, model_name=name)
