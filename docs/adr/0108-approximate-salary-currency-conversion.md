# 0108: Approximate offline salary currency conversion

- Status: Accepted
- Date: 2026-11-22

## Context

`compensation.base_target()` and `target_with_evidence()` rejected any annual base salary stated in a currency other than the candidate's target currency (e.g., `£100,000–£140,000` against a `EUR 100,000` target), leaving `compensation_fit` as `unknown` and causing the text evaluator to note that foreign salaries could not be compared. Users evaluating international/remote roles expect approximate cross-currency comparison without needing minute-precise live FX feeds.

## Decision

1. **Offline reference FX table (`compensation.EUR_PER_UNIT`, `convert_currency`)**:
   - Maintain a static, deterministic EUR reference rate table for major hiring currencies (`EUR`, `GBP`, `USD`, `CHF`, `CAD`, `AUD`, `NZD`, `SGD`, `PLN`, `SEK`, `NOK`, `DKK`, `CZK`, `JPY`, `INR`, `BRL`, `MXN`, `ILS`, `HKD`, `KRW`) with zero external network calls.
   - Convert disclosed annual base salaries between any two supported currencies before applying the existing upper-bound target rule (`10` if reachable, `0` if known upper bound is below target, `None` otherwise).
   - Explicitly note the approximate converted range and original currency in the `compensation_fit` reason (e.g. `Approximately EUR 118,000–165,200 (converted from GBP 100,000–140,000 at reference rates).`).
   - Keep unsupported currencies, mixed-currency ranges (`EUR 100,000–USD 140,000`), monthly/hourly/B2B/total/unspecified pay, and inverted ranges `unknown`.
2. **Posting text parser & prompt alignment (`compensation.py`, `evaluation.py`, `models.py`)**:
   - Expand `_CURRENCY` in `compensation.py` to recognize all supported currency codes and symbols, accepting any single supported currency per pay claim.
   - Update `evaluation.py` instructions and the default `compensation_fit` rubric in `models.py` so the text model also compares major foreign currencies approximately rather than flagging them as incomparable.

## Consequences

- Foreign-currency annual base salaries (such as GBP, USD, CHF, PLN) now produce deterministic `compensation_fit` ratings with transparent approximate conversion notes, without adding external API dependencies or relaxing non-base/monthly/B2B safety checks.
