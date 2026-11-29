# Job Radar visuals

Adapted from [personal-infra/visuals](https://github.com/ValeriiZhyla/personal-infra/tree/bc75d7ac232f5972be3704366e8101f6d99122d0/visuals): dark windows, thin gray borders and restrained navigation, with Job Radar's status colors and console typography.

- [Design guide](design-guide.md): palette, typography, components and accessibility.
- [Color accent rationale](color-accents-proposal.md): approved Emotional Damage palette, semantic usage and repository ownership; implemented under [0070](../docs/adr/0070-restrained-semantic-color-accents.md).
- [Browser reference](reference.html): local component reference using the application's real stylesheets. Open directly or serve the repository with a local static server.
- [Theme](../src/job_radar/web/static/theme.css): shared tokens and font declarations.
- [Components](../src/job_radar/web/static/app.css): responsive dashboard and form styles.

Production loads every asset locally. There is no CDN, frontend framework or extra build step.
