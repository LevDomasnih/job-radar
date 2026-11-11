-- Preserve product qualifiers just as observation/review qualifiers are kept.
-- Legacy rows and private overlays retain their values and history.
ALTER TABLE company_products ADD COLUMN source_context TEXT NOT NULL DEFAULT '';
