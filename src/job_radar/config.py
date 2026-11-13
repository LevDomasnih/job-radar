from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator


class Search(BaseModel):
    id: str = Field(pattern=r"^S\d{2}$")
    name: str
    geography: Literal["germany", "eu_remote"]
    seniority: Literal["senior", "staff", "lead"]
    category: list[str]
    queries: list[str] = Field(min_length=1)
    max_records: int | None = Field(default=None, ge=1, le=10000)

    @model_validator(mode="after")
    def valid_queries(self):
        for query in self.queries:
            if len(query.split(" OR ")) > 5:
                raise ValueError("freehire allows at most five OR alternatives")
        return self


class SearchConfig(BaseModel):
    open_within_days: int = Field(default=60, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    max_records_per_search: int = Field(default=30, ge=1, le=10000)
    request_interval_seconds: float = Field(default=1.1, ge=0)
    searches: list[Search]

    @model_validator(mode="after")
    def unique_ids(self):
        if len({s.id for s in self.searches}) != len(self.searches):
            raise ValueError("duplicate search IDs")
        return self


class Profile(BaseModel):
    country: str = "DE"
    target_base_min: int = 120000
    currency: str = "EUR"
    preferred_employment: str = "full_time"
    # Hybrid is kept separately and never enters the relevant remote pool.
    collect_germany_hybrid: bool = True


def load_searches(path: str | Path) -> SearchConfig:
    return SearchConfig.model_validate(yaml.safe_load(Path(path).read_text()))


def load_profile(path: str | Path) -> Profile:
    return Profile.model_validate(yaml.safe_load(Path(path).read_text()))


def build_params(search: Search, config: SearchConfig, query: str, country: str = "DE") -> dict[str, str | int]:
    if hasattr(search,'search'):
        from job_radar.platform.discovery import params
        return params(search.search,config)
    params = {
        "q": query, "q_fields": "title", "description_format": "html",
        "seniority": search.seniority, "seniority_include_unspecified": "true",
        "category": ",".join(search.category),
        "open_within_days": config.open_within_days,
        "sort": "created_at", "order": "desc",
    }
    if search.geography == "germany":
        params["countries"] = country
    else:
        params.update(regions="eu", work_mode="remote")
    return params
