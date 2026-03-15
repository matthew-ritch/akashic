"""Tests for akashic.llm — provider selection and message format conversion."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from akashic.llm import (
    ContentBlock,
    LLMResponse,
    ToolCall,
    _AnthropicProvider,
    _OpenAIProvider,
    _anthropic_tool_defs,
    _openai_tool_defs,
    create_llm_client,
)


# ── Tool definition converters ───────────────────────────────────────────


class TestAnthropicToolDefs:
    def test_passthrough(self):
        tools = [
            {
                "name": "navigate",
                "description": "Go to a URL",
                "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}},
            }
        ]
        result = _anthropic_tool_defs(tools)
        assert result is tools  # identity — no transformation


class TestOpenAIToolDefs:
    def test_converts_format(self):
        tools = [
            {
                "name": "navigate",
                "description": "Go to a URL",
                "input_schema": {
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
            }
        ]
        result = _openai_tool_defs(tools)
        assert len(result) == 1
        t = result[0]
        assert t["type"] == "function"
        assert t["function"]["name"] == "navigate"
        assert t["function"]["description"] == "Go to a URL"
        assert "url" in t["function"]["parameters"]["properties"]

    def test_missing_description_defaults_to_empty(self):
        tools = [{"name": "click", "input_schema": {"type": "object", "properties": {}}}]
        result = _openai_tool_defs(tools)
        assert result[0]["function"]["description"] == ""

    def test_missing_input_schema_defaults(self):
        tools = [{"name": "screenshot", "description": "Take a screenshot"}]
        result = _openai_tool_defs(tools)
        assert result[0]["function"]["parameters"] == {"type": "object", "properties": {}}

    def test_multiple_tools(self):
        tools = [
            {"name": "navigate", "description": "Navigate", "input_schema": {"type": "object", "properties": {}}},
            {"name": "click", "description": "Click", "input_schema": {"type": "object", "properties": {}}},
        ]
        result = _openai_tool_defs(tools)
        assert len(result) == 2
        names = [t["function"]["name"] for t in result]
        assert "navigate" in names
        assert "click" in names


# ── create_llm_client factory ────────────────────────────────────────────


class TestCreateLLMClient:
    def test_claude_model_returns_anthropic(self):
        with patch("anthropic.AsyncAnthropic"):
            client = create_llm_client(api_key="sk-ant-test", model="claude-sonnet-4-20250514")
        assert isinstance(client, _AnthropicProvider)

    def test_claude_opus_returns_anthropic(self):
        with patch("anthropic.AsyncAnthropic"):
            client = create_llm_client(api_key="sk-ant-test", model="claude-opus-4-5")
        assert isinstance(client, _AnthropicProvider)

    def test_gpt_model_returns_openai(self):
        with patch("openai.AsyncOpenAI"):
            client = create_llm_client(api_key="sk-openai-test", model="gpt-4o")
        assert isinstance(client, _OpenAIProvider)

    def test_non_claude_non_openai_returns_openai(self):
        with patch("openai.AsyncOpenAI"):
            client = create_llm_client(api_key="key", model="gemini-pro")
        assert isinstance(client, _OpenAIProvider)

    def test_custom_base_url_non_anthropic_returns_openai(self):
        with patch("openai.AsyncOpenAI"):
            client = create_llm_client(
                api_key="key",
                model="claude-sonnet-4-20250514",
                base_url="https://openrouter.ai/api/v1",
            )
        assert isinstance(client, _OpenAIProvider)

    def test_anthropic_base_url_with_claude_model_returns_anthropic(self):
        with patch("anthropic.AsyncAnthropic"):
            client = create_llm_client(
                api_key="sk-ant-test",
                model="claude-sonnet-4-20250514",
                base_url="https://api.anthropic.com/v1",
            )
        assert isinstance(client, _AnthropicProvider)

    def test_empty_model_returns_openai(self):
        with patch("openai.AsyncOpenAI"):
            client = create_llm_client(api_key="key", model="")
        assert isinstance(client, _OpenAIProvider)


# ── _AnthropicProvider message formatting ────────────────────────────────


class TestAnthropicProviderFormatting:
    @pytest.fixture
    def provider(self):
        with patch("anthropic.AsyncAnthropic"):
            return _AnthropicProvider(api_key="test-key")

    def test_format_assistant_message_text_only(self, provider):
        response = LLMResponse(
            content=[ContentBlock(type="text", text="Hello there")],
            stop_reason="end_turn",
        )
        msg = provider.format_assistant_message(response)
        assert msg["role"] == "assistant"
        assert msg["content"][0] == {"type": "text", "text": "Hello there"}

    def test_format_assistant_message_with_tool_call(self, provider):
        response = LLMResponse(
            content=[
                ContentBlock(
                    type="tool_use",
                    tool_call=ToolCall(id="tc-1", name="navigate", input={"url": "https://example.com"}),
                )
            ],
            stop_reason="tool_use",
        )
        msg = provider.format_assistant_message(response)
        assert msg["role"] == "assistant"
        block = msg["content"][0]
        assert block["type"] == "tool_use"
        assert block["name"] == "navigate"
        assert block["input"] == {"url": "https://example.com"}

    def test_format_tool_results_text(self, provider):
        results = [{"tool_call_id": "tc-1", "content": "Navigated to example.com"}]
        msg = provider.format_tool_results(results)
        assert msg["role"] == "user"
        assert msg["content"][0]["type"] == "tool_result"
        assert msg["content"][0]["tool_use_id"] == "tc-1"
        assert msg["content"][0]["content"] == "Navigated to example.com"

    def test_format_tool_results_list_content(self, provider):
        results = [
            {
                "tool_call_id": "tc-1",
                "content": [{"type": "text", "text": "Result text"}],
            }
        ]
        msg = provider.format_tool_results(results)
        assert isinstance(msg["content"][0]["content"], list)

    def test_format_multiple_tool_results(self, provider):
        results = [
            {"tool_call_id": "tc-1", "content": "Result 1"},
            {"tool_call_id": "tc-2", "content": "Result 2"},
        ]
        msg = provider.format_tool_results(results)
        assert len(msg["content"]) == 2


# ── _OpenAIProvider message conversion ──────────────────────────────────


class TestOpenAIProviderConversion:
    @pytest.fixture
    def provider(self):
        with patch("openai.AsyncOpenAI"):
            return _OpenAIProvider(api_key="test-key")

    def test_simple_user_message_passthrough(self, provider):
        messages = [{"role": "user", "content": "Hello"}]
        result = provider._convert_messages(messages)
        assert result == [{"role": "user", "content": "Hello"}]

    def test_anthropic_tool_use_to_openai(self, provider):
        messages = [
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "tc-1",
                        "name": "navigate",
                        "input": {"url": "https://example.com"},
                    }
                ],
            }
        ]
        result = provider._convert_messages(messages)
        assert result[0]["role"] == "assistant"
        assert "tool_calls" in result[0]
        tc = result[0]["tool_calls"][0]
        assert tc["id"] == "tc-1"
        assert tc["function"]["name"] == "navigate"
        parsed_args = json.loads(tc["function"]["arguments"])
        assert parsed_args["url"] == "https://example.com"

    def test_anthropic_text_block_to_openai(self, provider):
        messages = [
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "I will navigate now"}],
            }
        ]
        result = provider._convert_messages(messages)
        assert result[0]["content"] == "I will navigate now"

    def test_tool_result_to_openai_tool_message(self, provider):
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tc-1",
                        "content": "Page loaded successfully",
                    }
                ],
            }
        ]
        result = provider._convert_messages(messages)
        assert result[0]["role"] == "tool"
        assert result[0]["tool_call_id"] == "tc-1"
        assert result[0]["content"] == "Page loaded successfully"

    def test_tool_result_with_image_content_flattened(self, provider):
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tc-1",
                        "content": [
                            {"type": "text", "text": "Text result"},
                            {"type": "image", "source": {"type": "base64", "data": "abc"}},
                        ],
                    }
                ],
            }
        ]
        result = provider._convert_messages(messages)
        assert result[0]["role"] == "tool"
        assert "Text result" in result[0]["content"]
        assert "[screenshot taken]" in result[0]["content"]

    def test_mixed_text_and_tool_use_in_assistant(self, provider):
        messages = [
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "Let me navigate"},
                    {"type": "tool_use", "id": "tc-1", "name": "navigate", "input": {"url": "https://x.com"}},
                ],
            }
        ]
        result = provider._convert_messages(messages)
        assert result[0]["content"] == "Let me navigate"
        assert len(result[0]["tool_calls"]) == 1

    def test_format_assistant_message_openai_provider(self, provider):
        response = LLMResponse(
            content=[ContentBlock(type="text", text="Done")],
            stop_reason="end_turn",
        )
        msg = provider.format_assistant_message(response)
        # Stored in Anthropic format for consistency
        assert msg["role"] == "assistant"
        assert msg["content"][0]["type"] == "text"

    def test_format_tool_results_openai_provider(self, provider):
        results = [{"tool_call_id": "tc-1", "content": "Result"}]
        msg = provider.format_tool_results(results)
        assert msg["role"] == "user"
        assert msg["content"][0]["tool_use_id"] == "tc-1"


# ── _AnthropicProvider.chat (mocked client) ──────────────────────────────


class TestAnthropicProviderChat:
    def _make_provider(self):
        with patch("anthropic.AsyncAnthropic"):
            p = _AnthropicProvider(api_key="sk-test")
        return p

    def _make_api_response(self, blocks, stop_reason="end_turn"):
        resp = MagicMock()
        resp.content = blocks
        resp.stop_reason = stop_reason
        return resp

    @pytest.mark.asyncio
    async def test_text_response(self):
        p = self._make_provider()
        block = MagicMock()
        block.type = "text"
        block.text = "Hello there"
        p._client.messages.create = AsyncMock(
            return_value=self._make_api_response([block], stop_reason="end_turn")
        )
        result = await p.chat(model="claude-3-5-sonnet", system="Help", messages=[])
        assert result.stop_reason == "end_turn"
        assert len(result.content) == 1
        assert result.content[0].type == "text"
        assert result.content[0].text == "Hello there"

    @pytest.mark.asyncio
    async def test_tool_use_response(self):
        p = self._make_provider()
        block = MagicMock()
        block.type = "tool_use"
        block.id = "tc-1"
        block.name = "navigate"
        block.input = {"url": "https://example.com"}
        p._client.messages.create = AsyncMock(
            return_value=self._make_api_response([block], stop_reason="tool_use")
        )
        result = await p.chat(model="claude-3-5-sonnet", system="Help", messages=[])
        assert result.stop_reason == "tool_use"
        assert result.content[0].type == "tool_use"
        tc = result.content[0].tool_call
        assert tc.name == "navigate"
        assert tc.input == {"url": "https://example.com"}

    @pytest.mark.asyncio
    async def test_mixed_text_and_tool(self):
        p = self._make_provider()
        text_block = MagicMock()
        text_block.type = "text"
        text_block.text = "Navigating now"
        tool_block = MagicMock()
        tool_block.type = "tool_use"
        tool_block.id = "tc-1"
        tool_block.name = "navigate"
        tool_block.input = {"url": "https://x.com"}
        p._client.messages.create = AsyncMock(
            return_value=self._make_api_response([text_block, tool_block], stop_reason="tool_use")
        )
        result = await p.chat(model="claude-3-5-sonnet", system="Help", messages=[])
        assert len(result.content) == 2
        assert result.content[0].type == "text"
        assert result.content[1].type == "tool_use"

    @pytest.mark.asyncio
    async def test_tools_passed_to_api(self):
        p = self._make_provider()
        p._client.messages.create = AsyncMock(
            return_value=self._make_api_response([])
        )
        tools = [{"name": "navigate", "description": "Nav", "input_schema": {"type": "object", "properties": {}}}]
        await p.chat(model="claude-3-5-sonnet", system="Help", messages=[], tools=tools)
        kwargs = p._client.messages.create.call_args[1]
        assert "tools" in kwargs

    @pytest.mark.asyncio
    async def test_no_tools_omits_tools_kwarg(self):
        p = self._make_provider()
        p._client.messages.create = AsyncMock(
            return_value=self._make_api_response([])
        )
        await p.chat(model="claude-3-5-sonnet", system="Help", messages=[], tools=None)
        kwargs = p._client.messages.create.call_args[1]
        assert "tools" not in kwargs

    @pytest.mark.asyncio
    async def test_end_turn_stop_reason(self):
        p = self._make_provider()
        block = MagicMock()
        block.type = "text"
        block.text = "Done"
        p._client.messages.create = AsyncMock(
            return_value=self._make_api_response([block], stop_reason="max_tokens")
        )
        result = await p.chat(model="claude-3-5-sonnet", system="Help", messages=[])
        assert result.stop_reason == "end_turn"  # anything other than "tool_use" maps to "end_turn"


# ── _OpenAIProvider.chat (mocked client) ─────────────────────────────────


class TestOpenAIProviderChat:
    def _make_provider(self):
        with patch("openai.AsyncOpenAI"):
            p = _OpenAIProvider(api_key="sk-test")
        return p

    def _make_api_response(self, content=None, tool_calls=None, finish_reason="stop"):
        choice = MagicMock()
        choice.message.content = content
        choice.message.tool_calls = tool_calls
        choice.finish_reason = finish_reason
        resp = MagicMock()
        resp.choices = [choice]
        return resp

    @pytest.mark.asyncio
    async def test_text_response(self):
        p = self._make_provider()
        p._client.chat.completions.create = AsyncMock(
            return_value=self._make_api_response(content="Hi there", finish_reason="stop")
        )
        result = await p.chat(model="gpt-4o", system="Help", messages=[])
        assert result.stop_reason == "end_turn"
        assert result.content[0].type == "text"
        assert result.content[0].text == "Hi there"

    @pytest.mark.asyncio
    async def test_tool_call_response(self):
        p = self._make_provider()
        tc = MagicMock()
        tc.id = "call-1"
        tc.function.name = "navigate"
        tc.function.arguments = json.dumps({"url": "https://example.com"})
        p._client.chat.completions.create = AsyncMock(
            return_value=self._make_api_response(content=None, tool_calls=[tc], finish_reason="tool_calls")
        )
        result = await p.chat(model="gpt-4o", system="Help", messages=[])
        assert result.stop_reason == "tool_use"
        assert result.content[0].type == "tool_use"
        assert result.content[0].tool_call.name == "navigate"
        assert result.content[0].tool_call.input == {"url": "https://example.com"}

    @pytest.mark.asyncio
    async def test_system_message_prepended(self):
        p = self._make_provider()
        p._client.chat.completions.create = AsyncMock(
            return_value=self._make_api_response(content="OK")
        )
        await p.chat(model="gpt-4o", system="You are helpful", messages=[])
        kwargs = p._client.chat.completions.create.call_args[1]
        messages = kwargs["messages"]
        assert messages[0]["role"] == "system"
        assert messages[0]["content"] == "You are helpful"

    @pytest.mark.asyncio
    async def test_tools_converted_to_openai_format(self):
        p = self._make_provider()
        p._client.chat.completions.create = AsyncMock(
            return_value=self._make_api_response(content="OK")
        )
        tools = [{"name": "click", "description": "Click", "input_schema": {"type": "object", "properties": {}}}]
        await p.chat(model="gpt-4o", system="Help", messages=[], tools=tools)
        kwargs = p._client.chat.completions.create.call_args[1]
        assert kwargs["tools"][0]["type"] == "function"

    @pytest.mark.asyncio
    async def test_no_content_no_crash(self):
        p = self._make_provider()
        p._client.chat.completions.create = AsyncMock(
            return_value=self._make_api_response(content=None, tool_calls=None)
        )
        result = await p.chat(model="gpt-4o", system="Help", messages=[])
        assert result.content == []
