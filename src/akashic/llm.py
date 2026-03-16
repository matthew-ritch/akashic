"""Unified async LLM client — supports Anthropic and OpenAI-compatible APIs."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any


# ── Normalized response types ───────────────────────────────────────────


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class ContentBlock:
    type: str  # "text" or "tool_use"
    text: str | None = None
    tool_call: ToolCall | None = None


@dataclass
class LLMResponse:
    content: list[ContentBlock]
    stop_reason: str  # "end_turn" or "tool_use"


# ── Tool format converters ──────────────────────────────────────────────


def _anthropic_tool_defs(tools: list[dict]) -> list[dict]:
    """Ensure tool definitions are in Anthropic format."""
    return tools  # already in Anthropic format (name + input_schema)


def _openai_tool_defs(tools: list[dict]) -> list[dict]:
    """Convert Anthropic-format tool defs to OpenAI function-calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for t in tools
    ]


# ── Provider implementations ───────────────────────────────────────────


class _AnthropicProvider:
    def __init__(self, api_key: str):
        import anthropic

        self._client = anthropic.AsyncAnthropic(api_key=api_key)

    async def chat(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int = 2048,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = dict(
            model=model,
            max_tokens=max_tokens,
            # Send system as content blocks with cache_control so the
            # Anthropic API caches the system prompt across turns.
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
        )
        if tools:
            tool_defs = _anthropic_tool_defs(tools)
            # Mark the last tool definition for caching so the full
            # tool list is cached as a single prefix.
            tool_defs[-1] = {**tool_defs[-1], "cache_control": {"type": "ephemeral"}}
            kwargs["tools"] = tool_defs

        response = await self._client.messages.create(**kwargs)

        blocks: list[ContentBlock] = []
        for b in response.content:
            if b.type == "text":
                blocks.append(ContentBlock(type="text", text=b.text))
            elif b.type == "tool_use":
                blocks.append(
                    ContentBlock(
                        type="tool_use",
                        tool_call=ToolCall(id=b.id, name=b.name, input=b.input),
                    )
                )

        stop = "tool_use" if response.stop_reason == "tool_use" else "end_turn"
        return LLMResponse(content=blocks, stop_reason=stop)

    def format_assistant_message(self, response: LLMResponse) -> dict:
        """Convert LLMResponse back to Anthropic assistant message format."""
        content = []
        for b in response.content:
            if b.type == "text":
                content.append({"type": "text", "text": b.text})
            elif b.type == "tool_use" and b.tool_call:
                content.append(
                    {
                        "type": "tool_use",
                        "id": b.tool_call.id,
                        "name": b.tool_call.name,
                        "input": b.tool_call.input,
                    }
                )
        return {"role": "assistant", "content": content}

    def format_tool_results(self, results: list[dict]) -> dict:
        """Wrap tool results as an Anthropic user message."""
        # results: [{"tool_call_id": ..., "content": ...}, ...]
        content = []
        for r in results:
            entry: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": r["tool_call_id"],
            }
            if isinstance(r["content"], list):
                entry["content"] = r["content"]
            else:
                entry["content"] = r["content"]
            content.append(entry)
        return {"role": "user", "content": content}


class _OpenAIProvider:
    def __init__(self, api_key: str, base_url: str | None = None):
        import openai

        kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = openai.AsyncOpenAI(**kwargs)

    async def chat(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int = 2048,
    ) -> LLMResponse:
        oai_messages = [{"role": "system", "content": system}]
        oai_messages.extend(self._convert_messages(messages))

        kwargs: dict[str, Any] = dict(
            model=model,
            max_tokens=max_tokens,
            messages=oai_messages,
        )
        if tools:
            kwargs["tools"] = _openai_tool_defs(tools)

        response = await self._client.chat.completions.create(**kwargs)
        choice = response.choices[0]

        blocks: list[ContentBlock] = []
        if choice.message.content:
            blocks.append(ContentBlock(type="text", text=choice.message.content))

        if choice.message.tool_calls:
            for tc in choice.message.tool_calls:
                blocks.append(
                    ContentBlock(
                        type="tool_use",
                        tool_call=ToolCall(
                            id=tc.id,
                            name=tc.function.name,
                            input=json.loads(tc.function.arguments),
                        ),
                    )
                )

        stop = (
            "tool_use"
            if choice.finish_reason == "tool_calls"
            else "end_turn"
        )
        return LLMResponse(content=blocks, stop_reason=stop)

    def _convert_messages(self, messages: list[dict]) -> list[dict]:
        """Convert Anthropic-style messages to OpenAI format."""
        out: list[dict] = []
        for msg in messages:
            role = msg["role"]
            content = msg.get("content")

            if role == "assistant" and isinstance(content, list):
                # Anthropic-style assistant with content blocks
                text_parts = []
                tool_calls = []
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            text_parts.append(block["text"])
                        elif block.get("type") == "tool_use":
                            tool_calls.append(
                                {
                                    "id": block["id"],
                                    "type": "function",
                                    "function": {
                                        "name": block["name"],
                                        "arguments": json.dumps(block["input"]),
                                    },
                                }
                            )
                    else:
                        # Anthropic SDK content block objects
                        if getattr(block, "type", None) == "text":
                            text_parts.append(block.text)
                        elif getattr(block, "type", None) == "tool_use":
                            tool_calls.append(
                                {
                                    "id": block.id,
                                    "type": "function",
                                    "function": {
                                        "name": block.name,
                                        "arguments": json.dumps(block.input),
                                    },
                                }
                            )
                entry: dict[str, Any] = {
                    "role": "assistant",
                    "content": "\n".join(text_parts) if text_parts else None,
                }
                if tool_calls:
                    entry["tool_calls"] = tool_calls
                out.append(entry)

            elif role == "user" and isinstance(content, list):
                # Could be tool_result blocks (Anthropic) → convert to tool messages
                tool_results = [c for c in content if isinstance(c, dict) and c.get("type") == "tool_result"]
                if tool_results:
                    for tr in tool_results:
                        text = tr.get("content", "")
                        if isinstance(text, list):
                            # Anthropic image+text content → flatten to text for OpenAI tools
                            parts = []
                            for item in text:
                                if isinstance(item, dict) and item.get("type") == "text":
                                    parts.append(item["text"])
                                elif isinstance(item, dict) and item.get("type") == "image":
                                    parts.append("[screenshot taken]")
                            text = "\n".join(parts)
                        out.append(
                            {
                                "role": "tool",
                                "tool_call_id": tr.get("tool_use_id", ""),
                                "content": text if isinstance(text, str) else str(text),
                            }
                        )
                else:
                    out.append({"role": "user", "content": content})
            else:
                out.append(msg)
        return out

    def format_assistant_message(self, response: LLMResponse) -> dict:
        """Convert LLMResponse to OpenAI-style assistant message (stored as Anthropic format for consistency)."""
        # We store messages in Anthropic format internally; _convert_messages handles the translation
        content = []
        for b in response.content:
            if b.type == "text":
                content.append({"type": "text", "text": b.text})
            elif b.type == "tool_use" and b.tool_call:
                content.append(
                    {
                        "type": "tool_use",
                        "id": b.tool_call.id,
                        "name": b.tool_call.name,
                        "input": b.tool_call.input,
                    }
                )
        return {"role": "assistant", "content": content}

    def format_tool_results(self, results: list[dict]) -> dict:
        """Wrap tool results as an Anthropic-style user message (converted on send)."""
        content = []
        for r in results:
            entry: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": r["tool_call_id"],
            }
            if isinstance(r["content"], list):
                entry["content"] = r["content"]
            else:
                entry["content"] = r["content"]
            content.append(entry)
        return {"role": "user", "content": content}


# ── Factory ─────────────────────────────────────────────────────────────


def create_llm_client(
    api_key: str,
    model: str = "",
    base_url: str | None = None,
) -> _AnthropicProvider | _OpenAIProvider:
    """Create the right LLM provider based on model/base_url.

    Heuristic:
    - Explicit base_url pointing to non-Anthropic → OpenAI-compatible
    - Model starts with "claude" → Anthropic
    - Otherwise → OpenAI-compatible
    """
    if base_url and "anthropic" not in base_url:
        return _OpenAIProvider(api_key=api_key, base_url=base_url)

    if model.startswith("claude"):
        return _AnthropicProvider(api_key=api_key)

    # Default to OpenAI-compatible (covers GPT, Gemini, Llama, Mistral, etc.)
    return _OpenAIProvider(api_key=api_key, base_url=base_url)
