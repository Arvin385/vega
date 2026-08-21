"""Dual language-model client: private OpenAI-style /v1, local Ollama /api/chat."""

from __future__ import annotations

import json
import time
from typing import Callable, Iterator, Optional, Sequence
from urllib.parse import urljoin

from agent.runtime.cancel import AgentCancel
from agent.model.http_json import VegaLLMError, post_json
from agent.model.ollama_chat import OllamaChatMixin
from agent.model.thinking_text import (
    RepeatGuard,
    ThinkStripper,
    delta_increment,
    delta_reasoning,
    delta_text,
)
from agent.model.turn_result import ToolCall, TurnResult
from settings.config import (
    CHAT_MODEL,
    CHAT_TIMEOUT,
    KEEP_ALIVE,
    MODE_LOCAL,
    MODE_PRIVATE,
    OLLAMA_HOST,
    PRIVATE_API_KEY,
    PRIVATE_BASE_URL,
    PRIVATE_IDLE_TIMEOUT,
    PRIVATE_MAX_TOKENS,
    PRIVATE_MODEL,
    PRIVATE_THINK_MAX_TOKENS,
    PRIVATE_TIMEOUT,
)
from settings.user_preferences import VegaPrefs


def list_models(host: str = OLLAMA_HOST, *, timeout: float = 5.0) -> list[str]:
    """Return names of models Ollama currently has pulled."""
    import urllib.error
    import urllib.request

    url = urljoin(host.rstrip("/") + "/", "api/tags")
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise VegaLLMError(f"Ollama HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise VegaLLMError(f"Cannot reach Ollama at {host}: {exc.reason}") from exc

    names: list[str] = []
    for item in data.get("models") or []:
        name = item.get("name")
        if isinstance(name, str) and name:
            names.append(name)
    return names


class VegaLLM(OllamaChatMixin):
    def __init__(
        self,
        *,
        mode: Optional[str] = None,
        model: Optional[str] = None,
        host: Optional[str] = None,
        think: bool = False,
        timeout: Optional[float] = None,
        keep_alive: str = KEEP_ALIVE,
    ):
        self.mode = (mode or VegaPrefs.llm_mode()).strip().lower()
        if self.mode not in {MODE_PRIVATE, MODE_LOCAL}:
            self.mode = MODE_PRIVATE
        self.think = think
        self.keep_alive = keep_alive
        self._force_model = model
        self._force_host = host
        self._force_timeout = timeout
        self._sync_endpoint()

        self.quick_system_prompt = (
            "You answer simple questions with the bare answer only.\n"
            "\n"
            "Reply with exactly one of:\n"
            "- SKIP\n"
            "- ANSWER: <the answer only>\n"
            "\n"
            "Rules:\n"
            "- Use ANSWER only for simple math, unit conversions, or short factoids.\n"
            "- Use SKIP for anything complex, ambiguous, or when unsure.\n"
            "- After ANSWER: put only the answer itself — a number, short phrase, "
            "or one short sentence.\n"
            "- Never add commentary, labels, explanations, or parentheticals "
            "like \"(as a simple arithmetic response)\".\n"
            "- No preamble. No markdown. No quotes around the answer.\n"
        )

    def _sync_endpoint(self) -> None:
        if self.mode == MODE_LOCAL:
            self.model = self._force_model or CHAT_MODEL
            self.host = (self._force_host or OLLAMA_HOST).rstrip("/") + "/"
            self.timeout = (
                self._force_timeout if self._force_timeout is not None else CHAT_TIMEOUT
            )
            self.base_url = ""
        else:
            self.model = self._force_model or PRIVATE_MODEL
            self.host = (self._force_host or PRIVATE_BASE_URL).rstrip("/")
            self.timeout = (
                self._force_timeout
                if self._force_timeout is not None
                else PRIVATE_TIMEOUT
            )
            self.base_url = self.host

    def set_mode(self, mode: str) -> str:
        v = mode.strip().lower()
        if v not in {MODE_PRIVATE, MODE_LOCAL}:
            raise ValueError(mode)
        self.mode = v
        self._sync_endpoint()
        return v

    def _ollama_chat_url(self) -> str:
        return urljoin(self.host, "api/chat")

    def _openai_chat_url(self) -> str:
        return self.base_url.rstrip("/") + "/chat/completions"

    def _openai_headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {PRIVATE_API_KEY}",
        }

    def _messages(
        self,
        message: str,
        *,
        history: Optional[Sequence[dict]] = None,
        system: Optional[str] = None,
    ) -> list[dict]:
        sys_prompt = system or "You are Vega."
        messages: list[dict] = [{"role": "system", "content": sys_prompt}]
        if history:
            for turn in history:
                role = turn.get("role")
                if role not in {"user", "assistant", "tool", "system"}:
                    continue
                messages.append(dict(turn))
        messages.append({"role": "user", "content": message})
        return messages

    def chat(self, message: str, *, system: Optional[str] = None) -> str:
        messages = self._messages(message, system=system)
        turn = self.complete_turn(messages, tools=None, stream=False)
        return turn.content

    def quick_chat(self, message: str) -> str:
        return self.chat(message, system=self.quick_system_prompt)

    def complete_turn(
        self,
        messages: list[dict],
        *,
        tools: Optional[list[dict]] = None,
        stream: bool = True,
        on_phase: Optional[Callable[[str], None]] = None,
        on_token: Optional[Callable[[str], None]] = None,
        cancel: Optional[AgentCancel] = None,
    ) -> TurnResult:
        turn = TurnResult()
        if not stream:
            if self.mode == MODE_LOCAL:
                self._ollama_complete(messages, tools=tools, turn=turn)
            else:
                self._openai_complete(messages, tools=tools, turn=turn)
            return turn
        for kind, payload in self.iter_turn(
            messages, tools=tools, turn=turn, cancel=cancel
        ):
            if kind == "thinking_token" and on_phase is not None:
                on_phase("thinking")
            elif kind == "token" and on_token is not None:
                on_token(str(payload))
        return turn

    def iter_turn(
        self,
        messages: list[dict],
        *,
        tools: Optional[list[dict]],
        turn: TurnResult,
        cancel: Optional[AgentCancel] = None,
    ) -> Iterator[tuple[str, object]]:
        if self.mode == MODE_LOCAL:
            yield from self._ollama_stream(
                messages, tools=tools, turn=turn, cancel=cancel
            )
        else:
            yield from self._openai_stream(
                messages, tools=tools, turn=turn, cancel=cancel
            )

    def _strip_images_for_openai(self, messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for msg in messages:
            images = msg.get("images")
            if not images:
                item = dict(msg)
                item.pop("images", None)
                out.append(item)
                continue
            content = msg.get("content") or ""
            parts: list[dict] = []
            if isinstance(content, str) and content:
                parts.append({"type": "text", "text": content})
            elif isinstance(content, list):
                parts.extend(content)
            for img in images:
                if not isinstance(img, str) or not img:
                    continue
                url = img if img.startswith("data:") else f"data:image/jpeg;base64,{img}"
                parts.append({"type": "image_url", "image_url": {"url": url}})
            item = {k: v for k, v in msg.items() if k != "images"}
            item["content"] = parts or content
            out.append(item)
        return out

    def _openai_payload(
        self,
        messages: list[dict],
        *,
        stream: bool,
        tools: Optional[list[dict]],
        compat: bool = False,
    ) -> bytes:
        max_tokens = PRIVATE_THINK_MAX_TOKENS if self.think else PRIVATE_MAX_TOKENS
        body: dict = {
            "model": self.model,
            "messages": self._with_qwen_think_switch(
                self._strip_images_for_openai(messages)
            ),
            "stream": stream,
            "max_tokens": max_tokens,
            "enable_thinking": bool(self.think),
        }
        if not compat:
            body["chat_template_kwargs"] = {"enable_thinking": bool(self.think)}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        return json.dumps(body).encode("utf-8")

    def _openai_open(
        self,
        messages: list[dict],
        *,
        stream: bool,
        tools: Optional[list[dict]],
        timeout: float,
    ):
        try:
            return post_json(
                self._openai_chat_url(),
                self._openai_payload(messages, stream=stream, tools=tools),
                timeout=timeout,
                headers=self._openai_headers(),
            )
        except VegaLLMError as exc:
            if "HTTP 400" not in str(exc):
                raise
            return post_json(
                self._openai_chat_url(),
                self._openai_payload(
                    messages, stream=stream, tools=tools, compat=True
                ),
                timeout=timeout,
                headers=self._openai_headers(),
            )

    def _with_qwen_think_switch(self, messages: list[dict]) -> list[dict]:
        """Only inject /think when thinking is on. /no_think in the user
        message makes Qwen narrate it as part of the question."""
        if not self.think:
            return messages
        marker = "/think"
        out = [dict(msg) for msg in messages]
        for i in range(len(out) - 1, -1, -1):
            if out[i].get("role") != "user":
                continue
            content = out[i].get("content")
            if isinstance(content, str):
                if "/think" in content or "/no_think" in content:
                    return out
                out[i]["content"] = content.rstrip() + f"\n{marker}"
            elif isinstance(content, list):
                texts = [
                    p.get("text", "")
                    for p in content
                    if isinstance(p, dict) and p.get("type") == "text"
                ]
                blob = "\n".join(texts)
                if "/think" in blob or "/no_think" in blob:
                    return out
                extra = {"type": "text", "text": marker}
                out[i]["content"] = list(content) + [extra]
            return out
        return out

    def _openai_complete(
        self,
        messages: list[dict],
        *,
        tools: Optional[list[dict]],
        turn: TurnResult,
    ) -> None:
        with self._openai_open(
            messages, stream=False, tools=tools, timeout=self.timeout
        ) as response:
            data = json.loads(response.read().decode("utf-8"))
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = message.get("content") or ""
        if isinstance(content, list):
            content = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
        turn.content = content if isinstance(content, str) else ""
        for raw in message.get("tool_calls") or []:
            fn = raw.get("function") or {}
            turn.tool_calls.append(
                ToolCall(
                    id=str(raw.get("id") or f"call_{len(turn.tool_calls)}"),
                    name=str(fn.get("name") or ""),
                    arguments=fn.get("arguments") or "{}",
                )
            )

    def _openai_stream(
        self,
        messages: list[dict],
        *,
        tools: Optional[list[dict]],
        turn: TurnResult,
        cancel: Optional[AgentCancel] = None,
    ) -> Iterator[tuple[str, object]]:
        pending: dict[int, dict] = {}
        stripper = ThinkStripper()
        guard = RepeatGuard()
        last_useful = time.monotonic()
        idle = max(8.0, PRIVATE_IDLE_TIMEOUT)
        response = self._openai_open(
            messages, stream=True, tools=tools, timeout=self.timeout
        )
        if cancel is not None:
            cancel.attach_http(response)
        try:
            while True:
                if cancel is not None and cancel.requested:
                    break
                try:
                    raw = response.readline()
                except (TimeoutError, OSError, ValueError):
                    if cancel is not None and cancel.requested:
                        break
                    raise VegaLLMError(
                        "Private server stalled — no tokens. "
                        "Thinking may still be on in LM Studio."
                    )
                if not raw:
                    break
                line = raw.decode("utf-8").strip()
                if not line or line.startswith(":"):
                    if time.monotonic() - last_useful > idle:
                        raise VegaLLMError(
                            "Private server stalled (keepalive only). "
                            "Disable thinking in LM Studio or use /thinking off."
                        )
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError as exc:
                    raise VegaLLMError(f"Invalid stream chunk: {data!r}") from exc
                if err := chunk.get("error"):
                    if isinstance(err, dict):
                        raise VegaLLMError(str(err.get("message") or err))
                    raise VegaLLMError(str(err))
                choice = (chunk.get("choices") or [{}])[0]
                delta = choice.get("delta") or {}
                finish = choice.get("finish_reason")
                raw_reason = delta_reasoning(delta)
                reasoning = delta_increment(turn.thinking_text, raw_reason)
                if reasoning:
                    last_useful = time.monotonic()
                    turn.thinking = True
                    turn.thinking_text += reasoning
                    tripped = guard.push(reasoning)
                    yield ("thinking_token", reasoning)
                    if tripped:
                        break
                content = delta_text(delta)
                if content:
                    last_useful = time.monotonic()
                    visible, thinking = stripper.feed(content)
                    thinking = delta_increment(turn.thinking_text, thinking)
                    visible = delta_increment(turn.content, visible)
                    if thinking:
                        turn.thinking = True
                        turn.thinking_text += thinking
                        tripped = guard.push(thinking)
                        yield ("thinking_token", thinking)
                        if tripped:
                            break
                    if visible:
                        turn.content += visible
                        yield ("token", visible)
                        if guard.push(visible):
                            break
                for tc in delta.get("tool_calls") or []:
                    last_useful = time.monotonic()
                    idx = int(tc.get("index") or 0)
                    slot = pending.setdefault(
                        idx, {"id": "", "name": "", "arguments": ""}
                    )
                    if tc.get("id"):
                        slot["id"] = str(tc["id"])
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["name"] += str(fn["name"])
                    if fn.get("arguments"):
                        slot["arguments"] += str(fn["arguments"])
                if finish:
                    break
            leftover_vis, leftover_think = stripper.flush()
            leftover_think = delta_increment(turn.thinking_text, leftover_think)
            leftover_vis = delta_increment(turn.content, leftover_vis)
            if leftover_think and not guard.tripped:
                turn.thinking_text += leftover_think
                yield ("thinking_token", leftover_think)
            if leftover_vis and not guard.tripped:
                turn.content += leftover_vis
                yield ("token", leftover_vis)
            for idx in sorted(pending):
                slot = pending[idx]
                name = slot["name"].strip()
                if not name:
                    continue
                turn.tool_calls.append(
                    ToolCall(
                        id=slot["id"] or f"call_{idx}",
                        name=name,
                        arguments=slot["arguments"] or "{}",
                    )
                )
        finally:
            if cancel is not None:
                cancel.detach_http()
            try:
                response.close()
            except Exception:
                pass
