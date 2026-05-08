from __future__ import annotations

import logging
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Anthropic
    anthropic_api_key: str
    anthropic_model: str = "claude-opus-4-7"

    # Voyage AI
    voyage_api_key: str
    voyage_model: str = "voyage-3"
    embedding_dim: int = 1024

    # Database
    database_url: str

    # Slack
    slack_bot_token: str
    slack_signing_secret: str
    slack_app_token: str = ""  # only needed for Socket Mode

    # Jira — all optional; if unset the agent stores tickets in the DB only
    jira_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""
    jira_project_key: str = "LOCAL"

    @property
    def jira_enabled(self) -> bool:
        return bool(self.jira_url and self.jira_email and self.jira_api_token)

    # Agent behaviour
    max_agent_iterations: int = 10  # hard ceiling — prevents infinite loops
    duplicate_similarity_threshold: float = 0.92
    max_input_length: int = 2000
    rate_limit_per_user_per_hour: int = 5

    # App
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    # Pydantic BaseSettings raises ValidationError immediately if any required
    # field is missing — this is intentional. Fail fast at startup, never at
    # request time.
    settings = Settings()
    logger.info("Configuration loaded successfully")
    return settings
