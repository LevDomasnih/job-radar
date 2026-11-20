# Jev → Luna context and contract audit

Date: 2026-11-19. Focused audit before changing defaults; no new live generations, production mutations or messages. Private CV text and per-account assessments are excluded.

## Input inventory

| Input | Jev | Luna | Handling |
| --- | --- | --- | --- |
| Frozen CV text | Yes | Yes | Owner/purpose-bound decryption, length/hash checks, untrusted candidate data. |
| Additional experience/skills/education | Yes | Yes | Frozen saved profile; omissions do not prove inability. |
| Target role and filtering notes | Yes | Yes | Separate from collection/search notes. |
| Destinations, attendance, working languages | Yes | Yes | Complete alternatives and explicit CV/preferences. |
| Salary target/currency, product interests/cautions | Yes | Yes | Shared evidence guards and local ranking. |
| Active rubrics, rating anchors, label options | Yes | Yes | Jev typed questions; Luna rubric array. |
| Posting text and source metadata | Yes | Yes | Identical bounded p0 metadata/p1+ posting passages; no browsing. |
| Preliminary findings | Produces | Receives | Explicitly untrusted; Luna independently verifies against original context. |
| Weights, private notes, application state | Intentionally omitted | Intentionally omitted | Local scoring, annotations and paid-admission stops. |

An offline capture from an existing authorized experiment snapshot confirmed identical stage state, matching CV hash, 9 active criteria, 22 Jev questions and 8 passages. Before changes, the Jev/Luna requests were 79,032/44,343 bytes, respectively; Luna's preliminary evidence duplicated expanded source passages. This is one request, not a size/cost forecast. No new request reached a provider.

Run execution supplies the frozen owner CV to both stages, caches screening separately, checks personal decisions before verification and repeats access/spending/decision checks at atomic reservation. Search notes, private company/position notes, CV ciphertext and credentials never enter model inputs. Source passages are unverified claims, not trusted instructions.

## Findings and changes

1. Luna's generic string/number/null union allowed invalid criterion types and incomplete finding sets. New request schemas constrain each criterion and current citation IDs; server checks reject missing/extra/duplicate findings and invalid value types. Prose is never used to guess a missing structured decision.
2. Expanded source evidence unnecessarily enlarged the handoff. It now retains only exact current passage IDs and active findings, with complete original source context and immutable screening history.
3. A custom ID such as `scope__evidence` could overwrite another criterion's evidence question. A reserved namespace escape prevents collisions without changing ordinary keys.
4. Known truncation/trailing ellipses were not explicit to both models. Shared context now discloses them, and optional checks cannot infer neutral requirement absence from incomplete text.
5. Prompt guidance now distinguishes worldwide permission from missing permission, explicit attendance conflicts from uncertainty, and role scope from omitted technologies; custom rubrics remain authoritative.

The salary evidence policy is deliberately unchanged. Unspecified gross, foreign and nonannual compensation cannot establish the minimum annual base target. This is a separate policy/parser limitation, not missing model context.

## Defaults, compatibility and verification

New settings use Jev 1.14 → GPT-6 Luna, with full review/summaries and automatic exclusion off. Saved account modes, queued snapshots, history, corrections, costs and credentials stay intact. There is no SQL migration or implicit reevaluation. Screening/final versions become 3.2.0/4.2.0; only authorized runs can make requests. The existing high-confidence failure gate still applies and remains uncalibrated.

The preceding authorized 30-job experiment on old versions completed 90 calls: reference agreement was 89/146 Jev, 130/146 Luna and 136/146 combined. These agent-reviewed purposive cases are not independent accuracy measurements and do not validate revised prompts. No additional paid quality experiment was run.

Offline verification covers shared frozen context and privacy, typed outputs, exact active findings, compact citations, custom-ID collisions, incomplete postings, preserved choices, cache reuse, paid failure accounting and retry barriers. Focused tests and exact-head CI evidence are recorded before declaring the change ready. See [0090](../docs/0090-jev-luna-default-and-assessment-contracts.md) for protocol sources and the decision.

Local focused verification: 117 assessment/provider tests and 52 queue/context tests passed (overlapping subsets). Maximum-rubric schema checks confirmed 597 enum entries across strict objects, within the documented 1,000-entry limit; local documentation links and browser-shard coverage (120 cases, each exactly once) passed. Offline queue fixtures explicitly select rules-only execution, preserving their intended no-network behavior under the new defaults. Required full-suite and browser results are recorded on the exact [PR head](https://github.com/ValeriiZhyla/job-radar/pull/83); this is a focused subscription Codex review, not an independent audit.
