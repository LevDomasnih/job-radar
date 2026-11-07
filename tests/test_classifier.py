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


def test_description_hybrid_overrides_remote_facet(row):
    result = classify(dict(row, description=row['description'] + ' Du arbeitest bei uns hybrid (mobiles Arbeiten + Office).'))
    assert result.opportunity == "germany_hybrid" and result.relevance == "possibly_relevant"
    assert result.evidence["effective_work_mode"] == "hybrid"


def test_weekly_office_day_overrides_remote_facet(row):
    result = classify(dict(row, description=row['description'] + ' Come together in the office for a dedicated day of teamwork each week.'))
    assert result.relevance == "possibly_relevant" and result.opportunity == "germany_hybrid"


def test_hybrid_cloud_does_not_imply_office_attendance(row):
    result = classify(dict(row, description=row['description'] + ' Build hybrid cloud infrastructure.'))
    assert result.opportunity == "remote" and result.relevance == "relevant"


def test_foreign_role_overrides_broad_country_facets(row):
    result = classify(dict(row, countries='["DE","CA"]', location="Canada", description='Our partner is looking for a Staff Platform Engineer based in Canada. ' + row['description']))
    assert result.geography == "unknown" and result.relevance == "possibly_relevant"


def test_explicit_europe_wide_scope(row):
    result = classify(dict(row, countries='[]', location='Remote', description=row['description'] + ' Fully remote within Europe, with residence within three hours of Central European Time.'))
    assert result.geography == "eligible"


def test_direct_consulting_duties_rejected_without_company_type(row):
    result = classify(dict(row, description='Du arbeitest in Beratungs- und Softwareentwicklungsprojekten bei Kunden. ' + row['description']))
    assert result.role == "excluded" and result.relevance == "irrelevant"


def test_it_admin_without_software_is_not_target(row):
    result = classify(dict(row, title='Senior IT System Engineer - Data Center & Infrastructure', description='Administration of VMware, Windows servers, backups and hardware installation.'))
    assert result.relevance == "irrelevant"


def test_field_engineering_account_advisory_excluded(row):
    result = classify(dict(row, title='Staff Software Engineer, Field Engineering', description=row['description'] + ' Work with Account Management for strategic enterprise customers.'))
    assert result.role == "excluded"


def test_explicit_technical_lead_takes_precedence_over_senior(row):
    assert classify(dict(row, title='Senior Software Engineer / Technical Lead')).role == "tech_lead"


def test_country_bound_residence_outside_germany(row):
    result = classify(dict(row, countries='["PL","ES"]', location='Poland; Spain', description=row['description'] + " All we ask is that you're based in the country/region this role is advertised in."))
    assert result.geography == "ineligible" and result.relevance == "irrelevant"


def test_architect_without_implementation_is_unknown(row):
    result = classify(dict(row, title='Senior AI Platform Architect', description='Set architectural strategy and prepare governance recommendations.'))
    assert result.role == "unknown" and result.relevance != "relevant"


def test_german_hands_on_technical_lead(row):
    result = classify(dict(row, title='Senior Software Engineer / Technical Lead', description='Du gestaltest Backend-Architekturen und setzt diese Konzepte selbst um, vom Proof of Concept bis zum produktionsreifen Feature.'))
    assert result.role == "tech_lead"
