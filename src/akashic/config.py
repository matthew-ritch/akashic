from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class AuthMethod(str, Enum):
    NONE = "none"
    FORM = "form"
    COOKIE = "cookie"
    LOCAL_STORAGE = "local_storage"
    MANUAL = "manual"


BUILTIN_PERSONAS = {
    "target": (
        "I'm the intended user of this product. I know this domain "
        "but I'm seeing this app for the first time."
    ),
    "power": (
        "I'm a power user. I want efficiency, shortcuts, and depth. "
        "I'll look for advanced features and shortcuts."
    ),
    "noob": (
        "I have no context. I don't know this domain. "
        "I just landed on this app and I'm trying to figure out what it does."
    ),
}


@dataclass
class ScanConfig:
    """All configuration for a single scan run."""

    target_url: str
    persona: str
    persona_description: str
    auth_method: AuthMethod = AuthMethod.NONE
    login_url: str | None = None
    username: str | None = None
    password: str | None = None
    session_cookie_name: str | None = None
    session_cookie_value: str | None = None
    # Optional override for the cookie domain (e.g. ".loom.com").
    # When None, auth._auth_cookie derives a dot-prefixed root domain automatically.
    session_cookie_domain: str | None = None
    # localStorage-based JWT auth (AKASHIC_AUTH_METHOD=local_storage)
    local_storage_key: str | None = None
    local_storage_value: str | None = None
    llm_api_key: str = ""
    llm_model: str = "claude-sonnet-4.6-20250514"
    llm_base_url: str | None = None
    output_dir: str = "/data/scans" if os.path.isdir("/data") else "scans"
    report_port: int = 4040
    max_exploration_steps: int = 40
    verbose: bool = False
    debug: bool = False
    extra_instruction: str | None = None
    fake_ui_for_media_stream: bool = True
    fake_device_for_media_stream: bool = True
    headless: bool = True

    @classmethod
    def from_env_and_args(
        cls,
        target_url: str,
        persona: str,
        output_dir: str | None = None,
        report_port: int = 4040,
        verbose: bool = False,
        debug: bool = False,
        extra_instruction: str | None = None,
        fake_ui_for_media_stream: bool = True,
        fake_device_for_media_stream: bool = True,
        headless: bool = True,
    ) -> ScanConfig:
        """Build config from CLI args + environment variables."""
        # Resolve persona
        persona_description = BUILTIN_PERSONAS.get(
            persona.lower(), persona
        )
        persona_name = persona.lower() if persona.lower() in BUILTIN_PERSONAS else persona

        # Auth from env
        auth_method = AuthMethod(
            os.environ.get("AKASHIC_AUTH_METHOD", "none").lower()
        )
        login_url = os.environ.get("AKASHIC_LOGIN_URL")
        username = os.environ.get("AKASHIC_TARGET_USERNAME")
        password = os.environ.get("AKASHIC_TARGET_PASSWORD")

        # If creds are present but no explicit method, use form
        if auth_method == AuthMethod.NONE and username and password:
            auth_method = AuthMethod.FORM
        # If localStorage key+value are present but no explicit method, use local_storage
        if auth_method == AuthMethod.NONE and os.environ.get("AKASHIC_LOCAL_STORAGE_KEY") and os.environ.get("AKASHIC_LOCAL_STORAGE_VALUE"):
            auth_method = AuthMethod.LOCAL_STORAGE

        # Manual auth requires a visible browser
        headless_resolved = headless
        if auth_method == AuthMethod.MANUAL:
            headless_resolved = False

        return cls(
            target_url=target_url,
            persona=persona_name,
            persona_description=persona_description,
            auth_method=auth_method,
            login_url=login_url,
            username=username,
            password=password,
            session_cookie_name=os.environ.get("AKASHIC_SESSION_COOKIE_NAME"),
            session_cookie_value=os.environ.get("AKASHIC_SESSION_COOKIE_VALUE"),
            session_cookie_domain=os.environ.get("AKASHIC_SESSION_COOKIE_DOMAIN"),
            local_storage_key=os.environ.get("AKASHIC_LOCAL_STORAGE_KEY"),
            local_storage_value=os.environ.get("AKASHIC_LOCAL_STORAGE_VALUE"),
            llm_api_key=os.environ.get("AKASHIC_LLM_API_KEY", ""),
            llm_model=os.environ.get(
                "AKASHIC_LLM_MODEL", "claude-sonnet-4-20250514"
            ),
            llm_base_url=os.environ.get("AKASHIC_LLM_BASE_URL"),
            output_dir=output_dir or os.environ.get(
                "AKASHIC_OUTPUT_DIR",
                "/data/scans" if os.path.isdir("/data") else "scans",
            ),
            report_port=report_port,
            verbose=verbose,
            debug=debug,
            extra_instruction=extra_instruction,
            fake_ui_for_media_stream=fake_ui_for_media_stream,
            fake_device_for_media_stream=fake_device_for_media_stream,
            headless=headless_resolved,
        )
