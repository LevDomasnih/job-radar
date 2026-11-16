# Simple CV profile and navigation verification

Date: 2026-11-16. Scope: profile UI, legacy education consolidation, CV-profile AI inputs, redundant navigation controls and directly affected flows. Current subscription-authenticated Codex focused self-review; no independent/full audit or API-billed reviewer.

- Affected offline CV/profile/preferences/generator contracts: **85 passed**, covering both AI stages, optional education, owner/CSRF boundaries, failed-save rollback, legacy frozen snapshots and normalized hash preservation. Separate everyday-workflow/notes suite: **36 passed**.
- Nine unique profile/generator/criteria browser flows passed across 320px native Chromium, 375px WebKit/Chromium and 1440px Chromium. Checks include 200% text reflow, CV picker/drop, flattened controls, ordered tabs, optional textarea saves, explicit source generation/apply and private criterion editing. The mobile generator fixture now opens More before selecting the sidebar link; its final WebKit rerun and profile flow both passed.
- Visually inspected the simplified phone upload control. Native picker, drop, privacy/limits, explicit upload and extracted-text preview remain available; the card and input frames are removed.
- Real isolated Compose HTTP smoke extracted synthetic PDF/DOCX, rejected an active PDF without replacing the current CV, saved additional education and confirmed the absent title/structured-education fields. Web/worker/parser were healthy with separate preview data; the unchanged parser boundary remains networkless, data-less and resource limited.
- JavaScript syntax, changed documentation links and whitespace checks passed. No SQL migration, new dependency, paid provider call, real CV or user notification was introduced.

Existing current title and structured education remain readable for legacy snapshots. CV profiles omit the separate title and normalize optional education for prompts/hash inputs. Education is read from CV during review, without an extra extraction action. Enabling the optional education criterion stays an explicit owner choice. Existing current settings are only consolidated on a successful education save; deployment itself does not rewrite them.

Release gates: exact-head PR CI, focused subscription review, production/local-pilot readiness and preservation verification. File parsing security and extraction limits remain as recorded in [CV verification](private-cv-verification-2026-11-16.md); these controls are not a malware-free certification.
