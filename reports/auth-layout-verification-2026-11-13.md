# Authentication layout verification — 2026-11-13

Scope: signed-out presentation, concise authentication instructions and usable phone viewports. Synthetic accounts and temporary SQLite databases only; no live email, Google authentication, paid AI, Telegram messages or ingestion.

## Measurements and browser checks

The previous login document measured 1,213 CSS pixels in a 390 × 664 usable viewport. The new form's final Google button ends at 508px and the document fits the viewport. Branding, headings, labels, both fields, the optional remember checkbox and all three authentication actions remain visible. Controls retain 16px text and 48px minimum height; the checkbox label has a 44px minimum target. The decorative window header/footer, slogan, repeated access explanations and session-duration paragraph are removed.

Twelve opt-in browser cases cover Chromium and WebKit. Login fits usable viewports of 375 × 548, 390 × 664, 393 × 659 and 430 × 744, plus a 1440 × 900 desktop. Email signup, check-email, password setup and waiting-for-approval fit 390 × 664. Validation-error pages retain reachable controls without horizontal overflow at 320 × 480, landscape 844 × 390, reduced-height 390 × 360 and 200% root text. Reduced height simulates available keyboard space; it does not claim to reproduce the physical iPhone keyboard.

Screenshots of the compact WebKit phone login and password setup were inspected. Synthetic measurements/screenshots are under `/tmp/job-radar-auth-layout/`. WebKit runs in an isolated official Playwright runtime with no network, no production database, no environment secrets and no host package changes. A physical iPhone Safari check remains useful for browser chrome, keyboard and user text-size settings.

## Functional and deployment checks

Focused authentication/session/email-verification tests and existing browser workflows check password sign-in, trusted-device selection, signup, ownership proof, administrator approval, optional mocked Google identity and account navigation. Required PR CI supplies the full offline suite, packaging and Compose validation. Backend authentication code and schema are unchanged.

An isolated loopback branch stack uses `.env.example`, with test-account bootstrap disabled and no production credentials. Production and the existing local pilot use the reviewed main release. Before/after preservation checks cover account settings, credentials, master keys, job history, run snapshots and ledgers; environment fingerprints verify that Google/SMTP configuration is retained. Normal upgrades do not rebootstrap accounts or start application work.
