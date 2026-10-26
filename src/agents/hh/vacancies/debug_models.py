from pydantic import BaseModel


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
