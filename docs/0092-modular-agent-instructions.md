# 0092: Modular agent instructions and size guardrails

- Status: Accepted
- Date: 2026-11-21

## Context

`AGENTS.md` grew to ~80 KiB (304 lines) by appending chronological summaries for ~75 ADRs, including pre-launch migration and compatibility clauses already superseded by [0068](0068-prelaunch-current-contract-and-schema.md). Both Codex (32 KiB default project-doc cap) and Antigravity (~24 KiB auto-loaded rule cap) truncated the file before reaching working commands, UI standards and branch/review/deployment instructions.

## Decision

Refactor agent instructions into a portable, vendor-neutral two-tier layout:

1. **Slim root `AGENTS.md` (<= 16 KiB)**: keeps the pre-launch contract, branch/commit/review/deployment rules, working commands, proportional verification, core cross-cutting invariants, compact architecture map, subsystem guide routing table and maintenance conventions at the top where no agent truncates them.
2. **Current-state subsystem guides under `docs/agents/*.md`**: six focused guides (`auth-and-security`, `profile-and-search`, `evaluation-and-tracking`, `notifications-and-worker`, `web-and-ui`, `legacy-cli`) describing live contracts with links to governing ADRs. Future changes edit the matching guide **in place** instead of appending chronological bullets to root `AGENTS.md`, while immutable ADRs remain in `docs/NNNN-*.md` and `docs/index.md`.
3. **Tiny subdirectory `AGENTS.md` pointers (<= 1 KiB each)** in `src/job_radar/web/AGENTS.md` and `src/job_radar/platform/AGENTS.md` for hierarchical discovery by Codex and Antigravity without duplicating content.
4. **Automated guardrail test (`tests/test_agents_docs.py`)**: verifies the root `AGENTS.md` <= 16 KiB budget, subdirectory pointer <= 1 KiB budget, complete routing of `docs/agents/*.md` from root `AGENTS.md`, and zero broken relative links across all agent instruction files.

## Consequences

Both Codex and Antigravity load the complete root workflow and cross-cutting invariants on every turn without truncation, and read only the targeted ~4–7 KiB domain guide needed for the subsystem being modified. Superseded pre-launch clauses stay preserved in their historical ADRs without polluting live instructions.
