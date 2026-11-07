"""Reproducible statistics and review samples; editorial findings stay separate."""
import json
import random
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from job_radar.storage.repository import now


def statistics_for(repo) -> dict:
    jobs = repo.jobs()
    runs = [dict(r) for r in repo.db.execute("SELECT * FROM ingestion_runs ORDER BY started_at")]
    batches = []
    for batch_id in dict.fromkeys(r["batch_id"] for r in runs):
        group = [r for r in runs if r["batch_id"] == batch_id]
        batches.append({"batch_id": batch_id, "started_at": group[0]["started_at"],
                        **{k: sum(r[k] for r in group) for k in ["api_requests", "records_retrieved", "new_records", "updated_records", "duplicate_records"]},
                        "failed_segments": sum(r["status"] != "complete" for r in group)})
    retrieved = sum(r["records_retrieved"] for r in runs)
    dupes = sum(r["duplicate_records"] for r in runs)
    first = batches[0] if batches else {}
    reasons = Counter(v for j in jobs for v in json.loads(j["reasons"]))
    by_search = [dict(r) for r in repo.db.execute("""SELECT s.id,s.name,s.geography,COUNT(m.job_id) AS jobs
                    FROM searches s LEFT JOIN job_search_matches m ON m.search_id=s.id GROUP BY s.id ORDER BY s.id""")]
    geo_modes = Counter(f"{j['geography']} / {j['opportunity']}" for j in jobs)
    de_ids = {r[0] for r in repo.db.execute("SELECT m.job_id FROM job_search_matches m JOIN searches s ON s.id=m.search_id WHERE s.geography='germany'")}
    eu_ids = {r[0] for r in repo.db.execute("SELECT m.job_id FROM job_search_matches m JOIN searches s ON s.id=m.search_id WHERE s.geography='eu_remote'")}
    # Diagnose source/filter inconsistencies without discarding source material.
    mismatches = Counter()
    for match in repo.db.execute("SELECT j.raw_payload,s.geography FROM jobs j JOIN job_search_matches m ON m.job_id=j.id JOIN searches s ON s.id=m.search_id"):
        raw = json.loads(match["raw_payload"])
        if match["geography"] == "eu_remote":
            if "eu" not in raw.get("regions", []):
                mismatches["eu_query_without_eu_wire_region"] += 1
            if raw.get("work_mode") != "remote":
                mismatches["remote_query_without_remote_wire_mode"] += 1
        elif "DE" not in {c.upper() for c in raw.get("countries", [])}:
            mismatches["germany_query_without_DE_wire_country"] += 1
    salaries = defaultdict(list)
    salary_count = 0
    for job in jobs:
        if job["salary_min"] is not None or job["salary_max"] is not None:
            salary_count += 1
        # Only complete ranges with identical units/kind; no currency conversion or base assertion.
        if job["salary_min"] is not None and job["salary_max"] is not None and job["salary_currency"] and job["salary_period"]:
            key = f"{job['role']} / {job['salary_currency']} / {job['salary_period']} / {job['salary_kind']}"
            salaries[key].append((job["salary_min"] + job["salary_max"]) / 2)
    n = len(jobs)
    relevant = sum(j["relevance"] == "relevant" for j in jobs)
    possible = sum(j["relevance"] == "possibly_relevant" for j in jobs)
    return {
        "unique_jobs": n, "records_retrieved_all_runs": retrieved,
        "duplicate_rate_all_runs": dupes / retrieved if retrieved else 0,
        "initial_sample_duplicate_rate": first.get("duplicate_records", 0) / first["records_retrieved"] if first.get("records_retrieved") else 0,
        "batches": batches, "by_search": by_search,
        "roles": dict(Counter(j["role"] for j in jobs)),
        "specializations": dict(Counter(s for j in jobs for s in json.loads(j["specializations"]))),
        "work_modes": dict(Counter(j["work_mode"] or "unknown" for j in jobs)),
        "geography": dict(Counter(j["geography"] for j in jobs)),
        "geography_by_opportunity": dict(geo_modes),
        "collection_geography": {"germany_segments": len(de_ids), "eu_remote_segments": len(eu_ids), "both": len(de_ids & eu_ids), "germany_only": len(de_ids - eu_ids), "eu_remote_only": len(eu_ids - de_ids)},
        "wire_facet_diagnostics": dict(mismatches),
        "relevance": dict(Counter(j["relevance"] for j in jobs)),
        "salary_disclosed": salary_count, "salary_undisclosed": n - salary_count,
        "salary_groups": {k: {"n": len(v), "median_range_midpoint": statistics.median(v) if len(v) >= 3 else None} for k, v in sorted(salaries.items())},
        "missing_descriptions": sum(not j["description"].strip() for j in jobs),
        "descriptions_under_200_chars": sum(len(j["description"]) < 200 for j in jobs),
        "apparently_truncated_descriptions": sum(len(" ".join(j["description"].split())) < 1000 and bool(re.search(r"(?:…|\.\.\.)$", j["description"].strip())) for j in jobs),
        "effective_work_modes": dict(Counter(json.loads(j["evidence"]).get("effective_work_mode") or "unknown" for j in jobs)),
        "missing_application_urls": sum(not j["original_url"] for j in jobs),
        "source_errors": [dict(search=r["search_id"], status=r["status"], errors=json.loads(r["errors"])) for r in runs if r["status"] != "complete" or json.loads(r["errors"])],
        "exclusion_reasons": dict(reasons),
        "strict_useful_fraction": relevant / n if n else 0,
        "review_inclusive_useful_fraction": (relevant + possible) / n if n else 0,
        "companies": len({j["company"] for j in jobs}),
        "source_country_DE": sum("DE" in json.loads(j["countries"]) for j in jobs),
        "company_types": dict(Counter(j["company_type"] or "unknown" for j in jobs)),
        "java_title_count": sum("java" in j["title"].lower() for j in jobs),
        "principal_positions_rejected": sum("principal_or_distinguished" in json.loads(j["reasons"]) for j in jobs),
        "management_consulting_customer_roles_rejected": sum(bool({"people_management", "customer_facing_or_consulting"} & set(json.loads(j["reasons"]))) for j in jobs),
        "geography_rejections": sum(j["geography"] == "ineligible" for j in jobs),
        "multi_search_jobs": repo.db.execute("SELECT COUNT(*) FROM (SELECT job_id FROM job_search_matches GROUP BY job_id HAVING COUNT(*)>1)").fetchone()[0],
    }


def sample_jobs(repo, size: int = 30, seed: int = 20261107) -> list[dict]:
    """Round-robin (search, relevance) strata, unique jobs, seeded random within strata."""
    jobs = {j["id"]: j for j in repo.jobs()}
    strata = defaultdict(list)
    for match in repo.db.execute("SELECT * FROM job_search_matches ORDER BY search_id,job_id"):
        job = jobs[match["job_id"]]
        strata[(match["search_id"], job["relevance"])].append(job["id"])
    rng = random.Random(seed)
    for ids in strata.values():
        rng.shuffle(ids)
    keys = sorted(strata)
    selected = []
    seen = set()
    while len(selected) < min(size, len(jobs)):
        progress = False
        for key in keys:
            while strata[key] and strata[key][-1] in seen:
                strata[key].pop()
            if strata[key]:
                identity = strata[key].pop()
                seen.add(identity)
                selected.append(dict(jobs[identity], sampling_stratum=list(key)))
                progress = True
                if len(selected) >= size:
                    break
        if not progress:
            break
    return selected


def table(headers, rows):
    def cell(v):
        return str(v if v is not None else "unknown").replace("|", "\\|").replace("\n", " ")
    return "\n".join(["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |", *["| " + " | ".join(map(cell, row)) + " |" for row in rows]])


def salary_label(job):
    if job["salary_min"] is None and job["salary_max"] is None:
        return "not disclosed"
    return f"{job['salary_min'] if job['salary_min'] is not None else '?'}–{job['salary_max'] if job['salary_max'] is not None else '?'} {job['salary_currency'] or '?'} / {job['salary_period'] or '?'} (kind unspecified)"


def shortlist_reason(job):
    domains = ", ".join(s.replace("_", " ") for s in json.loads(job["specializations"]))
    ownership = "ownership evidence" if json.loads(job["evidence"]).get("ownership") else "ownership still unconfirmed"
    scope = {"relevant": "German remote scope supported by source evidence",
             "possibly_relevant": "employment, work model or engineering scope still needs review"}[job["relevance"]]
    return f"{job['role'].replace('_', ' ').title()} {domains} work with {ownership}; {scope}."


def generate_report(repo, destination: str | Path):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    stats = statistics_for(repo)
    sample = sample_jobs(repo)
    jobs = repo.jobs()
    frozen_path = destination.with_name("review-sample.json")
    if frozen_path.exists():
        frozen = json.loads(frozen_path.read_text())
        lookup = {j["public_slug"]: j for j in jobs}
        sample = [dict(lookup[s["public_slug"]], sampling_stratum=s["sampling_stratum"],
                       baseline_relevance=s["relevance"], baseline_version=s["classifier_version"])
                  for s in frozen if s["public_slug"] in lookup]
    notes_path = destination.with_name("review-notes.json")
    notes = json.loads(notes_path.read_text()) if notes_path.exists() else {}
    lines = ["# Job Radar ingestion quality", "", f"Generated {now()}. All counts come from the local SQLite database.",
             "", "## Collection", "",
             f"Unique vacancies: **{stats['unique_jobs']}** across {stats['companies']} companies. Total retrievals across all runs: {stats['records_retrieved_all_runs']}. "
             f"Initial-batch duplicate rate: {stats['initial_sample_duplicate_rate']:.1%}; all-run repeated-retrieval rate: {stats['duplicate_rate_all_runs']:.1%}. "
             "The latter includes deliberate re-ingestion and is not a cross-posting estimate.", "",
             table(["Batch", "Requests", "Retrieved", "New", "Updated", "Repeated", "Failed segments"],
                   [(b["batch_id"], b["api_requests"], b["records_retrieved"], b["new_records"], b["updated_records"], b["duplicate_records"], b["failed_segments"]) for b in stats["batches"]]),
             "", "Search associations overlap; segment counts do not sum to unique vacancies.", "",
             table(["Segment", "Focus", "Geography", "Unique matches"], [(s["id"], s["name"], s["geography"], s["jobs"]) for s in stats["by_search"]]),
             "", f"Jobs matched by multiple segments: {stats['multi_search_jobs']}."]
    for key, title in [("roles", "Roles"), ("specializations", "Technical specializations (multiple allowed)"),
                       ("work_modes", "Source work modes"), ("effective_work_modes", "Description-adjusted work modes"), ("geography", "German hiring eligibility"),
                       ("geography_by_opportunity", "Eligibility and opportunity"), ("company_types", "Employer types"),
                       ("collection_geography", "Collection geography (overlapping segment unions)"), ("wire_facet_diagnostics", "Wire facet diagnostics (associations)"),
                       ("relevance", "Preliminary relevance"), ("exclusion_reasons", "Decision reasons (overlapping)")]:
        lines += ["", f"### {title}", "", table(["Value", "Jobs"], sorted(stats[key].items()))]
    lines += ["", "## Salary and completeness", "",
              f"Disclosed salary: {stats['salary_disclosed']}; undisclosed: {stats['salary_undisclosed']}. "
              "No salary was estimated or converted. Freehire ranges do not guarantee a base-pay discriminator; all are marked unspecified. "
              "Bonus, equity and TC statements remain in the description/raw JSON; none are added to base pay. "
              "The following medians are range midpoints, not verified median base salaries, and require at least three complete ranges with the same role, currency, period and kind.", "",
              table(["Comparable group", "n", "Median range midpoint"], [(k, v["n"], v["median_range_midpoint"] if v["median_range_midpoint"] is not None else "insufficient sample") for k, v in stats["salary_groups"].items()]),
              "", f"Missing descriptions: {stats['missing_descriptions']}; descriptions shorter than 200 characters: {stats['descriptions_under_200_chars']}; apparently truncated source descriptions: {stats['apparently_truncated_descriptions']}; missing application URLs: {stats['missing_application_urls']}.",
              "", "## Source errors and filter audit", "",
              "Every persisted page passed Pydantic validation, pagination echo checks, and checks for ignored parameters and values. "
              "Exact request parameters and response metadata are in `ingestion_pages`; run configuration is snapshotted in `ingestion_runs`. "
              "A missing warning validates parameter recognition, not the correctness of freehire enrichment or search recall. "
              "Wire facet diagnostics above expose any returned records whose source facets do not literally contain the requested location/mode.", "",
              "```json", json.dumps(stats["source_errors"], indent=2), "```", "",
              "## Useful share", "",
              f"Strict relevant remote share: **{stats['strict_useful_fraction']:.1%}**. Share retained when cases needing review are included: **{stats['review_inclusive_useful_fraction']:.1%}**. This retained share is not a verified useful-job rate. "
              "Unknown eligibility and Germany hybrid opportunities never count as confirmed relevant remote jobs. "
              "Eligible means evidence of German employment in the posting/source metadata, subject to verification with the employer.",
              "", f"Explicit Principal/Distinguished positions rejected: {stats['principal_positions_rejected']}; management/consulting/customer roles rejected: {stats['management_consulting_customer_roles_rejected']}; geography rejections: {stats['geography_rejections']}.",
              "", "## Stratified description review", "",
              "Sample seed 20261107; random within (search segment, relevance) strata, round-robin across strata, without replacement. "
              "This deliberately represents small segments and relevance groups; it is not a simple random market sample. "
              "The initial 1.0.0 sample is frozen in `review-sample.json` when present; the table shows current classifications after rule corrections. "
              "The review pack contains full stored descriptions and evidence. Review judgments are recorded separately in `review-notes.json`. "
              "This is a calibration review, not an independent held-out classifier evaluation.", ""]
    review_rows = []
    for j in sample:
        note = notes.get(j["public_slug"], {})
        review_rows.append((j["sampling_stratum"][0], j["company"], j["title"], j["relevance"], note.get("verdict", "not yet reviewed"), note.get("assessment", "pending")))
    lines.append(table(["Stratum", "Company", "Title", "Classifier", "Review", "Assessment"], review_rows))
    reviewed = sum(j["public_slug"] in notes for j in sample)
    lines += ["", f"Reviewed sample rows: {reviewed}/{len(sample)}.", "", "## Highest-ranked remote candidates", ""]
    top = [j for j in jobs if j["relevance"] == "relevant"][:5]
    lines.append(table(["Company", "Title", "Score", "Review"], [(j["company"], j["title"], j["score"], notes.get(j["public_slug"], {}).get("assessment", "pending")) for j in top]))
    lines += ["", "## Real vacancy shortlist", "",
              "Ordered by deterministic score; preliminary candidates include unresolved cases when needed. These are actual source records, not verified job offers. "
              "Salary kind and missing fields remain explicit.", ""]
    shortlist = [j for j in jobs if j["role"] in {"senior", "staff", "tech_lead"} and j["relevance"] != "irrelevant"][:20]
    lines.append(table(["Company", "Title", "Location", "Work model", "Salary", "Application URL", "Classification", "Reason"],
                       [(j["company"], j["title"], j["location"], json.loads(j["evidence"]).get("effective_work_mode") or "unknown", salary_label(j),
                         f"[Application]({j['original_url']})" if j["original_url"] else "not supplied",
                         f"{j['role']}; {j['geography']}; {j['relevance']}", shortlist_reason(j)) for j in shortlist]))
    analysis = destination.with_name("experiment-findings.md")
    if analysis.exists():
        lines += ["", analysis.read_text()]
    else:
        lines += ["", "## Coverage and recommendation", "", "Editorial coverage analysis pending; do not treat this generated report as a completed manual quality review."]
    destination.write_text("\n".join(lines) + "\n")
    destination.with_suffix(".json").write_text(json.dumps(stats, indent=2, ensure_ascii=False) + "\n")
    # Descriptions are local review material, excluded from Git with other collected data.
    pack = destination.parent.parent / "data" / "review-pack.json"
    pack.parent.mkdir(parents=True, exist_ok=True)
    pack.write_text(json.dumps({"sample": sample, "top_relevant": top}, indent=2, ensure_ascii=False))
    return destination
