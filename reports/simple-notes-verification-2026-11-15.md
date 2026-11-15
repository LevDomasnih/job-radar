# Simple notes and Tracking verification — 2026-11-15

Scope: [0050](../docs/0050-simple-notes-and-applied-tracking.md), [PR 44](https://github.com/ValeriiZhyla/job-radar/pull/44).

## Data and behavior

Five integration cases cover private company-note lists, creation/edit/deletion, stale revisions, CSRF/origin rejection, escaping, bounded text, safe returns, company-note export, notes at each personal stage, stale position-note protection, independent AI keys, no implicit runs/billing/delivery, first/default Applied, old links and tenant-safe account erasure. Migration testing reopens schema 027 with private marks/observations/products/source evidence and public research: private text is copied to ordinary notes, public research is excluded, original rows/ciphertext/key are preserved and foreign keys remain valid. Reopening does not duplicate imported notes.

The initial affected offline checks passed 93 cases; the one revised legacy-alias fixture was corrected to allow its existing public identity context while still rejecting private-note leakage. Follow-up checks passed 39 cases plus seven opt-in skips; two old state/migration expectations were updated and passed with the new erasure check. Initial complete CI passed 805 cases and skipped 71; two storage tests still hardcoded schema 027. Their inventory/count expectations now include additive migration 028; all nine storage cases passed (4.94s). Required final-head CI covers the full suite, packaging and both Compose configurations.

Focused review additionally caught deletion of a last standalone company note: it now returns to the company-note library instead of an inaccessible empty company page. Its owner/privacy/revision/safe-return integration case passed, including this branch. Legacy Applied redirect filters are bounded. These small follow-ups do not change the successful layout/browser inputs.

## Browser and layout

Four new complete flows passed in 33.24s: 375px WebKit and 1440px Chromium, each with JavaScript on/off. Save position notes, add two company entries from the position, open each private library, return with list context, edit a company note, inspect two full-width position cards, apply and confirm first/default Tracking Applied. Another account cannot see the notes. No pipeline or charges are created. Company pages reflow at 100%/200% text size and cards occupy separate full-width rows. Phone/desktop screenshots were inspected.

Another 25 browser regression checks passed in 211.54s: revised shortlist/application flows, 320/375/1440px grouped navigation with native/enhanced access, dirty-form/session controls, posting-fit surfaces, responsive application states and historical funnel/outcome charts. Existing typography/control tokens and native semantics remain in use.

## Isolated deployment and persistence

The branch Compose stack built using `.env.example`, separate data and loopback port 8877. A synthetic account/position created position and company notes through the real HTTP forms. Eight authenticated workspace/legacy routes returned 200/no-store. Restarting both containers preserved notes and the signed-in session; web/worker returned healthy with schema 028. Independent storage checks found no provider credentials, pipeline runs, charges or deliveries. No production data/users/keys were imported.

Production rollout must use the exact-head reviewed PR and guarded main-push deployment, then synchronize the local pilot. Verify original business tables, runtime environment and keys, database integrity/foreign keys, expected note migration counts, HTTP-to-HTTPS/HSTS, private-view authentication, release assets and all four service health checks. Record actual rollout evidence on the PR.
