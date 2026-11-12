# Job Radar UI, UX and account-security review

Date: 2026-11-12. Reviewed deployed application commit: `05c034f3ed996bf41e3f8492a23fab63d843f3cf`. The local runtime source, Compose files and Dockerfile match that deployment.

The visual design is coherent and the core features work. Everyday workflows need fewer steps, better recovery and clearer setup. The public deployment uses HTTPS and the credential-storage basics are in place. The current fixed seven-day session does not meet the requested long-lasting login experience.

## Scope and evidence

- Inspected every web template, the web routes, session/credential storage, relevant account models, browser behavior and production proxy/Compose configuration. Reviewed Telegram command/digest flows in source and existing verification evidence.
- Rendered 12 page states at both 1440×1000 and 390×844 in Chromium: inbox, vacancy, company directory, company profile, preferences, criteria, connections, runs, run results, account, empty filter and error page. Captured 39 screenshots, including viewport captures and a validation error. No horizontal page overflow or browser JavaScript errors occurred in those states. Navigation and tables still have their own horizontal scrolling.
- Exercised login, invitation acceptance, multiple login tabs, status saving, credential saving, invalid preferences, filtered navigation, starting a run and submitting a duplicate run. All changes used a temporary synthetic database, fake credentials and no worker/provider calls.
- Ran 21 focused existing tests for authentication, CSRF/origin checks, secure cookies, login throttling, owner isolation, encrypted/write-only credentials, key persistence/permissions, password-driven session revocation and trusted proxy boundaries. All passed in 14.62 seconds. No complete test-suite or separate reviewer run was needed.
- Verified public HTTP/HTTPS and TLS directly. Inspected production file permissions and aggregate account/job counts without reading secret values. No production account/data/settings changes, paid AI calls or Telegram messages were made.
- Synthetic screenshots and detailed browser observations are under `/tmp/job-radar-ui-ux-review-2026-11-12-bkjionvc/`. Their measurements describe this fixture, not every possible dataset or device.

## Findings and priorities

### 1. High: long-lasting login needs a deliberate session design

`src/job_radar/web/app.py:167` and `:169` set both server expiration and cookie lifetime to 604800 seconds. Activity does not renew expiration (`src/job_radar/platform/store.py:38`). Confirmed with a synthetic secure-cookie session. Sessions survive ordinary application restarts because they live in the persistent database, but expire seven days after sign-in.

There is no keep-signed-in choice, session/device list, revoke-other-sessions control, token-renewal policy or separate recent-authentication gate. Password changes already require the current password and revoke all sessions. Credential edits, Telegram-destination/budget edits and administrator access changes currently rely on the existing session plus CSRF protection.

Proposed policy, not implemented: an explicit trusted-device choice with a 30-day inactivity limit and 90-day absolute lifetime, transparent token rotation, a shorter shared-device option and account controls to revoke sessions. Require recent password confirmation for sensitive credential/access changes and significant spending-limit increases; browsing, application tracking and normal runs should stay friction-free. These durations are a product tradeoff, not an OWASP-prescribed default. Coordinate renewal, concurrent tabs, logout and revocation before extending lifetimes.

References: [OWASP session expiration and renewal](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html#session-expiration), [OWASP reauthentication for sensitive features](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#require-re-authentication-for-sensitive-features).

### 2. High operational priority: the public instance has no accounts

The production database currently has zero users and 232 source vacancies. Its public login shows the first-administrator bootstrap notice. The existing development bot instance has one account and 178 vacancies in its separate database. Development credentials and run IDs do not authenticate against or identify records in production.

Before normal public use, provision a production account deliberately and configure its connections. Keep a single Telegram listener for a given bot token. Any desired transfer of private development history, credentials and settings needs its own explicit migration plan; copying test secrets into production automatically would be inappropriate.

### 3. High UX priority: routine job actions are buried

On the synthetic mobile vacancy page, the Status control starts at about 3271 px, nearly four 844-pixel viewports down. Even the desktop fixture places it below the first 1000-pixel screen. Company-association controls and the full evidence list precede the mobile shortlist form (`src/job_radar/web/templates/detail.html:2`).

Marking a job currently requires opening its detail, finding the status control, selecting a state and submitting “Save your notes”; returning to the inbox adds navigation. Put Want to apply / Applied / Ignore near the title and on inbox cards, with clear confirmation and an undo path. Move company reassignment, assessment correction and sourced-evidence editing behind secondary controls. A status change must continue to avoid automatic applications, paid evaluation or messages.

### 4. High UX priority: unsaved settings can be discarded and errors are difficult to recover from

Connections has three credential forms plus a separate large settings form. Reproduced changing a run budget, then saving a credential: the redirect discards the unsaved budget. The settings Save button was about 4573 px down on mobile. A deliberately invalid salary range produced a generic error page with no field-specific explanation or rendered form values (`src/job_radar/web/app.py:112`). Browser Back may recover some values, but the application provides no reliable recovery flow.

Group connections, AI/budgets and Telegram into short independently saved sections, with protection against unsaved navigation. Show safe inline field errors and retain nonsecret input. Never repopulate submitted API keys/passwords in error HTML. Add success feedback for job status/notes and company associations; the status-save probe currently receives no success notice.

### 5. Medium: onboarding and connection state are misleading

An arbitrary invalid key is labelled green “Connected” immediately after saving; there is no connection verification (`src/job_radar/web/templates/connections.html:1`, `src/job_radar/web/app.py:569`). Credential encryption is working, but storage success does not prove provider access, available funds, model availability or Telegram delivery.

Use “Key saved · not verified” until a suitable check establishes readiness. Keep validation explicit and bounded; a key check must not silently become a paid generation or message send. Show separate states for a saved Telegram token, linked destination and active commands. Provide a guided Telegram account-linking flow rather than requiring users to discover and type a numeric chat/controller ID.

New accounts inherit the same Germany-based, eight-year engineer profile and salary targets (`src/job_radar/platform/models.py:61`), without a setup checklist before running. Invitation acceptance redirects to another login with an empty email field (`src/job_radar/web/app.py:211`). Opening a second login tab invalidates the first tab's CSRF token; submitting the first gives a Form expired error.

Use a brief first-run setup that confirms the person's profile, optional AI connection/budget and optional Telegram link. Treat the default profile as a visible editable example. Improve invitation completion and concurrent login-tab handling while keeping CSRF protection.

### 6. Medium: navigation repeatedly loses context

After opening a vacancy from a filtered Want to apply view, the inbox link returns to `/` and drops the view/search/sort. Switching inbox tabs also resets filter parameters (`src/job_radar/web/templates/inbox.html:17`). Logging in from `/jobs/2` loses that destination because the return allowlist omits vacancy details (`src/job_radar/web/app.py:33`). Run-result pages have no selected main navigation item.

Preserve validated local view/search/page context through job inspection, saving and login. Keep the strict redirect validation; extend known local destinations rather than accepting arbitrary return URLs. Remember the user's ordinary inbox view and sort.

### 7. Medium: starting and following work takes extra navigation

A web run starts with one submit, but returns to the history list rather than the new run (`src/job_radar/web/app.py:623`). A second submit is blocked correctly, yet produces a generic error page instead of showing the active run. Buttons do not indicate an existing run. A job-specific evaluation also redirects away to the general history list.

Take users directly to the newly queued or already active run, show collection/evaluation/delivery stages and a clear budget/queue summary, and keep current-job access nearby. Use compact mobile run cards instead of squeezing table cells; the tested mobile history rendered “complete” across three lines.

The five-second refresh script uses a single timer: if the document is hidden when it fires, it does nothing and does not resume on visibility change (`src/job_radar/web/static/app.js:1`). Resume progress updates when users return, without resetting their scroll position or expanded evidence.

### 8. Medium: mobile information density hides the work

The first mobile inbox viewport contains navigation, heading and four metrics; no job card is visible. Mobile navigation hides Account, Runs and Connections offscreen in a horizontal strip. Page content otherwise reflows correctly. Much secondary text is 9–11 px; the console style can stay while body text and controls become easier to scan.

Make the vacancy list and status actions the primary mobile content. Collapse summary metrics, use an obvious menu, increase supporting text size and preserve independent table scrolling where tables are still appropriate. This was Chromium viewport inspection, not a complete accessibility or real-iOS audit.

### 9. Lower priority: advanced company and criterion controls need clearer boundaries

Personal company marks are comparatively straightforward: labels, notes and optional ratings save together without a source URL. Sourced observations, products, aliases, parents, archived research and per-vacancy legacy company evidence compete for attention. Changing employer and selecting its product requires two saves because the product list belongs to the currently saved employer. Product updates require retyping the name and fields rather than using an Edit action.

Keep personal marks prominent; reveal sourced evidence, archives and administrator identity management on demand. Support a single association save with the relevant product choices. Criteria should reveal fields appropriate to Requirement / Rating / Label, generate stable IDs automatically with an advanced override, and keep one clear home for ranking weights. The company-marks weight link currently goes to individual criterion editors rather than the bulk Preferences & weights screen.

The empty-filter state always suggests connection setup, even if the user only needs Clear filters. “Export shortlist” exports the whole account's current job pool, including New/Ignore, rather than just the shortlist (`src/job_radar/web/app.py:683`). Historical assessment links open raw JSON. These labels and destinations should match the user's task.

## Flow assessment

| Flow | Current experience | Recommended action budget |
| --- | --- | --- |
| Open inbox / inspect a role | Familiar cards and visible score/evidence; large mobile header | Jobs visible promptly; open detail in one action |
| Want to apply / Applied / Ignore | Open detail, scroll, select, save, return | One direct status action with confirmation/undo |
| Read summary / evidence / original | Summary and expandable findings work; company editing precedes them | Summary and decision actions first; evidence on demand |
| Mark a company | One form saves labels, notes and optional ratings | Retain one save; keep advanced company tools secondary |
| Change profile / weights | One form save; weights also appear in individual criteria | One clear editing location and visible save feedback |
| Add a criterion | Technical ID plus fields for every type | Name/type first; reveal the applicable fields |
| Connect AI / Telegram | Several forms, long settings page, manual IDs, unverified green badges | Short guided setup; explicit saved/readiness states |
| Run / inspect progress | One start, then history and another click; duplicate gives error | Start opens its result/progress page directly |
| Telegram commands / digest | Helpful command menu, run links and full escaped summaries; manual setup is the main friction | Keep commands; simplify account linking and matching dashboard origin |
| Retry uncertain delivery | Requires explicit duplicate acknowledgement | Keep this intentional safety step |
| Invitation / login / account | Invite-only and password revocation work; signup adds login; seven-day expiry | Finish signup smoothly; optional persistent login plus session controls |
| Errors / empty states / export | Generic recovery, wrong empty-state action and misleading export label | Preserve safe input, specific recovery actions, accurate labels |

## Security conclusions

- **Public HTTPS is active.** HTTP returned 308 to HTTPS. A verified TLS 1.3 handshake succeeded for `jobs.valeriizhyla.com`; the certificate expires 2027-02-06. The login response has HSTS for one year, CSP, anti-framing, nosniff, no-store and same-origin referrer policy. Unauthenticated workspace access redirects to login; public `/healthz` is blocked. Web and worker have no production host-port bindings. Caddy-to-app traffic stays on the VM's Docker network. Private loopback development uses HTTP.
- **Passwords are hashed.** Argon2id uses 64 MiB memory and three iterations (`src/job_radar/platform/security.py:12`); passwords are not stored as plaintext. Login is throttled, and invitations are hashed, single-use and expire after 24 hours.
- **API and bot tokens are encrypted and write-only in the dashboard.** Fernet authenticated encryption binds ciphertext to user and credential kind. Synthetic tests confirmed another account cannot decrypt/retrieve them; saved token values do not appear in rendered HTML. Session bearer tokens are random and stored only as hashes. There is no application use of browser localStorage for credentials.
- **Host and backup access remain trusted.** The persistent master key and `.env` are mode 0600; production data is inside a mode-0700 directory and backup files inspected were 0600. The live SQLite file is 0644, protected by that private parent directory; explicitly restricting database/WAL/SHM files is useful defense in depth. Backups include both the database and decryption key, so their access must remain restricted. Encryption does not protect against a compromised application/host administrator who can read the key.
- **Account protections are present, with persistent-session improvements needed.** Secure, HttpOnly, SameSite=Lax session cookies, CSRF, allowed origins/hosts, owner-bound reads/writes, password-driven revocation and administrator disable/revocation are implemented. No credential exposure or cross-account access was reproduced in the focused checks. This is not a proof that the entire system is vulnerability-free.
- **Explain outbound AI data clearly.** Vacancy text, the configured career profile and applicable private sourced evidence can be sent to OpenRouter during explicit evaluation. “Private workspace” means account isolation; it should not imply all assessment input stays on this VM. Personal unsourced company marks remain excluded from AI inputs.

## Suggested implementation order

1. Persistent-session controls and safe sensitive-action confirmation; deliberate production account setup as a separate operational step.
2. Direct job status actions, mobile content ordering and preserved inbox/login destinations.
3. Short settings sections, safe inline validation, saved/readiness states and guided optional connections.
4. Direct active-run progress, reliable refresh and mobile history cards.
5. Simplify advanced company/criterion editing, exports and historical assessment presentation.

These are review findings and proposed changes. Application behavior, authentication policy and deployments were not changed by this review.
