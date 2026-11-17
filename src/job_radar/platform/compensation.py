"""Comparable base-pay targets and descriptive posting benefits. No external calls."""
import math
import re

# Deliberately narrow: an explicit base label, currency, amount/range and annual
# period must occur together. Upstream unlabelled ranges remain untrusted.
_NUMBER = r'\d(?:[\d.,]*\d)?(?:\s*[kK])?'
_CURRENCY = r'(?:EUR|USD|GBP|€|\$|£)'
_AMOUNT = rf'(?P<currency1>{_CURRENCY})?\s*(?P<lower>{_NUMBER})(?:\s*(?:-|–|—|to|bis)\s*(?P<currency_range>{_CURRENCY})?\s*(?P<upper>{_NUMBER}))?\s*(?P<currency2>{_CURRENCY})?'
_BASE = r'(?:base\s+(?:salary|pay)|Grundgehalt)'
_ANNUAL = r'(?:per\s+(?:year|annum)|annually|yearly|p\.?\s*a\.?|pro\s+Jahr|jährlich)'
_PAY = re.compile(rf'(?:(?P<annual>annual|yearly|jährliches)\s+{_BASE}|{_BASE})\s*(?:is|of|:)?\s*{_AMOUNT}(?:\s*(?P<period>{_ANNUAL}))?', re.I)


def _number(value):
    value = value.strip().lower()
    kilo = value.endswith('k')
    value = value.removesuffix('k').strip()
    if re.fullmatch(r'\d{1,3}(?:[.,]\d{3})+', value):
        value = value.replace(',', '').replace('.', '')
    elif re.fullmatch(r'\d+(?:[.,]\d{1,2})?', value):
        value = value.replace(',', '.')
    else:
        raise ValueError('Ambiguous salary amount')
    return float(value) * (1000 if kilo else 1)


def target_with_evidence(metadata, passages, target, currency):
    pay = base_target(metadata, target, currency)
    if pay['value'] is not None:
        return pay, ['p0']
    posting = [(key, value) for key, value in passages.items() if re.fullmatch(r'p[1-9][0-9]*', key)]
    posting.sort(key=lambda item: int(item[0][1:]))
    text = ''.join(value for _, value in posting)[:48000]
    claims = list(_PAY.finditer(text))
    # Conflicting/repeated pay clauses need a person to establish applicability.
    if len(claims) != 1:
        return pay, []
    claim = claims[0]
    before, after = text[max(0, claim.start()-40):claim.start()], text[claim.end():claim.end()+40]
    if (re.search(r'\b(?:not|no|estimated|example|hypothetical|minimum|at least|from|starting)\s*(?:an?\s*)?$', before, re.I)
            or re.match(r'\s*(?:\+|or more|and up|per\s+(?:month|hour|day|week)|monthly|weekly|pro\s+(?:Monat|Stunde|Tag|Woche))', after, re.I)
            or re.search(r'\b(?:B2B|freelance|contractor|invoicing)\b', before + claim[0] + after, re.I)
            or re.match(r'\s*\(\s*(?:up to|from|at least)', after, re.I)):
        return pay, []
    if not (claim['annual'] or claim['period']):
        return pay, []
    codes = {'€': 'EUR', '$': 'USD', '£': 'GBP'}
    currencies = {codes.get(c.upper(), c.upper()) for c in (claim['currency1'], claim['currency_range'], claim['currency2']) if c}
    if currencies != {currency}:
        return pay, []
    try:
        lower = _number(claim['lower'])
        upper = _number(claim['upper']) if claim['upper'] else lower
    except ValueError:
        return pay, []
    # A lower endpoint may omit k when the upper endpoint supplies it.
    if claim['upper'] and claim['upper'].lower().endswith('k') and not claim['lower'].lower().endswith('k') and lower < 1000:
        lower *= 1000
    pay = base_target(dict(salary_kind='base', salary_period='year', salary_currency=currency,
                           salary_min=lower, salary_max=upper), target, currency)
    refs, offset = [], 0
    for key, value in posting:
        if offset < claim.end() and offset + len(value) > claim.start():
            refs.append(key)
        offset += len(value)
    return pay, refs if pay['value'] is not None else []

BENEFIT_INSTRUCTIONS = {
    'bonus': 'Does this vacancy offer a cash bonus, variable pay, commission or profit-sharing payment in addition to base salary? Conditional eligibility counts as yes; explain the condition. No requires explicit absence. Bonus points, signing an employment contract, pension contributions, general perks and stock awards do not establish a cash bonus.',
    'equity': 'Does this vacancy offer employee shares, stock options, RSUs, an ESOP/VSOP or a comparable ownership award? Conditional eligibility counts as yes; explain the condition. No requires explicit absence. Diversity/equity/inclusion, equity markets, company ownership or capitalization, public listing and building stock-trading software do not establish an employee equity award.',
}


def base_target(pay, target, currency):
    """A range qualifies if its upper bound reaches the target, or starts above it.

    Unspecified/total/monthly/foreign pay is never promoted to annual base pay.
    A lower bound alone below the target cannot prove a below-target maximum.
    """
    unknown = {'value': None, 'confidence': 0, 'reason': 'Comparable annual base pay in your target currency is not established.'}
    if target <= 0:
        return unknown | {'reason': 'Set a minimum base salary target to enable this rating.'}
    if pay.get('salary_kind') != 'base' or pay.get('salary_period') != 'year' or pay.get('salary_currency') != currency:
        return unknown
    lower, upper = pay.get('salary_min'), pay.get('salary_max')
    if any(value is not None and (type(value) not in {int, float} or not math.isfinite(value) or value < 0) for value in (lower, upper)):
        return unknown
    if lower is not None and upper is not None and lower > upper:
        return unknown
    if upper is None and (lower is None or lower < target):
        return unknown | {'reason': 'The disclosed lower bound does not establish whether the salary can reach your target.'}
    meets = (upper if upper is not None else lower) >= target
    return {'value': 10.0 if meets else 0.0, 'confidence': 1,
            'reason': 'Your minimum base salary target is within or below the disclosed range.' if meets else 'The disclosed annual base salary maximum is below your target.'}
