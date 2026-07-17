"""Typed settings loaded from environment variables / a local .env file.

Import `get_settings()` wherever configuration is needed. This module does
NOT raise on import if variables are missing — many code paths (unit tests,
dry-run report generation against fixtures) never touch DataHub, the LLM, or
GitHub, and should not be forced to have credentials just to import this
module. Individual client constructors raise `MissingConfigError` themselves
if a required value is actually used and absent.
"""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from pydantic import BaseModel


class MissingConfigError(RuntimeError):
    """Raised when a setting is required by the calling code but not configured."""


class Settings(BaseModel):
    datahub_gms_url: str | None = None
    datahub_token: str | None = None
    anthropic_api_key: str | None = None
    github_token: str | None = None
    github_repository: str | None = None

    def require(self, field_name: str) -> str:
        """Return the named field's value, raising a clear error if unset.

        Used by client code (DataHubClient, github_client, classify) at the
        point a credential is actually needed, rather than at import time.
        """
        value = getattr(self, field_name, None)
        if not value:
            raise MissingConfigError(
                f"Required setting '{field_name}' is not set. "
                f"Set it via environment variable {field_name.upper()} or in a .env file "
                f"(see .env.example)."
            )
        return value


@lru_cache
def get_settings() -> Settings:
    """Load settings once per process from the environment (and .env, if present)."""
    load_dotenv(override=False)
    return Settings(
        datahub_gms_url=os.environ.get("DATAHUB_GMS_URL"),
        datahub_token=os.environ.get("DATAHUB_TOKEN"),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY"),
        github_token=os.environ.get("GITHUB_TOKEN"),
        github_repository=os.environ.get("GITHUB_REPOSITORY"),
    )
