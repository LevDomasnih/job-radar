"""External wire validation; unknown upstream fields remain available in raw JSON."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Enrichment(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)
    seniority: str | None = None
    category: str | None = None
    employment_type: str | None = None
    company_type: str | None = None
    relocation: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None


class WireJob(BaseModel):
    model_config = ConfigDict(extra="allow")
    public_slug: str = Field(min_length=1)
    title: str = Field(min_length=1)
    company: str = Field(min_length=1)
    source: str | None = None
    external_id: str | None = None
    url: str | None = None
    apply_url: str | None = None
    direct_apply: bool | None = None
    location: str | None = None
    description: str | None = None
    countries: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)
    work_mode: Literal["remote", "hybrid", "onsite"] | None = None
    posted_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    closed_at: datetime | None = None
    enrichment: Enrichment | None = None


class PageMeta(BaseModel):
    model_config = ConfigDict(extra="allow")
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    ignored_params: list[str | dict[str, Any]] = Field(default_factory=list)
    ignored_values: dict[str, list[Any]] | list[Any] = Field(default_factory=list)


class SearchPage(BaseModel):
    data: list[WireJob]
    meta: PageMeta
    received_count: int | None = Field(default=None, exclude=True)
    rejected_records: list[int] = Field(default_factory=list, exclude=True)

    @property
    def source_count(self):
        return len(self.data) if self.received_count is None else self.received_count


class SearchEnvelope(BaseModel):
    """Validate source-wide guarantees independently of individual vacancies."""
    data: list[Any]
    meta: PageMeta


class Classification(BaseModel):
    role: Literal["senior", "staff", "tech_lead", "excluded", "unknown"]
    specializations: list[str]
    geography: Literal["eligible", "ineligible", "unknown"]
    opportunity: Literal["remote", "germany_hybrid", "onsite", "unknown"]
    relevance: Literal["relevant", "possibly_relevant", "irrelevant"]
    reasons: list[str]
    evidence: dict[str, Any]
    score: int
    classifier_version: str
