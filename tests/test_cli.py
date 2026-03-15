"""Tests for akashic.cli — URL validation, hostname sanitization, and helpers."""

from __future__ import annotations

import pytest
import typer

from akashic.cli import _sanitize_hostname, _validate_url, _default_scans_dir


# ── _sanitize_hostname ────────────────────────────────────────────────────


class TestSanitizeHostname:
    def test_simple_domain(self):
        assert _sanitize_hostname("https://example.com") == "example-com"

    def test_www_prefix(self):
        assert _sanitize_hostname("https://www.example.com") == "www-example-com"

    def test_subdomain(self):
        assert _sanitize_hostname("https://app.staging.example.com") == "app-staging-example-com"

    def test_with_path(self):
        assert _sanitize_hostname("https://example.com/foo/bar") == "example-com"

    def test_with_port(self):
        assert _sanitize_hostname("http://localhost:3000") == "localhost"

    def test_with_query(self):
        assert _sanitize_hostname("https://example.com?q=1") == "example-com"

    def test_dots_replaced_with_dashes(self):
        hostname = _sanitize_hostname("https://a.b.c.d.com")
        assert "." not in hostname
        assert hostname == "a-b-c-d-com"


# ── _validate_url ─────────────────────────────────────────────────────────


class TestValidateUrl:
    def test_https_url_valid(self):
        result = _validate_url("https://example.com")
        assert result == "https://example.com"

    def test_http_url_valid(self):
        result = _validate_url("http://localhost:3000")
        assert result == "http://localhost:3000"

    def test_returns_url_unchanged(self):
        url = "https://example.com/path?q=1#anchor"
        assert _validate_url(url) == url

    def test_ftp_scheme_raises(self):
        with pytest.raises(typer.BadParameter) as exc_info:
            _validate_url("ftp://example.com")
        assert "http or https" in str(exc_info.value)

    def test_no_scheme_raises(self):
        with pytest.raises(typer.BadParameter):
            _validate_url("example.com")

    def test_file_scheme_raises(self):
        with pytest.raises(typer.BadParameter):
            _validate_url("file:///etc/passwd")

    def test_javascript_scheme_raises(self):
        with pytest.raises(typer.BadParameter):
            _validate_url("javascript:alert(1)")

    def test_no_hostname_raises(self):
        with pytest.raises(typer.BadParameter) as exc_info:
            _validate_url("https://")
        assert "hostname" in str(exc_info.value)

    def test_error_message_includes_scheme(self):
        with pytest.raises(typer.BadParameter) as exc_info:
            _validate_url("sftp://example.com")
        assert "sftp" in str(exc_info.value)


# ── _default_scans_dir ────────────────────────────────────────────────────


class TestDefaultScansDir:
    def test_returns_string(self):
        result = _default_scans_dir()
        assert isinstance(result, str)

    def test_returns_scans_locally(self, tmp_path, monkeypatch):
        # Ensure /scans doesn't exist by patching Path.is_dir
        from pathlib import Path
        monkeypatch.setattr(Path, "is_dir", lambda self: False)
        result = _default_scans_dir()
        assert result == "scans"
