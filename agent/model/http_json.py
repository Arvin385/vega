"""Tiny HTTP helper for language-model servers."""

from __future__ import annotations

import urllib.error
import urllib.request
from typing import Optional


class VegaLLMError(RuntimeError):
    """Raised when a chat request fails."""


def post_json(
    url: str,
    payload: bytes,
    *,
    timeout: float,
    headers: Optional[dict[str, str]] = None,
):
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    request = urllib.request.Request(url, data=payload, headers=hdrs, method="POST")
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except TimeoutError as exc:
        raise VegaLLMError(f"Timed out talking to {url}") from exc
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise VegaLLMError(f"HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise VegaLLMError(f"Timed out talking to {url}") from exc
        raise VegaLLMError(f"Cannot reach {url}: {reason}") from exc
