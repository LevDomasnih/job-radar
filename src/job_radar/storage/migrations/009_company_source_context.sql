-- Preserve salary headings and qualifiers separately from the short extract.
ALTER TABLE company_observations ADD COLUMN source_context TEXT NOT NULL DEFAULT '';
