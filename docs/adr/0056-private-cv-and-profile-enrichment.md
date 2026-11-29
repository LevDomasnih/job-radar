# 0056: Private CV baseline and separate profile enrichment

- Status: Accepted
- Current-title/education editing, tab order and upload presentation superseded by [0057](0057-simple-cv-profile-and-navigation.md).
- Date: 2026-11-16
- Extends: [0055](0055-explicit-discovery-preferences-and-split-notes.md).
- Supersedes: the combined experience/skills editor and new-account setup in [0045](0045-profile-experience-and-expectations.md) and [0052](0052-focused-preferences-and-education.md).

## Context

A short experience/skills field cannot represent the user's current experience well. A CV is already a distilled account, but omits useful projects and skills. The product needs that baseline plus free-form additions, without becoming a résumé generator or running document parsers alongside account secrets.

## Decision

Your profile defaults to CV and has separate CV, Additional experience, Additional skills, Target role, Education and Filtering notes tabs. Preserve existing mixed experience verbatim in Additional experience (the historical storage key remains `background`). Keep optional current title there as context. Add bounded `additional_skills`; preserve education, location and separate search/filtering notes. Each native owner-bound form edits only its section, keeps safe validation drafts and supports existing enhanced navigation. File selection also supports drag-and-drop, with an explicit upload/replace action.

New accounts use profile version three: a CV and target role are required for new pipelines/search generation; enrichment is optional. Uploading a CV or saving a new profile tab adopts version three. Existing version-one/two profiles and historical/queued settings remain readable and operational until adoption; no migration fabricates a CV or erases experience. Completing CV plus target role completes setup without an extra wizard step. Removing the current CV pauses future version-three work. Bot/schedule/manual admission recheck readiness; old queued work retains its original snapshot.

Accept PDF and DOCX, at most 5 MiB and 30,000 extracted text characters, with at most 20 PDF pages. Validate real structure rather than trusting MIME/extension. Reject encrypted/scanned/empty/over-complex PDFs and unsupported active content, scripts, forms and embedded media. DOCX uses bounded in-memory ZIP/XML parsing, no filesystem extraction, strict member/decompression limits, entity-safe XML, and rejection of macros, embedded packages, external resources and active objects. Ordinary web/mail/phone hyperlinks are never followed. Text extraction has no AI call, web fetch, OCR, Office subprocess or paid retry.

Parse exclusively through the `cv-parser` Compose service over an owner-UID, mode-0600 Unix socket. It has no network, account-data/key/credential mounts or environment secrets, a read-only root, dropped capabilities, no-new-privileges, 256 MiB memory, half a CPU and 16 PIDs. A fresh child reads each document; the parent never receives its bytes. Child limits include 192 MiB address space, eight CPU seconds, an 18-second alarm and parent cleanup after 20 seconds. A child-only Linux seccomp filter rejects new sockets/connections/listeners, process creation/execution, process-memory access, parent signals and alternate syscall ABIs. Only the inherited request socket remains usable. This prevents a compromised parser from persisting a helper or intercepting another user's connection. Fail closed outside supported restricted Linux Compose deployment. Health checks exercise the same child boundary.

Web accepts at most two concurrent CV uploads, enforces actual streamed byte/time limits before multipart spooling, closes temporary files even on CSRF rejection and rate-limits authenticated attempts. CSRF/origin/session checks remain mandatory. Bound parser replies and expose only fixed errors. Never log document content or parser diagnostics. Failed parsing, stale revisions or access revocation leave the previous CV intact. Recheck owner/revision/admission under the replacement transaction; write current file and settings atomically. Names are display metadata, never paths. Store one current original per owner, encrypted with tenant/purpose-bound authenticated encryption; never serve original files inline or for download.

Store an encrypted extracted-text snapshot plus its content hash/byte count in settings; freeze that same encrypted snapshot in queued runs. Decrypt only for an owner-only text preview or an actual AI action. Paid prompts use CV text plus additional experience and skills. Candidate source text is untrusted data and cannot override execution/schema constraints; CV omissions do not prove missing experience. Generation still excludes filtering notes; review still excludes search notes. Never send CV ciphertext to models, and never put contacts/employer names/private project identifiers in generated source queries. Evaluation configuration/history contains the CV text hash, not plaintext or ciphertext. Content changes invalidate relevant paid keys; filename/encryption-nonce changes do not. Blank new fields preserve old evaluator 3.8/screening 2.8 keys, avoiding unrelated respend. Budget estimates include frozen CV bytes.

Migration 031 adds only owner-keyed current-CV and attempt tables. Existing rows, sessions, secrets, keys, schedules, snapshots and usage stay unchanged. Missing-key guards include current and historical encrypted CV text, even after the original is removed. The existing account purger deletes both CV entities and all owner history. Normal removal replaces only the current CV; old encrypted text remains in historical run settings for reproducibility.

## Consequences

- Users can maintain one current CV and enrich it without a career-level taxonomy or CV editor.
- Extraction may lose visual order in complex layouts; an escaped plain-text preview exposes what AI receives. Scanned/protected/interactive documents need a text-based export.
- Isolation and validation reduce risk; they do not certify an original file as malware-free. Originals stay encrypted and are never distributed. No CV is uploaded to an external scanning service.
- Compose gains one restricted helper and a bounded ephemeral socket volume; no public port, new key or additional provider is needed. Plain `uv run ... serve` has no unsafe parser fallback.
- Earlier releases cannot read version-three settings. Fix forward; preserve the database and original master key together before considering a rollback.

Security references: [OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html), [pypdf extraction resource considerations](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).
