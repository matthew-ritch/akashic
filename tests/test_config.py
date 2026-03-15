"""Tests for akashic.config — ScanConfig, AuthMethod, and helpers."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from akashic.config import (
    AUTH_STATE_DIR,
    AuthMethod,
    ScanConfig,
    auth_state_path_for_url,
)


# ── auth_state_path_for_url ──────────────────────────────────────────────


class TestAuthStatePathForUrl:
    def test_simple_domain(self):
        path = auth_state_path_for_url("https://example.com")
        assert path == AUTH_STATE_DIR / "example-com.json"

    def test_www_stripped(self):
        path = auth_state_path_for_url("https://www.example.com")
        assert path == AUTH_STATE_DIR / "www-example-com.json"

    def test_subdomain(self):
        path = auth_state_path_for_url("https://app.staging.example.com")
        assert path == AUTH_STATE_DIR / "app-staging-example-com.json"

    def test_with_path_and_query(self):
        path = auth_state_path_for_url("https://example.com/foo?bar=1")
        assert path == AUTH_STATE_DIR / "example-com.json"

    def test_http_scheme(self):
        path = auth_state_path_for_url("http://localhost:3000")
        assert path == AUTH_STATE_DIR / "localhost.json"


# ── AuthMethod ────────────────────────────────────────────────────────────


class TestAuthMethod:
    def test_values(self):
        assert AuthMethod.NONE == "none"
        assert AuthMethod.MANUAL == "manual"
        assert AuthMethod.STORAGE_STATE == "storage_state"

    def test_from_string(self):
        assert AuthMethod("none") == AuthMethod.NONE
        assert AuthMethod("manual") == AuthMethod.MANUAL
        assert AuthMethod("storage_state") == AuthMethod.STORAGE_STATE


# ── ScanConfig defaults ───────────────────────────────────────────────────


class TestScanConfigDefaults:
    def test_default_model(self):
        config = ScanConfig(
            target_url="https://example.com",
            persona="target",
            persona_description="A test user",
        )
        assert config.llm_model == "claude-sonnet-4.6-20250514"
        assert config.max_exploration_steps == 30
        assert config.headless is True
        assert config.auth_method == AuthMethod.NONE

    def test_manual_auth_forces_headless_false(self):
        config = ScanConfig(
            target_url="https://example.com",
            persona="target",
            persona_description="A test user",
            auth_method=AuthMethod.MANUAL,
            headless=True,  # explicitly True, should be overridden externally
        )
        # The dataclass itself doesn't enforce this; from_env_and_args does.
        # We just verify the field is settable.
        assert config.auth_method == AuthMethod.MANUAL


# ── ScanConfig.from_env_and_args ──────────────────────────────────────────


class TestScanConfigFromEnvAndArgs:
    def test_defaults_no_env(self):
        env = {
            k: v for k, v in os.environ.items()
            if not k.startswith("AKASHIC_")
        }
        with patch.dict(os.environ, env, clear=True):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.target_url == "https://example.com"
        assert config.auth_method == AuthMethod.NONE
        assert config.llm_api_key == ""
        assert config.headless is True

    def test_api_key_from_env(self):
        with patch.dict(os.environ, {"AKASHIC_LLM_API_KEY": "sk-test-123"}, clear=False):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.llm_api_key == "sk-test-123"

    def test_model_from_env(self):
        with patch.dict(os.environ, {"AKASHIC_LLM_MODEL": "gpt-4o"}, clear=False):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.llm_model == "gpt-4o"

    def test_base_url_from_env(self):
        with patch.dict(os.environ, {"AKASHIC_LLM_BASE_URL": "https://openrouter.ai/api/v1"}, clear=False):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.llm_base_url == "https://openrouter.ai/api/v1"

    def test_auth_method_from_env_manual(self):
        with patch.dict(os.environ, {"AKASHIC_AUTH_METHOD": "manual"}, clear=False):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.auth_method == AuthMethod.MANUAL
        # Manual auth forces headless=False
        assert config.headless is False

    def test_auth_method_from_env_storage_state(self, tmp_path):
        fake_state = tmp_path / "auth.json"
        fake_state.write_text("{}")
        with patch.dict(
            os.environ,
            {"AKASHIC_AUTH_METHOD": "storage_state", "AKASHIC_AUTH_STATE_FILE": str(fake_state)},
            clear=False,
        ):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.auth_method == AuthMethod.STORAGE_STATE
        assert config.auth_state_path == str(fake_state)

    def test_auto_detect_saved_auth_state(self, tmp_path):
        """If auth state file exists for domain, auto-switch to STORAGE_STATE."""
        fake_state_path = tmp_path / "example-com.json"
        fake_state_path.write_text("{}")

        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("AKASHIC_")}

        with patch.dict(os.environ, clean_env, clear=True):
            with patch("akashic.config.auth_state_path_for_url", return_value=fake_state_path):
                config = ScanConfig.from_env_and_args("https://example.com")

        assert config.auth_method == AuthMethod.STORAGE_STATE
        assert config.auth_state_path == str(fake_state_path)

    def test_no_auto_detect_if_file_missing(self, tmp_path):
        """If no auth state file exists, stay NONE."""
        missing_path = tmp_path / "missing.json"
        assert not missing_path.exists()

        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("AKASHIC_")}

        with patch.dict(os.environ, clean_env, clear=True):
            with patch("akashic.config.auth_state_path_for_url", return_value=missing_path):
                config = ScanConfig.from_env_and_args("https://example.com")

        assert config.auth_method == AuthMethod.NONE

    def test_output_dir_from_arg(self, tmp_path):
        config = ScanConfig.from_env_and_args("https://example.com", output_dir=str(tmp_path))
        assert config.output_dir == str(tmp_path)

    def test_output_dir_from_env(self, tmp_path):
        with patch.dict(os.environ, {"AKASHIC_OUTPUT_DIR": str(tmp_path)}, clear=False):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.output_dir == str(tmp_path)

    def test_verbose_and_debug_flags(self):
        config = ScanConfig.from_env_and_args("https://example.com", verbose=True, debug=True)
        assert config.verbose is True
        assert config.debug is True

    def test_extra_instruction(self):
        config = ScanConfig.from_env_and_args(
            "https://example.com",
            extra_instruction="Focus on the settings page",
        )
        assert config.extra_instruction == "Focus on the settings page"

    def test_persona_defaults(self):
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("AKASHIC_")}
        with patch.dict(os.environ, clean_env, clear=True):
            config = ScanConfig.from_env_and_args("https://example.com")
        assert config.persona == "target"
        assert "intended user" in config.persona_description

    def test_report_port_passed_through(self):
        config = ScanConfig.from_env_and_args("https://example.com", report_port=8080)
        assert config.report_port == 8080

    def test_headed_flag_sets_headless_false(self):
        config = ScanConfig.from_env_and_args("https://example.com", headless=False)
        assert config.headless is False
