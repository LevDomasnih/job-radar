# Interface control verification

Date: 2026-11-13. Base: `45588009ad0f10914aa030865c26719a8e318877`.

## Findings and changes

The old rules produced different heights, line heights and font weights within one filter bar. A comparison replayed the base stylesheets against the same isolated inbox, restoring the former disclosure class for the baseline. Chromium measured:

| Control | Before height | Before font / weight | After height | After font / weight |
| --- | --- | --- | --- | --- |
| Search and label fields | 50.39px | 16px / 400 | 48px | 16px / 400 |
| Sort select | 47px | 16px / 400 | 48px | 16px / 400 |
| Filter button | 46px | 16px / 600 | 48px | 16px / 400 |
| More disclosure | 44px | 14px / 400 | 48px | 16px / 400 |

Shared tokens now govern buttons/links, text actions, fields, selects, disclosures and icon-only card actions. Status actions no longer have compact geometry. Clickable company-label filters use standard controls; descriptive badges keep their metadata treatment. Tabs share the control typography; labels wrap rather than disappearing into a narrow scrolling strip. Labeled search forms align buttons with the bottom of their fields. Icon padding applies only when the field actually has an icon.

Inbox search occupies a full row; label/sort controls and equal-sized Filter/More actions align below it. The default sort text fits its field. Narrow layouts stack fields. Native More opens a full-width advanced-filter panel, and active advanced filters remain open after submission. Native select keyboard behavior remains intact; its local chevron has reserved padding and a forced-color native fallback. Date inputs use the same relative box height.

## Verification

- **108 workspace layouts**, covering 18 representative routes at widths 320, 390, 768, 1440 and 1920px, plus 1440px with 200% root text size. This sampled **738 visible controls** across inbox, job/detail, companies/detail, preferences, criteria, four connection sections, runs/results, account, setup, three admin states and an error page.
- Every sampled single-line action/field used the same font family, 16px size, 400 weight, 24px line height and 4px radius at the default root, with at least 48px height. The closed inbox toolbar measured exactly 48px across every case. At 200% these relative dimensions doubled. No page-level horizontal overflow occurred. Multiline textareas, native checkboxes and metadata retain their appropriate separate treatment.
- Two additional mobile authentication layouts checked sign-in/sign-up controls. More toggled with the keyboard; advanced filter values survived GET submission and stayed visible. Expanded segment/date fields matched 48px at normal size and 96px at 200%. Forced-color mode restored the native select arrow. Representative desktop/mobile inbox, filter-panel and connection screenshots were visually inspected.
- The final company-label template change received two additional checks at 320/1440px: clickable labels use the 48px/16px control contract and still filter the directory correctly. Earlier successful evidence was reused for unchanged views/styles.
- **8 existing browser workflow cases passed**: full dashboard interaction, three responsive surfaces, desktop/mobile progressive navigation, and desktop/mobile signup/admin approval/mocked Google flows. The OAuth test's two immediate visibility assertions were updated to wait for asynchronous workspace navigation; earlier successful cases were reused without rerunning unchanged flows.
- An isolated branch Compose deployment built successfully and both services became healthy. No production credentials were copied; bootstrap was disabled. Required PR CI supplies the full offline suite, packaging and Compose validation.

All UI checks used synthetic accounts and temporary databases. No real ingestion, AI generation, Telegram message or email was triggered. Screenshots/metrics describe sampled Chromium layouts, not exhaustive browser/device certification. Font delivery, authentication, ranking, credentials and database schema were not changed. See [0033](../docs/0033-uniform-interface-controls.md).
