# Job Radar ingestion quality

Generated 2026-11-07T21:08:18.903595+00:00. All counts come from the local SQLite database.

## Collection

Unique vacancies: **232** across 159 companies. Total retrievals across all runs: 514. Initial-batch duplicate rate: 7.9%; all-run repeated-retrieval rate: 54.9%. The latter includes deliberate re-ingestion and is not a cross-posting estimate.

| Batch | Requests | Retrieved | New | Updated | Repeated | Failed segments |
| --- | --- | --- | --- | --- | --- | --- |
| 7f700e4b-34a9-4b70-aa10-75407aaf804d | 17 | 252 | 232 | 0 | 20 | 0 |
| f3696718-3dee-492d-b136-95497b8ebf08 | 17 | 252 | 0 | 0 | 252 | 0 |
| 5d72b99f-5251-423a-8677-c55afff1a8e4 | 1 | 5 | 0 | 0 | 5 | 0 |
| 3bb3fa03-0996-4e61-93f8-c43f83791739 | 1 | 5 | 0 | 0 | 5 | 0 |

Search associations overlap; segment counts do not sum to unique vacancies.

| Segment | Focus | Geography | Unique matches |
| --- | --- | --- | --- |
| S01 | Senior Backend Engineer — Germany | germany | 30 |
| S02 | Senior Platform / Infrastructure Engineer — Germany | germany | 30 |
| S03 | Senior Java / Spring Engineer — Germany | germany | 19 |
| S04 | Senior Distributed Systems Engineer — Germany | germany | 7 |
| S05 | Staff Software / Backend Engineer — Germany | germany | 19 |
| S06 | Staff Platform / Infrastructure Engineer — Europe remote | eu_remote | 30 |
| S07 | Senior Backend / Distributed Systems Engineer — Europe remote | eu_remote | 30 |
| S08 | Senior Platform / Reliability Engineer — Europe remote | eu_remote | 29 |
| S09 | Tech Lead / Technical Lead Backend — Germany | germany | 28 |
| S10 | Tech Lead / Lead Software Engineer — Europe remote | eu_remote | 30 |

Jobs matched by multiple segments: 20.

### Roles

| Value | Jobs |
| --- | --- |
| excluded | 6 |
| senior | 137 |
| staff | 42 |
| tech_lead | 21 |
| unknown | 26 |

### Technical specializations (multiple allowed)

| Value | Jobs |
| --- | --- |
| backend | 110 |
| database | 2 |
| distributed_systems | 54 |
| infrastructure | 141 |
| other | 43 |
| platform | 62 |
| reliability | 33 |

### Source work modes

| Value | Jobs |
| --- | --- |
| hybrid | 34 |
| onsite | 4 |
| remote | 125 |
| unknown | 69 |

### Description-adjusted work modes

| Value | Jobs |
| --- | --- |
| hybrid | 40 |
| onsite | 4 |
| remote | 119 |
| unknown | 69 |

### German hiring eligibility

| Value | Jobs |
| --- | --- |
| eligible | 133 |
| ineligible | 6 |
| unknown | 93 |

### Eligibility and opportunity

| Value | Jobs |
| --- | --- |
| eligible / germany_hybrid | 37 |
| eligible / onsite | 4 |
| eligible / remote | 23 |
| eligible / unknown | 69 |
| ineligible / remote | 6 |
| unknown / remote | 90 |
| unknown / unknown | 3 |

### Employer types

| Value | Jobs |
| --- | --- |
| inhouse | 7 |
| outsource | 15 |
| outstaff | 2 |
| product | 51 |
| startup | 13 |
| unknown | 144 |

### Collection geography (overlapping segment unions)

| Value | Jobs |
| --- | --- |
| both | 19 |
| eu_remote_only | 100 |
| eu_remote_segments | 119 |
| germany_only | 113 |
| germany_segments | 132 |

### Wire facet diagnostics (associations)

| Value | Jobs |
| --- | --- |
| eu_query_without_eu_wire_region | 19 |

### Preliminary relevance

| Value | Jobs |
| --- | --- |
| irrelevant | 17 |
| possibly_relevant | 204 |
| relevant | 11 |

### Decision reasons (overlapping)

| Value | Jobs |
| --- | --- |
| advertised_residence_required_outside_germany | 1 |
| architect_without_implementation_evidence | 11 |
| conflicting_or_foreign_role_location | 3 |
| customer_facing_or_consulting | 6 |
| description_requires_hybrid | 13 |
| description_requires_onsite | 2 |
| disclosed_range_overlaps_salary_preference_not_verified_base | 2 |
| engineering_ownership_unconfirmed | 24 |
| foreign_locations_without_german_hiring_confirmation | 84 |
| german_hiring_unconfirmed | 6 |
| germany_explicitly_excluded_or_relocation | 5 |
| germany_location_evidence | 133 |
| hybrid_separate_from_remote | 37 |
| intermediary_employer_unverified | 9 |
| it_operations_without_software_engineering | 1 |
| lead_without_hands_on_evidence | 6 |
| non_preferred_employment | 10 |
| onsite_outside_remote_or_hybrid_pool | 4 |
| source_description_appears_truncated | 29 |
| specialization_unconfirmed | 38 |
| target_level_unconfirmed | 24 |
| title_target_level | 206 |
| work_mode_unconfirmed | 69 |

## Salary and completeness

Disclosed salary: 35; undisclosed: 197. No salary was estimated or converted. Freehire ranges do not guarantee a base-pay discriminator; all are marked unspecified. Bonus, equity and TC statements remain in the description/raw JSON; none are added to base pay. The following medians are range midpoints, not verified median base salaries, and require at least three complete ranges with the same role, currency, period and kind.

| Comparable group | n | Median range midpoint |
| --- | --- | --- |
| excluded / EUR / year / unspecified | 1 | insufficient sample |
| excluded / PLN / day / unspecified | 1 | insufficient sample |
| senior / EUR / month / unspecified | 1 | insufficient sample |
| senior / EUR / year / unspecified | 5 | 86650.0 |
| senior / GBP / year / unspecified | 3 | 105000.0 |
| senior / PLN / day / unspecified | 1 | insufficient sample |
| senior / PLN / hour / unspecified | 6 | 167.5 |
| senior / PLN / month / unspecified | 2 | insufficient sample |
| senior / USD / month / unspecified | 2 | insufficient sample |
| staff / EUR / year / unspecified | 2 | insufficient sample |
| staff / GBP / year / unspecified | 1 | insufficient sample |
| staff / PLN / year / unspecified | 1 | insufficient sample |
| staff / USD / year / unspecified | 3 | 155000.0 |
| tech_lead / EUR / year / unspecified | 1 | insufficient sample |

Missing descriptions: 0; descriptions shorter than 200 characters: 0; apparently truncated source descriptions: 29; missing application URLs: 0.

## Source errors and filter audit

Every persisted page passed Pydantic validation, pagination echo checks, and checks for ignored parameters and values. Exact request parameters and response metadata are in `ingestion_pages`; run configuration is snapshotted in `ingestion_runs`. A missing warning validates parameter recognition, not the correctness of freehire enrichment or search recall. Wire facet diagnostics above expose any returned records whose source facets do not literally contain the requested location/mode.

```json
[]
```

## Useful share

Strict relevant remote share: **4.7%**. Share retained when cases needing review are included: **92.7%**. This retained share is not a verified useful-job rate. Unknown eligibility and Germany hybrid opportunities never count as confirmed relevant remote jobs. Eligible means evidence of German employment in the posting/source metadata, subject to verification with the employer.

Explicit Principal/Distinguished positions rejected: 0; management/consulting/customer roles rejected: 6; geography rejections: 6.

## Stratified description review

Sample seed 20261107; random within (search segment, relevance) strata, round-robin across strata, without replacement. This deliberately represents small segments and relevance groups; it is not a simple random market sample. The initial 1.0.0 sample is frozen in `review-sample.json` when present; the table shows current classifications after rule corrections. The review pack contains full stored descriptions and evidence. Review judgments are recorded separately in `review-notes.json`. This is a calibration review, not an independent held-out classifier evaluation.

| Stratum | Company | Title | Classifier | Review | Assessment |
| --- | --- | --- | --- | --- | --- |
| S01 | Clera | Senior Software Engineer | irrelevant | correct rejection | Senior product engineer with real backend architecture ownership, but the description explicitly says on-site Munich. Base salary in prose is EUR 90–130k plus equity; no remote opportunity. |
| S01 | Schwarz Digits | (Senior) Fullstack Software Engineer - Go / Kotlin / VueJS (m/w/x) | possibly_relevant | review required | Senior Go/Kotlin fullstack title is plausible, but the supplied description stops mid-sentence after qualifications. Germany is stated; work model, ownership and application accuracy cannot be verified from this fragment. |
| S01 | Mesalvo | Senior Software Developer Cloud (w/m/d) | relevant | plausible relevant | Real cloud and microservice architecture ownership with Java/C#, PostgreSQL and container work; Workday location says Remote Germany and prose offers remote work. No salary guarantee; direct source link not independently fetched. |
| S02 | Schwarz Digits | (Senior) Compute Platform Engineer - OpenStack, KVM, QEMU, libvirt - STACKIT (m/w/d) | possibly_relevant | review required | Senior OpenStack/virtualization platform work includes production debugging and upstream fixes, fitting infrastructure. Country is Germany; flexible hours do not establish remote work. Original URL is an aggregator. |
| S02 | Orderyoyo | Senior Data & AI Platform Engineer Remote | relevant | plausible relevant with caveat | Hands-on Python/SQL data platform migration and production ownership are substantial; remote with quarterly gatherings. Fabric/BI and applied ML dominate more than backend services. Prose caps pay at GBP 80k or local equivalent; source page confirms scope. |
| S03 | Accso – Accelerated Solutions GmbH | Senior Java Engineer* | irrelevant | corrected exclusion | Initial possibly-relevant result was a consulting false positive: core duties explicitly place the engineer in consulting/software projects for clients. Final rules reject it without relying on missing company_type metadata. |
| S03 | Device Insight | Senior Software Engineer (m/w/d) mit Schwerpunkt Backend & Cloud (Java / Kotlin) | possibly_relevant | corrected hybrid | Initial relevant classification was a remote false positive. The original Breezy description confirms hybrid work and Munich-area residence or relocation. Backend architecture is strong, but this is only a separate local hybrid lead. |
| S04 | LOXXESS AG | Senior IT System Engineer (m/w/d) - Data Center & Infrastructure | irrelevant | corrected exclusion | Initial possible candidate was an engineering-domain false positive: VMware, Windows/AS400, storage, cabling and backups define an IT operations role, with no substantial software development. Two home-office days are hybrid. |
| S04 | Core Talent Finder | Senior Software Engineer – Backend (Go / Distributed Systems) | relevant | plausible relevant | Senior Go distributed backend ownership, scalable network security services, production lifecycle and remote work fit well. Germany comes from source location; the named company is a recruiter and the actual employer remains undisclosed. |
| S05 | Sportradar | Staff Forward Deployed AI Engineer (m/f/d) | irrelevant | correct rejection | Internal AI delivery has real technical strategy and Python production ownership, rather than external sales advisory. Nevertheless, the description requires five office days in Leipzig, so rejection from the remote/hybrid target is correct. |
| S05 | adjoe | Staff Go Backend Developer (f/m/d) | possibly_relevant | correct separate hybrid | Strong Staff scope: 200M daily interactions, org-wide event streaming standards, data architecture and mentoring. Hamburg hybrid is collected separately; relocation support is not permission to assume the candidate will move. |
| S05 | ZenRows | Staff Software Engineer | relevant | plausible relevant | Staff IC product ownership and high-load developer infrastructure fit despite Go rather than Java. Prose explicitly allows work anywhere and mentions Deel employment; source country list includes Germany. Customer interaction supports product ownership, not consulting. |
| S06 | Jet HR | Staff Software Engineer | possibly_relevant | potential false negative | Italian description gives real architecture and full-cycle product ownership, Python/Django and AWS. It permits working anywhere with Italian-compatible time zones, but German employment legality is unstated; unknown is appropriate pending verification. Multilingual rules miss some ownership evidence. |
| S06 | Jobgether | Staff Platform Engineer | possibly_relevant | corrected geography uncertainty | Initial relevant result was a geography false positive: source facets include Germany, but the original Lever page names a role based in Canada with Americas support hours. Final rules retain unknown rather than asserting German hiring or definite exclusion. |
| S07 | SoTalent | Senior Backend Engineer (Remote) | irrelevant | correct rejection | Senior Kotlin/Python microservice ownership fits technically, but both the description and eligibility sentence require UK residence. German remote eligibility is explicitly incompatible. |
| S07 | Booksy | Senior Software Engineer | irrelevant | corrected geography rejection | The role mixes developer tooling with substantial Vue web ownership. More decisively, the description requires residence in the advertised country/region, which is Poland/Spain. Initial unknown is tightened to ineligible. |
| S07 | Jobgether | Senior Software Engineer (Backend): Onboarding | relevant | plausible relevant | Senior JVM/PostgreSQL/Kafka onboarding services have clear engineering ownership. Posting says based in Germany and offers hybrid or remote options. The link is an intermediary repost; employer and remote contract terms still need confirmation. |
| S08 | Clera | Senior Platform Software Engineer | relevant | corrected potential false negative | Initial unknown geography missed explicit fully remote within Europe and residence within three hours of CET, which includes Germany. AWS/PostgreSQL/Terraform platform ownership fits. Final classification accepts the stated geographic scope, subject to employer verification. |
| S08 | N26 | Senior Site Reliability Engineer - Connectivity | possibly_relevant | corrected hybrid; URL stale | Initial relevant result was a remote false positive: description requires a dedicated office day each week plus another chosen day. Service-mesh/SRE ownership is strong. Original N26 URL returned HTTP 404; this does not automatically close the stored vacancy. |
| S09 | Aufinity | Lead Software Engineer (m/w/d) | irrelevant | correct rejection | Technical leadership is hands-on: programming, reviews, architecture and seven years experience. Source work mode is onsite Cologne, and prose does not establish fully remote work; rejection is conservative. Location requirement has not been independently confirmed. |
| S09 | NTT DATA Deutschland SE von Jobs-Daheim.de | Lead Cloud Software Architect für Microsoft Azure (w/m/x) in Ettlingen | possibly_relevant | insufficient description | Aggregator fragment describes NTT DATA rather than role duties, then ends with an ellipsis. Lead Architect title cannot establish hands-on technical leadership. Consulting is plausible but not proven by this fragment, so unknown role is safer than inventing duties. |
| S09 | Device Insight | Senior Software Engineer / Technical Lead (m/w/d) mit Schwerpunkt Cloud & Azure | possibly_relevant | corrected level and hybrid | Original stored description explicitly combines technical team guidance and implementing concepts to production: Tech Lead is more accurate than Senior. Munich hybrid/residence wording prevents a fully remote classification. Source is the same employer as the separately reviewed backend vacancy; distinct slugs remain separate. |
| S10 | WIRE IT | Salesforce Technical Lead / Solution Architect | irrelevant | correct rejection | Salesforce Solution Architect at a self-described IT consulting partner is outside the target. Remote is Portugal-scoped; Germany is unconfirmed. Relevant Apex coding does not turn customer consulting into the desired product engineering role. |
| S10 | TECDATA ENGINEERING | Ingeniero DevOps / SRE / Platform Support Lead | possibly_relevant | review required | Spanish Platform Support Lead is mainly operations/support with meaningful scripting and IaC. Technical leadership may be real, but target career level and German employment are unconfirmed. Do not infer Tech Lead from Lead alone. |
| S10 | Jobgether | Tech Lead (Backend): Billing & Fees | relevant | plausible relevant | Backend Tech Lead owns billing architecture, idempotency, Java/Kotlin/Spring and production operations, with explicit hands-on code and mentoring. Germany and hybrid/remote choices are stated. Intermediary hides the employer; direct HTTP check returned 502, so availability is unverified. |
| S01 | SCHUFA Holding AG | Senior Software Engineer: AWS Native / Serverless, Typescript (m/w/d) | possibly_relevant | insufficient description | SCHUFA title suggests serverless software work, but the body is a clipped company introduction. No usable duties or remote terms are supplied. Retain for review without treating AWS in the title as proof of engineering ownership. |
| S02 | HOERBIGER Deutschland Holding GmbH | Senior AI Platform Architect (m/w/d) (Cloud-Architect) | possibly_relevant | corrected ambiguous role | AI platform architecture and governance are real, but the posting emphasizes strategic target states, recommendations and PoCs rather than substantial hands-on delivery. Architect-only title is now unknown; work mode and German remote terms also remain unconfirmed. |
| S02 | Jobgether | Senior DevOps Engineer | relevant | plausible relevant with caveat | Senior DevOps duties are genuine provisioning, access and lifecycle automation with IaC and scripting, not customer advisory. Germany and remote options are stated. Scope is sandbox operations rather than broad platform architecture; actual employer is undisclosed. |
| S03 | X1F GmbH | Senior Business Architect/Developer (m/w/d) - Java & Integrationslösungen im Team Engineering, Visua | possibly_relevant | insufficient description | X1F aggregator snippet contains a services-company introduction and no job duties. Consulting is likely but unproven in the retained text; Senior title alone cannot confirm relevant engineering ownership or remote access. |
| S04 | Celonis | Senior Software Engineer - Query Engine & Database Systems | possibly_relevant | correct separate hybrid | Excellent distributed query/database-engine work with modern C++/Java and technical roadmaps. Original Greenhouse page confirms hybrid Munich and asks about residence/relocation. Different systems language does not disqualify; remote incompatibility is kept explicit. |

Reviewed sample rows: 30/30.

## Highest-ranked remote candidates

| Company | Title | Score | Review |
| --- | --- | --- | --- |
| Jobgether | Tech Lead (Backend): Billing & Fees | 84 | Backend Tech Lead owns billing architecture, idempotency, Java/Kotlin/Spring and production operations, with explicit hands-on code and mentoring. Germany and hybrid/remote choices are stated. Intermediary hides the employer; direct HTTP check returned 502, so availability is unverified. |
| F11 | Staff Backend Engineer (all genders) – Remote within the EU | 81 | Staff backend technical authority over order workflows, Kafka, idempotency and integrations is an excellent specialization match. Source title specifies remote within the EU and source country is Germany; actual application is an Arc repost, so employer terms should be confirmed. |
| Core Talent Finder | Senior Software Engineer – Backend (Go / Distributed Systems) | 79 | Senior Go distributed backend ownership, scalable network security services, production lifecycle and remote work fit well. Germany comes from source location; the named company is a recruiter and the actual employer remains undisclosed. |
| Jobgether | Senior Software Engineer (Backend): Onboarding | 79 | Senior JVM/PostgreSQL/Kafka onboarding services have clear engineering ownership. Posting says based in Germany and offers hybrid or remote options. The link is an intermediary repost; employer and remote contract terms still need confirmation. |
| ZenRows | Staff Software Engineer | 78 | Staff IC product ownership and high-load developer infrastructure fit despite Go rather than Java. Prose explicitly allows work anywhere and mentions Deel employment; source country list includes Germany. Customer interaction supports product ownership, not consulting. |

## Real vacancy shortlist

Ordered by deterministic score; preliminary candidates include unresolved cases when needed. These are actual source records, not verified job offers. Salary kind and missing fields remain explicit.

| Company | Title | Location | Work model | Salary | Application URL | Classification | Reason |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Jobgether | Tech Lead (Backend): Billing & Fees | Germany | remote | not disclosed | [Application](https://jobs.lever.co/jobgether/d86170e0-fe04-45d3-84d9-4b6dc72522dd?utm_source=freehire.me) | tech_lead; eligible; relevant | Tech Lead backend, distributed systems, infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| F11 | Staff Backend Engineer (all genders) – Remote within the EU |  | remote | not disclosed | [Application](https://arc.dev/remote-jobs/j/f11-staff-backend-engineer-all-genders-remote-within-the-eu-px8jk9rirp?utm_source=freehire.me) | staff; eligible; relevant | Staff backend, distributed systems work with ownership evidence; German remote scope supported by source evidence. |
| Core Talent Finder | Senior Software Engineer – Backend (Go / Distributed Systems) | Berlin, Germany | remote | not disclosed | [Application](https://www.careers-page.com/core-talent-finder/job/V63Y76W8?utm_source=freehire.me) | senior; eligible; relevant | Senior backend, distributed systems, infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| Jobgether | Senior Software Engineer (Backend): Onboarding | Germany | remote | not disclosed | [Application](https://jobs.lever.co/jobgether/e580b16d-bf9a-450a-a5bd-0e9c4399971c?utm_source=freehire.me) | senior; eligible; relevant | Senior backend, distributed systems, infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| ZenRows | Staff Software Engineer | GRC; NOR; ITA; ESP; HUN; CYP; FRA; POL; SWE; TUR; BEL; DEU; DNK; EST; FIN; HRV; UKR; BGR; PRT; ISL; ROU; LUX; CHE; NLD; IRL; CZE | remote | not disclosed | [Application](https://builtin.com/job/staff-software-engineer/12096536?utm_source=freehire.me) | staff; eligible; relevant | Staff infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| Clera | Senior Platform Software Engineer | remote | remote | not disclosed | [Application](https://jobs.ashbyhq.com/clera/68e2fae1-ba8d-452f-a9e8-df49aa8acbfa?utm_source=freehire.me) | senior; eligible; relevant | Senior platform, infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| Mesalvo | Senior Software Developer Cloud (w/m/d) | Remote, Germany | remote | not disclosed | [Application](https://mesalvo.wd103.myworkdayjobs.com/Mesalvo/job/Remote-Germany/Senior-Software-Developer-Cloud--w-m-d-_JR100159-1?utm_source=freehire.me) | senior; eligible; relevant | Senior backend, distributed systems work with ownership evidence; German remote scope supported by source evidence. |
| Core Talent Finder | Senior Software Engineer – Networking (Go / Distributed Systems) | Berlin, Germany | remote | not disclosed | [Application](https://www.careers-page.com/core-talent-finder/job/V63Y7668?utm_source=freehire.me) | senior; eligible; relevant | Senior distributed systems, infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| Jobgether | Senior DevOps Engineer | Germany | remote | not disclosed | [Application](https://jobs.lever.co/jobgether/8a5c66d3-6774-4d0e-bd3b-2931b4091c73?utm_source=freehire.me) | senior; eligible; relevant | Senior infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| Mozilla | Staff Software Engineer, Firefox Enterprise | Remote Germany | remote | 81000.0–108000.0 EUR / year (kind unspecified) | [Application](https://job-boards.greenhouse.io/mozilla/jobs/8142616?utm_source=freehire.me) | staff; eligible; relevant | Staff infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| Orderyoyo | Senior Data & AI Platform Engineer Remote | Berlin, DE | remote | not disclosed | [Application](https://orderyoyo.teamtailor.com/jobs/8674453-senior-data-ai-platform-engineer-remote?utm_source=freehire.me) | senior; eligible; relevant | Senior platform, infrastructure work with ownership evidence; German remote scope supported by source evidence. |
| Neuroscale AI | Founding Staff Software Engineer • Python/FastAPI | Remote | remote | 100000.0–200000.0 USD / year (kind unspecified) | [Application](https://jobs.ashbyhq.com/neuroscale/d3ec6281-3914-4bd8-9b79-eb4f75a7ccb2?utm_source=freehire.me) | staff; unknown; possibly_relevant | Staff backend, distributed systems, platform, infrastructure work with ownership evidence; employment, work model or engineering scope still needs review. |
| Bloomreach | Staff DevOps Engineer  | Czechia | remote | not disclosed | [Application](https://job-boards.greenhouse.io/bloomreach/jobs/8329267?utm_source=freehire.me) | staff; unknown; possibly_relevant | Staff backend, distributed systems, infrastructure, reliability work with ownership evidence; employment, work model or engineering scope still needs review. |
| SoftServe | Senior Platform Engineer (Golang) |  | remote | not disclosed | [Application](https://arc.dev/remote-jobs/j/softserve-senior-platform-engineer-golang-px8g097vg0?utm_source=freehire.me) | senior; unknown; possibly_relevant | Senior backend, distributed systems, platform, infrastructure, reliability work with ownership evidence; employment, work model or engineering scope still needs review. |
| Kozak Agency | Senior / Lead Platform Engineer | Europe | remote | not disclosed | [Application](https://djinni.co/jobs/856293-senior-lead-platform-engineer/?utm_source=freehire.me) | tech_lead; unknown; possibly_relevant | Tech Lead backend, platform, infrastructure work with ownership evidence; employment, work model or engineering scope still needs review. |
| Jobgether | Staff AI Engineer | Norway | remote | not disclosed | [Application](https://jobs.lever.co/jobgether/060ef5b5-e782-4d08-b022-d16707745ea3?utm_source=freehire.me) | staff; unknown; possibly_relevant | Staff backend, platform, infrastructure work with ownership evidence; employment, work model or engineering scope still needs review. |
| Jobgether | Staff Backend Engineer, Operations | US | remote | 222000.0–314000.0 USD / year (kind unspecified) | [Application](https://jobs.lever.co/jobgether/917ab84f-af86-42ff-abd9-c43203665d6e?utm_source=freehire.me) | staff; unknown; possibly_relevant | Staff backend, distributed systems, infrastructure work with ownership evidence; employment, work model or engineering scope still needs review. |
| Fivetran | Staff Software Engineer | Novi Sad, South Bačka, Serbia, EMEA | remote | not disclosed | [Application](https://www.fivetran.com/careers/job?gh_jid=8179022003&utm_source=freehire.me) | staff; unknown; possibly_relevant | Staff backend, distributed systems, infrastructure work with ownership evidence; employment, work model or engineering scope still needs review. |
| Npv | Middle/Senior/Staff Site Reliability Engineer (K8s) | Remote | remote | 100000.0–210000.0 USD / year (kind unspecified) | [Application](https://www.arbeitnow.com/jobs/companies/npv/remote-middle-senior-staff-site-reliability-engineer-k8s-1859?utm_source=freehire.me) | staff; unknown; possibly_relevant | Staff distributed systems, platform, infrastructure, reliability work with ownership evidence; employment, work model or engineering scope still needs review. |
| Razom | Senior Backend Engineer (Go) AI Infrastructure/Agentic Systems |  | remote | not disclosed | [Application](https://djinni.co/jobs/856266-senior-backend-engineer-go-ai-infrastructure-/?utm_source=freehire.me) | senior; unknown; possibly_relevant | Senior backend, distributed systems, infrastructure, reliability work with ownership evidence; employment, work model or engineering scope still needs review. |

## Experiment findings and source suitability

The two full runs on 7 November 2026 retrieved the same 252 records each, yielding 232 unique vacancies and 252 unique search associations. The first-run overlap was 20 repeated records (7.9%); the second run inserted zero jobs and changed zero material records. Twenty jobs belong to multiple segments. Reopening SQLite retained all jobs, classifications, associations and run history. No live material updates occurred in this observation window; update handling and timestamp preservation were exercised with controlled changes in isolated test databases.

Classifier 1.0.0 labeled 17 jobs relevant, 208 possibly relevant and 7 irrelevant. The description review exposed false positives, so 1.1.0 was run entirely from stored data. Final results are **11 relevant (4.7%), 204 possibly relevant (87.9%) and 17 irrelevant (7.3%)**. Only 200 jobs have a confirmed target title level: 137 Senior, 42 Staff and 21 Tech Lead. The remaining 26 have unknown level and 6 are excluded. No Principal/Distinguished position appeared in this sample; exclusion is covered by automated tests, not a claim that live Principal false positives were observed.

The 11 relevant jobs comprise 7 Senior, 3 Staff and 1 Tech Lead. They are preliminary remote candidates, not independently verified offers. Germany eligibility overall is 133 eligible, 93 unknown and 6 ineligible. Of the 119 vacancies associated with Europe-remote searches, only 21 have affirmative German location evidence; 92 remain unknown and 6 are ineligible. These cohorts overlap Germany searches. Across the entire pool, 23 jobs have Germany evidence and an effective remote work model; role, specialization and employment checks reduce this to 11 relevant jobs. Thirty-seven Germany-eligible hybrid jobs are kept separately. A city residence requirement still needs checking against the candidate's actual residence; no move is assumed.

### What the review actually established

Thirty jobs were sampled randomly within segment/relevance strata using seed 20261107 before changing the classifier. All ten segments are represented, including the five initial irrelevant examples and eleven initial relevant examples. Their identities, original strata and classifier version are frozen in `review-sample.json`. The review additionally inspected the initial top five, final top five, and two other relevant descriptions, for **36 distinct written assessments**. Notes assess title level, real engineering ownership, geography, technical fit, description completeness and link provenance. This was an agent-led qualitative review of source text, not employer verification or an independent human audit.

Among the eleven initially relevant sampled jobs, four were clear false positives for a confirmed Germany-remote pool: both Device Insight listings require Munich hybrid/residence, N26 requires weekly office attendance, and Jobgether's Staff Platform description specifies Canada despite DE in its country facets. All four are now outside the strict remote pool. The initial top five also contained Norway- and US-specific Jobgether reposts and an account-focused Field Engineering role; the former are now unknown geography and the latter excluded as primarily customer-facing. The customer-facing product ownership at ZenRows and occasional product-engineering customer conversations are not treated as consulting by themselves.

Other corrections reject Accso's explicit consulting-project duties and LOXXESS's physical datacenter/IT administration role. A Senior/Technical Lead title with implementation responsibilities now counts as Tech Lead, and a strategic architect-only title without implementation evidence stays unknown. Booksy explicitly requires residence in the advertised country/region (Poland/Spain) and is now geographically ineligible.

Potential false negatives remain: Clera's fully remote Europe/CET wording was initially missed and is now recognized; Jet HR's Italian description describes substantial architecture and remote autonomy but does not settle German employment arrangements. Conservative unknowns preserve such jobs. English/German regex rules under-read Italian, Spanish and compressed German text. Generic words such as design/development and technologies in qualifications can overstate actual ownership; architect, support-lead and mixed fullstack roles still require review. The calibration sample informed these rules, so its corrected results cannot be used as an unbiased precision estimate. No market recall is claimed.

### Original descriptions and application links

Eight known application URLs were checked individually; six returned HTTP 200, N26 returned 404, and the Jobgether Billing & Fees request returned 502. Status and redirect evidence are in `source-checks.json`. A 200 response alone does not verify a vacancy or an application form. Original Device Insight and Celonis pages confirm the hybrid/location restrictions; the original Jobgether Staff Platform page confirms Canada. OrderYOYO's original page confirms Fabric/Python data-platform scope and quarterly gatherings. The Arc F11 and Built In ZenRows links are accessible reposts, so the employer's own application route remains less certain. No automated application was submitted and no ATS crawling was added.

The N26 404 demonstrates source-link staleness while freehire still lists a job as open. It is documented for review; the pipeline does not mark jobs closed because of a search disappearance or one link failure. Likewise, intermediary company labels are preserved: Jobgether, Core Talent Finder and Clera can represent unnamed employers. Reported company counts therefore describe source labels, not verified distinct hiring employers. Cross-postings with different slugs are not merged, even when they might represent the same underlying opportunity.

### API behavior and data limitations actually observed

- All 36 ingestion requests across the two complete passes and two focused refinement passes succeeded without authentication, schema errors, ignored parameters or ignored values. Three additional diagnostic/smoke requests and the initial one-request schema probe were outside ingestion accounting. No 429 or server failure occurred during ingestion; retry and Retry-After behavior were verified with mocks.
- The documented `regions=eu` search returned 19 search associations whose wire regions contained `uk` (sometimes also `north_america`) and did not contain `eu`. A separate small query reproduced a UK-only Natter record under both `regions=eu` and `regions=uk`, with no ignored-parameter warning. This may reflect search-index geography semantics or divergence from wire enrichment; it is not evidence that Germany is allowed. The local diagnostic counts these discrepancies and the classifier checks descriptions independently. Other checked country, category, seniority and work-mode facets matched returned wire metadata. Request and response pagination metadata are stored for every ingested page.
- Complete API descriptions are verbatim database bodies, but **29 source bodies appear truncated**, mostly short aggregator snippets ending in an ellipsis. None are empty; normalized description lengths range from 241 to 12,694 characters (median 3,216). A full agent-search response does not restore text already truncated upstream. Such bodies cannot support confident ownership/location decisions.
- Source work mode is absent for 69 jobs. Although 125 carry a remote facet, description checks change the effective remote count to 119 and hybrid count to 40. Work-mode and country enrichment can conflict with explicit prose and are not hiring guarantees.
- Salary is disclosed in 35 records and absent in 197. Units span EUR/GBP/USD/PLN and annual/monthly/daily/hourly periods; none are converted. For the final Senior EUR/year group (n=5 complete ranges), the median **range midpoint** is EUR 86,650; Staff USD/year (n=3) is USD 155,000. These are unverified range kinds and describe the collected pool, not comparable German base-pay offers. No reliable median base salary can be established. Mozilla's EUR 81–108k and OrderYOYO's prose GBP 80k cap are below the preference; missing salary never excludes a job.
- Public reads, title OR queries, `q_fields=title`, `seniority_include_unspecified=true`, `sort=created_at`, `open_within_days=60`, limit/offset paging and full HTML descriptions worked. No attempt was made to exceed the 100-row page or 10,000-result query bounds. Posting and discovery dates are stored separately; no refreshed source date creates another job identity.

### Coverage and query improvements

Germany segments reached 132 unique jobs; Europe-remote segments reached 119, with 19 in both. The sample intentionally reserves up to 30 records per segment, rather than following the first segment to exhaustion. It is bounded to the newest discovered matches in a 60-day window, and is neither an unbiased sample of freehire nor a measure of the whole market.

Traditional German and enterprise service-provider labels are prominent: Schwarz Digits appears 14 times, NTT DATA variants 14 times, EPAM 10 times and Accso variants 6 times. These labels and the manual consulting examples suggest enterprise/services bias in Germany searches. Company-type enrichment is missing for 144 jobs, so the 15 `outsource` and 2 `outstaff` labels cannot measure consulting prevalence reliably. Do not exclude every customer interaction or every employer with an enterprise-services business; distinguish primarily consulting duties.

Java appears in 24 titles (10.3%); only S03 requires Java/Spring title terms. This is not a Java-only pool: strong Go, Python, Rust, Node.js and C++ examples survived. Senior roles dominate (137 versus 42 Staff and 21 Tech Lead); S05 and S06 are deliberately separate, but broad Staff title searches also pull non-platform domains. Database specialization has just 2 detected jobs and S04 returned only 7 original matches, so database internals/distributed systems coverage is weak. Title-only discovery misses generic Staff titles whose specialization is stated only in the body. Seniority enrichment can also mislabel explicit Staff/Lead titles; including unspecified does not recover a job assigned the wrong level.

One concrete query refinement was executed: S04 replaced `title:"senior data infrastructure"` with `title:"senior query engine" OR title:"senior database systems"`. The old alternative admitted the LOXXESS IT administrator. Both focused reruns returned the same 5 records, no new jobs and no material updates; LOXXESS was absent from the refined result. Historical jobs and associations remain available. Exact configurations are snapshotted per run, so the historical segment count of 7 is not the current query's result count.

Next experiments should:

1. Keep primary title searches, then add a separate, bounded generic Staff/Lead title query with backend/platform categories and more body-based post-filtering; compare its incremental relevant yield rather than relaxing every segment.
2. Split database/query-engine and event-streaming/storage-internals coverage, adding title variants such as storage engine and database kernel. Use a documented separate query for broad infrastructure titles with strict software/automation responsibility checks.
3. Add a parallel Germany-country remote search for Staff and Lead to prioritize confirmed DE scope, while retaining Europe-region searches as an uncertainty queue. Never combine country and region assuming AND, and never exclude all UK-tagged jobs when their multi-country scope also includes Germany.
4. Capture employer identity, original-application provenance and description completeness as review fields before ranking. Prefer verified employer links and complete descriptions over intermediary reposts; preserve uncertain duplicates rather than silently merging them.
5. Audit a new held-out stratified sample after rule tuning, with explicit labels for Germany employment, mandatory office attendance, contract type and base compensation. Measure precision by segment. Expanding the freshness window or page cap is an experiment, not proof of recall.

### Recommendation

**Freehire is useful as a broad bootstrap intake, but this experiment does not support using it as the sole trusted primary source for this candidate.** It produced real, relevant engineering opportunities with usable descriptions, yet only 11/232 currently clear deterministic role, specialization and Germany-remote checks. Most records need location or work-mode review, salary data cannot validate the target German base-pay band, and several apparent top hits were intermediary/location false positives.

For the next iteration, improve evidence and provenance first, then add a separately versioned AI evaluator behind the classification interface. Feed it complete descriptions plus explicit unknowns and the fixed candidate profile, keep deterministic Principal/customer-role and geography guards, and validate against new reviewed labels before introducing notifications. Do not discard the 204 possible cases or equate them with 204 useful jobs. Independent ground truth would be required to compare market coverage or claim recall.

### Local verification and operational footprint

The application is a CLI with no listening ports, scheduler, container or deployed service. Read endpoint: `https://freehire.me/api/v1/agent/jobs/search`. The live SQLite file is approximately 3.3 MiB and its backup was reopened and checked for integrity and retained rows. A representative stats command took 0.44 seconds and 46,952 KiB peak RSS on this VM; this measures reporting, not peak live-ingestion resource use. Existing host services, SSH, firewall and Tailscale were untouched.

