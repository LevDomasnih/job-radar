# CV and profile

Open **Your profile → CV** and upload a PDF or DOCX, then fill **Target role**, the next tab. Use **Additional experience**, **Additional skills** and **Additional education** only for context your CV leaves out. Education is read from the CV during AI review; the optional education field is a single free-form addition. Filtering notes has its own tab. Existing experience and education details are preserved.

Only one current CV is stored. Drop a file into the upload area or choose it in the file picker; upload starts automatically. Without JavaScript, use Upload/Replace after choosing. Review **Text used by AI** to check extraction. A rejected replacement keeps the previous CV. Removing it pauses future CV-based runs until another is supplied.

Files must be below 5 MiB; PDFs must be text-based and at most 20 pages. The extracted text limit is 30,000 characters. Password-protected, scanned, active/embedded-content and overly complex documents are rejected. Export a simpler text-based file if necessary. No OCR or AI extraction charge is involved.

The original and extracted text are encrypted and private to your account. Original files are never served back to browsers. Your CV text and additions reach OpenRouter only when you explicitly generate searches or start/configure AI pipeline runs. Search notes guide generation; Filtering notes guide job review. Uploading or editing starts neither action. Changing CV content or additions affects future assessments; an existing queued run retains its earlier encrypted profile snapshot. Previously sent provider requests cannot be recalled.

Use the sidebar and tabs to move between settings. Search generation is available on **Search setup**; other profile tabs only save their own fields.

For deployment, use Docker Compose: the restricted `cv-parser` service communicates with web through a private Unix socket and cannot access account data, credentials or a network. There is no host-process parsing fallback. Keep the database and existing master key together. See [0056](0056-private-cv-and-profile-enrichment.md) for limits and security boundaries and [0057](0057-simple-cv-profile-and-navigation.md) for compatibility.
