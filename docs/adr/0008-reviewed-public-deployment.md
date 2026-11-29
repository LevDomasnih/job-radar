# 0008: Authenticated public deployment and subscription review

- Status: Accepted
- Date: 2026-11-08
- Extends [0007](0007-python-dashboard-and-private-compose.md), superseding its private-only production topology.
- Review breadth and repeated verification are superseded by [0024](0024-focused-reviews-and-proportional-verification.md); exact-head release gates remain in effect.

## Context

The user requested `jobs.valeriizhyla.com`, automatic main-branch releases, separate development containers and thorough Codex PR reviews through their subscription without AI API billing. The VM already hosts Caddy in an independent repository. The current private GitHub plan rejects branch protection.

## Decision

Keep the private Compose default. Add a production override with fixed HTTPS host/origin, Secure cookies, no published backend port and a web-only alias on Caddy's external network. Accept forwarded client IPs only from explicitly configured proxy CIDRs. Retain the single worker and original persistent database/key. Development uses branch-specific projects, images and independent ignored data.

Run tests on PRs. A subscription-authenticated Codex agent performs and records an exact-head review; no AI API key/job is used. Main-push Actions invokes a restricted SSH release entrypoint. Root-owned infrastructure code verifies the current main SHA and every new first-parent commit's merged PR, review and latest successful checks before building. Existing deployment SHA bootstraps the trusted release anchor. Back up data/key and wait for readiness; refuse to interrupt active work.

## Consequences

The dashboard is publicly reachable with invite-only authentication and no default credentials. Reviews need an authenticated Codex session and explicit owner attestation; they are not unattended API calls. Production rejects unreviewed/direct-push updates even though GitHub's merge button cannot currently be protected. The trusted owner/host remain administrators. Deployment briefly interrupts web service; active work defers release. Automatic data rollback and zero-downtime deployment remain outside scope.
