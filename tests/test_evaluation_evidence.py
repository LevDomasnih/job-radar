import json

import httpx
import pytest

from job_radar.platform.evaluation import Evaluator, JobAssessmentError, context, validated
from job_radar.platform.models import Assessment, Criterion, Finding, Settings, score


@pytest.mark.parametrize('value', [False, True, 0, 0.0])
@pytest.mark.parametrize('stage', ['text', 'jev'])
@pytest.mark.parametrize('field', ['rating', 'confidence'])
def test_provider_booleans_cannot_become_ratings_but_numeric_zero_is_real(row, value, stage, field):
    settings = Settings(criteria=[Criterion(id='fit', name='Fit', kind='rating', instructions='Compare explicit technical scope.')])
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('No provider request'))) as client:
        evaluator = Evaluator(None, None, 'owner', 'run', settings, client=client)
        rating = value if field == 'rating' else 0
        confidence = value if field == 'confidence' else .99
        response = {'answers': {
            'fit': {'score': rating, 'confidence': confidence},
            'fit__evidence': {'choice': 'p1', 'confidence': .99}
        }} if stage == 'jev' else {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({
            'findings': [{'criterion_id': 'fit', 'value': rating, 'confidence': confidence, 'evidence': ['p1']}]
        })}}]}
        evaluator.request = lambda *_: response
        if type(value) is bool:
            with pytest.raises(JobAssessmentError, match='no result was accepted'):
                getattr(evaluator, stage)(context(row, settings))
        else:
            result = getattr(evaluator, stage)(context(row, settings))
            assert result.findings[0].value == 0
            assert score(result.model_dump(), settings)['match'] == 0


@pytest.mark.parametrize("pay", [
    {}, {"salary_currency": "PLN", "salary_period": "month", "salary_kind": "base", "salary_min": 22000},
    {"salary_currency": "EUR", "salary_period": "year", "salary_kind": "unspecified", "salary_min": 120000},
    {"salary_currency": "EUR", "salary_period": "year", "salary_kind": "total", "salary_max": 150000},
    {"salary_currency": "EUR", "salary_period": "year", "salary_kind": "base"},
])
def test_incomparable_pay_cannot_become_a_rating(row, pay):
    settings = Settings(salary_min=105000)
    result = Assessment(findings=[Finding(criterion_id="compensation_fit", value=2, confidence=.99, evidence=["p0"])])
    result = validated(result, settings, context(row | pay, settings)["passages"])
    finding = next(f for f in result.findings if f.criterion_id == "compensation_fit")
    assert finding.value is None and finding.confidence == 0


def test_matching_annual_base_pay_can_be_rated(row):
    settings = Settings(salary_min=105000)
    job = row | {"salary_currency": "EUR", "salary_period": "year", "salary_kind": "base", "salary_min": 120000}
    result = validated(Assessment(findings=[Finding(criterion_id="compensation_fit", value=8, evidence=["p0"])]), settings, context(job, settings)["passages"])
    assert next(f for f in result.findings if f.criterion_id == "compensation_fit").value == 10




def test_metadata_alone_cannot_confirm_hiring_eligibility(row):
    settings = Settings(salary_min=105000)
    # Structured discovery location metadata may support positive location fit,
    # but p0 alone can never establish a location mismatch (unmet).
    for value, refs, expected in [("met", ["p0"], "met"), ("unmet", ["p0"], "unknown"), ("met", ["p1"], "met")]:
        result = validated(Assessment(findings=[Finding(criterion_id="location", value=value, confidence=.99, evidence=refs)]), settings, context(row, settings)["passages"])
        assert next(f for f in result.findings if f.criterion_id == "location").value == expected
    without_location = row | {"location": "", "countries": []}
    result = validated(Assessment(findings=[Finding(criterion_id="location", value="met", confidence=.99, evidence=["p0"])]), settings, context(without_location, settings)["passages"])
    assert next(f for f in result.findings if f.criterion_id == "location").value == "unknown"


def test_unconfigured_product_interest_is_dormant_but_manual_override_counts():
    settings = Settings(salary_min=105000)
    assessment = Assessment(findings=[Finding(criterion_id="technical_fit", value=8), Finding(criterion_id="career_growth", value=6)])
    result = score(assessment.model_dump(), settings)
    assert result["match"] == 8 and result["coverage"] == .667
    settings.product_interests = "Databases"
    assert score(assessment.model_dump(), settings)["match"] == 8
    settings.product_interests = ""
    assert score(assessment.model_dump(), settings, {"product_interest": 10})["match"] == 8.4
    assert score(assessment.model_dump(), settings, {"product_interest": "unknown"})["match"] == 8
