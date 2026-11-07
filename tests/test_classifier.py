import json

import pytest

from job_radar.filtering.classifier import classify


@pytest.mark.parametrize("title,role", [
    ("Senior Backend Engineer", "senior"), ("Sr. Software Developer", "senior"),
    ("Staff Platform Engineer", "staff"), ("Staff Software Engineer", "staff"),
    ("Technical Lead", "tech_lead"), ("Backend Tech Lead", "tech_lead"),
    ("Lead Software Engineer", "tech_lead"), ("Senior Infrastructure Engineer", "senior"),
    ("Software Engineer", "unknown"), ("Lead Customer Support", "unknown"),
    ("Principal Backend Engineer", "excluded"), ("Senior Principal Engineer", "excluded"),
    ("Distinguished Engineer", "excluded"), ("Senior Engineering Manager", "excluded"),
    ("Head of Engineering", "excluded"), ("CTO", "excluded"),
    ("Senior Solutions Engineer", "excluded"), ("Customer Success Architect", "excluded"),
    ("Senior Software Consultant", "excluded"), ("Junior Backend Engineer", "excluded"),
])
def test_role_classification(row, title, role):
    result = classify(dict(row, title=title))
    assert result.role == role
    if role == "excluded":
        assert result.relevance == "irrelevant"


def test_missing_salary_and_seniority_do_not_reject(row):
    result = classify(dict(row, seniority=None, salary_min=None, salary_max=None))
    assert result.role == "senior" and result.relevance == "relevant"


def test_lead_needs_hands_on(row):
    result = classify(dict(row, title="Lead Software Engineer", description="Coordinate stakeholders and prepare reports."))
    assert result.role == "unknown" and result.relevance != "relevant"


@pytest.mark.parametrize("changes,expected", [
    ({"countries": '["DE"]', "location": "Remote", "description": "Build backend architecture"}, "eligible"),
    ({"countries": '[]', "location": "Remote"}, "unknown"),
    ({"countries": '["PL"]', "location": "Europe Remote"}, "unknown"),
    ({"countries": '[]', "location": "Europe", "description": "You may work from anywhere in Europe. Build backend architecture."}, "eligible"),
    ({"countries": '["DE"]', "description": "Must be based in the United Kingdom. Build backend architecture."}, "ineligible"),
    ({"countries": '["DE"]', "description": "Not hiring in Germany. Build backend architecture."}, "ineligible"),
    ({"raw_payload": '{"enrichment":{"relocation":"required"}}'}, "ineligible"),
])
def test_geographic_eligibility(row, changes, expected):
    assert classify(dict(row, **changes)).geography == expected


def test_hybrid_separate_from_eligible_remote(row):
    result = classify(dict(row, work_mode="hybrid"))
    assert result.geography == "eligible" and result.opportunity == "germany_hybrid"
    assert result.relevance == "possibly_relevant"


def test_unknown_work_mode_cannot_qualify_remote(row):
    assert classify(dict(row, work_mode=None)).relevance == "possibly_relevant"


def test_onsite_and_frontend_not_remote_target_pool(row):
    assert classify(dict(row, work_mode="onsite")).relevance == "irrelevant"
    assert classify(dict(row, title="Senior Frontend Engineer")).relevance == "irrelevant"


def test_contract_preference(row):
    assert classify(dict(row, employment_type="contract")).relevance == "possibly_relevant"


def test_specializations_and_reasons(row):
    result = classify(row)
    assert {"backend", "distributed_systems"} <= set(result.specializations)
    assert result.evidence["ownership"]
    assert "germany_location_evidence" in result.reasons
    assert result.classifier_version


def test_closed_vacancy_excluded(row):
    assert classify(dict(row, closed_at="2026-11-07T00:00:00Z")).relevance == "irrelevant"
