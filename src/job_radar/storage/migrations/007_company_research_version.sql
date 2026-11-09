-- Keep research-cache compatibility explicit without rewriting applied schema 006.
ALTER TABLE companies ADD COLUMN research_version TEXT;
