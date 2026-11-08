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

Body: 13px, line height 1.65; descriptions: 12–13px, line height 1.8; labels and metadata: 11–12px. Page titles: 27–38px. All editable controls are at least 16px on mobile to avoid zoom. Font loading uses `swap`; no external font request is required. Font files and their license must remain packaged together.

## Layout and components

- Use a quiet `vz /job-radar /section` window header. `vz` links to the personal homepage.
- Desktop sidebar is 248px; main content expands to the workflow, up to 1500px. At 800px and below, navigation becomes a horizontal scroll region; Account and Sign out remain available.
- Center sign-in/invitation acceptance in a compact 480px window, matching the reference family. Keep access instructions user-facing; server commands belong in deployment docs.
- Cards show real company/title, location, assessment summary, labels, match and evidence coverage. Status color supplements the text. Keep original posting and evaluation actions separate.
- Use two card columns on normal desktops, one on smaller screens, and three only on very wide screens. Forms, detail columns and connection cards collapse to one column.
- Keep tables within their own horizontal scroll regions. Never hide essential controls to make a narrow layout fit.
- Use the local SVG sprite for icons. Decorative SVGs are hidden from assistive technology; buttons and links retain readable names.

## Accessibility and checks

Use white 2px keyboard focus outlines with 3px offset, visible labels, real links/buttons, a skip link and `aria-current` on selected navigation. Targets are at least 44px. Do not depend on hover, animation or color alone. Preserve native details/summary behavior and keyboard order. Honor reduced motion.

Check sign-in, populated/empty inbox, job details, criteria, preferences, connections, runs, account, invitation and error states at 375px, 768px and 1440px. Verify keyboard navigation, long labels/titles, visible account/logout actions, forms and write-only secrets, local font loading, and no page-level horizontal scrolling. Browser checks use isolated synthetic accounts/data, never production credentials or paid providers.
