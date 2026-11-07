"""Conservative deterministic rules. Reasons are stable codes, evidence is inspectable."""
import json
import re

from job_radar.config import Profile
from job_radar.models import Classification

VERSION = "1.0.0"


def evidence(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, re.I)
    return text[max(0, match.start() - 80):match.end() + 140].strip() if match else None


def classify(job: dict, profile: Profile | None = None) -> Classification:
    profile = profile or Profile()
    title = job["title"].lower()
    description = job.get("description") or ""
    text = title + "\n" + description.lower()
    reasons, proof = [], {}
    role = "unknown"
    exclusion_rules = [
        ("principal_or_distinguished", r"\b(principal|distinguished)\b"),
        ("people_management", r"\b(engineering manager|head of|cto|chief technology|director of engineering|vp engineering)\b"),
        ("customer_facing_or_consulting", r"\b(consultant|consulting|berater|beratung|solutions? engineer|sales engineer|presales|pre-sales|customer success|customer engineer|solutions? architect|advisory)\b"),
        ("non_target_level", r"\b(junior|jun\.?|mid[- ]level|intermediate|intern|graduate|working student|werkstudent)\b"),
    ]
    for reason, pattern in exclusion_rules:
        if re.search(pattern, title):
            role = "excluded"
            reasons.append(reason)
            break
    ownership = evidence(
        r"\b(architect(?:ure|ural|ing)?|design(?:ing)?|technical (?:direction|ownership|leadership)|"
        r"own(?:ership)?|build(?:ing)?|implement(?:ing|ation)?|develop(?:ing|ment)?|"
        r"entwickl\w*|gestalt\w*|verantwort\w*)\b", description)
    hands_on = evidence(
        r"\b(hands[- ]on|coding|write (?:production |clean )?code|code reviews?|"
        r"implement\w*|build(?:ing)?|develop(?:ing)?|programmier\w*|mitentwick\w*)\b", description)
    engineering = bool(re.search(
        r"\b(software|backend|back-end|platform|infrastructure|distributed|database|devops|"
        r"sre|reliability|java|python|engineer|developer|entwickler)\b", title))
    if role != "excluded":
        if re.search(r"\b(senior|sr\.?)\b", title) and engineering:
            role = "senior"
        elif re.search(r"\bstaff\b", title) and engineering:
            role = "staff"
        elif re.search(r"\b(tech(?:nical)?[- ]lead|lead[- ](?:software|backend|platform|infrastructure|engineer|developer))\b", title):
            if hands_on and (engineering or re.search(r"\b(software|backend|platform|api|code)\b", text)):
                role = "tech_lead"
            else:
                reasons.append("lead_without_hands_on_evidence")
        if role == "unknown":
            reasons.append("target_level_unconfirmed")
        else:
            reasons.append("title_target_level")
    proof["role_title"] = job["title"]
    proof["ownership"] = ownership
    proof["hands_on"] = hands_on

    specs = []
    patterns = {
        "backend": r"\b(back[- ]?end|microservices?|server[- ]side|rest(?:ful)? api|spring boot|springboot)\b",
        "distributed_systems": r"\b(distributed systems?|verteilte\w* system\w*|kafka|jetstream|event[- ]driven|distributed computing)\b",
        "platform": r"\b(platform engineer\w*|developer (?:platform|infrastructure|experience)|internal developer|plattform\w*)\b",
        "infrastructure": r"\b(kubernetes|infrastructure|infrastruktur|terraform|devops|container orchestration)\b",
        "database": r"\b(database engineer\w*|database internals|storage engine|query (?:engine|optimizer)|datenbankentwick\w*)\b",
        "reliability": r"\b(site reliability|\bsre\b|fault[- ]toleran\w*|high availability|hochverfügbar\w*|reliability engineer\w*)\b",
    }
    for name, pattern in patterns.items():
        found = evidence(pattern, text)
        if found:
            specs.append(name)
            proof[name] = found
    if not specs:
        specs = ["other"]
    non_target = re.search(r"\b(front[- ]?end|ios|android|mobile|machine learning research|research scientist|ml researcher)\b", title)
    if non_target and not re.search(r"\b(backend|platform|infrastructure|full[- ]?stack)\b", title):
        reasons.append("non_target_specialization")
    primary_consulting = evidence(
        r"(?:consulting (?:services|engagements)|(?:our|external) clients.{0,70}(?:consulting|advisory)|"
        r"(?:berat\w*|consult\w*).{0,60}(?:kunden|clients))", description)
    if primary_consulting and job.get("company_type") in {"outsource", "outstaff", "agency"}:
        role = "excluded"
        reasons.append("customer_facing_or_consulting")
        proof["consulting"] = primary_consulting

    country = profile.country.upper()
    countries = job.get("countries") or []
    if isinstance(countries, str):
        countries = json.loads(countries)
    countries = {c.upper() for c in countries}
    location = job.get("location") or ""
    geo_text = location + "\n" + description
    negative = evidence(
        r"(?:not (?:hire|hiring|available|employ\w*|open).{0,60}(?:germany|deutschland)|"
        r"(?:excluding|except|outside of).{0,12}(?:germany|deutschland)|"
        r"(?:must|need to|required to) (?:be |currently )?(?:based|reside|live|located).{0,45}(?:united states|united kingdom|uk\b|poland|spain|france|netherlands)|"
        r"(?:us|uk|poland|spain|france)[- ]only|relocation (?:is )?(?:required|mandatory))", geo_text)
    positive = evidence(
        r"(?:remote.{0,50}(?:within|from|in|across).{0,15}(?:germany|deutschland)|"
        r"(?:work|based|hire|hiring|employ\w*).{0,30}(?:anywhere|any country).{0,20}(?:europe|european union|\beu\b)|"
        r"(?:germany|deutschland).{0,35}(?:remote|fully remote)|"
        r"(?:remote[- ]first|fully remote).{0,25}(?:across|throughout) europe)", geo_text)
    local_germany = bool(re.search(r"\b(germany|deutschland)\b", location, re.I))
    if negative:
        geography = "ineligible"
        reasons.append("germany_explicitly_excluded_or_relocation")
        proof["geography"] = negative
    elif country in countries or positive or (country == "DE" and local_germany):
        geography = "eligible"
        reasons.append("germany_location_evidence")
        proof["geography"] = positive or f"source countries={sorted(countries)}; location={location}"
    elif countries:
        # Foreign-only facets might describe offices rather than permitted remote hiring.
        # They are insufficient to infer either German hiring or an explicit exclusion.
        geography = "unknown"
        reasons.append("foreign_locations_without_german_hiring_confirmation")
        proof["geography"] = f"source countries={sorted(countries)}; location={location}"
    else:
        geography = "unknown"
        reasons.append("german_hiring_unconfirmed")
        proof["geography"] = location or "no location evidence"
    raw = json.loads(job.get("raw_payload") or "{}")
    if (raw.get("enrichment") or {}).get("relocation") == "required":
        geography = "ineligible"
        reasons.append("relocation_required")

    mode = job.get("work_mode")
    opportunity = {"remote": "remote", "onsite": "onsite"}.get(mode, "unknown")
    if mode == "hybrid" and geography == "eligible":
        opportunity = "germany_hybrid"
        reasons.append("hybrid_separate_from_remote")
    if mode is None:
        reasons.append("work_mode_unconfirmed")
    if role == "excluded" or geography == "ineligible" or non_target and "non_target_specialization" in reasons:
        relevance = "irrelevant"
    elif mode == "onsite":
        relevance = "irrelevant"
        reasons.append("onsite_outside_remote_or_hybrid_pool")
    elif specs == ["other"]:
        relevance = "possibly_relevant"
        reasons.append("specialization_unconfirmed")
    elif role == "unknown" or geography == "unknown" or mode != "remote" or not ownership:
        relevance = "possibly_relevant"
    else:
        relevance = "relevant"
    if not ownership:
        reasons.append("engineering_ownership_unconfirmed")
    if job.get("employment_type") not in {None, profile.preferred_employment}:
        reasons.append("non_preferred_employment")
        if relevance == "relevant":
            relevance = "possibly_relevant"
    if job.get("closed_at"):
        relevance = "irrelevant"
        reasons.append("explicitly_closed")
    score = {"relevant": 60, "possibly_relevant": 25, "irrelevant": 0}[relevance]
    if relevance != "irrelevant":
        score += min(15, 3 * len([s for s in specs if s != "other"]))
        score += 5 * (role in {"staff", "tech_lead"})
        score += 5 * bool(hands_on)
        score += 5 * (job.get("employment_type") == profile.preferred_employment)
        # Salary is only a preference; source ranges remain unspecified, not asserted base.
        if job.get("salary_currency") == profile.currency and job.get("salary_period") == "year":
            if (job.get("salary_max") or 0) >= profile.target_base_min:
                score += 3
                reasons.append("disclosed_range_overlaps_salary_preference_not_verified_base")
    return Classification(role=role, specializations=specs, geography=geography,
                          opportunity=opportunity, relevance=relevance, reasons=reasons,
                          evidence=proof, score=score, classifier_version=VERSION)
