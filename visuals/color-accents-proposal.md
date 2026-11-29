# Restrained color accents

Status: Accepted — 18 November 2026. Implemented under [0070](../docs/adr/0070-restrained-semantic-color-accents.md); the [design guide](design-guide.md) and [component reference](reference.html) describe current usage.

## Direction

Keep the current dark monochrome shell, bundled JetBrains Mono, system-sans headings, thin gray borders and off-white primary actions. Borrow Emotional Damage's four anchor colors, rather than its gradients, ambient glow or continuously changing hue. Color should answer “what happened?” or “what deserves attention?” White contrast, type hierarchy and spacing still identify the main action.

Treat roughly 90–95% neutral visible area as a visual review heuristic, not a measurable product requirement. On an ordinary page, accents should occupy labels, a small icon/dot, selected numbers and occasional notice rails. A status-heavy history may legitimately show several colors together. Never assign a different color to each navigation item, application stage, chart series or criterion.

## Palette

The four accents are the exact anchors in Emotional Damage's [style.css](https://github.com/ValeriiZhyla/emotional-damage/blob/5ef08edf7a9857e44c2fca52ed2dec98da79ef1b/public/style.css), variables `--zone-0` through `--zone-3`.

| Role | Color | Intended meaning |
| --- | --- | --- |
| Positive | Sage `#97C77B` | Successful operation, met requirement, current Match, offer accepted |
| Notice | Ochre `#E0BC70` | New information, notification, neutral closure such as withdrawn/offer declined |
| Review | Peach `#E79C70` | Human judgment, ambiguous or uncertain outcome, blocked work needing intervention |
| Negative | Coral `#FF4D5A` | Failed operation, rejected application, confirmed unmet requirement, destructive action |

Retain canvas `#101010`, panel `#111111`, control surface `#171717`, hover `#202020`, line `#383838`, primary text `#F5F5F5`, supporting text `#B3B3B3` and muted text `#999999`. No additional blue/purple brand accent is needed.

Use full-strength accents for small text and icons. A tinted status surface mixes 8% of the accent with `#171717`, with the existing gray border. Derived 8% surfaces are approximately sage `#21251F`, ochre `#27241E`, peach `#28221E` and coral `#2A1B1C`; derive them in CSS rather than storing duplicate values. Keep explanatory body text off-white.

Calculated sRGB text contrast on the canvas: sage 9.76:1, ochre 10.51:1, peach 8.51:1, coral 5.85:1. On the corresponding 8% surface: 7.97:1, 8.53:1, 7.05:1 and 5.07:1. These checks concern the listed foreground/background pairs, not an accessibility certification of the complete interface. Faint borders are decorative; meaningful symbols and text carry the state.

## Where color belongs

| Surface | Treatment |
| --- | --- |
| Navigation, tabs, primary actions | Monochrome. White selection/underline, off-white primary button, gray inactive items. One ochre count can identify genuinely new information. |
| Inbox | One leading state badge per card. Green Match, orange Needs human review, red confirmed exclusion. Titles, company identities, metadata and personal tags remain neutral. Do not tint or outline entire cards by score. |
| Match and criterion numbers | Keep the existing 8/5 presentation thresholds: green >=8, ochre >=5, red <5, gray unknown. Change no scoring/ranking thresholds. Pending/stale/review state takes visual precedence; its provisional or old number can stay white/gray. A numeric zero remains zero. |
| Evidence | Green Met, red Unmet, orange a mandatory requirement needing human review. Ordinary missing optional evidence and coverage remain neutral; incomplete coverage alone is not a warning or exclusion. |
| Tracking | Green Offer accepted; red Rejected; quiet ochre Withdrawn/Offer declined; orange manually recorded Ghosted. Applied, Screening, Interviewing and Offer remain neutral stages. An offer can receive a small positive milestone mark without making the whole row green. |
| Runs and delivery | Green Completed/Sent; red Failed; orange Uncertain/interrupted or blocked work requiring intervention. Routine queued/running work is gray. Use ochre for a new informational notification, rather than painting every background process yellow. Preserve the distinction between provider acceptance and confirmed delivery. |
| Connections and budget | Small green checked/connected indicator; red rejected key or actual failure. Saved-but-unchecked is gray, an unavailable check may be orange when action is required. Normal spend is white. A real approaching/exceeded configured limit may be ochre/orange; no invented percentage threshold or automatic retry. |
| Forms and feedback | Small green Saved confirmation. Orange recoverable situation needing a choice; red invalid input or failed save. Long notice text stays off-white, with a colored icon/label and at most a 2px rail. One notice per event. |
| Switches, pauses and disabled controls | White on, gray off. These are user choices, not positive/negative outcomes. An intentionally paused schedule is neutral; unexpected blockage needing intervention is orange. |
| Insights/charts | Gray funnel bars and stage labels. Use the same outcome colors only where they encode actual outcomes. No multicolor stage sequence or red-to-green score gradient. |

AI results remain assessments of supplied evidence, not verified employer facts. A high number must not visually override a human-review state. Application outcomes remain manual. These treatments change neither gates nor scores, coverage, queues, charges, paid keys or notifications.

## Keep it consistent in the repository

Use the existing files, with no token package, JSON mirror, frontend framework or CSS generation step:

1. `src/job_radar/web/static/theme.css` owns the four semantic accent values. Keep the current font and neutral tokens there.
2. `src/job_radar/web/static/app.css` owns shared badge, notice, number and destructive-control treatments. Derive tint from the semantic color; remove hardcoded accent border hexes. Feature styles do not choose colors.
3. The existing `_components.html` and application macros map domain states to semantic tones. Keep context explicit: application stages, application outcomes, evaluation state and transport state have different meanings. Share application-outcome presentation instead of repeating it in several templates. Do not add a universal color inference from arbitrary labels or scores.
4. `visuals/design-guide.md` records the accepted mapping, `visuals/reference.html` shows the four accents and representative edge cases, and the agent guide links the implemented decision.
5. Adoption checks cover Inbox, Tracking, run/delivery uncertainty, settings, errors and Connections at desktop/320px/200% text, with color-blind/forced-color and keyboard checks. Reuse the browser workflows. Add only meaningful mapping regressions: disabled is neutral, stage versus outcome, review versus high score, unknown versus zero. Do not add snapshots for every hex value.

The implementation uses this semantic CSS shape (simplified here):

```css
/* theme.css: the only stored accent hex values */
:root {
  --signal-positive: #97c77b;
  --signal-notice: #e0bc70;
  --signal-review: #e79c70;
  --signal-negative: #ff4d5a;
}

/* app.css: components consume roles */
.tone-positive { --signal-color: var(--signal-positive); }
.tone-notice { --signal-color: var(--signal-notice); }
.tone-review { --signal-color: var(--signal-review); }
.tone-negative { --signal-color: var(--signal-negative); }
.tag {
  color: var(--signal-color, var(--secondary));
  background: color-mix(in srgb, var(--signal-color, var(--secondary)) 8%, var(--surface));
  border: 1px solid var(--line);
}
```

Every state retains its text and, where helpful, a distinct icon: check, bell, question/triangle or cross. Keep the white focus ring and visible switch position. Never communicate status only through hue; never animate or glow to demand attention.
