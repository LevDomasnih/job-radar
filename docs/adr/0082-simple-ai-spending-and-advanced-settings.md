# 0082: Simple AI spending and advanced settings

Status: Accepted

Date: 2026-11-19

## Context

First-pass screening and the text-model checkbox expose implementation choices without explaining the usual evaluation flow. The user approved keeping the current defaults and moving technical choices out of the main settings view.

## Decision

AI & spending starts with a short summary of the current review mode and visible spending/job limits. The usual summary is “AI reviews jobs against your CV and criteria.” Rules-only and Jev-without-full-review configurations get accurate alternative summaries.

Put text-model selection, screening strategy, screening-model selection, AI review/summaries and automatic-exclusion controls in one native Advanced settings disclosure, closed on ordinary visits. Open it on validation errors so corrections remain reachable. Rename the text-model checkbox to describe criteria review as well as summaries. Keep spending confirmation and uncertain-charge information beside Save; put the reevaluation consequence inside Advanced settings.

Collection's fetch limit lives in Search setup → Advanced, with the label **Postings fetched per query per run** and its own Save collection limit action. Explain that each query/location/work-arrangement variant has its own limit, previously seen postings count, and AI review has a separate limit. Preserve the saved value, default 10 and range 1–100. The explicit owner/CSRF-protected save merges only this limit into live settings, rejects a stale limit and never activates queries or starts work. AI & spending retains spending and evaluation limits; its saves preserve the existing fetch limit.

## Consequences

Saved modes and defaults, native control names/values, owner/CSRF/recent-auth checks and paid-work admission remain unchanged. Controls inside a closed disclosure are still submitted by the existing form. Budget-only saves preserve all evaluation choices, including unchecked checkboxes, and require no reevaluation. No migration, provider call, implicit evaluation or cost increase is introduced. JavaScript still reveals the Jev model only for Jev; without JavaScript the native controls remain available.
