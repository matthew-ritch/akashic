from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


# Default directory for persisted auth state files.
AUTH_STATE_DIR = Path.home() / ".akashic" / "auth"


def auth_state_path_for_url(url: str) -> Path:
    """Return the auth state file path for a given URL's domain."""
    from urllib.parse import urlparse
    host = urlparse(url).hostname or "unknown"
    slug = host.replace(".", "-")
    return AUTH_STATE_DIR / f"{slug}.json"


class AuthMethod(str, Enum):
    NONE = "none"
    MANUAL = "manual"
    STORAGE_STATE = "storage_state"


DEFAULT_PERSONA = "target"
DEFAULT_PERSONA_DESCRIPTION = (
    "I'm the intended user of this product. I know this domain "
    "but I'm seeing this app for the first time."
)


@dataclass
class ScanConfig:
    """All configuration for a single scan run."""

    target_url: str
    persona: str
    persona_description: str
    auth_method: AuthMethod = AuthMethod.NONE
    auth_state_path: str | None = None
    llm_api_key: str = ""
    llm_model: str = "claude-sonnet-4.6-20250514"
    llm_base_url: str | None = None
    output_dir: str = "/data/scans" if os.path.isdir("/data") else "scans"
    report_port: int = 4040
    max_exploration_steps: int = 30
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
        persona_name = DEFAULT_PERSONA
        persona_description = DEFAULT_PERSONA_DESCRIPTION

        # Auth from env
        auth_method = AuthMethod(
            os.environ.get("AKASHIC_AUTH_METHOD", "none").lower()
        )

        # Auto-detect saved auth state if no explicit auth method was set
        auth_state_file = os.environ.get("AKASHIC_AUTH_STATE_FILE")
        if not auth_state_file and auth_method == AuthMethod.NONE:
            auto_path = auth_state_path_for_url(target_url)
            if auto_path.exists():
                auth_method = AuthMethod.STORAGE_STATE
                auth_state_file = str(auto_path)

        # Manual auth requires a visible browser
        headless_resolved = headless
        if auth_method == AuthMethod.MANUAL:
            headless_resolved = False

        return cls(
            target_url=target_url,
            persona=persona_name,
            persona_description=persona_description,
            auth_method=auth_method,
            auth_state_path=auth_state_file,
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
