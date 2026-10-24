from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import (
    AliasChoices,
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HH_SEARCH_TIMEOUT_MS = 150_000


def resolve_project_path(path_value: str) -> Path:
    path = Path(path_value).expanduser()
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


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
    openrouter_fallback_model: str | None = Field(
        default="qwen3.6-35b-a3b",
        validation_alias=AliasChoices("OPENROUTER_FALLBACK_MODEL", "LLM_FALLBACK_MODEL"),
    )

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
        default=15000,
        ge=100,
        validation_alias="AGENT_MAX_OUTPUT_TOKENS",
    )
    agent_request_timeout_seconds: float = Field(
        default=200,
        ge=1,
        validation_alias="AGENT_REQUEST_TIMEOUT_SECONDS",
    )
    browser_agent_enabled: bool = Field(
        default=False,
        validation_alias="BROWSER_AGENT_ENABLED",
    )
    browser_headless: bool = Field(default=False, validation_alias="BROWSER_HEADLESS")
    browser_timeout_ms: int = Field(default=30_000, ge=1, validation_alias="BROWSER_TIMEOUT_MS")
    browser_debug_enabled: bool = Field(
        default=False,
        validation_alias="BROWSER_DEBUG_ENABLED",
    )
    browser_debug_dir: str = Field(
        default="logs/browser-debug", validation_alias="BROWSER_DEBUG_DIR"
    )
    browser_max_steps: int = Field(default=20, ge=1, le=100, validation_alias="BROWSER_MAX_STEPS")
    browser_allowed_domains: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        validation_alias="BROWSER_ALLOWED_DOMAINS",
    )
    hh_browser_profile_dir: str = Field(
        default=".browser/hh",
        validation_alias="HH_BROWSER_PROFILE_DIR",
    )
    hh_search_timeout_ms: int | None = Field(
        default=None,
        ge=1,
        validation_alias="HH_SEARCH_TIMEOUT_MS",
    )
    hh_vacancy_limit: int = Field(default=10, ge=1, validation_alias="HH_VACANCY_LIMIT")
    hh_title_llm_max_concurrency: int = Field(
        default=3, ge=1, validation_alias="HH_TITLE_LLM_MAX_CONCURRENCY"
    )
    hh_script_classification_enabled: bool = Field(
        default=True, validation_alias="HH_SCRIPT_CLASSIFICATION_ENABLED"
    )
    hh_title_llm_classification_enabled: bool = Field(
        default=True, validation_alias="HH_TITLE_LLM_CLASSIFICATION_ENABLED"
    )
    hh_description_llm_classification_enabled: bool = Field(
        default=True, validation_alias="HH_DESCRIPTION_LLM_CLASSIFICATION_ENABLED"
    )
    hh_parse_debug_enabled: bool = Field(
        default=False,
        validation_alias="HH_PARSE_DEBUG_ENABLED",
    )
    hh_parse_debug_dir: str = Field(
        default="logs/hh-debug",
        validation_alias="HH_PARSE_DEBUG_DIR",
    )
    hh_vacancy_storage_dir: str = Field(
        default="logs/reports",
        validation_alias="HH_VACANCY_STORAGE_DIR",
    )
    hh_resume_path_value: str | None = Field(
        default=None,
        validation_alias="HH_RESUME_PATH",
    )
    hh_answers_bank_path_value: str = Field(
        default="hh-answers.md",
        validation_alias="HH_ANSWERS_BANK_PATH",
    )
    hh_human_scroll_enabled: bool = Field(
        default=True,
        validation_alias="HH_HUMAN_SCROLL_ENABLED",
    )
    hh_human_delay_min_ms: int = Field(
        default=2_000,
        ge=0,
        validation_alias="HH_HUMAN_DELAY_MIN_MS",
    )
    hh_human_delay_max_ms: int = Field(
        default=5_000,
        ge=0,
        validation_alias="HH_HUMAN_DELAY_MAX_MS",
    )
    hh_use_ui_search: bool = Field(
        default=True,
        validation_alias="HH_USE_UI_SEARCH",
    )
    hh_click_next_page: bool = Field(
        default=True,
        validation_alias="HH_CLICK_NEXT_PAGE",
    )
    hh_manual_check_enabled: bool = Field(
        default=True,
        validation_alias="HH_MANUAL_CHECK_ENABLED",
    )
    hh_manual_check_timeout_ms: int = Field(
        default=600_000,
        ge=1,
        validation_alias="HH_MANUAL_CHECK_TIMEOUT_MS",
    )
    hh_manual_check_poll_ms: int = Field(
        default=2_000,
        ge=1,
        validation_alias="HH_MANUAL_CHECK_POLL_MS",
    )
    hh_results_first_scroll_delay_min_ms: int = Field(
        default=1_000,
        ge=0,
        validation_alias="HH_RESULTS_FIRST_SCROLL_DELAY_MIN_MS",
    )
    hh_results_first_scroll_delay_max_ms: int = Field(
        default=2_000,
        ge=0,
        validation_alias="HH_RESULTS_FIRST_SCROLL_DELAY_MAX_MS",
    )
    hh_results_bottom_timeout_ms: int = Field(
        default=30_000,
        ge=1,
        validation_alias="HH_RESULTS_BOTTOM_TIMEOUT_MS",
    )
    hh_mid_page_pause_chance: float = Field(
        default=0.45,
        ge=0,
        le=1,
        validation_alias="HH_MID_PAGE_PAUSE_CHANCE",
    )
    hh_mid_page_delay_min_ms: int = Field(
        default=1_000,
        ge=0,
        validation_alias="HH_MID_PAGE_DELAY_MIN_MS",
    )
    hh_mid_page_delay_max_ms: int = Field(
        default=2_000,
        ge=0,
        validation_alias="HH_MID_PAGE_DELAY_MAX_MS",
    )
    hh_page_dwell_chance: float = Field(
        default=0.35,
        ge=0,
        le=1,
        validation_alias="HH_PAGE_DWELL_CHANCE",
    )
    hh_page_dwell_delay_min_ms: int = Field(
        default=2_000,
        ge=0,
        validation_alias="HH_PAGE_DWELL_DELAY_MIN_MS",
    )
    hh_page_dwell_delay_max_ms: int = Field(
        default=4_000,
        ge=0,
        validation_alias="HH_PAGE_DWELL_DELAY_MAX_MS",
    )
    hh_vacancy_dwell_delay_min_ms: int = Field(
        default=2_000,
        ge=0,
        validation_alias="HH_VACANCY_DWELL_DELAY_MIN_MS",
    )
    hh_vacancy_dwell_delay_max_ms: int = Field(
        default=2_000,
        ge=0,
        validation_alias="HH_VACANCY_DWELL_DELAY_MAX_MS",
    )
    hh_reverse_scroll_chance: float = Field(
        default=0.18,
        ge=0,
        le=1,
        validation_alias="HH_REVERSE_SCROLL_CHANCE",
    )
    hh_scroll_step_min_px: int = Field(
        default=600,
        ge=1,
        validation_alias="HH_SCROLL_STEP_MIN_PX",
    )
    hh_scroll_step_max_px: int = Field(
        default=1_000,
        ge=1,
        validation_alias="HH_SCROLL_STEP_MAX_PX",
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

    @field_validator("browser_allowed_domains", mode="before")
    @classmethod
    def parse_browser_allowed_domains(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip().lower() for part in value.split(",") if part.strip()]
        return value

    @field_validator("hh_human_delay_max_ms")
    @classmethod
    def validate_hh_human_delay_range(cls, value: int, info: ValidationInfo) -> int:
        delay_min = getattr(info, "data", {}).get("hh_human_delay_min_ms", 0)
        if value < delay_min:
            raise ValueError(
                "HH_HUMAN_DELAY_MAX_MS must be greater than or equal to HH_HUMAN_DELAY_MIN_MS"
            )
        return value

    @field_validator("hh_results_first_scroll_delay_max_ms")
    @classmethod
    def validate_hh_results_first_scroll_delay_range(cls, value: int, info: ValidationInfo) -> int:
        delay_min = getattr(info, "data", {}).get("hh_results_first_scroll_delay_min_ms", 0)
        if value < delay_min:
            raise ValueError(
                "HH_RESULTS_FIRST_SCROLL_DELAY_MAX_MS must be greater than or equal to "
                "HH_RESULTS_FIRST_SCROLL_DELAY_MIN_MS"
            )
        return value

    @field_validator("hh_mid_page_delay_max_ms")
    @classmethod
    def validate_hh_mid_page_delay_range(cls, value: int, info: ValidationInfo) -> int:
        delay_min = getattr(info, "data", {}).get("hh_mid_page_delay_min_ms", 0)
        if value < delay_min:
            raise ValueError(
                "HH_MID_PAGE_DELAY_MAX_MS must be greater than or equal to HH_MID_PAGE_DELAY_MIN_MS"
            )
        return value

    @field_validator("hh_page_dwell_delay_max_ms")
    @classmethod
    def validate_hh_page_dwell_delay_range(cls, value: int, info: ValidationInfo) -> int:
        delay_min = getattr(info, "data", {}).get("hh_page_dwell_delay_min_ms", 0)
        if value < delay_min:
            raise ValueError(
                "HH_PAGE_DWELL_DELAY_MAX_MS must be greater than or equal to "
                "HH_PAGE_DWELL_DELAY_MIN_MS"
            )
        return value

    @field_validator("hh_vacancy_dwell_delay_max_ms")
    @classmethod
    def validate_hh_vacancy_dwell_delay_range(cls, value: int, info: ValidationInfo) -> int:
        delay_min = getattr(info, "data", {}).get("hh_vacancy_dwell_delay_min_ms", 0)
        if value < delay_min:
            raise ValueError(
                "HH_VACANCY_DWELL_DELAY_MAX_MS must be greater than or equal to "
                "HH_VACANCY_DWELL_DELAY_MIN_MS"
            )
        return value

    @field_validator("hh_scroll_step_max_px")
    @classmethod
    def validate_hh_scroll_step_range(cls, value: int, info: ValidationInfo) -> int:
        step_min = getattr(info, "data", {}).get("hh_scroll_step_min_px", 1)
        if value < step_min:
            raise ValueError(
                "HH_SCROLL_STEP_MAX_PX must be greater than or equal to HH_SCROLL_STEP_MIN_PX"
            )
        return value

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
    def hh_browser_profile_path(self) -> Path:
        return resolve_project_path(self.hh_browser_profile_dir)

    @property
    def browser_debug_path(self) -> Path:
        return resolve_project_path(self.browser_debug_dir)

    @property
    def hh_parse_debug_path(self) -> Path:
        return resolve_project_path(self.hh_parse_debug_dir)

    @property
    def hh_vacancy_storage_path(self) -> Path:
        return resolve_project_path(self.hh_vacancy_storage_dir)

    @property
    def hh_resume_path(self) -> Path | None:
        if self.hh_resume_path_value is None:
            return None
        value = self.hh_resume_path_value.strip()
        if not value:
            return None
        return resolve_project_path(value)

    @property
    def hh_answers_bank_path(self) -> Path:
        return resolve_project_path(self.hh_answers_bank_path_value)

    @property
    def effective_hh_search_timeout_ms(self) -> int:
        return self.hh_search_timeout_ms or max(
            self.browser_timeout_ms,
            DEFAULT_HH_SEARCH_TIMEOUT_MS,
        )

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
        raise RuntimeError(
            f"РќРµ С…РІР°С‚Р°РµС‚ РїРµСЂРµРјРµРЅРЅС‹С… РѕРєСЂСѓР¶РµРЅРёСЏ{details}."
        ) from exc
