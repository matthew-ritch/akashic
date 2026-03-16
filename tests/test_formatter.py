"""Tests for akashic.spec.formatter — spec adaptation from unstructured text."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from akashic.models import ImplicitSpec
from akashic.spec.formatter import format_spec


def _make_llm_response(text: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    return response


class TestFormatSpec:
    @pytest.mark.asyncio
    async def test_basic_success(self, minimal_spec):
        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(
            return_value=_make_llm_response(minimal_spec.model_dump_json())
        )

        with patch("akashic.spec.formatter.create_llm_client", return_value=mock_llm):
            spec = await format_spec(
                spec_text="Our product helps developers find docs fast.",
                api_key="test-key",
                model="claude-sonnet-4-20250514",
            )

        assert isinstance(spec, ImplicitSpec)
        assert spec.product_identity.jtbd == minimal_spec.product_identity.jtbd

    @pytest.mark.asyncio
    async def test_source_text_in_user_message(self, minimal_spec):
        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(
            return_value=_make_llm_response(minimal_spec.model_dump_json())
        )

        source_text = "We are building a CLI tool for product alignment."

        with patch("akashic.spec.formatter.create_llm_client", return_value=mock_llm):
            await format_spec(
                spec_text=source_text,
                api_key="test-key",
                model="claude-sonnet-4-20250514",
            )

        call_kwargs = mock_llm.chat.call_args[1]
        # Source text should appear in the user message
        messages = call_kwargs["messages"]
        user_content = messages[0]["content"]
        assert source_text in user_content

    @pytest.mark.asyncio
    async def test_system_prompt_is_formatter(self, minimal_spec):
        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(
            return_value=_make_llm_response(minimal_spec.model_dump_json())
        )

        with patch("akashic.spec.formatter.create_llm_client", return_value=mock_llm):
            await format_spec(
                spec_text="Some spec text",
                api_key="test-key",
                model="claude-sonnet-4-20250514",
            )

        call_kwargs = mock_llm.chat.call_args[1]
        assert "reshape" in call_kwargs["system"].lower() or "intended spec" in call_kwargs["system"].lower()

    @pytest.mark.asyncio
    async def test_retry_on_invalid_json(self, minimal_spec):
        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(side_effect=[
            _make_llm_response("This is not JSON"),
            _make_llm_response(minimal_spec.model_dump_json()),
        ])

        with patch("akashic.spec.formatter.create_llm_client", return_value=mock_llm):
            spec = await format_spec(
                spec_text="Some spec",
                api_key="test-key",
                model="claude-sonnet-4-20250514",
            )

        assert mock_llm.chat.call_count == 2
        assert spec.product_identity.jtbd == minimal_spec.product_identity.jtbd

    @pytest.mark.asyncio
    async def test_raises_if_both_attempts_fail(self):
        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(side_effect=[
            _make_llm_response("not json"),
            _make_llm_response("also not json"),
        ])

        with patch("akashic.spec.formatter.create_llm_client", return_value=mock_llm):
            with pytest.raises(ValueError, match="Could not parse JSON"):
                await format_spec(
                    spec_text="Some spec",
                    api_key="test-key",
                    model="claude-sonnet-4-20250514",
                )

    @pytest.mark.asyncio
    async def test_normalization_applied(self):
        """Formatter should apply the same normalization as synthesizer."""
        # Return flat-layout JSON (keys at top level instead of nested)
        flat_json = '{"jtbd": "Find docs", "description": "A search tool", "role": "Dev", "tech_level": "Technical", "value_prop": "Search fast", "primary_emotion": "Confident", "feels_like": "Fast", "does_not_feel_like": "Slow", "first_minute": "See search", "time_to_value": "First result", "sources": [{"detail": "test"}]}'

        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(return_value=_make_llm_response(flat_json))

        with patch("akashic.spec.formatter.create_llm_client", return_value=mock_llm):
            spec = await format_spec(
                spec_text="Some spec",
                api_key="test-key",
                model="claude-sonnet-4-20250514",
            )

        # Flat keys should have been re-nested
        assert spec.product_identity.jtbd == "Find docs"
        assert spec.target_user.role == "Dev"
        assert spec.emotional_register.primary_emotion == "Confident"

    @pytest.mark.asyncio
    async def test_base_url_passed_to_llm(self, minimal_spec):
        mock_llm = MagicMock()
        mock_llm.chat = AsyncMock(
            return_value=_make_llm_response(minimal_spec.model_dump_json())
        )

        with patch("akashic.spec.formatter.create_llm_client", return_value=mock_llm) as mock_create:
            await format_spec(
                spec_text="Some spec",
                api_key="test-key",
                model="claude-sonnet-4-20250514",
                base_url="http://localhost:8080",
            )

        mock_create.assert_called_once_with(
            api_key="test-key",
            model="claude-sonnet-4-20250514",
            base_url="http://localhost:8080",
        )
