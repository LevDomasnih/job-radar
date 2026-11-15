# Inbox, Matches and Tracking verification — 2026-11-15

Scope: [0049](../docs/0049-separate-inbox-matches-and-tracking.md). AI result filtering, explicit private selection, submitted-application outcomes and Execution navigation. No schema or background processing changes.

## Functional checks

Five offline integration cases cover current complete vs stale/preliminary/missing assessments; all three processed result labels; inclusion of all personal states in All opportunities; no implicit shortlist; private Want to apply/Applied/Ignored transitions; retained untracked application history; notes/progress return context; external/nested redirect rejection; old personal-view bookmarks; independent Inbox memory; outcome/offer partitions, withdrawn history and private funnel access. They create no pipeline, provider request or delivery. Four passed initially; the closing-outcome fixture was corrected to supply the existing stage/date contract and passed its targeted rerun.

Affected existing offline tests initially passed 47 cases. The prior All-opportunities assertion was updated for intentional inclusion of ignored jobs; its targeted rerun and the outcome case both passed (5.33s). Required exact-head PR CI covers the complete offline suite, packaging and Compose. Additional browser regression evidence is recorded in the focused PR review.

The first full CI run passed 800 cases and skipped 72; two old assertions still expected Inbox to hide ignored jobs and remember a personal shortlist view. Those tests now verify inclusion in All opportunities and use the AI Needs review view for canonical-navigation coverage. Both affected modules passed all 92 cases (32.05s). Application code and the successful browser evidence are unchanged.

## Browser flow and layout

Four new complete flows passed (45.10s): 375px WebKit and 1440px Chromium, each with JavaScript on/off. A user selects an AI-approved job, filters Matches, saves notes and returns with context, marks Applied, records Screening/Ghosted in Tracking, ignores the job and inspects the independent unchanged AI result. The flows verify active navigation, no automatic run/billing, new Execution access, private forms and persistent enhanced navigation.

Processed, Matches/Ignored and Tracking/Ghosted/Offer/Insights were measured at 100% and 200% text size without page-level horizontal overflow. Native links/forms work without enhancement. Synthetic Processed, Applied and Ghosted screenshots were inspected locally.

An isolated branch Compose stack using `.env.example`, fresh synthetic identity and separate loopback port 8876 built and reached web/worker readiness. Six authenticated workspace/legacy views and internal health returned 200; private responses remained `no-store`. No production users, credentials or data were imported.

## Boundaries

Approved/Needs review/Mismatch are presentation labels for the existing `match`/`review`/`excluded` ranking outcomes. Automatic exclusion/confidence settings and AI/cache semantics do not change. Matches accepts explicitly selected jobs with any AI state. Existing states, milestones, dates, event history, frozen scores and archived outcomes remain compatible; tracking updates never submit applications or send messages.

No source, AI, Telegram or email calls were used for verification. Performance and security guards from the existing navigation remain applicable; this change makes no universal latency promise.
