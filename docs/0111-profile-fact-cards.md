# 0111: Named fact cards (`Title + Description`) for Additional experience, skills, and education

- Status: Accepted
- Date: 2026-11-22

## Context

`Additional experience`, `Additional skills`, and `Additional education` rendered as single 7-row textareas inside `.narrow-panel`, making it awkward to maintain multiple distinct topics (such as separate skill areas, projects, or degrees) with rich descriptions, while rigid LinkedIn-style forms (dates, dropdowns, proficiency levels) would add unwanted friction.

## Decision

1. **Repeatable 2-field fact cards (`profile.py`, `_fact_cards.html`, `preferences.html`, `preference_routes.py`)**:
   - Render `Additional experience`, `Additional skills`, and `Additional education` inside a wider `.wide-panel` (`860px`) as repeatable **Title (optional) + auto-growing Description** cards with **`+ Add item`** and **`Remove`** controls (plus wider, taller textareas for `Target role` and `Filtering notes`).
   - Serialize entries cleanly into existing `background`, `additional_skills`, and `education` text fields using `## Title\nDescription` blocks (`parse_facts` / `serialize_facts`) — zero DB migration, 100% backwards-compatible with legacy plain text (parsed as a single untitled card), and compatible with existing AI prompts and exports.
2. **Progressive enhancement with native fallback (`app.js`, `preference_routes.py`)**:
   - With JS enabled, `+ Add item` and `Remove` update the DOM instantaneously with a live combined character counter (`used / max_length`) and dirty-form tracking.
   - Without JS, `action=add_fact` and `action=remove_fact:<index>` re-render the form server-side while preserving unsaved drafts.

## Consequences

- Users can organize rich supplementary experience, skills, and education into scannable named notes without rigid form fields, and existing plain-text profiles continue working untouched.
