# Job Radar visual language

Source: Valerii Zhyla's [Home/Links visual guide](https://github.com/ValeriiZhyla/personal-infra/blob/bc75d7ac232f5972be3704366e8101f6d99122d0/visuals/visual-style-guide.md), adapted for an authenticated job dashboard. The user-approved Emotional Damage accents and [0070](../docs/0070-restrained-semantic-color-accents.md) define current color usage.

## Palette and surfaces

Retain canvas `#101010`, panel `#111111`, control `#171717`, hover `#202020`, 1px border `#383838`, white text `#F5F5F5`, supporting gray `#B3B3B3` and muted gray `#999999`. Keep 4–6px corners, white primary actions, neutral navigation and the existing fonts. No shadows, stock images, decorative animation, ambient glow or decorative gradients. Functional hatching distinguishes chart categories sharing one hue.

`theme.css` is the only source for accent hex values. Components use semantic roles and derive an 8% tint over the control surface. Status badges keep gray borders; notices keep off-white text with a 2px accent rail. Most visible area remains neutral. The 90–95% neutral aim is a visual heuristic, not a quota.

| Token | Color | Meaning and examples |
| --- | --- | --- |
| `--signal-positive` | Sage `#97C77B` | Current Match, Met, completed operation, accepted delivery, checked connection, offer accepted |
| `--signal-notice` | Ochre `#E0BC70` | Informational preview/notification, withdrawn, offer declined, canceled work |
| `--signal-review` | Peach `#E79C70` | Human review, ambiguous required evidence, stale result needing refresh, uncertain/partial/interrupted work, unavailable check, manual Ghosted outcome, overdue follow-up |
| `--signal-negative` | Coral `#FF4D5A` | Failed operation, unmet requirement, rejected application, invalid key, destructive control |
| Neutral gray/white | Existing neutral tokens | Queued/running/sending/reserved work, application stages, disabled choices, intentional pauses, personal labels, source metadata, normal spend, unknown optional evidence |

Apply `.tone-*` to shared components. `_components.html` owns context-specific mappings for operations, assessments, applications, connections, accounts and requirements. `_application_components.html` supplies one outcome tag shared by Tracking and position actions/panels; the chart macro uses the same mapping. Keep local templates free of color-name mappings and accent hexes. Unknown enum values fall back to neutral.

Match/rating numbers retain the existing 8/5 thresholds: >=8 positive, >=5 notice, lower known values negative, unknown neutral. Pending/stale/review state suppresses headline score color even when a number is high; it does not change the value, thresholds, stored assessment or sorting. Keep zero visible as zero. Unknown mandatory requirements use review, ordinary missing optional evidence and partial coverage stay neutral. Coverage alone never becomes an exclusion or warning.

Navigation, active tabs, primary buttons and switches stay monochrome. Switch position/ARIA also conveys on/off. Applied, Screening, Interviewing and Offer are stages, not outcomes. Funnel bars remain gray; outcome bars and legends share semantic tones. Withdrawn and offer declined share ochre, with a hatch for the latter to retain a second visual distinction. Explicit outcome labels and counts remain visible.

The four text accents have at least 5.85:1 calculated contrast on the canvas and 5.07:1 on their corresponding 8% status surfaces. These values concern those foreground/background pairs only. Every state also has a text label/number, and keyboard focus remains white. Forced colors retain visible status/notice boundaries, switches and chart distinctions.

## Typography

Use **JetBrains Mono** for body, navigation, form controls, labels and numeric data. Regular and Semibold WOFF2 files are bundled under `src/job_radar/web/static/fonts/`, with the upstream SIL Open Font License. Source: [JetBrains/JetBrainsMono](https://github.com/JetBrains/JetBrainsMono/tree/19371302b95d218af43299bce79ddbddd0bc364d). Fall back to local system monospace fonts. Use system sans for page/section headings and job titles to keep longer role names readable.

Use the shared relative scale in `theme.css`: body and controls `1rem` (16px at the default root), supporting metadata `.875rem` (14px), and descriptions `1.0625rem` (17px). Body line height is 1.65; long reading text uses 1.75. Page titles remain prominent. Keep meaningful text at least 14px and editable controls at least 16px at the default root, on every screen size. These are project readability targets, not WCAG minimum font-size requirements. Keep the root at 100% and use rem units so browser preferences and text resizing work.

Preload both bundled weights with matching URLs and `crossorigin`. Use `font-display: optional` to prevent a late font swap on a slow first visit; that page can retain its system monospace fallback. Content-hashed font filenames are cached publicly for one year; rename them when the bytes change, updating the CSS, base preloads and cache allowlist together. Other responses, including private HTML, remain `no-store`. Font files and their license must remain packaged together. See [0030](../docs/0030-stable-font-loading.md).

Workspace links and view filters keep the sidebar and loaded assets in place. Replace content without a blank intermediate page; preserve browser history, focus, scroll, mobile access and unsaved drafts. Show a small status only when a transition takes more than 150ms, and retain the current view on network failure with a retry. Intent prefetch is short-lived and must revalidate the current session before displaying private content. See [0031](../docs/0031-progressive-workspace-navigation.md).

## Layout and components

- Overview uses an ochre configuration warning with automatic linked checkboxes until required saved inputs are ready. Both missing and ready-setting groups stack in one column at all widths; ready settings collapse into a native disclosure. How it works uses six broad numbered cards in one column, an ochre process summary and a peach paid-work notice. Valid defaults and manual execution count as configured; disabled notification channels stay optional. The reusable How it works guide at `/how-it-works` explains collection versus evaluation and links back to Overview. See [0077](../docs/0077-reusable-guide-and-overview-configuration.md) and [0079](../docs/0079-how-it-works-address-and-single-column.md).

- Below Overview readiness, stack Inbox, Want to Apply and Tracking in one panel. Inbox shows current AI selections and human reviews awaiting a personal decision; Want to Apply shows saved positions; Tracking shows current open stages and recorded follow-ups. Counts link to exactly those positions, with sage for AI matches, peach for human review/overdue follow-ups, muted zeros and neutral application stages. Keep Pipeline & budget and Latest runs below. Pipeline status describes the owner’s saved setup and execution choice: ochre incomplete/waiting, coral recorded failures and neutral ordinary modes/holds. Shared worker health is absent from this card. See [0085](../docs/0085-overview-pipeline-readiness.md). See [0080](../docs/0080-overview-workflow-sections.md).

- Search setup uses a small saved-plan landing page and three creation subpages. Starter presets has a neutral Quick start badge; From your profile has a neutral Tailored for you badge. Keep required linked readiness visible, optional context collapsed, and final review separate from the preset catalog. Use sage readiness, ochre changes, peach review and coral errors through existing tokens; retain neutral controls with wrapping gaps. See [0074](../docs/0074-focused-search-setup-subpages.md).

- Use the shared `--control-*` tokens for buttons/links, text actions, inputs, selects and filter disclosures: 16px regular JetBrains Mono, 24px line height, 48px minimum single-line height, 11px/14px padding, 4px corners and 12px gaps at the default root. Primary/danger/disabled states change colors, not geometry or font weight. Keep buttons tall enough for wrapped text; avoid per-view compact sizes. Native checkboxes and multiline textareas retain their appropriate shapes. See [0033](../docs/0033-uniform-interface-controls.md).
- Use standard controls for clickable company-label filters; reserve smaller tags for descriptive badges.
- Align labeled field/action rows at the bottom of the field. Give sorting enough room for its text and arrow; let controls wrap/stack without clipping. Inbox search occupies a full row, with matching Filter/More controls below. Tabs share the control typography and wrap instead of hiding labels in a horizontal strip.
- Start authenticated screens directly with their page content. Use the sidebar and page heading for orientation; no duplicated breadcrumb/branding strip. Settings contains a separate Export entry with native jobs, notes and pipeline-execution JSON downloads. See [0078](../docs/0078-settings-exports-without-top-bar.md).
- Desktop sidebar is 17.5rem (280px at the default root); main content expands to the workflow, up to 1500px. Keep Overview, Inbox, Want to Apply and Tracking visible as the primary group below the logo, with spacing and an accessible Job search label; put Search customization, Execution, Notes and Settings in native disclosures. Execution contains Runs and Connections & budget. At 800px and below, the four daily links form a two-column grid; More reveals the secondary groups. How it works has its own text-only link between Notes and Settings. Account and Sign out remain available under Settings. See [0051](../docs/0051-position-activity-and-single-shortlist.md).
- Use the compact shared authentication shell: a bounded 480px panel on desktop and a top-aligned, borderless form on phones. Keep controls readable and allow natural scrolling with keyboards, errors and enlarged text. See [0036](../docs/0036-compact-mobile-authentication.md).
- Cards show real company/title, location, assessment summary, labels, match and evidence coverage. Status color supplements the text. Keep original posting and evaluation actions separate.
- Use two card columns on normal desktops, one on smaller screens, and three only on very wide screens. Forms and detail columns collapse to one column. Connections & budget always stacks its connection cards and form fields in one column; missing credentials use ochre and saved unchecked credentials use peach. Checked, failed and unavailable states retain their existing semantic tones. See [0081](../docs/0081-single-column-connections-and-status-colors.md). AI & spending leads with the current review summary and spending/job limits; technical evaluation controls are in a native Advanced settings disclosure, closed on ordinary visits and open after validation errors. See [0082](../docs/0082-simple-ai-spending-and-advanced-settings.md).
- Keep tables within their own horizontal scroll regions. Never hide essential controls to make a narrow layout fit.
- Use the local SVG sprite for icons. Decorative SVGs are hidden from assistive technology; buttons and links retain readable names.
- Give different destinations within a menu distinct, recognizable icons, and keep each destination consistent across desktop/mobile navigation. Company notes uses a building, Evaluation criteria a checklist, Account a person and Administration a shield. Use the external-link icon for original postings and the horizontal arrow for internal navigation.

Schedule uses one column with a native Manual only / Automatic radio group. Suggest Automatic every 1 day for unconfigured owners without saving on GET. Missing execution choices stay visible in Overview readiness; an explicit manual-only choice completes that row. Automatic supports integer hours or days, explains setup-ready startup and spending beside the selection, and keeps pause/block states visible. See [0083](../docs/0083-explicit-execution-choice-and-setup-ready-start.md).

## Interface copy

Use task headings and clear control labels. Remove slogans, route captions, duplicate subtitles and prose that repeats a button or checkbox. Keep identity, real status, source context, errors and recovery actions. Put a short consequence beside actions that affect spending, privacy, other accounts or existing data; retain explicit duplicate-delivery consent and sign-out warnings. Offer longer policy details on demand rather than beside every control. See [0037](../docs/0037-concise-task-focused-interface-copy.md).

## Accessibility and checks

Use white 2px keyboard focus outlines with 3px offset, visible labels, real links/buttons, a skip link and `aria-current` on selected navigation. Targets are at least 44px. Do not depend on hover, animation or color alone. Preserve native details/summary behavior and keyboard order. Honor reduced motion.

Check sign-in/signup, populated/empty inbox, job details, companies, criteria, preferences, all connection sections, runs, account, setup, administration and error states. Include 320px narrow reflow, phone/tablet/desktop widths and 200% text enlargement. Verify keyboard navigation, long labels/titles, visible account/logout actions, forms and write-only secrets, local font loading, and no page-level horizontal scrolling. Inspect rendered fonts during navigation before waiting for font readiness, including cold/warm cache and delayed/failed font downloads. Browser checks use isolated synthetic accounts/data, never production credentials or paid providers.


Use Lighthouse accessibility as an optional diagnostic on representative authenticated pages. Its font-size audit was removed in version 13; a high score does not prove comfortable typography or full accessibility. Measure actual rendered text/control sizes, check contrast (normal text at least 4.5:1), visible keyboard focus, reachable controls and layout under enlargement. See [0029](../docs/0029-readable-typography-and-lightweight-checks.md).

- Notes uses simple entry lists and one full-width card per position, with title/location and a separate status/action area. Cards stack their sections on small screens; do not render an unstructured run of title links. Company notes uses a building icon; Position notes uses a document icon.

- Want to Apply is a single list with no duplicate subview navigation. Inbox AI labels and current personal stage/outcome remain separate badges. Long status labels must wrap at enlarged text sizes without overflowing card headers.
