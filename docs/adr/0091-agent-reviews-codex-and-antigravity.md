# 0091: Agent reviews from Codex and Antigravity

- Status: Accepted
- Date: 2026-11-21
- Extends [0024](0024-focused-reviews-and-proportional-verification.md) and [0008](0008-reviewed-public-deployment.md).

## Context

Development and routine PR reviews now take place with both subscription-authenticated Codex and Antigravity. Requiring every branch to be prefixed `codex/*` and every review to be recorded under the Codex-only wording of `scripts/record-codex-review.py` would either misattribute Antigravity reviews as Codex reviews or block Antigravity-assisted PRs from automatic release.

## Decision

Allow development on descriptive non-`main` branches (for example `codex/*` or `antigravity/*`) and allow focused exact-head PR reviews from either the active subscription-authenticated Codex agent or the active Antigravity agent under the same review scope, delta-review and proportional-verification rules in [0024](0024-focused-reviews-and-proportional-verification.md). Continue without provisioning an AI API key or API-billed GitHub Actions review job.

Record completed reviews honestly using personal-infra's `/opt/personal-infra/scripts/record-agent-review.py --reviewer <codex|antigravity>`, which publishes an `agent-review` GitHub commit status and PR comment (`<!-- agent-review:<sha> -->`) naming the reviewing agent. Legacy `scripts/record-codex-review.py` (`codex-review` status) remains supported for Codex.

The paired infrastructure update (`personal-infra` ADR 0011) updates `scripts/job-radar-release.py` to accept either `agent-review` or legacy `codex-review` on the exact PR head with a matching context marker, while failing closed on any failing or untrusted review status. Production enforces the updated gate only after the root-owned release script is explicitly reinstalled on the VM (`sudo /opt/personal-infra/scripts/install-job-radar-deploy.sh`).

## Consequences

Codex and Antigravity can both execute and honestly attest routine PR reviews with identical exact-head, owner-attestation and CI-check guarantees. Historical `main` commits with `codex-review` remain valid. Before the updated root-owned release guard is installed on the VM, production still requires the legacy `codex-review` status.
