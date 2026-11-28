# Evaluation quality 3-arm comparison — 2026-11-28

Completed 2026-11-28T10:11Z on branch `antigravity/recommendation-quality` (`EVALUATOR_VERSION` `5.0.0`, `SCREENING_VERSION` `4.0.0`) using an isolated temporary SQLite database, synthetic Senior/Staff Backend CV, and `TEST_OPENROUTER_API_KEY` under an explicit \$0.75 cap.

## Result

**`Jev 1.14 → GPT-6 Luna (reasoning: low)`** achieved **100% agreement (24/24 cases, 78/78 checks, 0 errors)** across every anti-interest, location, language, employment/duration, and edge-control scenario, costing **\$0.02823** for 24 postings (**\$0.00118/job**) — only **+\$0.00080 (+2.9%)** more than `Jev → Luna (reasoning: off)` while eliminating both the malformed-JSON `JobAssessmentError` and the unspecified-remote location false positive.

| Arm | Cases passed | Checks passed | Errors | Median s/job | Total cost (24 jobs) | Text-only cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `Jev → Luna (reasoning: off)` | 22/24 (91.7%) | 73/75 (97.3%) | 1 | 4.53s | \$0.02743 | \$0.02037 |
| `Luna alone (reasoning: low)` | 23/24 (95.8%) | 76/78 (97.4%) | 0 | 5.08s | \$0.01926 | \$0.01926 |
| `Jev → Luna (reasoning: low)` | **24/24 (100.0%)** | **78/78 (100.0%)** | **0** | 5.62s | \$0.02823 | \$0.02117 |

- Actual cumulative OpenRouter spend across all 96 live requests (24 shared Jev + 72 Luna calls): **\$0.067862** (well within the \$0.75 cap). Jev screening cost **\$0.00706** across all 24 postings (median 0.26s/job) and was reused between Arms 1 and 3.

## Benchmark design (24 frozen cases)

Synthetic candidate settings: Senior/Staff Backend Engineer (Java/Go/Python/Kafka/Kubernetes), `Germany: Remote`, `employment_types = ['full_time']`, `contract_duration = 'unlimited'`, `languages = ['en', 'de']`, `product_anti_interests = "old-school banks, gambling, advertising technology"`.

- **Product anti-interests (6)**: cryptocurrency exchange (`P01`), modern B2B fintech payments startup (`P02`), vague recruiter fintech client (`P03`), 150-year-old traditional retail bank (`P04`), online casino/sportsbook (`P05`), programmatic RTB adtech (`P06`).
- **Location fit (6)**: South Africa–only remote (`L01`), US-only remote (`L02`), Worldwide remote (`L03`), EU/EMEA remote (`L04`), unspecified *"fully remote team"* (`L05`), mandatory London hybrid (`L06`).
- **Language requirements (4)**: mandatory Chinese + English (`G01`), mandatory French + English (`G02`), mandatory English + optional French (`G03`), complete posting with no language stated (`G04`).
- **Employment & role duration (5)**: *"Backend (Java) Engineer - 1 Year Contract (Fully Remote)"* tagged `full_time` (`E01`), German *"befristet auf 18 Monate"* (`E02`), freelance/B2B 6-month (`E03`), part-time 20h (`E04`), silent permanent full-time (`E05`).
- **Role fit & edge controls (3)**: working student (`R01`), pure React frontend (`R02`), truncated description ending in `...` (`R03`).

## Key observations

1. **All 5 reported production failure classes passed 100% on `Jev → Luna (reasoning: low)`**:
   - `P01` (crypto exchange → `product_category = crypto / web3`, `product_caution = no`, `match`), `P02` (fintech startup → `product_caution = no`, `match`), `P03` (vague fintech client → `product_caution = no/unknown`, `match`), `P04` (legacy retail bank → `product_caution = yes`, `review`).
   - `L01` (South Africa–only remote → `location = unmet`, `AI mismatch`).
   - `G01` (mandatory Chinese with `[en, de]` selected → `language_fit = unmet`, `AI mismatch`).
   - `E01` (1-year fixed-term contract tagged `full_time` → `employment_fit = unmet`, `AI mismatch`).
2. **Why `Jev → Luna (reasoning: low)` beat the other two arms**:
   - `Jev → Luna (reasoning: off)` hit a `JobAssessmentError` (incomplete/invalid JSON output) on `E01_one_year_contract` and falsely marked `L05_remote_unspecified` as `location = met`.
   - `Luna alone (reasoning: low)` had 0 errors and was 32% cheaper (\$0.01926), but also falsely marked `L05_remote_unspecified` (*"We are a fully remote team"* with no country/region) as `location = met`. In `Jev → Luna (reasoning: low)`, Jev's `unknown` prior combined with low reasoning caught `L05` accurately as `location = unknown` (`review`).
   - To strengthen all modes further, `SIMPLE_LOCATION_INSTRUCTIONS` and `evaluation.context()` were also updated after the experiment to state explicitly that bare *"remote"* / *"fully remote"* without country/region or explicit worldwide/anywhere wording is `unknown`, never `met`.
3. **Output budget**: Every `low`-reasoning response completed well inside `MAX_OUTPUT = 6000` with zero `finish_reason == "length"` truncations.

## Decision

Keep `Jev 1.14 → GPT-6 Luna` as the default pipeline and set `Settings.openrouter_reasoning = "low"` (`{"effort": "low", "exclude": True}`, `MAX_OUTPUT = 6000`), documented in [ADR 0120](../docs/0120-recommendation-quality-and-luna-low-reasoning.md).
