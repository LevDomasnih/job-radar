# 0051: Position activity and one Want to Apply view

Status: Accepted. Supersedes the shortlist/Inbox tabs in [0049](0049-separate-inbox-matches-and-tracking.md) and [0050](0050-simple-notes-and-applied-tracking.md).

Date: 2026-11-15

## Context

The personal shortlist needs one destination, while ignored positions belong with Inbox filtering. Processed previously meant only a current complete AI result and hid selected, noted, failed, stale or submitted positions without that result.

## Decision

- Rename the Matches navigation destination to **Want to Apply**. Keep its existing `/matches` route for compatible bookmarks, forms and safe return links. It lists only explicitly selected `want_to_apply` positions and has no tabs, duplicate subheading or mobile view picker.
- Inbox tabs, in order: **Selected for you by AI**, **Needs human review**, **Processed**, **Ignored**, **All positions**. The first two retain current complete AI filtering, and AI review badges use the new wording. Ignored filters the owner's current `ignore` state. Old ignored-shortlist links redirect to Inbox, preserving bounded recognized filters. Existing Applied links still reach Tracking.
- Processed includes owner-specific position activity: stored evaluations (including preliminary/stale results), AI attempts, saved feedback/status/position notes, application records, retained legacy position associations, or participation in an owner run result. Merely collecting/opening a position and adding a company-wide note do not count as position processing. Use one owner-bound batch query; never issue requests or mutate records on navigation.
- Show the current personal state alongside the independent AI result. Tracked applications use their current stage/outcome, such as Screening, Ghosted or Offer. An explicit current Ignored/Want to apply state takes precedence over untracked application history. Unknown/pending/stale AI results remain marked accordingly; including them in Processed cannot assert current approval.
- Preserve owner visibility, native/enhanced navigation, remembered Inbox filters, private notes, historical records, revision/CSRF guards, existing evaluation/cache semantics and worker behavior. No migration or provider changes.

## Consequences

Want to Apply is a single actionable shortlist. Inbox provides personal-history browsing without requiring fresh AI results; All positions retains untouched collection. Tracking continues to own submitted applications and its existing outcomes/insights.
