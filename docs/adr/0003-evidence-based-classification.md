# 0003: Deterministic classification with explicit uncertainty

- Status: Accepted
- Recorded: 2026-11-08

## Context

Source seniority, location and remote-work metadata can be absent or conflict with descriptions. A Germany-based candidate needs Senior, Staff or hands-on Tech Lead opportunities without relocation. Compensation is a preference, and relevant systems work can use unfamiliar languages.

## Decision

Use versioned deterministic rules that return career level, multiple specializations, geographic eligibility, opportunity/work model, preliminary relevance, score, reasons and evidence snippets. Keep interpretations separate from original source fields.

Exclude explicit Principal/Distinguished, primarily people-management, consulting and customer-advisory roles. Require hands-on evidence for Lead titles. Let explicit description restrictions override source remote labels. Keep German employment eligibility three-valued: `eligible`, `ineligible`, `unknown`. A generic Remote label is insufficient; preserve unknown cases and separate Germany hybrid from the relevant remote pool. Do not assume relocation.

Do not automatically reject missing salary, absent seniority metadata or a different backend language. Retain salary currency/period and an unspecified range kind when base/bonus/total distinction is unproven. Never estimate or combine compensation. Bump the classifier version for semantic rule changes and reprocess stored vacancies.

## Consequences

Results are explainable and unknowns survive for later review, but only a limited subset may clear strict remote relevance checks. Regex rules can miss multilingual evidence, over-read generic ownership terms or misunderstand mixed roles. Source location evidence remains preliminary rather than employer confirmation.

Evaluate changes against reviewed descriptions and preserve the difference between a calibration sample and held-out validation. [Decision 0004](0004-quality-evaluation-before-ai.md) describes the quality workflow; [experiment findings](../../reports/experiment-findings.md) record observed false positives and potential false negatives.
