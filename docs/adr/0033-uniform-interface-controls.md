# 0033: Uniform interface controls

Status: Accepted. Extends [0029](0029-readable-typography-and-lightweight-checks.md) and the component styling in [0009](0009-monochrome-console-interface.md).

Date: 2026-11-13

## Context

Buttons, text actions, fields, selects and the inbox disclosure accumulated independent padding, font weights and line heights. A nominal 44px minimum did not produce equal rendered heights. The sort control clipped its default text, status actions had a separate compact style, and labeled search bars aligned actions to the top of the label rather than the field.

## Decision

- Define shared `--control-*` tokens in `theme.css`: regular console typography at 1rem/1.5, a 3rem minimum height, .6875rem vertical/.875rem horizontal padding, .25rem radius and .75rem spacing. At the default root this means 16px text, a 24px line and a 48px single-line box. Preserve relative sizing and allow buttons to grow for wrapped labels.
- Apply this contract to boxed buttons/links, text actions, single-line fields/selects and the inbox More disclosure. Variants express primary, secondary, danger, disabled and selected states through existing colors/borders rather than separate font/size rules. Remove the compact status-button variant. Icon-only card actions use the same box size.
- Keep native selects and keyboard behavior; use a bundled decorative chevron with reserved padding. Restore native arrows in forced-color mode. Normalize date controls to the same relative box height. Checkboxes retain a native checkmark and a larger clickable label; textareas remain multiline reading/editing areas.
- Use the same control typography for view/connection/admin tabs, with underline selection and wrapping. Metadata/badges remain at the separate metadata size; headings retain their established hierarchy.
- Put the inbox search on its own full-width row; let label/sort fields share the next row with equally sized Filter/More actions where space permits. Stack fields at narrower widths. Opening More exposes a full-width advanced-filter panel using native details/summary, and active advanced filters remain expanded after submission. Align other labeled search forms to the bottom of their fields; reserve search-icon padding only where an icon exists.
- Preserve forms, CSRF, private navigation, unsaved drafts, credentials, ranking and all backend behavior. Do not introduce a frontend framework, external assets or automatic provider work.

## Consequences

The app has one control specification across authentication, inbox, companies, criteria, preferences, connections, runs, account and administration. Functional widths can vary with content and available space; default typography, borders, padding and single-line heights remain consistent. Resizing and wrapped labels can increase height to keep content readable. The stylesheet revision activates the existing navigation reload guard after deployment.
