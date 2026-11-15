# Job Radar visual language

Source: Valerii Zhyla's [Home/Links visual guide](https://github.com/ValeriiZhyla/personal-infra/blob/bc75d7ac232f5972be3704366e8101f6d99122d0/visuals/visual-style-guide.md), adapted for an authenticated job dashboard. Its monochrome status guidance is superseded here by the user's explicit request for red, green and yellow accents.

## Palette and surfaces

Retain canvas `#101010`, panel `#111111`, control `#171717`, hover `#202020`, 1px border `#383838`, white text `#f5f5f5`, supporting gray `#b3b3b3` and muted gray `#999999`. Use 4–6px corners, no gradients, shadows, stock images or decorative animation. Primary actions are off-white with black text. Navigation remains neutral.

Use color sparingly and always with an explicit text label or numeric value:

| Color | Meaning | Examples |
| --- | --- | --- |
| Green `#86d69b` | Positive or complete | Assessed match, completed run, connected provider, met requirement, saved confirmation |
| Yellow `#e5bf62` | Attention or uncertainty | Pending evaluation, review, stale evidence, running work, uncertain delivery |
| Red `#ff8d86` | Failure or exclusion | Failed run, worker offline, unmet requirement, disabled account, destructive control |
| Gray | Neutral or unknown | Unscored match, personal label, source metadata, navigation |

Match/rating number colors use 8–10 green, 5–<8 yellow, <5 red, and unknown gray. These are presentation thresholds only: they never change ranking, eligibility, notifications or automatic exclusion. Pending/stale card status takes precedence over an older match badge. Keep unknown values explicit; never show them as zero or as a successful result.

## Typography

Use **JetBrains Mono** for body, navigation, form controls, labels and numeric data. Regular and Semibold WOFF2 files are bundled under `src/job_radar/web/static/fonts/`, with the upstream SIL Open Font License. Source: [JetBrains/JetBrainsMono](https://github.com/JetBrains/JetBrainsMono/tree/19371302b95d218af43299bce79ddbddd0bc364d). Fall back to local system monospace fonts. Use system sans for page/section headings and job titles to keep longer role names readable.

Use the shared relative scale in `theme.css`: body and controls `1rem` (16px at the default root), supporting metadata `.875rem` (14px), and descriptions `1.0625rem` (17px). Body line height is 1.65; long reading text uses 1.75. Page titles remain prominent. Keep meaningful text at least 14px and editable controls at least 16px at the default root, on every screen size. These are project readability targets, not WCAG minimum font-size requirements. Keep the root at 100% and use rem units so browser preferences and text resizing work.

Preload both bundled weights with matching URLs and `crossorigin`. Use `font-display: optional` to prevent a late font swap on a slow first visit; that page can retain its system monospace fallback. Content-hashed font filenames are cached publicly for one year; rename them when the bytes change, updating the CSS, base preloads and cache allowlist together. Other responses, including private HTML, remain `no-store`. Font files and their license must remain packaged together. See [0030](../docs/0030-stable-font-loading.md).

Workspace links and view filters keep the sidebar and loaded assets in place. Replace content without a blank intermediate page; preserve browser history, focus, scroll, mobile access and unsaved drafts. Show a small status only when a transition takes more than 150ms, and retain the current view on network failure with a retry. Intent prefetch is short-lived and must revalidate the current session before displaying private content. See [0031](../docs/0031-progressive-workspace-navigation.md).

## Layout and components

- Use the shared `--control-*` tokens for buttons/links, text actions, inputs, selects and filter disclosures: 16px regular JetBrains Mono, 24px line height, 48px minimum single-line height, 11px/14px padding, 4px corners and 12px gaps at the default root. Primary/danger/disabled states change colors, not geometry or font weight. Keep buttons tall enough for wrapped text; avoid per-view compact sizes. Native checkboxes and multiline textareas retain their appropriate shapes. See [0033](../docs/0033-uniform-interface-controls.md).
- Use standard controls for clickable company-label filters; reserve smaller tags for descriptive badges.
- Align labeled field/action rows at the bottom of the field. Give sorting enough room for its text and arrow; let controls wrap/stack without clipping. Inbox search occupies a full row, with matching Filter/More controls below. Tabs share the control typography and wrap instead of hiding labels in a horizontal strip.
- Use a quiet `vz /job-radar /section` window header. `vz` links to the personal homepage.
- Desktop sidebar is 17.5rem (280px at the default root); main content expands to the workflow, up to 1500px. Keep Overview, Inbox, Want to Apply and Tracking visible under Job search; put Search customization, Execution, Notes and Settings in native disclosures. Execution contains Runs and Connections & budget. At 800px and below, the four daily links form a two-column grid; More reveals the secondary groups. Account and Sign out remain available under Settings. See [0051](../docs/0051-position-activity-and-single-shortlist.md).
- Use the compact shared authentication shell: a bounded 480px panel on desktop and a top-aligned, borderless form on phones. Keep controls readable and allow natural scrolling with keyboards, errors and enlarged text. See [0036](../docs/0036-compact-mobile-authentication.md).
- Cards show real company/title, location, assessment summary, labels, match and evidence coverage. Status color supplements the text. Keep original posting and evaluation actions separate.
- Use two card columns on normal desktops, one on smaller screens, and three only on very wide screens. Forms, detail columns and connection cards collapse to one column.
- Keep tables within their own horizontal scroll regions. Never hide essential controls to make a narrow layout fit.
- Use the local SVG sprite for icons. Decorative SVGs are hidden from assistive technology; buttons and links retain readable names.
- Give different destinations within a menu distinct, recognizable icons, and keep each destination consistent across desktop/mobile navigation. Company notes uses a building, Evaluation criteria a checklist, Account a person and Administration a shield. Use the external-link icon for original postings and the horizontal arrow for internal navigation.

## Interface copy

Use task headings and clear control labels. Remove slogans, route captions, duplicate subtitles and prose that repeats a button or checkbox. Keep identity, real status, source context, errors and recovery actions. Put a short consequence beside actions that affect spending, privacy, other accounts or existing data; retain explicit duplicate-delivery consent and sign-out warnings. Offer longer policy details on demand rather than beside every control. See [0037](../docs/0037-concise-task-focused-interface-copy.md).

## Accessibility and checks

Use white 2px keyboard focus outlines with 3px offset, visible labels, real links/buttons, a skip link and `aria-current` on selected navigation. Targets are at least 44px. Do not depend on hover, animation or color alone. Preserve native details/summary behavior and keyboard order. Honor reduced motion.

Check sign-in/signup, populated/empty inbox, job details, companies, criteria, preferences, all connection sections, runs, account, setup, administration and error states. Include 320px narrow reflow, phone/tablet/desktop widths and 200% text enlargement. Verify keyboard navigation, long labels/titles, visible account/logout actions, forms and write-only secrets, local font loading, and no page-level horizontal scrolling. Inspect rendered fonts during navigation before waiting for font readiness, including cold/warm cache and delayed/failed font downloads. Browser checks use isolated synthetic accounts/data, never production credentials or paid providers.


Use Lighthouse accessibility as an optional diagnostic on representative authenticated pages. Its font-size audit was removed in version 13; a high score does not prove comfortable typography or full accessibility. Measure actual rendered text/control sizes, check contrast (normal text at least 4.5:1), visible keyboard focus, reachable controls and layout under enlargement. See [0029](../docs/0029-readable-typography-and-lightweight-checks.md).

- Notes uses simple entry lists and one full-width card per position, with title/location and a separate status/action area. Cards stack their sections on small screens; do not render an unstructured run of title links. Company notes uses a building icon; Position notes uses a document icon.

- Want to Apply is a single list with no duplicate subview navigation. Inbox AI labels and current personal stage/outcome remain separate badges. Long status labels must wrap at enlarged text sizes without overflowing card headers.
