# 0070: Restrained semantic color accents

Status: Accepted

Date: 2026-11-18

## Context

The user approved the [color accent proposal](../../visuals/color-accents-proposal.md), using Emotional Damage as a reference while retaining Job Radar's black/white surfaces and current fonts. Existing templates used broad color-name mappings that treated routine work, disabled choices and application stages as outcomes, and repeated application-outcome colors in several places.

## Decision

Keep the existing neutral tokens, bundled JetBrains Mono, system-sans headings, control geometry and white focus rings. Store four semantic accent values only in `theme.css`: sage positive `#97C77B`, ochre notice `#E0BC70`, peach review `#E79C70` and coral negative `#FF4D5A`. Derive 8% tinted status surfaces in `app.css`, with gray borders. Notices keep off-white body text, a subtle tint and one 2px accent rail; long content and ordinary cards stay monochrome.

The existing `_components.html` macros own context-specific status-to-tone mappings and numeric presentation thresholds. Operations, assessments, application outcomes, connection checks, account admission and individual requirements use explicit contexts. Unknown status values fall back to gray. The application outcome macro is shared by Tracking, position actions and the application panel. Charts use the same outcome mapping; neutral offer-declined segments use a small hatch so they remain distinguishable from withdrawn segments sharing ochre. Funnel stages stay gray. There are no decorative gradients, ambient glows, new libraries, remote assets or token-generation pipeline.

Green/red identify positive and negative outcomes, confirmed known evidence and explicit failures. Ochre identifies informational notifications and neutral closures. Orange identifies human review, uncertainty or intervention. Routine queued/running/sending/reserved states, active application stages, switches, intentional pauses and disabled choices remain neutral. The original gray treatment for missing and saved unchecked connections is superseded by [0081](0081-single-column-connections-and-status-colors.md): missing uses ochre and saved unchecked uses peach; an unavailable check needing intervention is orange.

Keep existing numeric thresholds: >=8 positive, >=5 notice, lower known values negative and unknown gray. Pending, stale and review states suppress headline score color while preserving the number; zero remains zero. Optional missing evidence and evidence coverage remain informational gray. A required unknown is orange. Colors do not change scoring, eligibility, coverage, exclusion, manual outcomes, retry/budget policy, paid cache keys, run snapshots or notifications.

Maintain the [visual guide](../../visuals/design-guide.md), [local component reference](../../visuals/reference.html) and this decision alongside the implementation. Shared CSS and templates remain the implementation; do not copy palette values into feature templates or JavaScript. The existing UI asset revision changes automatically with the stylesheets, forcing a complete document load when a browser has an incompatible revision.

## Consequences

Color is concentrated on labels, symbols, selected numbers and exceptions. Navigation and primary controls retain their monochrome hierarchy. Status-heavy history can show several accents because each has a stable meaning. Text, numeric values, switch position and chart labels carry meaning independently of hue. Forced-color styles preserve borders and the patterned series distinction; keyboard focus and native form behavior remain.

Verification uses synthetic accounts and mocked assessments, existing native/browser workflows and targeted presentation regressions. Contrast, 320px/desktop reflow, enlarged text, keyboard switching and forced colors are checked on rendered components. No production data is copied into development and no paid provider or notification test is required.
