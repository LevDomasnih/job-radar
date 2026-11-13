import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from job_radar.platform.providers import OPENROUTER_MODELS, OPENROUTER_JEV_MODELS

RETIRED_RESEARCH_SETTINGS = frozenset({
    'company_research_enabled', 'company_research_model', 'company_research_sources',
    'company_research_limit', 'company_research_budget', 'company_monthly_budget',
    'company_refresh_days',
})
COMPANY_RATING_IDS = frozenset({'company_engineering', 'company_career', 'company_compensation', 'company_prestige'})


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["requirement", "rating", "label"]
    instructions: str = Field(min_length=10, max_length=2000)
    enabled: bool = True
    weight: float = Field(default=1, ge=0, le=100)
    options: list[str] = Field(default_factory=list, max_length=15)
    low: str = Field(default="Evidence of poor fit", max_length=500)
    middle: str = Field(default="Evidence of adequate fit", max_length=500)
    high: str = Field(default="Evidence of excellent fit", max_length=500)

    @model_validator(mode="after")
    def label_options(self):
        if self.kind == "label" and (not self.options or len(set(self.options)) != len(self.options)):
            raise ValueError("Labels need distinct options")
        if any(len(x) > 80 or not x.strip() or x == "unknown" for x in self.options):
            raise ValueError("Invalid label option")
        return self


def default_criteria() -> list[Criterion]:
    items = [
        dict(id="location", name="Hiring eligibility", kind="requirement", instructions="The role permits employment from the candidate's country without relocation. Generic remote or Europe metadata alone is insufficient. Mandatory office attendance must fit the candidate's stated preferences."),
        dict(id="engineering_role", name="Engineering scope and level", kind="requirement", instructions="A Senior, Staff or hands-on Tech Lead software engineering role. Exclude explicit Principal, Distinguished, people management, mainly consulting or customer advisory work, and physical IT operations without software engineering."),
        dict(id="technical_fit", name="Technical fit", kind="rating", instructions="Rate actual backend, distributed systems, platform and software engineering responsibilities against the candidate background. Unfamiliar languages are not automatic exclusions."),
        dict(id="career_growth", name="Career growth", kind="rating", instructions="Rate the candidate's opportunities to learn, own substantial systems, increase technical influence and progress. Use concrete responsibilities and mentorship/progression evidence, rather than generic promises."),
        dict(id="company_engineering", name="Company: engineering quality", kind="rating", weight=.25, instructions="Rate the employer's engineering quality from supplied company evidence, not remembered reputation. An unnamed client must remain unknown."),
        dict(id="company_career", name="Company: career value", kind="rating", weight=.25, instructions="Rate the employer's value as a career credential and professional network from supplied evidence. Distinguish this from the specific role's learning and promotion."),
        dict(id="company_compensation", name="Company: compensation reputation", kind="rating", weight=.25, instructions="Rate typical employer compensation standing only if explicitly supported by supplied sources. Do not infer it from brand recognition or substitute it for disclosed role salary."),
        dict(id="company_prestige", name="Company: prestige", kind="rating", weight=.25, instructions="Rate employer prestige against supplied dated evidence. Do not use unsourced model memory, and do not rate a recruiting intermediary as its unnamed client."),
        dict(id="product_interest", name="Product interest", kind="rating", instructions="Rate appeal of the product/problem against the candidate's explicit product interests. If product interests have not been specified, return unknown."),
        dict(id="compensation_fit", name="Compensation fit", kind="rating", instructions="Check whether the minimum base salary target is inside or below the disclosed annual base pay bracket in the candidate currency. The upper bound reaching the target is sufficient; the lower bound need not reach it. Reaching the target scores 10, a known upper bound below it scores 0, otherwise unknown. Keep bonuses and equity separate; never estimate or convert pay."),
        dict(id="specialization", name="Specialization", kind="label", options=["backend", "platform", "distributed systems", "data", "fullstack", "other"], instructions="Identify the primary specialization from actual responsibilities."),
        dict(id="product_category", name="Product category", kind="label", options=["developer tools", "B2B SaaS", "fintech", "consumer", "infrastructure", "other"], instructions="Identify the product category if the supplied text establishes what the company builds."),
        dict(id="work_mode", name="Work mode", kind="label", options=["remote", "hybrid", "onsite"], instructions="Identify actual mandatory attendance requirements. Explicit hybrid/office requirements override a remote source tag."),
    ]
    return [Criterion(**x) for x in items]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    background: str = Field(default="Germany-based engineer with 8 years of backend, distributed systems and platform experience. Java/Spring, Python, SQL, PostgreSQL, Kafka/NATS, Kubernetes and Docker. Seeking Senior, Staff or hands-on Tech Lead roles. Remote preferred; Germany hybrid is a separate review pool. No relocation.", max_length=6000)
    country: str = Field(default="DE", pattern=r"^[A-Z]{2}$")
    salary_min: int = Field(default=120000, ge=0, le=10000000)
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    product_interests: str = Field(default="", max_length=3000)
    criteria: list[Criterion] = Field(default_factory=default_criteria, max_length=30)
    screening: Literal["rules", "jev", "llm"] = "rules"
    summaries: bool = True
    openrouter_model: str = "openai/gpt-6-luna"
    openrouter_jev_model: str = "typesafe/jev-1.14"
    run_budget: float = Field(default=.5, ge=0, le=100)
    monthly_budget: float = Field(default=5, ge=0, le=1000)
    max_jobs: int = Field(default=30, ge=1, le=500)
    collection_limit: int = Field(default=10, ge=1, le=100)
    queue_fresh_days: int = Field(default=14, ge=1, le=365)
    queue_max_age_days: int = Field(default=60, ge=1, le=365)
    queue_backlog_percent: int = Field(default=20, ge=0, le=100)
    minimum_coverage: float = Field(default=.5, ge=0, le=1)
    reject_threshold: float = Field(default=.95, ge=.5, le=1)
    auto_reject: bool = False
    telegram_enabled: bool = False
    telegram_chat: str = Field(default="", pattern=r"^-?\d{0,20}$")
    telegram_commands_enabled: bool = False
    telegram_command_user: str = Field(default="", pattern=r"^(?:[1-9]\d{0,19})?$")
    notification_min: float = Field(default=7, ge=0, le=10)
    notification_limit: int = Field(default=5, ge=1, le=10)
    notify_review: bool = False
    notify_quiet: bool = False

    @model_validator(mode="before")
    @classmethod
    def historical_settings(cls, value):
        # Old run snapshots remain readable, but can never re-enable research.
        # Continue rejecting all other unknown settings.
        if isinstance(value, dict):
            return {k: v for k, v in value.items() if k not in RETIRED_RESEARCH_SETTINGS and k != 'salary_max'}
        return value

    @model_validator(mode="after")
    def unique(self):
        if self.openrouter_model not in OPENROUTER_MODELS or self.openrouter_jev_model not in OPENROUTER_JEV_MODELS:
            raise ValueError("Choose a supported OpenRouter model")
        if len({c.id for c in self.criteria}) != len(self.criteria):
            raise ValueError("Criterion IDs must be unique")
        if self.queue_fresh_days > self.queue_max_age_days:
            raise ValueError("Fresh window must not exceed the automatic age limit")
        return self

    def evaluation_config(self):
        result = self.model_dump(include={"background", "country", "salary_min", "currency", "product_interests", "screening", "summaries", "openrouter_model", "openrouter_jev_model"})
        if self.screening == "jev" and self.summaries:
            result["reject_threshold"] = self.reject_threshold
        result["criteria"] = [c.model_dump(exclude={"weight"}) for c in self.criteria if c.enabled]
        return result


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    criterion_id: str
    value: str | float | None = None
    confidence: float = Field(default=0, ge=0, le=1)
    evidence: list[str] = Field(default_factory=list, max_length=5)
    reason: str = Field(default="", max_length=1000)


class BenefitFlag(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    value: Literal['yes', 'no', 'unknown'] = 'unknown'
    confidence: float = Field(default=0, ge=0, le=1)
    evidence: list[str] = Field(default_factory=list, max_length=3)
    reason: str = Field(default='Not assessed or not clearly stated in the posting.', max_length=500)


class Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[Finding] = Field(default_factory=list, max_length=30)
    summary: str = Field(default="", max_length=3000)
    concerns: list[str] = Field(default_factory=list, max_length=10)
    questions: list[str] = Field(default_factory=list, max_length=10)
    bonus: BenefitFlag = Field(default_factory=BenefitFlag)
    equity: BenefitFlag = Field(default_factory=BenefitFlag)
    provider: str = "rules"
    model: str = "deterministic"
    stage: Literal["screened", "complete"] = "complete"


def score(assessment: dict, settings: Settings, overrides: dict | None = None) -> dict:
    findings = {f["criterion_id"]: f for f in assessment.get("findings", [])}
    overrides = overrides or {}
    weighted = known = total = 0.0
    unmet, unknown = [], []
    components = []
    for c in settings.criteria:
        if not c.enabled:
            continue
        finding = findings.get(c.id, {})
        value = overrides.get(c.id, finding.get("value"))
        # A personal preference without a configured rubric is dormant, rather
        # than missing employer evidence. An explicit manual rating still counts.
        manual_product = overrides.get(c.id)
        if c.id == "product_interest" and not settings.product_interests.strip() and not (type(manual_product) in {int, float} and 0 <= manual_product <= 10):
            continue
        if c.kind == "requirement":
            if value == "unmet":
                unmet.append(c.name)
            elif value != "met":
                unknown.append(c.name)
        if c.kind == "rating":
            if c.id == 'compensation_fit' and settings.salary_min == 0 and not (type(value) in {int, float} and c.id in overrides):
                continue
            if c.id in COMPANY_RATING_IDS and (type(value) not in {int, float} or not 0 <= value <= 10):
                continue  # Optional company context must not hold up vacancy ranking.
            total += c.weight
            if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 10:
                weighted += value * c.weight
                known += c.weight
                components.append({"id": c.id, "name": c.name, "value": value, "weight": c.weight})
    coverage = known / total if total else 0
    match = round(weighted / known, 1) if known and coverage >= settings.minimum_coverage else None
    rejected = settings.auto_reject and any(
        (c.id in overrides and overrides[c.id] == "unmet") or
        (findings.get(c.id, {}).get("value") == "unmet" and findings[c.id].get("confidence", 0) >= settings.reject_threshold)
        for c in settings.criteria if c.enabled and c.kind == "requirement")
    status = "excluded" if rejected else "review" if unmet or unknown or match is None else "match"
    return {"match": None if rejected else match, "coverage": round(coverage, 3), "status": status,
            "unmet": unmet, "unknown": unknown, "components": components, "provisional": bool(unmet or unknown or coverage < 1)}
