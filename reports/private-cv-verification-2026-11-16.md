# Private CV and profile enrichment verification

Date: 2026-11-16. Scope: CV upload/isolation/encryption, independent profile subpages, frozen AI context, admission, migration and directly affected navigation/deployment. Focused review by the current subscription-authenticated Codex agent; no independent/full-codebase review or API-billed reviewer.

## Verified behavior

- PDF and DOCX structure extraction, Unicode normalization and table/header paragraphs; encrypted, scanned, active-PDF, macro/embedded-object, path-traversal, XML-entity, external-template, oversized/decompression and invalid-format rejection.
- Owner-only CSRF/origin-protected upload/preview/removal, bounded actual streamed bodies, one current original, stale revision guards, per-owner attempts and upload admission (at most one upload per owner and two globally). Invalid replacements retain the previous encrypted CV. Parser failure/reply errors cannot expose upstream diagnostics.
- Separate CV/Additional experience/Additional skills/Target role/Education/Filtering notes. New CV profiles require baseline plus target role, while additions can remain blank. Existing mixed experience stays intact and legacy profiles/snapshots remain readable until adoption. Completing the two required pieces completes setup; removal pauses future CV-based work.
- Original and text encryption bind owner/purpose. Wrong-owner/wrong-purpose and corrupted ciphertext fail closed. Historical encrypted text remains usable after replacement; removal does not silently lose its master-key guard. Account erasure removes owner CV/history without touching another owner's CV.
- Both Jev and text evaluation receive the frozen CV plus additions. Generation receives the CV/additions/search notes but excludes filtering notes. No ciphertext or raw CV enters stored evaluation configuration. Content changes alter semantic keys; renamed/re-encrypted identical text preserves them, and blank new fields retain exact pre-CV reference keys. Bad CV ciphertext stops before provider spending.

## Checks

- Initial broad offline suite: **899 passed, 77 expected opt-in skips**. Subsequent security/cache/profile deltas were checked separately: **75 focused checks passed**, and **31 final protection checks passed**, with required CI covering the exact PR head.
- Profile/generator browser flows: **6 passed** across 320px native Chromium, 375px iPhone/WebKit and 1440px Chromium. CV picker/drop, text preview, independent section saves, failed replacement preservation, explicit query Apply/edit, persistent shell and 100%/200% reflow were exercised. Additional navigation, identity/prefetch, network-failure recovery and the general dashboard smoke flow were checked; one adapted test needed to wait for the new subpage before intentionally interrupting navigation.
- Real isolated Compose HTTP smoke: PDF and DOCX uploaded through web and parsed through the restricted service; active PDF rejected and previous CV preserved; private replacement/text preview succeeded. No real account file was used.
- Container boundary inspected: parser has no network, database/key/credential mount or secret environment; root is read-only, capabilities dropped and no-new-privileges enabled, with 256 MiB/0.5 CPU/16 PID limits. Child-only seccomp tests deny new sockets/processes, parent signals and file writes. Real extraction succeeds under those restrictions.
- Packaging/Compose validation, final exact-head review/CI and production/local-pilot health are required before release. The branch preview uses loopback `127.0.0.1:8825` and separate persistent data; no production keys/accounts are copied there.

## Limits

Extraction can lose visual ordering; the text preview exposes what AI receives. No OCR, password unlocking, Office automation or external antivirus service is used. Validation/isolation do not certify an original as malware-free: originals remain encrypted and are never served. Source claims and candidate data remain unverified. Tests use synthetic documents/mocked AI; no paid generation or notification was sent for routine verification. Earlier runs retain encrypted text snapshots; ordinary removal affects the current CV, while account erasure removes live private history. Keep the original master key with the database.
