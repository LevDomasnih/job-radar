# 0085: Single-column setup and account pipeline status

Status: Accepted  
Date: 2026-11-19

## Context

Overview's missing configuration groups expanded into three columns on wide screens. The bottom card's green Worker online badge described shared infrastructure even when the owner lacked a CV, role, required AI credential or execution choice. This made service availability look like account readiness.

## Decision

Stack both missing and disclosed ready-setting groups in one column at every viewport width. Preserve group headings, individual links, automatic disabled checkboxes, the collapsed Ready settings disclosure and the existing source-of-truth readiness rules.

Rename the operational card **Pipeline & budget**. Replace the worker heartbeat badge with account-specific status. Incomplete saved setup takes priority and shows an ochre Setup incomplete badge, missing-setting count and Finish setup link to the focusable checklist heading. Automatic owners see waiting-for-setup text; an administrator hold remains explicit even while setup is unfinished.

When saved setup is complete, show an intentional automatic hold, current owner run, actionable recorded failure, manual-only choice, scheduler block, first pending run or exact hourly/daily cadence and next-run time as applicable. Routine modes, pending/running work and intentional pauses stay neutral. Recorded failures use coral, incomplete setup and automatic blockers ochre. Keep the existing failure banner, active-run action, budget/held-cost precision, latest history and all private destinations. Display the shared heartbeat in Administration → Operations and preserve existing Runs diagnostics; Overview does not query or display the shared heartbeat.

The OpenRouter checklist row says Saved · not verified until a successful metadata check exists for that exact credential revision, then Checked. A saved key never establishes current provider credit; retain that explanation and existing explicit-check flow. Expose only already-computed, revision-bound check statuses to the presentation layer. Do not perform provider requests, change admission, require new checks or mutate configuration during a GET.

## Verification and consequences

Exercise missing setup with a live shared heartbeat, owner isolation, manual/automatic modes, pending first runs, administrator holds, active runs and recorded failures. Verify current versus stale credential check revisions. Browser checks cover 320px native, 375px WebKit and desktop, both checklist disclosures, native Finish setup focus and 200% font enlargement. No migrations, paid semantic changes, automatic work, retries, provider checks or notification sends are introduced. Existing first-run scheduling and run-admission checks remain authoritative.

This supersedes the checklist's multi-column presentation in [0077](0077-reusable-guide-and-overview-configuration.md) and the former Automation & budget card's worker badge under [0080](0080-overview-workflow-sections.md). Other overview sections and operational history remain unchanged.
