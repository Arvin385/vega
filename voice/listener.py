"""Mic + WebRTC VAD: wake-word when hidden, utterance capture when visible."""

from __future__ import annotations

import re
import threading
from typing import Callable, Optional

import numpy as np

from voice.stt import SAMPLE_RATE, STTError, transcribe

FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000
SILENCE_END_FRAMES = 20  # ~600 ms
MIN_SPEECH_FRAMES = 8  # ~240 ms
WAKE_MAX_FRAMES = 90  # ~2.7 s
UTTER_MAX_FRAMES = 500  # ~15 s
WAKE_RE = re.compile(r"\bhey[\s,]+vega\b", re.I)


class _EnergyVad:
    """Fallback if webrtcvad is missing or rejects a frame."""

    def is_speech(self, pcm_bytes: bytes, sample_rate: int) -> bool:
        del sample_rate
        pcm = np.frombuffer(pcm_bytes, dtype=np.int16)
        if pcm.size == 0:
            return False
        rms = float(np.sqrt(np.mean(np.square(pcm.astype(np.float32)))))
        return rms > 600.0


def _make_vad():
    try:
        import webrtcvad

        return webrtcvad.Vad(2)
    except Exception:
        return _EnergyVad()

MODE_IDLE = "idle"
MODE_WAKE = "wake"
MODE_UTTER = "utter"
MODE_PAUSED = "paused"


def looks_like_wake(text: str) -> bool:
    blob = " ".join((text or "").lower().split())
    return bool(WAKE_RE.search(blob))


class MicListener:
    """Background capture. Callbacks may run on the listener thread."""

    def __init__(
        self,
        *,
        on_wake: Optional[Callable[[], None]] = None,
        on_transcript: Optional[Callable[[str], None]] = None,
        on_listening: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ):
        self._on_wake = on_wake
        self._on_transcript = on_transcript
        self._on_listening = on_listening
        self._on_error = on_error
        self._mode = MODE_IDLE
        self._mode_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._listen_state = "off"
        self._holdoff = 0

    @property
    def mode(self) -> str:
        with self._mode_lock:
            return self._mode

    def set_mode(self, mode: str) -> None:
        if mode not in {MODE_IDLE, MODE_WAKE, MODE_UTTER, MODE_PAUSED}:
            mode = MODE_IDLE
        with self._mode_lock:
            prev = self._mode
            self._mode = mode
        if mode in {MODE_IDLE, MODE_PAUSED}:
            self._emit_listening("off")
        elif mode == MODE_WAKE and prev != MODE_WAKE:
            self._emit_listening("off")
        elif mode == MODE_UTTER and prev != MODE_UTTER:
            self._holdoff = 25
            self._emit_listening("listening")
        if mode != MODE_IDLE:
            self.start()
        elif prev != MODE_IDLE:
            pass

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="vega-stt", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._mode_lock:
            self._mode = MODE_IDLE
        self._emit_listening("off")
        thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=0.6)
        if thread is not None and not thread.is_alive():
            self._thread = None

    def close(self) -> None:
        self.stop()

    def _emit_listening(self, state: str) -> None:
        if state == self._listen_state:
            return
        self._listen_state = state
        if self._on_listening is not None:
            self._on_listening(state)

    def _emit_error(self, message: str) -> None:
        if self._on_error is not None:
            self._on_error(message)

    def _run(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            self._emit_error(f"Voice STT unavailable: {exc}")
            return
        vad = _make_vad()
        try:
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=FRAME_SAMPLES,
            )
        except Exception as exc:  # noqa: BLE001
            self._emit_error(f"Microphone unavailable: {exc}")
            return
        speech: list[np.ndarray] = []
        voiced = 0
        silent = 0
        with stream:
            while not self._stop.is_set():
                try:
                    chunk, overflowed = stream.read(FRAME_SAMPLES)
                except Exception as exc:  # noqa: BLE001
                    self._emit_error(f"Microphone read failed: {exc}")
                    break
                del overflowed
                mode = self.mode
                if mode in {MODE_IDLE, MODE_PAUSED}:
                    if speech:
                        speech.clear()
                        voiced = 0
                        silent = 0
                    continue
                if self._holdoff > 0:
                    self._holdoff -= 1
                    if speech:
                        speech.clear()
                        voiced = 0
                        silent = 0
                    continue
                samples = np.asarray(chunk, dtype=np.float32).reshape(-1)
                if samples.size < FRAME_SAMPLES:
                    continue
                pcm = np.clip(samples * 32768.0, -32768, 32767).astype(np.int16)
                try:
                    is_speech = vad.is_speech(pcm.tobytes(), SAMPLE_RATE)
                except Exception:
                    is_speech = False
                max_frames = WAKE_MAX_FRAMES if mode == MODE_WAKE else UTTER_MAX_FRAMES
                if is_speech:
                    speech.append(samples.copy())
                    voiced += 1
                    silent = 0
                    if mode == MODE_UTTER:
                        self._emit_listening("speak")
                elif speech:
                    silent += 1
                    speech.append(samples.copy())
                    if silent >= SILENCE_END_FRAMES or voiced + silent >= max_frames:
                        self._finish_utterance(mode, speech, voiced)
                        speech = []
                        voiced = 0
                        silent = 0
                if voiced + silent >= max_frames and speech:
                    self._finish_utterance(mode, speech, voiced)
                    speech = []
                    voiced = 0
                    silent = 0

    def _finish_utterance(
        self, mode: str, frames: list[np.ndarray], voiced: int
    ) -> None:
        if voiced < MIN_SPEECH_FRAMES:
            if mode == MODE_UTTER:
                self._emit_listening("listening")
            return
        audio = np.concatenate(frames)
        try:
            text = transcribe(audio)
        except STTError as exc:
            self._emit_error(str(exc))
            if mode == MODE_UTTER:
                self._emit_listening("listening")
            return
        except Exception as exc:  # noqa: BLE001
            self._emit_error(f"Transcription failed: {exc}")
            if mode == MODE_UTTER:
                self._emit_listening("listening")
            return
        text = (text or "").strip()
        if not text:
            if mode == MODE_UTTER and self.mode == MODE_UTTER:
                self._emit_listening("listening")
            return
        if mode == MODE_WAKE:
            if looks_like_wake(text) and self._on_wake is not None:
                self._on_wake()
            return
        if self.mode != MODE_UTTER:
            return
        self._emit_listening("listening")
        if self._on_transcript is not None:
            self._on_transcript(text)
