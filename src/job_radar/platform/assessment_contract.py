"""Request-specific assessment schemas and compact, source-bound stage handoffs."""
from copy import deepcopy
import re

from .models import Assessment, derived_criterion, neutral_requirement
from .providers import strict_schema


def requirement_values(criterion, settings):
    return ['met', 'unmet', 'unknown'] + (['not_applicable'] if neutral_requirement(criterion, settings) else [])


def assessment_schema(settings, passages):
    schema = Assessment.model_json_schema()
    finding = schema['$defs'].pop('Finding')
    schema['$defs']['PassageReferences'] = {
        'type': 'array', 'maxItems': 5,
        'description': 'At most 5 unique passage IDs supporting this finding. For not_applicable, cite 1 representative posting passage (e.g. p1).',
        'items': {'type': 'string', 'enum': list(passages)},
    }
    criteria = {}
    for criterion in settings.ai_criteria():
        variant = deepcopy(finding)
        props = variant['properties']
        props.pop('criterion_id')
        props['evidence'] = {'$ref': '#/$defs/PassageReferences'}
        if criterion.kind == 'requirement':
            props['value'] = {'type': 'string', 'enum': requirement_values(criterion, settings)}
        elif criterion.kind == 'label':
            props['value'] = {'type': ['string', 'null'], 'enum': [*criterion.options, None]}
        else:
            props['value'] = {'type': ['number', 'null'], 'minimum': 0, 'maximum': 10}
        criteria[criterion.id] = variant
    # Required object properties enforce exactly one answer per criterion even
    # on routes that do not support array cardinality constraints.
    schema['properties']['findings'] = {
        'type': 'object', 'properties': criteria,
    }
    posting_refs = [ref for ref in passages if re.fullmatch(r'p[1-9][0-9]*', ref)]
    schema['$defs']['BenefitFlag']['properties']['evidence'] = {
        'type': 'array', 'maxItems': 3,
        'description': 'At most 3 unique posting passage IDs (p1+); use [] when value is unknown.',
        'items': {'type': 'string', 'enum': posting_refs or ['none']},
    }
    if not settings.product_anti_interests.strip():
        schema['properties'].pop('product_caution')
    schema['properties'].pop('summary', None)
    for field in ('provider', 'model', 'stage'):
        schema['properties'].pop(field)
    schema['properties'].pop('issues', None)
    schema['properties']['position_summary']['description'] = 'One direct role overview, below 200 characters, without candidate fit or boilerplate.'
    schema['properties']['fit_summary']['description'] = 'Two or three concise sentences of candidate fit, below 70 words.'
    return strict_schema(schema)


def assessment_from_wire(parsed, settings):
    """Convert the generation contract to the durable, list-based domain model.

    Existing array-shaped answers remain subject to exact-ID/type validation;
    this also supports older offline fixtures and provider responses in flight.
    """
    if not isinstance(parsed, dict):
        return parsed
    parsed = deepcopy(parsed)
    findings = parsed.get('findings')
    derived = {c.id for c in settings.active_criteria() if derived_criterion(c)}
    if isinstance(findings, dict):
        expected = {c.id for c in settings.ai_criteria()}
        if not expected <= set(findings) <= expected | derived or any(not isinstance(v, dict) or 'criterion_id' in v for k,v in findings.items() if k not in derived):
            raise ValueError('Expected exactly one object for every active criterion.')
        parsed['findings'] = [dict(findings[c.id], criterion_id=c.id) for c in settings.ai_criteria()]
    elif isinstance(findings, list):
        parsed['findings'] = [f for f in findings if not isinstance(f, dict) or f.get('criterion_id') not in derived]
    return parsed


def validate_findings(assessment, settings):
    expected = {c.id: c for c in settings.ai_criteria()}
    ids = [f.criterion_id for f in assessment.findings]
    if len(ids) != len(expected) or set(ids) != set(expected):
        raise ValueError('Expected exactly one finding per active criterion.')
    for finding in assessment.findings:
        criterion = expected[finding.criterion_id]
        value = finding.value
        if criterion.kind == 'requirement':
            valid = value in requirement_values(criterion, settings)
        elif criterion.kind == 'label':
            valid = value is None or value in criterion.options
        else:
            valid = value is None or type(value) in {int, float} and 0 <= value <= 10
        if not valid:
            raise ValueError('Finding value does not match its criterion type.')


def compact_prior(assessment, settings, passages):
    """Only exact current passage references survive; never re-send source copies."""
    aliases = {ref: ref for ref in passages}
    aliases.update({f'[{ref}] {text}': ref for ref, text in passages.items()})
    omitted = {'provider', 'model', 'stage', 'summary', 'issues'}
    if not settings.product_anti_interests.strip():omitted.add('product_caution')
    result = assessment.model_dump(exclude=omitted)
    active = {c.id for c in settings.ai_criteria()}
    result['findings'] = [f for f in result['findings'] if f['criterion_id'] in active]
    for item in [*result['findings'], result['bonus'], result['equity'], *([result['product_caution']] if 'product_caution' in result else [])]:
        item['evidence'] = list(dict.fromkeys(aliases[ref] for ref in item['evidence'] if ref in aliases))
    return result


def criterion_evidence_keys(criteria):
    names = {c.id for c in criteria}
    # Separate from both user IDs and the __benefit_/__product_ namespaces.
    return {c.id: '__criterion_evidence_' + c.id if c.id + '__evidence' in names else c.id + '__evidence'
            for c in criteria}


def posting_incomplete(text):
    return len(text) >= 48000 or bool(re.search(r'(?:…|\.\.\.)\s*$', text))
