"""Comparable base-pay targets and descriptive posting benefits. No external calls."""
import math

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
