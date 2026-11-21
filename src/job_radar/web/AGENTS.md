# Web layer guide

Before editing templates, CSS, fonts, JavaScript modules or routes in `src/job_radar/web/`, read:
- [docs/agents/web-and-ui.md](../../../docs/agents/web-and-ui.md) — UI tokens, typography/fonts, controls, copy, workspace navigation, progressive enhancement and in-place actions.
- [visuals/design-guide.md](../../../visuals/design-guide.md) — visual palette, layout and component reference.

Also check the matching domain guide under `docs/agents/` when touching auth, CV/location/search forms, tracking or notifications. Keep route modules split by workflow without compatibility re-export modules, and update JS asset revisions whenever adding/editing static scripts.
