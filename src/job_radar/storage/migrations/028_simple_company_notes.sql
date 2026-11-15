-- Private annotations, independent of evaluations and application state.
CREATE TABLE company_notes (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    text TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX company_notes_owner ON company_notes(user_id, company_id, updated_at DESC, id DESC);

-- Retain the original tables/snapshots. Convert private content to ordinary notes;
-- public automatic research is deliberately excluded.
INSERT INTO company_notes(user_id,company_id,text,created_at,updated_at)
SELECT user_id,company_id,trim(notes || CASE WHEN labels_json!='[]' THEN char(10)||'Labels: '||labels_json ELSE '' END ||
    CASE WHEN ratings_json!='{}' THEN char(10)||'Personal ratings: '||ratings_json ELSE '' END),updated_at,updated_at
FROM company_marks WHERE trim(notes)!='' OR labels_json!='[]' OR ratings_json!='{}';
INSERT INTO company_notes(user_id,company_id,text,created_at,updated_at)
SELECT owner_id,company_id,field||': '||text ||
    CASE WHEN value IS NOT NULL THEN char(10)||'Value: '||value||coalesce(' / '||scale,'')||' '||unit ELSE '' END ||
    CASE WHEN review_count IS NOT NULL THEN char(10)||'Reviews: '||review_count ELSE '' END ||
    CASE WHEN scope!='' THEN char(10)||'Scope: '||scope ELSE '' END ||
    CASE WHEN as_of IS NOT NULL THEN char(10)||'As of: '||as_of ELSE '' END ||
    char(10)||source_url||CASE WHEN source_context!='' THEN char(10)||source_context ELSE '' END,
    observed_at,observed_at
FROM company_observations WHERE owner_id IS NOT NULL;
INSERT INTO company_notes(user_id,company_id,text,created_at,updated_at)
SELECT owner_id,company_id,name||': '||description ||
    CASE WHEN labels_json!='[]' THEN char(10)||'Labels: '||labels_json ELSE '' END ||char(10)||source_url||
    CASE WHEN source_context!='' THEN char(10)||source_context ELSE '' END,observed_at,observed_at
FROM company_products WHERE owner_id IS NOT NULL;
INSERT INTO company_notes(user_id,company_id,text,created_at,updated_at)
SELECT e.user_id,c.id,e.text||char(10)||e.source_url,e.observed_at,e.observed_at
FROM company_evidence e JOIN companies c ON c.id=coalesce(
    (SELECT company_id FROM company_aliases WHERE source_name=e.company),
    (SELECT id FROM companies WHERE source_name=e.company));
