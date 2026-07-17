from __future__ import annotations

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.agents.hh.utils import vacancy_url_key
from src.browser import BrowserPageCallback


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

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("company", "salary", "location", mode="before")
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


class HhCollectionPolicy(BaseModel):
    human_scroll_enabled: bool = True
    use_ui_search: bool = True
    click_next_page: bool = True
    manual_check_enabled: bool = True
    manual_check_visible_browser: bool = True
    manual_check_timeout_ms: int = Field(default=600_000, ge=1)
    manual_check_poll_ms: int = Field(default=2_000, ge=1)
    delay_min_ms: int = Field(default=2_000, ge=0)
    delay_max_ms: int = Field(default=5_000, ge=0)
    results_first_scroll_delay_min_ms: int = Field(default=3_500, ge=0)
    results_first_scroll_delay_max_ms: int = Field(default=8_000, ge=0)
    mid_page_pause_chance: float = Field(default=0.45, ge=0, le=1)
    mid_page_delay_min_ms: int = Field(default=3_000, ge=0)
    mid_page_delay_max_ms: int = Field(default=7_000, ge=0)
    page_dwell_chance: float = Field(default=0.35, ge=0, le=1)
    page_dwell_delay_min_ms: int = Field(default=8_000, ge=0)
    page_dwell_delay_max_ms: int = Field(default=18_000, ge=0)
    reverse_scroll_chance: float = Field(default=0.18, ge=0, le=1)
    scroll_step_min_px: int = Field(default=450, ge=1)
    scroll_step_max_px: int = Field(default=900, ge=1)

    @model_validator(mode="after")
    def validate_ranges(self) -> HhCollectionPolicy:
        if self.delay_max_ms < self.delay_min_ms:
            raise ValueError("delay_max_ms must be greater than or equal to delay_min_ms")
        if self.results_first_scroll_delay_max_ms < self.results_first_scroll_delay_min_ms:
            raise ValueError(
                "results_first_scroll_delay_max_ms must be greater than or equal to "
                "results_first_scroll_delay_min_ms"
            )
        if self.mid_page_delay_max_ms < self.mid_page_delay_min_ms:
            raise ValueError(
                "mid_page_delay_max_ms must be greater than or equal to mid_page_delay_min_ms"
            )
        if self.page_dwell_delay_max_ms < self.page_dwell_delay_min_ms:
            raise ValueError(
                "page_dwell_delay_max_ms must be greater than or equal to page_dwell_delay_min_ms"
            )
        if self.scroll_step_max_px < self.scroll_step_min_px:
            raise ValueError(
                "scroll_step_max_px must be greater than or equal to scroll_step_min_px"
            )
        return self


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
