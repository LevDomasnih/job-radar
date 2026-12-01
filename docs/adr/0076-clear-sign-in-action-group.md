# 0076: Clear sign-in action group

- Status: Accepted
- Date: 2026-11-18 (ported to `main` 2026-12-01)
- Supersedes the sign-in/sign-up/Google action order in [0036](0036-compact-mobile-authentication.md); preserves its compact shell and authentication semantics.

## Context

The full-width Sign up button separated email sign-in from Google, making the two ways to sign in look unrelated. The session checkbox appeared to govern only the email action despite applying to Google as well.

## Decision

Keep the familiar email/password form and put its shared session choice and two sign-in actions in one native fieldset. Place Keep me signed in directly before those actions and, when Google is configured, show Email & Google beside it. Associate that scope with the checkbox through `aria-describedby`. Show Sign in as the primary action, an unobtrusive or divider, and Continue with Google as the neutral alternative. Move Sign up outside the form into a quiet New here? footer link with a full touch target.

Keep the unchecked default, same native form, CSRF and safe return destination. Google retains its explicit `formaction` and `formnovalidate`, so empty email/password fields never prevent Google sign-in. No JavaScript, session-policy changes, provider calls on page load, migrations, browser persistence or new assets are introduced. Without Google, omit the scope note, alternative and divider. Registration and private first-admin setup keep their existing form behavior.

Use the shared monochrome palette and control sizes. Preserve initial visibility on the 375 × 548 usable phone viewport; 320px widths, keyboard/landscape, errors and 200% text use natural scrolling. Keep readable text and targets instead of clipping content or shrinking controls.

## Validation

Use existing Chromium/WebKit authentication layout and complete mocked OAuth workflows, including Google with empty password fields and the shared checkbox producing a trusted Google session. Keep password/session/Google tests and required PR checks. No production account or live Google credentials are used.
