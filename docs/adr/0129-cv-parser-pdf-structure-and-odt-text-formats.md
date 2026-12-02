# 0129: Spec-accurate PDF validation and ODT, TXT, and MD CV formats

- Status: Accepted
- Date: 2026-12-02
- Extends: [0056](0056-private-cv-and-profile-enrichment.md), [0064](0064-direct-cv-upload-and-in-place-switches.md).

## Context

Clean LibreOffice Writer and Ghostscript-distilled PDFs were being falsely rejected by `cv_extract.pdf()` for three reasons:
1. PDF Outline (bookmark) dictionaries use `/Next` as a doubly linked sibling pointer (ISO 32000-1 §12.3.3), but the parser treated every `/Next` key anywhere in the document as an Action dictionary.
2. Tagged PDF `/StructElem` dictionaries use `/A` for layout/list accessibility attributes (`{'/O': ...}`, ISO 32000-1 §14.7.2), but the parser treated every `/A` key as an Action dictionary.
3. Recursive DFS counted indirect object hops twice toward a fixed `depth <= 40` limit, causing ordinary multi-heading `/Outlines` lists and `/StructTreeRoot` trees to hit `limits`.

At the same time, users authoring CVs in LibreOffice Writer (`.odt`) or plain text / Markdown (`.txt`, `.md`) had to export to PDF or DOCX before uploading.

## Decision

1. **Context-aware iterative PDF inspection (`cv_extract.pdf`)**:
   - Propagate `action=True` across `/Next` only when the parent dictionary is itself an Action (covering both single Action dictionaries and `ArrayObject` action chains, closing an earlier array-of-actions gap) and disallow `/Next` chaining on `/OpenAction` `/GoTo` dictionaries.
   - Continue treating `/A` as an Action by default across `/Annots`, `/Outlines`, and unknown dictionaries, exempting `/A` only on genuine `/StructElem` dictionaries outside `/Annots`/`/Outlines` whose resolved `/A` value is a valid structure attribute object (`'/O' in attr`, `'/S' not in attr`, `/Type != '/Action'`) or bounded array of such attribute objects and revision integers — while still traversing nested objects for forbidden keys.
   - Replace recursive DFS with an iterative BFS worklist (`collections.deque`) where indirect hops reset direct inline container depth (`<= 40`) and total visited graph nodes stay bounded (`<= 50,000`).
   - Resolve indirect `/URI` strings (and validate Catalog `/URI << /Base ... >>` dicts), inspect link `/PA` actions, allow trailing spaces on the `%PDF-` header, accumulate raw page text up to `MAX_TEXT * 4` before `clean_text()` enforces `MAX_TEXT`, unlock permissions-only (empty user password) PDFs via `reader.decrypt('')` while still rejecting password-locked PDFs, and fall back to `strict=False` only when `strict=True` fails with a non-`CVError` parser exception (still running the full security walk and sandbox bounds).

2. **Add `.odt`, `.txt`, and `.md` CV formats and tighten DOCX/ODT ergonomics through the existing `cv-parser` sandbox**:
   - Extend the fixed IPC wire protocol (`b'O'` for ODT, `b'T'` for TXT/MD alongside `b'P'`/`b'D'`), `cv.filename()`, `cv_contract.ERRORS`, `_cv_upload.html`, and `cv-upload.js`.
   - **DOCX (`cv_extract.docx`)**: accept schemeless and whitespace-padded external `/hyperlink` URLs (matching PDF/ODT while still blocking unsafe schemes and non-hyperlink external relationships), support both Transitional and Strict OOXML namespaces with `<w:tab/>`/`<w:br/>` spacing, and raise the ZIP entry compression ratio cap to `200:1` alongside the hard 2 MiB actual XML read bound.
   - **ODT (`cv_extract.odt`)**: enforce the same bounded in-memory ZIP/XML limits (`200:1` ratio, 2 MiB/XML actual read, 8 MiB total XML) and `defusedxml` parsing as DOCX; validate `mimetype` (`application/vnd.oasis.opendocument.text`), `META-INF/manifest.xml` (rejecting `<manifest:encryption-data>` as `encrypted`), and `<office:text>` in `content.xml`; reject macro/script folders (`Basic/`, `Scripts/`, `Dialogs/`), embedded objects (`ObjectReplacements/`, `Object *`), active/form/DDE/source tags, and external non-hyperlink or unsafe-scheme `xlink:href` targets while tolerating standard empty LibreOffice placeholders (`<office:scripts/>`, `<office:forms/>`, empty `Configurations2/*.xml`); extract paragraphs, headings, inline spaces/tabs/line breaks, tables, and headers/footers from `content.xml` and `styles.xml` while omitting `<office:annotation>` comments.
   - **TXT / MD (`cv_extract.plain_text`)**: decode UTF-8 (with optional BOM) and explicit UTF-16 LE/BE BOM streams while rejecting NUL characters, non-UTF-8/invalid streams, and non-whitespace ASCII control characters as `format`; enforce `clean_text()` character/alphanumeric bounds (`10..30,000` chars). Extracted text remains Jinja2-escaped inside `<pre class="cv-text">` and encrypted in `user_cvs` and frozen run snapshots.

## Consequences

- Clean LibreOffice, Word, Google Docs, and Ghostscript PDFs with bookmarks and tagged structure trees are accepted without weakening script, form, embedded-file, or unsafe-action rejection.
- Users can upload `.pdf`, `.docx`, `.odt`, `.txt`, or `.md` CVs under the same 5 MiB / 30,000-character limits, sandbox isolation, and owner-scoped encryption contract, with no new runtime dependencies.
