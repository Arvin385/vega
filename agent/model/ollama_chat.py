"""Local Ollama chat streaming for VegaLLM."""

from __future__ import annotations

import json
from typing import Iterator, Optional

from agent.runtime.cancel import AgentCancel
from agent.model.http_json import VegaLLMError, post_json
from agent.model.thinking_text import RepeatGuard, delta_increment
from agent.model.turn_result import ToolCall, TurnResult


class OllamaChatMixin:
    def _ollama_payload(
        self,
        messages: list[dict],
        *,
        stream: bool,
        tools: Optional[list[dict]],
    ) -> bytes:
        ollama_messages = []
        for msg in messages:
            item = {
                "role": msg.get("role"),
                "content": msg.get("content") or "",
            }
            if msg.get("images"):
                item["images"] = list(msg["images"])
            if msg.get("tool_calls"):
                item["tool_calls"] = msg["tool_calls"]
            if msg.get("tool_name"):
                item["tool_name"] = msg["tool_name"]
            ollama_messages.append(item)
        body: dict = {
            "model": self.model,
            "messages": ollama_messages,
            "stream": stream,
            "think": self.think,
            "keep_alive": self.keep_alive,
        }
        if tools:
            body["tools"] = tools
        return json.dumps(body).encode("utf-8")

    def _ingest_ollama_tool_calls(self, message: dict, turn: TurnResult) -> None:
        for raw in message.get("tool_calls") or []:
            fn = raw.get("function") or {}
            args = fn.get("arguments")
            if isinstance(args, (dict, list)):
                args_s = json.dumps(args)
            else:
                args_s = args or "{}"
            turn.tool_calls.append(
                ToolCall(
                    id=str(raw.get("id") or f"call_{len(turn.tool_calls)}"),
                    name=str(fn.get("name") or raw.get("name") or ""),
                    arguments=str(args_s),
                )
            )

    def _ollama_complete(
        self,
        messages: list[dict],
        *,
        tools: Optional[list[dict]],
        turn: TurnResult,
    ) -> None:
        with post_json(
            self._ollama_chat_url(),
            self._ollama_payload(messages, stream=False, tools=tools),
            timeout=self.timeout,
        ) as response:
            data = json.loads(response.read().decode("utf-8"))
        if error := data.get("error"):
            raise VegaLLMError(str(error))
        message = data.get("message") or {}
        content = message.get("content") or ""
        turn.content = content if isinstance(content, str) else ""
        self._ingest_ollama_tool_calls(message, turn)

    def _ollama_stream(
        self,
        messages: list[dict],
        *,
        tools: Optional[list[dict]],
        turn: TurnResult,
        cancel: Optional[AgentCancel] = None,
    ) -> Iterator[tuple[str, object]]:
        response = post_json(
            self._ollama_chat_url(),
            self._ollama_payload(messages, stream=True, tools=tools),
            timeout=self.timeout,
        )
        if cancel is not None:
            cancel.attach_http(response)
        guard = RepeatGuard()
        try:
            while True:
                if cancel is not None and cancel.requested:
                    break
                try:
                    raw = response.readline()
                except (OSError, ValueError):
                    if cancel is not None and cancel.requested:
                        break
                    raise
                if not raw:
                    break
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise VegaLLMError(f"Invalid stream chunk: {line!r}") from exc
                if error := chunk.get("error"):
                    raise VegaLLMError(str(error))
                message = chunk.get("message") or {}
                thinking = delta_increment(
                    turn.thinking_text, message.get("thinking") or ""
                )
                content = delta_increment(turn.content, message.get("content") or "")
                if thinking:
                    turn.thinking = True
                    turn.thinking_text += thinking
                    yield ("thinking_token", thinking)
                    if guard.push(thinking):
                        break
                if content:
                    turn.content += content
                    yield ("token", content)
                    if guard.push(content):
                        break
                if message.get("tool_calls"):
                    turn.tool_calls.clear()
                    self._ingest_ollama_tool_calls(message, turn)
                if chunk.get("done"):
                    break
        finally:
            if cancel is not None:
                cancel.detach_http()
            try:
                response.close()
            except Exception:
                pass
