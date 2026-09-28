from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator

from src.agents.hh.utils import vacancy_url_key
from src.browser import BrowserPageCallback
from src.browser.human_behavior import HumanBehaviorPolicy


class HhSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    area: str | None = None
    only_remote: bool | None = None
    experience: str | None = None
    published_period: str | int | None = None
    limit: int | str | None = Field(default=None, validate_default=True)

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        return value.strip()

    @field_validator("area", "experience")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("published_period", mode="before")
    @classmethod
    def normalize_published_period(cls, value: str | int | None) -> str | int | None:
        if value is None:
            return None
        if isinstance(value, str):
            value = " ".join(value.strip().lower().split())
            return value or None
        return value

    @field_validator("limit", mode="before")
    @classmethod
    def normalize_limit(cls, value: int | str | None) -> int | None:
        if value is None:
            return 10
        if isinstance(value, str) and value.strip().lower() in {"all", "all_pages", "все"}:
            return None
        limit = int(value)
        return max(limit, 10)


class HhVacancy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    company: str | None = None
    salary: str | None = None
    location: str | None = None
    url: str
    description: str | None = None

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("company", "salary", "location", "description", mode="before")
    @classmethod
    def normalize_optional_field(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(str(value).split())
        return normalized or None

    @field_validator("url")
    @classmethod
    def normalize_url(cls, value: str) -> str:
        return vacancy_url_key(value)


class HhSearchResult(BaseModel):
    request: HhSearchRequest
    text: str
    vacancies: list[HhVacancy] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    stop_reason: str | None = None
    started_at: datetime | None = None
    _debug_run_directory: Path | None = PrivateAttr(default=None)

    @property
    def debug_run_directory(self) -> Path | None:
        """Каталог текущего debug-запуска, недоступный в публичном результате поиска."""
        return self._debug_run_directory

    def set_debug_run_directory(self, directory: Path | None) -> None:
        """Сохранить внутренний путь debug-запуска для последующих этапов HH-сценария."""
        self._debug_run_directory = directory


class HhCollectionPolicy(HumanBehaviorPolicy):
    use_ui_search: bool = True
    click_next_page: bool = True
    manual_check_enabled: bool = True
    manual_check_visible_browser: bool = True
    manual_check_timeout_ms: int = Field(default=600_000, ge=1)
    manual_check_poll_ms: int = Field(default=2_000, ge=1)
    results_bottom_timeout_ms: int = Field(default=30_000, ge=1)


class HhDebugField(BaseModel):
    value: str
    selector: str | None = None


class HhDebugRow(BaseModel):
    index: int
    card_selector: str | None = None
    title: HhDebugField
    company: HhDebugField
    salary: HhDebugField
    location: HhDebugField
    url: HhDebugField
    included: bool
    drop_reason: str | None = None
    raw_text: str


class HhDebugSnapshot(BaseModel):
    cards_found: int
    rows_before_filter: int
    rows_after_filter: int
    rows: list[HhDebugRow]


class HhWorkflow(Protocol):
    async def run(self, request: HhSearchRequest) -> str: ...


class HhBrowserRunner(Protocol):
    @property
    def hh_timeout_ms(self) -> int: ...

    async def run_with_hh_page(self, callback: BrowserPageCallback[str]) -> str: ...
