"""Conservative deterministic rules. Reasons are stable codes, evidence is inspectable."""
import json
import re

from job_radar.config import Profile
from job_radar.models import Classification

VERSION = "1.1.0"


def evidence(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, re.I)
    return text[max(0, match.start() - 80):match.end() + 140].strip() if match else None


def classify(job: dict, profile: Profile | None = None) -> Classification:
    profile = profile or Profile()
    title = job["title"].lower()
    description = " ".join((job.get("description") or "").split())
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
        r"implement\w*|build(?:ing)?|develop(?:ing)?|programmier\w*|mitentwick\w*|"
        r"selbst am code|setzt.{0,25}(?:selbst um|produktionsreif))\b", description)
    engineering = bool(re.search(
        r"\b(software|backend|back-end|platform|infrastructure|distributed|database|devops|"
        r"sre|reliability|java|python|engineer|developer|entwickler)\b", title))
    if role != "excluded":
        if re.search(r"\b(tech(?:nical)?[- ]lead|lead[- ](?:software|backend|platform|infrastructure|engineer|developer))\b", title):
            if hands_on and (engineering or re.search(r"\b(software|backend|platform|api|code)\b", text)):
                role = "tech_lead"
            else:
                reasons.append("lead_without_hands_on_evidence")
        elif re.search(r"\bstaff\b", title) and engineering:
            role = "staff"
        elif re.search(r"\b(senior|sr\.?)\b", title) and engineering:
            role = "senior"
        if role == "unknown":
            reasons.append("target_level_unconfirmed")
        else:
            reasons.append("title_target_level")
    proof["role_title"] = job["title"]
    proof["ownership"] = ownership
    proof["hands_on"] = hands_on
    if role not in {"excluded", "tech_lead"} and "architect" in title and not re.search(r"engineer|developer|entwickler", title) and not hands_on:
        role = "unknown"
        reasons.append("architect_without_implementation_evidence")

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
    consulting_duties = evidence(
        r"(?:du arbeitest in beratungs.{0,80}(?:projekten|kunden)|"
        r"(?:deliver|provide|lead) (?:technical |software )?consulting (?:services|engagements))", description)
    if consulting_duties or (primary_consulting and job.get("company_type") in {"outsource", "outstaff", "agency"}):
        role = "excluded"
        reasons.append("customer_facing_or_consulting")
        proof["consulting"] = consulting_duties or primary_consulting
    if re.search(r"\bfield engineering\b", title) and re.search(r"account management|strategic enterprise (?:customers|accounts)", description, re.I):
        role = "excluded"
        reasons.append("customer_facing_or_consulting")
        proof["consulting"] = evidence(r"account management|strategic enterprise (?:customers|accounts)", description)
    if re.search(r"\bit system engineer\b", title) and not re.search(r"\b(software development|programmierung|python|java|golang|kubernetes)\b", description, re.I):
        reasons.append("it_operations_without_software_engineering")

    country = profile.country.upper()
    countries = job.get("countries") or []
    if isinstance(countries, str):
        countries = json.loads(countries)
    countries = {c.upper() for c in countries}
    location = job.get("location") or ""
    geo_text = title + " " + location + " " + description
    negative = evidence(
        r"(?:not (?:hire|hiring|available|employ\w*|open).{0,60}(?:germany|deutschland)|"
        r"(?:excluding|except|outside of).{0,12}(?:germany|deutschland)|"
        r"(?:must|need to|required to) (?:be |currently )?(?:based|reside|live|located).{0,45}(?:united states|united kingdom|uk\b|poland|spain|france|netherlands)|"
        r"(?:us|uk|poland|spain|france)[- ]only|remote[- ,:]+(?:uk|united kingdom)\b|"
        r"relocation (?:is )?(?:required|mandatory))", geo_text)
    positive = evidence(
        r"(?:remote.{0,50}(?:within|from|in|across).{0,15}(?:germany|deutschland)|"
        r"(?:work|based|hire|hiring|employ\w*).{0,30}(?:anywhere|any country).{0,20}(?:europe|european union|\beu\b)|"
        r"(?:germany|deutschland).{0,35}(?:remote|fully remote)|"
        r"(?:remote[- ]first|fully remote).{0,25}(?:across|throughout|within) europe|"
        r"(?:work|working|work remotely).{0,20}anywhere (?:in|within) (?:europe|the eu)|"
        r"remote (?:role )?(?:within|across) the (?:eu|european union))", geo_text)
    foreign_role_location = evidence(
        r"(?:partner is looking for.{0,120}based in (?:the )?(?:canada|united states|norway|united kingdom|poland|spain|france|netherlands)|"
        r"(?:must|need to|required to) (?:be |currently )?(?:based|reside|live|located).{0,30}(?:canada|norway)|"
        r"based in the country/region this role is advertised in)", description)
    local_germany = bool(re.search(r"\b(germany|deutschland)\b", location, re.I))
    advertised_residence = evidence(r"based in the country/region this role is advertised in", description)
    if advertised_residence and countries and country not in countries:
        geography = "ineligible"
        reasons.append("advertised_residence_required_outside_germany")
        proof["geography"] = advertised_residence + f"; countries={sorted(countries)}"
    elif negative:
        geography = "ineligible"
        reasons.append("germany_explicitly_excluded_or_relocation")
        proof["geography"] = negative
    elif foreign_role_location and not positive:
        geography = "unknown"
        reasons.append("conflicting_or_foreign_role_location")
        proof["geography"] = foreign_role_location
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
    # The source facet remains untouched; stronger description evidence determines the pool.
    hybrid = evidence(
        r"(?:du arbeitest.{0,25}hybrid|hybrid (?:work(?:ing)? (?:model|arrangement)|role)|"
        r"(?:office|in-office).{0,70}(?:each|per|a) week|"
        r"(?:zwei|drei|2|3) tage.{0,25}(?:homeoffice|büro))", description)
    onsite = evidence(r"(?:fully on-site model|office five days a week|location on-site in)", description)
    if onsite:
        mode = "onsite"
        proof["work_mode_override"] = onsite
        reasons.append("description_requires_onsite")
    elif hybrid:
        mode = "hybrid"
        proof["work_mode_override"] = hybrid
        reasons.append("description_requires_hybrid")
    proof["effective_work_mode"] = mode
    opportunity = {"remote": "remote", "onsite": "onsite"}.get(mode, "unknown")
    if mode == "hybrid" and geography == "eligible":
        opportunity = "germany_hybrid"
        reasons.append("hybrid_separate_from_remote")
    if mode is None:
        reasons.append("work_mode_unconfirmed")
    if role == "excluded" or geography == "ineligible" or "non_target_specialization" in reasons or "it_operations_without_software_engineering" in reasons:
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
    if len(description) < 1000 and re.search(r"(?:…|\.\.\.)$", description):
        reasons.append("source_description_appears_truncated")
        if relevance == "relevant":
            relevance = "possibly_relevant"
    intermediary = evidence(r"(?:listed on behalf of a partner company|recruiting on behalf)", description)
    if intermediary:
        reasons.append("intermediary_employer_unverified")
        proof["intermediary"] = intermediary
    if opportunity == "germany_hybrid" and not profile.collect_germany_hybrid:
        relevance = "irrelevant"
        reasons.append("hybrid_collection_disabled")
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
