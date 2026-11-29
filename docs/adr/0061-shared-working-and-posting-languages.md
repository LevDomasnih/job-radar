# 0061: Shared working and posting languages

Status: Accepted

Date: 2026-11-16

## Context

Separate native posting-language multi-selects and free-form working-language proficiency text are awkward and can disagree. The candidate wants to collect postings in the languages they can work in, with the CV supplying additional evidence during review. Fellowship is unnecessary as a new employment choice.

## Decision

Search preferences has one searchable, themed checkbox selector, **Languages I can work in**, without proficiency fields. It works with keyboard/native checkboxes and without JavaScript. Choices are distinct catalog codes, canonicalized in sorted order, with at most 20 selections. None selected means no source posting-language filter; review can still read explicit CV/additional language information. State stays in the owner settings, never browser storage.

An explicit valid Save adopts `search_preferences.languages`; `None` retains legacy behavior and `[]` deliberately clears filtering. The current language selection overrides every active query, private preset and read-only preview, independent of shared location adoption. Newly generated queries inherit it. A legacy shared-pool account explicitly saving languages captures its existing role queries and retains the old pool through personal membership. GET/deployment never converts settings. Queued runs retain their frozen settings; no SQL migration, implicit generation, run, charge or notification occurs.

Both AI stages receive readable selected working languages alongside the CV/additions. Only explicit mandatory human-language requirements matter; optional languages and programming languages cannot establish a mismatch. Posting/CV language, name, country and nationality never establish proficiency. Missing/ambiguous mandatory language or proficiency evidence is unknown for the enabled Hiring eligibility requirement, with a reason and a brief-stage question, rather than an automatic language exclusion or skipped brief. Custom/disabled criteria remain authoritative. These are model instructions, not deterministic language comprehension guarantees.

Version the opt-in language policy in both paid semantic contexts (`language_policy_version=1`). Retain existing screening/evaluator versions and identical legacy inputs/keys when the new field is absent; selected-language changes invalidate both stages and suggestion drafts. Retired prose/posting fields cannot affect the adopted policy or its keys. Old stale editor saves cannot silently downgrade shared languages. Legacy per-query editing uses the same checkbox component until shared preferences are adopted, then displays a link to the authoritative setting.

Fellowship is absent from new employment choices and rejected on preference/query form submissions. Retain its wire literal for reading historical settings, presets and queued snapshots without destructive rewrites.

Browser verification also revealed delayed location-picker blur races. Ignore stale blur closures after focus returns, retain inline guidance on blur to avoid moving a clicked control, and prevent Enter in a combobox from accidentally submitting the surrounding form when suggestions are absent.

## Consequences

One language selection governs collection and review from the next run without regenerating queries. Source filters can omit postings with missing/incorrect language tags; they do not establish the actual working-language requirement. Unsupported requirements remain reviewable through the existing criteria workflow. No new AI request or source integration is added. Existing privacy, CSRF/origin, bounded forms, owner transactions, unsaved navigation and UI-asset revision guards remain intact.

Extends [0055](0055-explicit-discovery-preferences-and-split-notes.md); supersedes its separate posting/working language editor only.

Current scoring defaults and the separate language/optional education checks are refined by [0066](0066-known-evidence-ranking-and-default-checks.md); archived snapshots retain their original policy.
