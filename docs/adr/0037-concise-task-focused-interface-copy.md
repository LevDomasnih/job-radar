# 0037: Concise, task-focused interface copy

Status: Accepted

Date: 2026-11-13

## Context

The mobile authentication cleanup exposed a wider problem: most workspace views repeated their heading in a subtitle, displayed a technical route caption, and explained obvious controls in paragraphs. Settings repeated policy and confirmation instructions per form. These additions increased scrolling without helping users choose an action.

## Decision

Use one task heading and clear labels. Remove decorative route captions, footer slogans, redundant privacy branding, repeated descriptions and instructions such as choosing fields and saving a form. Preserve employer names, dates, counts, states, evidence passages, errors and recovery actions. Onboarding asks for the profile; optional integrations remain available through Connections instead of noninteractive preview cards.

Keep concise explanations where the consequence is otherwise unclear: annual salary matching, unknown evidence, weight recalculation, provider data sharing, spending confirmation/reservations, queue exceptions, personal versus sourced company notes, shared administrator edits, password sign-out and account approval. Keep posting claims visibly unverified. Shorten repeated model-confidence disclaimers without presenting confidence as measured accuracy.

Show longer session limits in an expandable section on Account, and retain advanced job-age/group-destination details in their existing disclosures. Keep destructive confirmation prompts and explicit duplicate-email/message consent. Required input labels, constraints, field names, form actions, CSRF, authentication/admission rules and account ownership are unchanged. Only the approval-status messages change in route code; no processing logic changes.

## Consequences

The interface needs less reading and scrolling while retaining information needed for informed actions. Detailed procedures remain in project documentation. Presentation checks compare rendered form contracts with the previous release, exercise mobile/desktop layouts and text enlargement, and reuse existing workflow tests. No schema, environment, provider or dependency changes are required.

Evidence: [interface copy verification](../../reports/interface-copy-verification-2026-11-13.md).
