# 0110: Retire `product_interest` weighted rating while keeping `product_category` and `product_anti_interests`

- Status: Accepted
- Date: 2026-11-22

## Context

Many job postings describe the engineering stack and responsibilities without describing the product in enough detail to score a 0–10 `product_interest` rating, and scraping company websites for product context is out of scope and error-prone. Scoring `product_interest` therefore produced frequent `unknown` values (diluting weighted evidence coverage and marking solid matches provisional) or noisy scores from brief marketing copy while consuming evaluation tokens.

## Decision

1. **Retire `product_interest` from default criteria, weights, evaluation, and Preferences (`models.py`, `evaluation.py`, `profile.py`, `preferences.html`, `setup.py`, `search_setup.py`, `criterion_cards.py`)**:
   - Remove `product_interest` from `default_criteria()` so default Match ratings are **Technical fit (weight 4)** and **Salary target fit (weight 2)** (plus optional **Equity** and any user-created custom criteria).
   - Strip legacy `product_interest` entries from `Settings.criteria` on load (`Settings.unique`) and omit `product_interests` from `Settings.evaluation_config()` while retaining the `product_interests` field on `Settings` for backwards-compatible JSON deserialization.
   - Remove the `Product interests` textarea from `/preferences/products`, leaving `/preferences/products` focused on `Product anti-interests`.
2. **Keep high-signal, non-weighted product signals**:
   - Keep `product_category` as a descriptive, weight-free label (`fintech`, `developer tools`, `energy`, etc.) when established by the posting.
   - Keep `product_anti_interests` (`product_caution`) as an optional human-review caution flag that never alters Match score or coverage.

## Consequences

- Default Match scores and coverage reflect reliable posting-level signals (technical fit and salary target fit) without scraping or sparse-product dilution.
- Existing accounts and historical evaluations deserialize cleanly with zero manual migration required.
