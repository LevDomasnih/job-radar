# 0078: Settings exports without the top bar

- Status: Accepted
- Date: 2026-11-18
- Supersedes the authenticated window header in [0009](0009-monochrome-console-interface.md) and global export placement in [0026](0026-everyday-workflows.md).

## Context

The authenticated header repeated the sidebar and page heading while promoting a rarely used combined JSON export on every screen. The user requested removing the whole component and placing separate data downloads in a dedicated Export submenu under Settings rather than in Account.

## Decision

Remove the authenticated top bar, its external personal-home link, breadcrumb markup/styles and JavaScript breadcrumb updates. Preserve the sign-in brand header. Convert former breadcrumb labels into document titles where no explicit title existed, preserving useful browser navigation and the sidebar's selected state.

Add **Settings → Export** at `/exports` as its own workspace page. It has three explicit native JSON downloads:

- **Jobs**, `/exports/jobs`: saved posting text/metadata, current assessments/rankings, private state, labels/corrections and complete application history. Standalone note downloads are separate.
- **Notes**, `/exports/notes`: every owner company-note entry, including companies without positions, and every nonempty position note with identifying job/company context and timestamps. Preserve note text and revisions.
- **Pipeline executions**, `/exports/executions`: complete owner run history across task types, statuses/timestamps, progress/errors, and reported USD separately from unconfirmed held reservations. Exclude frozen settings, credential/CV snapshots, provider request payloads and delivery contents.

Keep `/export` as the historical combined JSON attachment with the same filename and fields for saved links and existing clients. Account's deletion disclosure points to the Export page; downloads themselves live on that separate page.

All reads require current owner authentication and use owner predicates and explicit field projections under a read snapshot. Downloads include all records rather than the UI's pagination or sample limits; they never enqueue work or contact providers. Return private no-store JSON attachments. Only the HTML `/exports` page participates in validated login destinations, private prefetch and enhanced navigation. Download paths stay outside the workspace URL allowlists and use native download links.

Keep existing controls, neutral cards, a dedicated download icon, mobile Settings access, keyboard interaction, native fallback and 200% text reflow. No schema migration or paid semantic-key change is introduced.

## Consequences

Daily screens start with their content. Users can find and download the relevant data type from one persistent menu entry, including notes and execution history the combined export did not fully cover. JSON is an offline data export; there is no new import or full-account restore workflow.

Verification: [focused export and navigation report](../../reports/settings-exports-verification-2026-11-18.md).
