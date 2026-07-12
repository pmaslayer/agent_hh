from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    telegram_bot_token: SecretStr = Field(validation_alias="TELEGRAM_BOT_TOKEN")
    telegram_proxy_url: str | None = Field(default=None, validation_alias="TELEGRAM_PROXY_URL")
    database_url: str = Field(validation_alias="DATABASE_URL")

    openrouter_api_key: SecretStr = Field(
        validation_alias=AliasChoices("OPENROUTER_API_KEY", "LLM_API_KEY")
    )
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1",
        validation_alias=AliasChoices("OPENROUTER_BASE_URL", "LLM_BASE_URL"),
    )
    openrouter_model: str = Field(validation_alias=AliasChoices("OPENROUTER_MODEL", "LLM_MODEL"))

    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    sql_echo: bool = Field(default=False, validation_alias="SQL_ECHO")
    max_history_messages: int = Field(default=40, ge=2, validation_alias="MAX_HISTORY_MESSAGES")
    telegram_message_chunk_size: int = Field(
        default=3900,
        ge=1000,
        le=4096,
        validation_alias="TELEGRAM_MESSAGE_CHUNK_SIZE",
    )
    agent_temperature: float = Field(default=0.2, ge=0, le=2, validation_alias="AGENT_TEMPERATURE")
    agent_max_output_tokens: int = Field(
        default=1200,
        ge=100,
        validation_alias="AGENT_MAX_OUTPUT_TOKENS",
    )
    langfuse_enabled: bool = Field(default=True, validation_alias="LANGFUSE_ENABLED")
    langfuse_public_key: SecretStr | None = Field(
        default=None,
        validation_alias="LANGFUSE_PUBLIC_KEY",
    )
    langfuse_secret_key: SecretStr | None = Field(
        default=None,
        validation_alias="LANGFUSE_SECRET_KEY",
    )
    langfuse_base_url: str | None = Field(default=None, validation_alias="LANGFUSE_BASE_URL")

    @field_validator("openrouter_base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("telegram_proxy_url")
    @classmethod
    def normalize_optional_proxy_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("langfuse_base_url")
    @classmethod
    def normalize_optional_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().rstrip("/")
        return value or None

    @property
    def async_database_url(self) -> str:
        if self.database_url.startswith("postgresql+asyncpg://"):
            return self.database_url
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        if self.database_url.startswith("postgres://"):
            return self.database_url.replace("postgres://", "postgresql+asyncpg://", 1)
        return self.database_url

    @property
    def langfuse_is_configured(self) -> bool:
        return bool(
            self.langfuse_public_key and self.langfuse_secret_key and self.langfuse_base_url
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def load_settings() -> Settings:
    try:
        return get_settings()
    except ValidationError as exc:
        missing = [
            ".".join(str(part) for part in error["loc"])
            for error in exc.errors()
            if error.get("type") == "missing"
        ]
        details = f": {', '.join(missing)}" if missing else ""
        raise RuntimeError(f"Не хватает переменных окружения{details}.") from exc
