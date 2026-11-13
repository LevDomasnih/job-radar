# Salary target and benefit verification

Date: 2026-11-12. Base: `68f35d3c9f5eecde2c76141387ac41d49d9cb662`.

## Behavior

Preferences/setup have one minimum annual base salary target and no personal maximum. Source vacancy minimum/maximum values remain intact. A €120k target qualifies for €100k–140k, €140k–170k and a €120k endpoint; a known €110k maximum is below target. A lone €140k lower bound qualifies; a lone €100k lower bound cannot establish a €120k ceiling. Invalid/inverted ranges, missing values, unspecified/total/monthly/foreign pay remain unknown. The default compensation rating is 10/0 for established meeting/below-target conditions, remains a weighted preference and honors manual corrections. Zero makes the default rating dormant.

Separate bonus/equity facts contain yes/no/unknown, confidence, reason and posting references. Jev uses four extra typed questions within its existing request; text returns two structured fields within its existing request. No extra provider request or automatic processing was introduced. Known flags require cited posting passages, excluding metadata/company-only references. Model interpretation is not independently verified; the instructions distinguish actual cash/ownership offers from bonus points, DEI and financial-product references, and require explicit absence for No. Missing/ambiguous/unassessed fields stay unknown. Flags do not affect ranking/coverage or supplement base pay.

## Verification

- **33 new checks** cover salary boundaries and malformed/incomparable ranges, rules/AI consistency, zero-target behavior/manual corrections, direct benefit evidence, missing legacy fields, independent scoring, mocked Jev/text schema extraction with one request per stage, single-field forms, profile migration preservation, private UI/history/run/export/Telegram presentation and customized criterion types.
- **124 existing focused checks passed**, covering assessment evidence, dashboard/settings behavior, accounts/development bootstrap, storage/migration concurrency, Telegram formatting/delivery, and five browser flows including dashboard interaction, inline errors and responsive layouts at 375/768/1440px. Unchanged successful cases were reused after the final narrow evidence-gate fix; affected custom-type and rule cases were rerun. CI exposed one older upgrade test's hardcoded migration count; its expected list now includes migration 019, and the affected preservation test passed locally.
- Migration 019 removes only the retired live profile key. Temporary upgrade checks preserve every other setting, original run configurations, encrypted credential bytes and database integrity/foreign keys. Old `salary_max` JSON is accepted on read and omitted from new live settings, while unrelated unknown keys remain forbidden.
- Mocked complete assessments display separate flags in the inbox, detail, saved run, historical view, export and Telegram HTML. Untrusted posting text stays escaped. Another account cannot read the saved run and receives its own unknown baseline flags.
- All provider interactions in these checks use mock transports. No real generation, notification, ingestion or provider metadata call was made. Existing byte-based atomic reservations, output caps and fault/uncertain-send rules remain in force.

Evaluator/screening versions 3.5/2.5 preserve old histories while marking prior current evaluations stale. Source salaries with an unspecified kind still cannot establish annual base pay. Existing positions need explicit evaluation to acquire the new facts; rule-only processing leaves benefit flags unknown. These checks verify contracts/handling, not empirical model accuracy.

Jev request structure was checked against the primary [OpenRouter explanation](https://openrouter.ai/blog/insights/what-is-jev/): multiple typed questions share a request and answers retain their supplied keys. No live paid API test was performed.
