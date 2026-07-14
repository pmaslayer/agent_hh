from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.agents.hh.utils import vacancy_url_key
from src.browser import BrowserPageCallback


class HhSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    area: str | None = None
    only_remote: bool | None = None
    experience: str | None = None
    limit: int | None = Field(default=None, validate_default=True)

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

    @field_validator("limit", mode="before")
    @classmethod
    def normalize_limit(cls, value: int | str | None) -> int:
        if value is None:
            return 10
        limit = int(value)
        return min(max(limit, 10), 50)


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
