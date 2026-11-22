"""Request-specific assessment schemas and compact, source-bound stage handoffs."""
from copy import deepcopy
import re

from .models import Assessment, neutral_requirement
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
    variants = []
    for criterion in settings.active_criteria():
        variant = deepcopy(finding)
        props = variant['properties']
        props['criterion_id'] = {'type': 'string', 'enum': [criterion.id]}
        props['evidence'] = {'$ref': '#/$defs/PassageReferences'}
        if criterion.kind == 'requirement':
            props['value'] = {'type': 'string', 'enum': requirement_values(criterion, settings)}
        elif criterion.kind == 'label':
            props['value'] = {'type': ['string', 'null'], 'enum': [*criterion.options, None]}
        else:
            props['value'] = {'type': ['number', 'null'], 'minimum': 0, 'maximum': 10}
        variants.append(variant)
    # Empty rubrics remain valid; an impossible item schema plus maxItems=0
    # cannot invent an unknown criterion or require an empty anyOf.
    schema['properties']['findings'] = {
        'type': 'array', 'minItems': len(variants), 'maxItems': len(variants),
        'items': {'anyOf': variants} if variants else {'type': 'null'},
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
    return strict_schema(schema)


def validate_findings(assessment, settings):
    expected = {c.id: c for c in settings.active_criteria()}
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
    result = assessment.model_dump(exclude=set() if settings.product_anti_interests.strip() else {'product_caution'})
    active = {c.id for c in settings.active_criteria()}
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
