# 0009: Monochrome interface with semantic accents

- Status: Accepted; typography superseded by [0029](0029-readable-typography-and-lightweight-checks.md), font loading by [0030](0030-stable-font-loading.md), authenticated header removed by [0078](0078-settings-exports-without-top-bar.md)
- Date: 2026-11-08
- Extends [0007](0007-python-dashboard-and-private-compose.md); updates its presentation without changing the web stack.

## Context

The user requested the reusable personal-infra visuals adapted and committed to Job Radar, a black-and-white UI, red/green/yellow accents on important states, and console-like typography.

## Decision

Adapt the pinned Home/Links visual guide into this repository's `visuals/`. Share its dark surface palette, thin borders, quiet window header and accessible controls. Bundle JetBrains Mono with its OFL license for body/chrome; use system sans for headings and long job titles. Keep icons, fonts and CSS local.

Separate theme tokens from component/layout CSS. Use explicit status and score macros for green positive, yellow uncertain/active, red failure/exclusion, and gray unknown/neutral. Score colors are visual thresholds only; no ranking or eligibility behavior changes. Preserve server-rendered forms, CSRF, tenant boundaries and write-only secrets. Make mobile account/logout controls accessible and keep run usage tables in content rather than the breadcrumb.

## Consequences

The dashboard shares the personal site's visual family while supporting dense job data and configurable forms. No JavaScript framework, CDN or additional build pipeline is needed. Local font files add a small static payload and require retaining their license. Browser verification must include authenticated desktop/mobile views, unknown/pending/failure states, keyboard access, long content and packaged assets.
