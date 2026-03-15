"""Tests for akashic.agent.auth — authentication handlers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from akashic.agent.auth import handle_auth, save_auth_state
from akashic.config import AuthMethod, ScanConfig


# ── Fixtures ──────────────────────────────────────────────────────────────


def make_config(auth_method: AuthMethod = AuthMethod.NONE, auth_state_path: str | None = None) -> ScanConfig:
    return ScanConfig(
        target_url="https://example.com",
        persona="target",
        persona_description="I'm a test user",
        auth_method=auth_method,
        auth_state_path=auth_state_path,
    )


def make_mock_page(url: str = "https://example.com") -> MagicMock:
    page = MagicMock()
    page.url = url
    return page


# ── handle_auth: NONE ────────────────────────────────────────────────────


class TestHandleAuthNone:
    @pytest.mark.asyncio
    async def test_none_returns_immediately(self):
        config = make_config(auth_method=AuthMethod.NONE)
        page = make_mock_page()
        # Should complete without blocking or error
        await handle_auth(page, config)

    @pytest.mark.asyncio
    async def test_none_does_not_call_on_prompt(self):
        config = make_config(auth_method=AuthMethod.NONE)
        page = make_mock_page()
        on_prompt = MagicMock()
        await handle_auth(page, config, on_prompt=on_prompt)
        on_prompt.assert_not_called()


# ── handle_auth: STORAGE_STATE ────────────────────────────────────────────


class TestHandleAuthStorageState:
    @pytest.mark.asyncio
    async def test_storage_state_returns_immediately(self):
        """Storage state is applied at context creation; handle_auth just logs."""
        config = make_config(
            auth_method=AuthMethod.STORAGE_STATE,
            auth_state_path="/path/to/state.json",
        )
        page = make_mock_page()
        # Should return without blocking
        await handle_auth(page, config)

    @pytest.mark.asyncio
    async def test_storage_state_does_not_call_on_prompt(self):
        config = make_config(auth_method=AuthMethod.STORAGE_STATE)
        page = make_mock_page()
        on_prompt = MagicMock()
        await handle_auth(page, config, on_prompt=on_prompt)
        on_prompt.assert_not_called()


# ── handle_auth: MANUAL ──────────────────────────────────────────────────


class TestHandleAuthManual:
    @pytest.mark.asyncio
    async def test_manual_calls_on_prompt(self):
        """on_prompt callback should be invoked for manual auth."""
        config = make_config(auth_method=AuthMethod.MANUAL)
        page = make_mock_page()
        on_prompt = MagicMock()

        # asyncio is imported locally inside _auth_manual; patch at the global level.
        mock_loop = MagicMock()
        mock_loop.run_in_executor = AsyncMock(return_value=None)
        with patch("asyncio.get_event_loop", return_value=mock_loop):
            await handle_auth(page, config, on_prompt=on_prompt)

        on_prompt.assert_called_once()

    @pytest.mark.asyncio
    async def test_manual_without_on_prompt_doesnt_crash(self):
        """If no on_prompt is provided, manual auth should still work."""
        config = make_config(auth_method=AuthMethod.MANUAL)
        page = make_mock_page()

        mock_loop = MagicMock()
        mock_loop.run_in_executor = AsyncMock(return_value=None)
        with patch("asyncio.get_event_loop", return_value=mock_loop):
            await handle_auth(page, config, on_prompt=None)
        # Just verifying no exception


# ── save_auth_state ──────────────────────────────────────────────────────


class TestSaveAuthState:
    @pytest.mark.asyncio
    async def test_calls_storage_state_with_path(self, tmp_path):
        context = MagicMock()
        context.storage_state = AsyncMock()
        dest = tmp_path / "auth" / "example-com.json"

        await save_auth_state(context, str(dest))

        context.storage_state.assert_called_once_with(path=str(dest))

    @pytest.mark.asyncio
    async def test_creates_parent_directory(self, tmp_path):
        context = MagicMock()
        context.storage_state = AsyncMock()
        dest = tmp_path / "nested" / "dir" / "state.json"

        await save_auth_state(context, str(dest))

        assert dest.parent.exists()

    @pytest.mark.asyncio
    async def test_path_is_string_to_playwright(self, tmp_path):
        """Playwright's storage_state expects a string path, not a Path object."""
        context = MagicMock()
        context.storage_state = AsyncMock()
        dest = tmp_path / "state.json"

        await save_auth_state(context, str(dest))

        call_kwargs = context.storage_state.call_args
        path_arg = call_kwargs[1]["path"] if call_kwargs[1] else call_kwargs[0][0]
        assert isinstance(path_arg, str)
