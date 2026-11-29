# 0073: Explicit search choice

Status: Accepted

Date: 2026-11-18

## Context

The automatic checklist distinguished starter queries from a personal search, but accounts still received a backend query automatically. Initialization was presentation state and did not prevent collecting that query. A user must deliberately choose a collection plan, with useful free presets alongside profile generation.

## Decision

Dashboard settings default to an empty search list. Public, Google, administrator and development account creation all use that empty state. Do not infer roles from account creation, profile completion or a visit to Search setup. The independent legacy CLI configuration is unchanged.

Show Current search as Not selected until an explicit choice. Offer ten starter role groups, profile-based generation and manual Advanced editing. Starter selections are native checkboxes with no preselection. A bounded Preview action compiles the selected groups without saving settings, requesting source samples, using AI or creating work. A separate Use this search POST saves precisely those groups and marks initialization in the same transaction, checking the current owner's plan version and the previewed catalog definitions. Adjust in Advanced carries the draft through a native POST without activating it. Location, language, employment and posting-age preferences remain separately owned.

The reviewed starter catalog covers backend, frontend, platform/reliability, data/AI, security, design/research, product/projects, clinical research, business/operations and sales/customer success. Each compiles at most five plain title alternatives, without career-grade, category or compensation filters. Multiword alternatives are quoted. Presets are starting points, not claims of full recall; users can inspect their actual wording and combine up to ten groups. They need no OpenRouter credential or AI budget. Existing private presets, Sol medium generation and Advanced retain their explicit application paths. Saved private plans must still contain at least one query.

Make `workspace_state.search_initialized` authoritative for starting collection or a pipeline. Check it in manual enqueue, schedule admission, Telegram /run and immediately before worker collection. Unchosen accounts make no collection or evaluation request through a pipeline, including queued work that predates this guard. Single-position/bulk review of already discovered positions and explicit notification workflows keep their existing admission rules. All-paused chosen plans remain deliberately paused and can still evaluate previously discovered work.

Migration 003 clears initialization only for the exact historical automatically supplied stock query. Migration 002 inferred acceptance of that query from past collection; this is insufficient evidence of explicit selection. Such accounts must choose or confirm a plan again, including accounts that may previously have deliberately saved that exact stock query because their intent is indistinguishable. Preserve their stored queries, profile, inbox, schedules, paid results and frozen runs. Custom queries remain initialized. Never erase stored search data or reset a historical database. New explicit actions retain initialization normally; the migration runs once.

## Consequences

No new dashboard account receives an active search automatically. Owners can choose free presets, generate a personalized draft, or write their own queries; each path requires an explicit use/save action. Choosing presets does not bypass the CV/target-role requirements for running work. Existing schedules on the stock query wait with a visible search-choice reason rather than silently continuing. No automatic paid request, source expansion, message, setting migration or paid-cache invalidation is introduced by visiting or choosing a plan.

This supersedes the Default starter presentation and presentation-only initialization clause in [0071](0071-automatic-search-setup-checklist.md), extends [0065](0065-profile-first-search-setup.md), and preserves the generator contract in [0072](0072-sol-search-generation.md).
