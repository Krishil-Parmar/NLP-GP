"""Settings for the standalone Jeff demo, read from the environment (or ``.env``).

Velm's ``Settings`` carries JWKS, SQS, Consent Manager, CloudFront and market
data config. None of that exists here: one local Postgres, one Bedrock client,
one demo user.
"""

from __future__ import annotations

import uuid

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# The one user the demo serves. Fixed so a re-seed keeps the same id and the
# web client never needs to know it (the server binds it to every request).
DEMO_USER_ID = uuid.UUID("5a3e0000-0000-4000-8000-000000000001")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(
        default="postgresql+asyncpg://postgres:jeffdemo@localhost:5436/jeff",
        description="Async SQLAlchemy URL. The default matches docker-compose.yml.",
    )

    # --- Jeff on Bedrock (ADR 018 / ADR 021) -------------------------------
    jeff_model_id: str | None = Field(
        default="au.anthropic.claude-sonnet-4-6",
        description=(
            "Bedrock model or inference-profile id. Empty → Jeff answers with "
            "the 'sleeping' message instead of calling Bedrock."
        ),
    )
    aws_region: str = "ap-southeast-2"
    aws_profile: str | None = Field(
        default=None,
        description="Named AWS profile for Bedrock. Unset → the default credential chain.",
    )

    # --- HTTP ----------------------------------------------------------------
    host: str = "127.0.0.1"
    port: int = 8000
    debug: bool = False

    demo_user_id: uuid.UUID = DEMO_USER_ID

    @property
    def db_role(self) -> str | None:
        """Velm runs Jeff as ``jeff_ro`` (ADR 021 §3). The demo database has no
        per-service roles, so sessions run as the connecting user."""
        return None
