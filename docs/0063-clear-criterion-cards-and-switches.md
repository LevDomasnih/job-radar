# 0063: Clear criterion cards and switches

Status: Accepted

Enhanced switch saving and disclosure wording superseded by [0064](0064-direct-cv-upload-and-in-place-switches.md). Native forms remain the fallback.

Date: 2026-11-16

## Context

Criterion cards presented machine-like type labels, names, redundant Enabled/Disabled tags and large inverse-action buttons at the same visual level. Users could not readily see a criterion's purpose or its effect on automation.

## Decision

Make the stored criterion name the card heading. Below it, use plain type labels: Must-have check, Match rating (0–10), or Position label (does not affect Match). Show a short purpose preview, using reviewed wording only for exact known built-in instruction/type/ID combinations. Customized/default and private rules preview their actual text, bounded to 220 characters; the complete rule stays available in the editor. Never rewrite a private rubric or use a stale built-in summary after it changes.

Use one top-right submit button with switch semantics, a stable accessible name, `aria-checked`, visible thumb position, meaningful green on-state, focus treatment, forced-color support and at least a 48px touch target. It uses the existing owner/CSRF-protected explicit toggle POST with ordinary native keyboard/form behavior, including without JavaScript. Remove the visible state tag and separate enable checkbox from existing rule editors. Editing fields keep the current server-side switch state via an explicit form marker, including when the editor was opened before a toggle; legacy forms retain their previous contract. A missing default stays disabled unless explicitly enabled. New custom rules retain a single Use this criterion checkbox.

Keep full editing under Edit rules. Use clearer Type options, What to evaluate and Possible labels field labels. Retain the three-sentence explanation of automation, privacy and run snapshots. Preserve custom names, kinds, IDs, instructions, weights, default/custom ownership, historical runs, semantic keys and all ranking behavior. No migration, implicit pipeline/AI request or notification.

## Consequences

Users can scan names and purpose, distinguish selection checks from scores and labels, and toggle use from a consistent location. Native POST navigation and existing unsaved-form guards remain in place. Switch state no longer competes with a second editor control. Presentation remains local, responsive, readable at 200% text and compatible with keyboard/high-contrast use.

Extends [0047](0047-private-default-and-custom-criteria.md) without changing the criteria model or automation contract.
