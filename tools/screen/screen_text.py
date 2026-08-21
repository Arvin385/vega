"""Screenshot capture, Tesseract OCR, and hybrid BM25 + embedding RAG."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence

import numpy as np
from rank_bm25 import BM25Okapi

from settings.config import EMBED_MODEL, OLLAMA_HOST

LOGGER = logging.getLogger("vega.ocr")

VISION_MAX_WIDTH = int(os.getenv("VEGA_VISION_MAX_WIDTH", "1280"))
VISION_JPEG_QUALITY = int(os.getenv("VEGA_VISION_JPEG_QUALITY", "75"))


class ScreenOCRError(RuntimeError):
    """Raised when capture/OCR/index fails."""


@dataclass(frozen=True)
class TextChunk:
    chunk_id: int
    text: str
    tokens: List[str]


def tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def capture_all_monitors(output_path: Optional[Path] = None) -> Path:
    """Capture the full desktop (all monitors) via Spectacle."""
    if output_path is None:
        output_path = Path(tempfile.gettempdir()) / "vega-screen-ocr.png"

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    cmd = [
        "spectacle",
        "-f",
        "-b",
        "-n",
        "-o",
        str(output_path),
    ]
    try:
        completed = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except FileNotFoundError as exc:
        raise ScreenOCRError(
            "spectacle not found — install KDE Spectacle for screen capture"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ScreenOCRError("screenshot timed out") from exc

    if completed.returncode != 0 or not output_path.exists():
        detail = (completed.stderr or completed.stdout or "").strip()
        raise ScreenOCRError(
            f"screenshot failed (code {completed.returncode}): {detail}"
        )

    return output_path


def prepare_image_for_vision(image_path: Path) -> str:
    """Downscale/compress a screenshot to base64 for Ollama vision.

    Falls back to raw PNG bytes if Pillow is unavailable.
    """
    path = Path(image_path)
    try:
        from PIL import Image

        with Image.open(path) as img:
            img = img.convert("RGB")
            width, height = img.size
            if VISION_MAX_WIDTH > 0 and width > VISION_MAX_WIDTH:
                new_height = max(1, int(height * (VISION_MAX_WIDTH / width)))
                img = img.resize((VISION_MAX_WIDTH, new_height))

            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
            tmp.close()
            try:
                img.save(
                    tmp.name,
                    format="JPEG",
                    quality=VISION_JPEG_QUALITY,
                    optimize=True,
                )
                with open(tmp.name, "rb") as handle:
                    return base64.b64encode(handle.read()).decode("ascii")
            finally:
                Path(tmp.name).unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001 — fall back to raw PNG
        LOGGER.warning("vision JPEG prep failed; sending PNG: %s", exc)
        with open(path, "rb") as handle:
            return base64.b64encode(handle.read()).decode("ascii")


def run_tesseract(
    image_path: Path,
    *,
    lang: str = "eng",
) -> str:
    """OCR an image with system Tesseract (CPU).

    Runs sparse UI mode (PSM 11) and block mode (PSM 6), then merges uniquely
    so button labels and denser text both survive.
    """
    texts: List[str] = []
    for psm in (11, 6):
        cmd = [
            "tesseract",
            str(image_path),
            "stdout",
            "-l",
            lang,
            "--psm",
            str(psm),
        ]
        try:
            completed = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
                timeout=120,
            )
        except FileNotFoundError as exc:
            raise ScreenOCRError(
                "tesseract not found — install the tesseract package"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise ScreenOCRError("tesseract timed out") from exc

        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            raise ScreenOCRError(
                f"tesseract failed (code {completed.returncode}): {detail}"
            )

        piece = (completed.stdout or "").strip()
        if piece:
            texts.append(piece)

    if not texts:
        text = ""
    elif len(texts) == 1:
        text = texts[0]
    else:
        seen = set()
        lines: List[str] = []
        for block in texts:
            for line in block.splitlines():
                cleaned = line.strip()
                key = cleaned.lower()
                if not cleaned or key in seen:
                    continue
                seen.add(key)
                lines.append(cleaned)
        text = "\n".join(lines)

    LOGGER.info("OCR using tesseract (%s)", lang)
    print(f"[vega.ocr] using tesseract ({lang})", flush=True)
    return text


def chunk_text(
    text: str,
    *,
    max_chars: int = 450,
    overlap: int = 80,
) -> List[TextChunk]:
    """Chunk OCR text into overlapping windows for retrieval."""
    cleaned = text.strip()
    if not cleaned:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    if not paragraphs:
        paragraphs = [cleaned]

    packed: List[str] = []
    buf = ""
    for para in paragraphs:
        if len(para) > max_chars:
            if buf:
                packed.append(buf)
                buf = ""
            start = 0
            while start < len(para):
                end = min(len(para), start + max_chars)
                packed.append(para[start:end].strip())
                if end >= len(para):
                    break
                start = max(0, end - overlap)
            continue

        candidate = f"{buf}\n{para}".strip() if buf else para
        if len(candidate) <= max_chars:
            buf = candidate
        else:
            if buf:
                packed.append(buf)
            buf = para
    if buf:
        packed.append(buf)

    chunks: List[TextChunk] = []
    for idx, piece in enumerate(packed):
        tokens = tokenize(piece)
        if not tokens:
            continue
        chunks.append(TextChunk(chunk_id=idx, text=piece, tokens=tokens))
    return chunks


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / denom)


def _rrf_fuse(
    ranked_lists: Sequence[Sequence[int]],
    *,
    k: int = 60,
) -> List[int]:
    scores: dict[int, float] = {}
    for ranked in ranked_lists:
        for rank, doc_id in enumerate(ranked):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.keys(), key=lambda doc_id: scores[doc_id], reverse=True)


class OllamaEmbedder:
    def __init__(
        self,
        model: str = EMBED_MODEL,
        host: str = OLLAMA_HOST,
        *,
        timeout: float = 60.0,
    ):
        self.model = model
        self.host = host.rstrip("/") + "/"
        self.timeout = timeout
        self.available = False
        self._probe()

    def _url(self) -> str:
        return self.host + "api/embeddings"

    def _probe(self) -> None:
        try:
            self.embed("ping")
            self.available = True
        except Exception:
            self.available = False

    def embed(self, text: str) -> np.ndarray:
        payload = json.dumps({"model": self.model, "prompt": text}).encode("utf-8")
        request = urllib.request.Request(
            self._url(),
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ScreenOCRError(
                f"embedding HTTP {exc.code}: {detail or exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            raise ScreenOCRError(f"embedding unreachable: {exc.reason}") from exc

        vector = data.get("embedding")
        if not isinstance(vector, list) or not vector:
            raise ScreenOCRError("unexpected embedding response")
        return np.asarray(vector, dtype=np.float32)


class ScreenContextIndex:
    """Background-built OCR index queried via hybrid BM25 + embeddings."""

    def __init__(
        self,
        *,
        embed_model: str = EMBED_MODEL,
        host: str = OLLAMA_HOST,
        top_k: int = 5,
    ):
        self.embed_model = embed_model
        self.host = host
        self.top_k = top_k

        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._error: Optional[str] = None
        self._on_status: Optional[Callable[[str], None]] = None

        self.image_path: Optional[Path] = None
        self.raw_text: str = ""
        self.chunks: List[TextChunk] = []
        self._bm25: Optional[BM25Okapi] = None
        self._embeddings: Optional[np.ndarray] = None
        self._embedder: Optional[OllamaEmbedder] = None
        self.ocr_engine: str = "tesseract"

    @property
    def ready(self) -> bool:
        return self._ready.is_set() and self._error is None and bool(self.chunks)

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def status(self) -> str:
        if self._error:
            return f"error: {self._error}"
        if self.ready:
            mode = "hybrid" if self._embeddings is not None else "bm25"
            return f"ready ({len(self.chunks)} chunks, {mode}, ocr=tesseract)"
        if self._thread and self._thread.is_alive():
            return "indexing"
        return "idle"

    def _emit_status(self, message: str) -> None:
        callback = self._on_status
        if callback is not None:
            callback(message)

    def start(
        self,
        image_path: Path,
        *,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Begin OCR + index build on a background thread (replaces prior index)."""
        with self._lock:
            prev = self._thread
        if prev is not None and prev.is_alive():
            prev.join(timeout=120)

        with self._lock:
            self.image_path = Path(image_path)
            self._on_status = on_status
            self._ready.clear()
            self._error = None
            self._thread = threading.Thread(
                target=self._build,
                name="vega-ocr-rag",
                daemon=True,
            )
            self._thread.start()

    def capture_and_index(
        self,
        *,
        on_status: Optional[Callable[[str], None]] = None,
        after_capture: Optional[Callable[[], None]] = None,
    ) -> None:
        """Capture the desktop, then OCR + index it."""
        if on_status is not None:
            on_status("Capturing screen…")
        path = capture_all_monitors()
        if after_capture is not None:
            after_capture()
        self.start(path, on_status=on_status)

    def mark_failed(self, message: str) -> None:
        """Record a capture/index failure so `/screen` can surface it."""
        with self._lock:
            self._error = message
            self.raw_text = ""
            self.chunks = []
            self._bm25 = None
            self._embedder = None
            self._embeddings = None
            self._ready.set()

    def wait(self, timeout: Optional[float] = None) -> bool:
        return self._ready.wait(timeout=timeout)

    def _build(self) -> None:
        try:
            assert self.image_path is not None
            self._emit_status("Reading screen…")
            text = run_tesseract(self.image_path)
            if not text:
                # Vision can still answer from the screenshot alone.
                with self._lock:
                    self.raw_text = ""
                    self.chunks = []
                    self._bm25 = None
                    self._embedder = None
                    self._embeddings = None
                    self.ocr_engine = "tesseract"
                    self._error = None
                return

            self._emit_status("Indexing screen text…")
            chunks = chunk_text(text)
            if not chunks:
                with self._lock:
                    self.raw_text = text
                    self.chunks = []
                    self._bm25 = None
                    self._embedder = None
                    self._embeddings = None
                    self.ocr_engine = "tesseract"
                    self._error = None
                return

            bm25 = BM25Okapi([chunk.tokens for chunk in chunks])

            embedder = OllamaEmbedder(model=self.embed_model, host=self.host)
            embeddings = None
            active_embedder = None
            if embedder.available:
                try:
                    vectors = [embedder.embed(chunk.text) for chunk in chunks]
                    embeddings = np.vstack(vectors)
                    active_embedder = embedder
                except Exception as exc:  # noqa: BLE001 — keep BM25 if embeds fail
                    LOGGER.warning("embedding failed; BM25-only: %s", exc)
                    embeddings = None
                    active_embedder = None

            with self._lock:
                self.raw_text = text
                self.chunks = chunks
                self._bm25 = bm25
                self._embedder = active_embedder
                self._embeddings = embeddings
                self.ocr_engine = "tesseract"
                self._error = None
        except Exception as exc:  # noqa: BLE001 — store for UI
            with self._lock:
                self._error = str(exc)
                self.raw_text = ""
                self.chunks = []
                self._bm25 = None
                self._embedder = None
                self._embeddings = None
        finally:
            self._ready.set()

    def retrieve(self, query: str, *, top_k: Optional[int] = None) -> str:
        """Return OCR context for a `/screen` query (may be empty)."""
        if not self.wait(timeout=0):
            if not self.wait(timeout=120):
                raise ScreenOCRError("OCR index is still building — try again")

        if self._error:
            raise ScreenOCRError(self._error)

        with self._lock:
            chunks = list(self.chunks)
            bm25 = self._bm25
            embeddings = self._embeddings
            embedder = self._embedder
            raw_text = self.raw_text

        if not chunks or bm25 is None:
            return raw_text or ""

        if len(raw_text) <= 12000:
            return raw_text

        k = top_k or max(self.top_k, 12)
        k = max(1, min(k, len(chunks)))
        query_tokens = tokenize(query)
        if not query_tokens:
            return raw_text[:12000]

        bm25_scores = bm25.get_scores(query_tokens)
        bm25_ranked = list(np.argsort(bm25_scores)[::-1])

        ranked_lists = [bm25_ranked]
        if embeddings is not None and embedder is not None:
            qvec = embedder.embed(query)
            sims = np.asarray([_cosine(qvec, vec) for vec in embeddings])
            embed_ranked = list(np.argsort(sims)[::-1])
            ranked_lists.append(embed_ranked)

        fused = _rrf_fuse(ranked_lists)
        selected = fused[:k]
        blocks = []
        for rank, idx in enumerate(selected, start=1):
            blocks.append(f"[chunk {rank}]\n{chunks[idx].text}")
        return "\n\n".join(blocks)
