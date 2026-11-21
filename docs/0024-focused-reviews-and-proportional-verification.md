# 0024: Focused reviews and proportional verification

- Status: Accepted
- Date: 2026-11-12
- Supersedes the review breadth and repeated verification policy in [0008](0008-reviewed-public-deployment.md).
- Reviewer scope extended by [0091](0091-agent-reviews-codex-and-antigravity.md) to allow focused reviews from Antigravity as well as Codex.

## Context

Separate comprehensive reviewer runs and repeated validation dominated development time, including a second lengthy review after a wording fix. The user requested faster routine changes and complete code reviews on demand. Exact-head review records, required PR checks and the production release guard already operate independently of review breadth.

## Decision

The current subscription-authenticated Codex agent reviews the PR diff and directly affected behavior and interfaces. Inspect security, tenant boundaries, fault tolerance, persistence/migrations and deployment when affected, following dependencies as needed. Resolve blocking findings. Full codebase audits and separate reviewer processes run only when requested by the user. Reviews continue through the existing ChatGPT subscription, without AI API billing.

Review and record the final exact PR head. Follow-up commits need a focused delta review and checks for affected interactions. Reuse prior review and test evidence only while the relevant code, dependencies and configuration remain unchanged. Reports name their scope, base/prior reviewed SHAs, checks and reused evidence. They identify a focused self-review accurately. Never copy a passing status to a new, unreviewed head.

Run affected tests locally and rely on required PR CI for the full offline suite, packaging and Compose validation. Run a full local suite when broad changes, failures or unavailable CI justify it. Use browser tests for changed flows. Documentation-only changes need content/link checks without local application builds or development deployments. Repeat passed checks only after relevant changes, failures or unresolved concerns.

Preserve branches and PRs, exact-head `codex-review` records, required CI and the fail-closed production gate. Main-push CI and automatic releases remain unchanged. The release guard accepts an honest focused review record; no guard reinstall or application configuration change is required.

## Consequences

Routine work avoids separate reviewer startup and duplicate validation. Review scope follows the change, and unchanged evidence can carry forward with its identity recorded. This does not provide an independent whole-codebase audit on each PR. A requested full audit remains a separate task with an explicit scope. Security, data preservation and account isolation still require appropriate focused checks when touched.
