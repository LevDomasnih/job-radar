# 0089: Private manual applications and Telegram /track

Status: Accepted

Date: 2026-11-19

## Context

Applications submitted through referrals, company sites or other job boards need
the same progress, outcomes and insights as freehire discoveries. Public source
vacancies and company identities must not become storage for private user input.
Tracking currently means an application has been submitted; intended applications
continue to belong to Want to Apply.

## Decision

Give applications an integer identity independent of their optional source job.
Source applications retain a unique owner/job association and their existing
job-page controls and URLs. Manual applications store bounded position/company
names and an optional HTTP(S) link in the private application row. They never
create public vacancies, company identities, discovery memberships or user_jobs.
Names are required, single-line and at most 300 characters each; links are at
most 2,048 characters, without embedded credentials, whitespace or backslashes.
Links are stored and displayed, never fetched or expanded.

Migration 006 copies application values and observed milestones, preserves event
IDs/history and binds child rows by owner/application ID. The migration is one
forward transaction, with foreign-key enforcement. Existing revisions, tracked
flags, real zero/missing scores, evaluation references, dates and timestamps are
preserved. The pre-launch baseline is unchanged and databases are never reset.

Tracking has an Add application form and private manual detail pages under
`/tracking/{application_id}`. Creation records an Applied date (today initially,
correctable or explicitly unknown), current stage and optional timeline note.
Starting at a later stage does not invent intermediate meetings or stage dates.
Manual detail pages reuse the existing progress/outcome/date/follow-up/timeline
controls, plus revision-checked position details. The same owner read supplies
Tracking, Overview counts, cohort filters and Insights. Manual scores remain
unknown. Both jobs downloads include complete manual histories; public-source
fields that do not exist are empty/unknown, with an explicit manual source and
application ID. Account erasure deletes all metadata and child history.

Creation uses a per-form/draft random key under an IMMEDIATE transaction. Repeated
saves return the existing application without altering progress or restoring it.
A per-owner manual-link key conservatively ignores URL fragments and scheme/host
casing, retaining path and query semantics. Matching links return existing manual
applications. Only source positions already visible to that owner are compared:
an already tracked match returns its existing application, otherwise an explicit
link offers the existing position's Mark applied flow. Titles/company similarity
never merges records, and different accounts never share manual metadata. Entries
without a URL can be distinct; a repeated form submission still deduplicates.

`/track` starts a guided private conversation: position, company, optional link
(`/skip`), then preview with Save application, Change details and Cancel buttons.
The shortcut `/track Position | Company | https://example.com/job` reaches the same
preview, with the link optional. Telegram creation uses Applied/today, displayed
before confirmation; dates and stages can be edited on the website afterward.
`/cancel` discards the draft. Drafts are private database rows, expire after 15
minutes, survive a listener restart and are bound to owner, bot, controller and
binding activation. They are erased on expiry/binding invalidation and immediately
on account deletion request. Changing details replaces the nonce, invalidating
older buttons. Callback data contains only an action and random nonce.

Accept message commands/plain draft replies and tracking callbacks only through
the existing opt-in private controller authorization. Preserve stale-message,
forward/group/bot rejection and ambiguous-routing failure. A callback rechecks
live access and binding, private sender/chat equality, draft state/expiry and
nonce. Cursor advancement, draft transitions/application creation and reply intent
commit together. Only after commit is the callback acknowledged. Failed or
uncertain acknowledgements/replies cannot undo a save or repeat creation. Existing
bots register the updated menu on upgrade; polling still belongs to the single
web listener. No new deployment service is required. See the
[Telegram callback contract](https://core.telegram.org/bots/api#callbackquery).

## Consequences

External applications use one tracker and honest cohorts without entering AI
review, collection, queue estimates, digests or search readiness. No CV, AI key or
configured search is required. Source applications preserve the shared review-stop
rule in 0088, including closed outcomes. Native forms and enhanced navigation work
without private drafts in browser storage.

Manual Want to Apply entries, source association for a manually entered position
discovered later, separate reapplication attempts, scraping, AI extraction,
automatic applications and follow-up messages are outside this release.
