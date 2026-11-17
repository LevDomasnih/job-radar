import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator
from job_radar.platform.providers import OPENROUTER_MODELS, OPENROUTER_JEV_MODELS
from job_radar.platform.discovery import DiscoverySearch
from job_radar.platform.search_preferences import SearchPreferences, filtering_context
from job_radar.platform.cv_contract import CVSnapshot
from job_radar.platform.locations import WorkLocations

RETIRED_RESEARCH_SETTINGS = frozenset({
    'company_research_enabled', 'company_research_model', 'company_research_sources',
    'company_research_limit', 'company_research_budget', 'company_monthly_budget',
    'company_refresh_days',
})
# Retained IDs describe historical judgments only; never restore them to live AI/ranking.
COMPANY_RATING_IDS = frozenset({'company_engineering', 'company_career', 'company_compensation', 'company_prestige'})
RETIRED_CRITERION_IDS = COMPANY_RATING_IDS | {'career_growth'}

LEGACY_ROLE_INSTRUCTIONS = "A Senior, Staff or hands-on Tech Lead software engineering role. Exclude explicit Principal, Distinguished, people management, mainly consulting or customer advisory work, and physical IT operations without software engineering."
LEGACY_LOCATION_INSTRUCTIONS = "The role permits employment from the candidate's country without relocation. Generic remote or Europe metadata alone is insufficient. Mandatory office attendance must fit the candidate's stated preferences."
PROFILE_ROLE_INSTRUCTIONS = "Compare the advertised responsibilities, scope and requirements with the candidate's target_roles and experience. Respect their stated expectations and exclusions. Current title is context, not a required next title, a career level or a ceiling. Never infer suitability from years of experience or a standardized career ladder. Unclear or conflicting scope stays unknown."
PROFILE_LOCATION_INSTRUCTIONS = "Compare explicit employment eligibility and mandatory attendance with the candidate's country and work_preferences. Do not assume willingness to relocate or commute. Generic remote or regional metadata alone is insufficient. Missing or conflicting arrangements stay unknown."
DESTINATION_LOCATION_INSTRUCTIONS = "Compare explicit eligibility and attendance against any one complete selected destination: its country/city, work modes, relocation choice and country-specific sponsorship requirement together. Remote means working from that destination. Current residence does not limit all alternatives. Never mix conditions from different destinations or infer legal authorization. Missing or conflicting evidence stays unknown."
SIMPLE_LOCATION_INSTRUCTIONS = "Compare advertised permitted work locations and mandatory attendance against any selected destination and one of its enabled work modes. Remote means physically working from that destination. Selecting a destination means willingness to work there, including moving for hybrid/office work. Current residence does not limit other destinations. Do not assess relocation or visa sponsorship, or demand work-authorization evidence. Missing or conflicting work-location/attendance evidence stays unknown."


LANGUAGE_INSTRUCTIONS = "Compare only explicit mandatory human-language requirements with the candidate's selected working languages and explicit CV/additions. Posting language, nationality and residence do not establish ability. Optional languages do not disqualify. If the complete supplied posting states no mandatory human-language requirement, return not_applicable. If a mandatory language or proficiency is not established by candidate evidence, return unknown for human confirmation, never unmet solely for an omission. Do not invent proficiency grades. Keep language uncertainty separate from location and role fit; it must not skip the brief or automatically exclude a position."
EDUCATION_INSTRUCTIONS = "Compare explicit mandatory education requirements with the supplied CV and additional education. Honor stated equivalent professional experience and alternatives. If the complete supplied posting states no mandatory education requirement, return not_applicable. A satisfied stated alternative is met; an explicit mandatory credential contradicted by candidate evidence is unmet. If a stated requirement or the relevant candidate qualification is unclear, return unknown. CV omissions do not prove lack of qualifications. Focus and interests are not credentials; never infer ability, seniority or institutional prestige."


def neutral_requirement(c, settings):
    # Only the stock optional checks understand not_applicable; custom rubrics
    # and frozen historical runs retain their original three-state contract.
    return settings.matching_policy >= 2 and c.kind == 'requirement' and (
        (c.id, c.instructions) in {('language_fit', LANGUAGE_INSTRUCTIONS), ('education_fit', EDUCATION_INSTRUCTIONS)})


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
        dict(id="location", name="Hiring eligibility", kind="requirement", instructions=LEGACY_LOCATION_INSTRUCTIONS),
        dict(id="engineering_role", name="Engineering scope and level", kind="requirement", instructions=LEGACY_ROLE_INSTRUCTIONS),
        dict(id="technical_fit", name="Technical fit", kind="rating", weight=4, low="Concrete core responsibilities and technologies conflict with the candidate experience and stated expectations.", middle="Some relevant experience or transferable skills support the advertised work; material gaps remain.", high="Strong concrete overlap in advertised responsibilities and technologies, including relevant transferable skills; ignore workplace promises.", instructions="Compare the advertised technical stack and concrete engineering responsibilities against the candidate background. These are unverified employer claims, not established workplace facts. Unfamiliar languages are not automatic exclusions. Generic promises about growth, learning, mentorship, team quality or culture must never improve this score."),
        dict(id="product_interest", name="Product interest", kind="rating", low="An identified position product has little overlap with the candidate explicit interests.", middle="An identified position product has some overlap with the candidate explicit interests.", high="Direct position-product evidence strongly matches the candidate explicit interests; company reputation is not evidence.", instructions="Rate appeal of the product/problem against the candidate's explicit product interests. If product interests have not been specified, return unknown."),
        dict(id="compensation_fit", name="Salary target fit", kind="rating", weight=2, instructions="Check whether the minimum base salary target is inside or below the disclosed annual base pay bracket in the candidate currency. The upper bound reaching the target is sufficient; the lower bound need not reach it. Reaching the target scores 10, a known upper bound below it scores 0, otherwise unknown. Keep bonuses and equity separate; never estimate or convert pay."),
        dict(id="specialization", name="Type of work", kind="label", options=["backend", "frontend", "fullstack", "mobile", "platform", "distributed systems", "data", "AI/ML", "security", "quality engineering", "design", "product", "management", "other"], instructions="Identify the primary type of work from advertised responsibilities, without assuming a software engineering role. Use other for a clearly described type outside the available options; missing or conflicting responsibilities stay unknown."),
        dict(id="product_category", name="Product category", kind="label", options=["developer tools", "B2B SaaS", "fintech", "consumer", "infrastructure", "healthcare", "education", "commerce", "industrial", "energy", "public services", "professional services", "other"], instructions="Identify the product category if the supplied text establishes what the company builds."),
        dict(id="work_mode", name="Work mode", kind="label", options=["remote", "hybrid", "onsite"], instructions="Identify actual mandatory attendance requirements. Explicit hybrid/office requirements override a remote source tag."),
        dict(id="education_fit", name="Education requirements", kind="requirement", enabled=False, instructions=EDUCATION_INSTRUCTIONS),
        dict(id="language_fit", name="Language requirements", kind="requirement", instructions=LANGUAGE_INSTRUCTIONS),
    ]
    return [Criterion(**x) for x in items]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    # Old serialized runs without this marker retain coverage-gated scoring.
    # Only current account settings are upgraded by migration 032.
    matching_policy: Literal[1, 2] = 2
    # Version 1 keeps legacy mixed background text/snapshots readable without
    # inventing a structured profile or overwriting a user's custom rubric.
    profile_version: Literal[1, 2, 3] = 1
    current_title: str = Field(default="", max_length=200)
    background: str = Field(default="Germany-based engineer with 8 years of backend, distributed systems and platform experience. Java/Spring, Python, SQL, PostgreSQL, Kafka/NATS, Kubernetes and Docker. Seeking Senior, Staff or hands-on Tech Lead roles. Remote preferred; Germany hybrid is a separate review pool. No relocation.", max_length=6000)
    additional_skills: str = Field(default='', max_length=4000)
    cv_context: CVSnapshot | None = None
    target_roles: str = Field(default="", max_length=2000)
    work_preferences: str = Field(default="", max_length=2000)
    filtering_notes: str = Field(default="", max_length=2000)
    search_notes: str = Field(default="", max_length=2000)
    search_preferences: SearchPreferences | None = None
    location_setup: WorkLocations | None = None
    education: str = Field(default="", max_length=6000)
    education_institutions: str = Field(default="", max_length=1000)
    education_focus: str = Field(default="", max_length=1000)
    education_interests: str = Field(default="", max_length=1000)
    country: str = Field(default="DE", pattern=r"^[A-Z]{2}$")
    salary_min: int = Field(default=120000, ge=0, le=10000000)
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    product_interests: str = Field(default="", max_length=3000)
    product_anti_interests: str = Field(default="", max_length=3000)
    equity_expected: bool = False
    equity_weight: float = Field(default=1, ge=0, le=100)
    criteria: list[Criterion] = Field(default_factory=default_criteria, max_length=30)
    screening: Literal["rules", "jev", "llm"] = "rules"
    summaries: bool = True
    openrouter_model: str = "openai/gpt-6-luna"
    openrouter_jev_model: str = "typesafe/jev-1.14"
    run_budget: float = Field(default=.5, ge=0, le=100)
    monthly_budget: float = Field(default=5, ge=0, le=1000)
    max_jobs: int = Field(default=30, ge=1, le=500)
    collection_limit: int = Field(default=10, ge=1, le=100)
    searches: list[DiscoverySearch] | None = Field(default=None, min_length=1, max_length=10)
    queue_fresh_days: int = Field(default=14, ge=1, le=365)
    queue_max_age_days: int = Field(default=60, ge=1, le=365)
    queue_backlog_percent: int = Field(default=20, ge=0, le=100)
    minimum_coverage: float = Field(default=.5, ge=0, le=1)
    reject_threshold: float = Field(default=.95, ge=.5, le=1)
    auto_reject: bool = False
    email_enabled: bool = False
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
    def historical_settings(cls, value, info: ValidationInfo):
        # Old run snapshots remain readable, but can never re-enable research.
        # Continue rejecting all other unknown settings.
        if isinstance(value, dict):
            value = {k: v for k, v in value.items() if k not in RETIRED_RESEARCH_SETTINGS and k != 'salary_max'}
            if info.mode == 'json':
                value.setdefault('matching_policy', 1)
            if 'profile_notes' in value:
                value.setdefault('filtering_notes', value.pop('profile_notes'))
            if isinstance(value.get('criteria'), list):
                value['criteria'] = [c for c in value['criteria']
                    if (c.get('id') if isinstance(c, dict) else getattr(c, 'id', None)) not in RETIRED_CRITERION_IDS]
            return value
        return value

    @model_validator(mode="after")
    def unique(self):
        if self.openrouter_model not in OPENROUTER_MODELS or self.openrouter_jev_model not in OPENROUTER_JEV_MODELS:
            raise ValueError("Choose a supported OpenRouter model")
        if len({c.id for c in self.criteria}) != len(self.criteria):
            raise ValueError("Criterion IDs must be unique")
        if self.queue_fresh_days > self.queue_max_age_days:
            raise ValueError("Fresh window must not exceed the automatic age limit")
        if self.profile_version >= 2 or self.location_setup is not None:
            criteria = []
            for c in self.criteria:
                if self.profile_version >= 2 and (c.id, c.kind, c.name, c.instructions) == ('engineering_role', 'requirement', 'Engineering scope and level', LEGACY_ROLE_INSTRUCTIONS):
                    c = c.model_copy(update={'name': 'Role fit', 'instructions': PROFILE_ROLE_INSTRUCTIONS})
                if (c.id, c.kind, c.name, c.instructions) == ('location', 'requirement', 'Hiring eligibility', LEGACY_LOCATION_INSTRUCTIONS):
                    c = c.model_copy(update={'instructions': PROFILE_LOCATION_INSTRUCTIONS})
                if self.location_setup and self.location_setup.destinations is not None and (c.id,c.kind,c.name,c.instructions)==('location','requirement','Hiring eligibility',PROFILE_LOCATION_INSTRUCTIONS):
                    c=c.model_copy(update={'instructions':DESTINATION_LOCATION_INSTRUCTIONS})
                if self.location_setup and self.location_setup.simple_destinations and (c.id,c.kind,c.name,c.instructions)==('location','requirement','Hiring eligibility',DESTINATION_LOCATION_INSTRUCTIONS):
                    c=c.model_copy(update={'name':'Location fit','instructions':SIMPLE_LOCATION_INSTRUCTIONS})
                criteria.append(c)
            self.criteria = criteria
        return self

    def active_criteria(self):
        # Defense in depth for objects modified in memory or old queued configurations.
        return [c for c in self.criteria if c.enabled and c.id not in RETIRED_CRITERION_IDS]

    def evaluation_config(self):
        result = self.model_dump(include={"background", "country", "salary_min", "currency", "product_interests", "screening", "summaries", "openrouter_model", "openrouter_jev_model"})
        if self.profile_version >= 2:
            result.update(self.model_dump(include={"profile_version", "target_roles", "work_preferences", "filtering_notes"}))
            if self.profile_version == 2:
                result['current_title'] = self.current_title
        elif self.work_preferences:
            result['work_preferences'] = self.work_preferences
        if self.additional_skills:
            result['additional_skills'] = self.additional_skills
        if self.cv_context:
            result['cv_text_hash'] = self.cv_context.text_hash
        if self.profile_version == 1 and self.filtering_notes:
            result['filtering_notes'] = self.filtering_notes
        if preferences := filtering_context(self):
            result['work_preferences_structured'] = preferences
        if self.product_anti_interests:
            result['product_anti_interests'] = self.product_anti_interests
        # Blank optional education must not invalidate old paid caches. Populated
        # fields enter both stages, including profiles still using legacy text.
        if self.profile_version == 3:
            from .profile import education_text
            if additions := education_text(self):
                result['education'] = additions
        else:
            result.update({k: v for k, v in self.model_dump(include={"education", "education_institutions", "education_focus", "education_interests"}).items() if v})
        if self.screening == "jev" and self.summaries:
            result["reject_threshold"] = self.reject_threshold
        result["criteria"] = [c.model_dump(exclude={"weight"}) for c in self.active_criteria()]
        if self.matching_policy >= 2 and (any(neutral_requirement(c, self) for c in self.active_criteria()) or
                self.search_preferences is not None and self.search_preferences.languages is not None):
            result['requirement_policy'] = 2
        if self.searches is not None:
            result['role_rules'] = 'custom'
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
    product_caution: BenefitFlag = Field(default_factory=lambda: BenefitFlag(reason='No product anti-interest overlap established.'))
    provider: str = "rules"
    model: str = "deterministic"
    stage: Literal["screened", "complete"] = "complete"


def score(assessment: dict, settings: Settings, overrides: dict | None = None) -> dict:
    findings = {f["criterion_id"]: f for f in assessment.get("findings", [])}
    overrides = overrides or {}
    weighted = known = total = 0.0
    unmet, unknown = [], []
    components = []
    cautions = []
    for c in settings.active_criteria():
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
            elif value != "met" and not (value == "not_applicable" and neutral_requirement(c, settings)):
                unknown.append(c.name)
        if c.kind == "rating":
            if settings.matching_policy >= 2 and c.weight == 0:
                continue
            if c.id == 'compensation_fit' and settings.salary_min == 0 and not (type(value) in {int, float} and c.id in overrides):
                continue
            total += c.weight
            if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 10:
                weighted += value * c.weight
                known += c.weight
                components.append({"id": c.id, "name": c.name, "value": value, "weight": c.weight})
    if settings.equity_expected and (settings.matching_policy == 1 or settings.equity_weight > 0):
        total += settings.equity_weight
        flag = assessment.get('equity') or {}
        if flag.get('value') in {'yes', 'no'} and flag.get('confidence', 0) > 0 and flag.get('evidence'):
            value = 10.0 if flag['value'] == 'yes' else 0.0
            weighted += value * settings.equity_weight
            known += settings.equity_weight
            components.append({'id':'__equity_preference', 'name':'Equity availability', 'value':value, 'weight':settings.equity_weight})
    flag = assessment.get('product_caution') or {}
    if settings.product_anti_interests.strip() and flag.get('value') == 'yes' and flag.get('confidence', 0) > 0 and flag.get('evidence'):
        cautions.append('Product overlaps your anti-interests')
    coverage = known / total if total else 0
    match = round(weighted / known, 1) if known and (settings.matching_policy >= 2 or coverage >= settings.minimum_coverage) else None
    rejected = settings.auto_reject and any(
        (c.id in overrides and overrides[c.id] == "unmet") or
        (findings.get(c.id, {}).get("value") == "unmet" and findings[c.id].get("confidence", 0) >= settings.reject_threshold)
        for c in settings.active_criteria() if c.kind == "requirement")
    status = "excluded" if rejected else "review" if unmet or unknown or cautions or match is None else "match"
    result = {"match": None if rejected else match, "coverage": round(coverage, 3), "status": status,
            "unmet": unmet, "unknown": unknown, "components": components, "provisional": bool(unmet or unknown or coverage < 1)}
    if cautions:
        result['cautions'] = cautions
    return result
