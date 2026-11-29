# 0066: Known-evidence ranking and default checks

Status: Accepted

Date: 2026-11-17

## Context

The weighted average already omitted unknown ratings, but a minimum evidence-coverage threshold could still hide Match. Missing salary, equity or product details should not penalize otherwise assessable positions. The equal default weights also overstated product preferences relative to concrete technical fit. Language uncertainty was coupled to Location fit, and the optional education check could request review even when no qualification was required.

## Decision

For current accounts, calculate Match as the sum of known numeric ratings multiplied by their weights, divided by the sum of those known weights. Unknown values and zero-weight ratings contribute nothing. A real zero remains evidence. If no positive-weight rating is known, there is no Match score. Evidence coverage and provisional status remain informational, without a minimum-coverage control or scoring gate. Unknown or unmet must-have checks still require review; the existing explicit automatic-exclusion preference remains separate.

Set untouched defaults to Technical fit **4**, Salary target fit **2**, Product interest **1**. Equity availability remains an opt-in rating with weight **1**; bonuses remain a separate flag. Add concrete technical/product rating anchors. Salary retains the comparable annual base-pay target rule: 10 when the target is reached, 0 when a known upper bound is below it, otherwise unknown. Product interest is dormant without a configured preference. Do not introduce company reputation, culture or career-growth predictions.

Add a separate default Language requirements check. It uses selected working languages and explicit CV/additions; language/proficiency omissions request human confirmation, never automatic exclusion or skipping the brief. Built-in Location fit and Role fit do not absorb language uncertainty. Keep Education requirements disabled by default and honor stated equivalent professional experience. For the exact stock language/education instructions, both AI stages may return `not_applicable` when the complete supplied posting states no mandatory requirement of that kind. This neutral state is neither proof of qualification nor a numeric rating. It requires posting references and is disallowed when the evaluator truncates the posting; missing evidence for a stated requirement remains unknown. Custom must-have rubrics retain met/unmet/unknown.

Rename the stock Specialization label to Type of work and broaden its options and Product category. Labels never affect Match. Keep profile-driven Role fit, selected destination/attendance checks and the legacy CLI's explicit engineering rules.

Migration 032 changes only current `user_settings`. It introduces matching policy 2, upgrades exact unchanged built-in rubrics/anchors/names/options, and changes stock weight 1 to the new default while preserving other weights and every enabled flag. Custom edits and colliding language IDs are preserved. A new language check is appended only below the 30-criterion bound. Missing older defaults stay absent. Do not change timestamps, histories, queued settings, source records, CVs, notes, credentials, spending, schedules or deliveries.

Serialized settings lacking a matching-policy marker use policy 1, preserving the old coverage behavior and paid-key shape for frozen work. New settings default to policy 2. Changed requirement prompts/validation use an explicit `requirement_policy: 2` semantic marker in both stage configurations, rather than invalidating every legacy run through a global version bump. Pure weight, coverage and equity-preference changes remain outside paid keys. Built-in rubric changes invalidate current assessments normally; nothing starts paid reevaluation automatically.

## Consequences

Incomplete postings can have a useful Match score based on limited evidence. The separate coverage figure shows that limitation; a high score is not a claim that all details are known. Numeric unknowns do not block selection, but unresolved must-have checks still do. Existing user customizations and frozen results remain reproducible. Migration and deployment enqueue no work or notifications.

Refines ranking defaults in [0035](0035-posting-fit-without-company-or-growth-scores.md), optional education in [0052](0052-focused-preferences-and-education.md), and language handling in [0061](0061-shared-working-and-posting-languages.md). Prior archived records remain unchanged.
