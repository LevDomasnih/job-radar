# Want to Apply and Tracking

To record an application submitted through another job board, a company site or
a referral, open **Tracking → Add application**. Enter the position and company,
an optional job link, the application date (or Date unknown), current stage and
an optional note. Later-stage dates stay unknown until you record them. Manual
applications use the same stages, outcomes, follow-ups and Insights. Their detail
page also lets you correct the position, company and link.

You can also send **`/track`** to your linked private Telegram bot. Follow the
prompts and choose **Save application** after reviewing the preview. See
[Telegram commands](telegram-commands.md).

Choose **Want to apply** in Inbox to add a vacancy to your private **Want to Apply** view. AI approval alone does not add it. There is no submenu; manually selected jobs can be included before evaluation. Ignored positions are in Inbox.

After submitting an application yourself, choose **Mark applied** in Want to Apply or on the position. Open **Tracking**, whose first/default **Applied** tab lists all submitted applications, including progressed and closed records. Other tabs are In progress, Rejected, Ghosted, Offer and Insights. In progress covers Applied, Screening and Interviewing. Offer includes pending, accepted and declined offers. **All closed** retains withdrawn and other closed outcomes. Existing `/applications` bookmarks still work.

- **Update application** opens its own Tracking workspace, with the same position and company notes shown on the posting. The saved evaluation and original posting have separate links. A captured Match remains the score from when you applied. Evaluator version updates preserve capture of still-current completed assessments; changed posting/settings assessments and missing captured evaluations are not substituted.
- **Application actions** is separate from the stage display. Choose **Proceed to Screening**, then **Proceed to Interviewing**, then **Proceed to Offer** to record each next stage with today's date. Offer is the final active stage. Individual interview rounds belong in activity notes.
- **Close application** asks for a required reason: Rejected, Ghosted or Withdrawn, plus Offer accepted or Offer declined at Offer. Add an optional note; for a cancelled vacancy, use Rejected and optionally "Hiring cancelled". Closing keeps the current stage and records today's date. **Edit closure** changes the reason/note after closing.
- **Reopen application** restores active tracking without losing its milestones.
- **Next action** stays visible. Edit its text and follow-up date directly; date corrections are under **Application details → Edit dates**. Unknown dates may stay blank. Follow-up dates are shown without sending messages.
- **Activity** shows the latest five events directly. **Add update** logs a dated event; earlier activity is available on demand, up to 100 events on screen.
  **Settings → Export** (`Download jobs (JSON)`) includes the complete application history.

Ghosting is recorded manually, never inferred from elapsed time or a source
vacancy disappearing. To skip a stage or correct a mistake, use **Application details → Correct stage**, with an optional date (leave it blank if unknown). Choosing an earlier stage removes later
milestones from insights while keeping timeline history. Changing discovery
status away from Applied removes tracking; marking Applied again restores the
same history. The MVP tracks one application per account/vacancy.

## Reading insights

**Application funnel** counts applications that reached each stage or further.
An application that skips screening and enters interviews counts toward the
screening-or-further threshold without inventing a screening meeting/date.
Offers remain offers after acceptance or decline. **Closed by stage** separates
rejection, ghosting and your own decisions at the last stage reached.

Applied-from/through filters select an application-date cohort, including its
later outcomes. Applications still active remain unresolved. Legacy Applied
records start with an unknown application date and appear in Applied; date filters
exclude them with an explicit count until you supply a date. Timing statistics use only recorded dates and display the sample size. Application dates use your configured account timezone (derived from your browser on registration and editable under **Account → Timezone**; fallback `Europe/Berlin`) and can be corrected.

Your application history is private to your account. Tracking requires no AI
key, creates no pipeline run and sends no messages. Applied jobs remain outside
automatic evaluation and new-job digests, including after closure.

## Notes in Tracking

Position and company notes remain visible for open and closed applications. For source-linked positions, edits update the same notes as the posting and company pages, with the same autosave, version history and conflict protection. Activity updates are dated events; they do not replace these ongoing notes.

Manually added applications have private position notes and a separate company note. Equal company names stay separate. Under **Application details → Company notes selection**, explicitly choose an existing private company note to share it with another manual application, or start a separate one. Changing a title/company label keeps the current notes. Previous company notes remain available after changing this selection.

Removing a manual application deletes its position note and activity. Company notes are kept for reuse. **Settings → Export → Download notes** includes manual position/company notes, including company notes no longer attached to an application. Account deletion erases all of them.
