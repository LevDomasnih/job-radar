# User guide

## 1. Profile & search setup

Open **Overview** after signing in. Its setup checklist guides you through the required settings and disappears once ready.

- **Your profile** (`/preferences`): Upload a PDF/DOCX CV (parsed in a networkless sandbox) and describe your target role. Optional tabs cover experience, skills, education, and filtering notes.
- **Location preferences** (`/preferences/location`): Set your residence, accepted destination countries/cities (with per-destination Remote/Hybrid/Office choices), and excluded remote countries.
- **Search preferences** (`/preferences/search`): Employment types, working languages, and posting age limits.
- **Compensation & Product preferences**: Optional annual base-pay target, equity preference, and product anti-interests (flagging overlaps for human review without auto-rejecting).
- **Evaluation criteria & Ranking weights** (`/criteria`, `/weights`): Enable, edit, or add custom must-have / rating criteria. Weights are applied locally and recalculate match scores without calling AI.
- **Search setup** (`/searches`): Pick **Starter presets**, generate queries **From your profile** (AI draft), or write queries in **Advanced**. Previewing never activates a search—confirm with **Use this search**.

## 2. Connectors, budget & execution

- **Connectors** (`/connections`):
  - **Connections**: Save your encrypted OpenRouter API key (with a spending limit set in OpenRouter too) and optional Telegram bot token.
  - **Notifications**: Enable email and/or Telegram digests and set minimum match score and digest size.
  - **Telegram**: Link your private chat and toggle bot commands.
- **Budget** (`/budget`): View current monthly spend (reported + held reservations) and configure hard per-run and monthly USD caps.
- **Collection & evaluation** (`/evaluation`):
  - **Collection & queue**: Per-run evaluation cap, postings per query, unused-quota redistribution, and older-job share.
  - **AI evaluation**: Screening mode (`Jev` two-pass default, `rules`, or single-pass `llm`), text model (`Luna` default), summaries toggle, and AI mismatch confidence threshold.
- **Schedule** (`/schedule`): Choose **Manual only** or **Automatic** (every N hours/days). Automatic schedules activate after you confirm the first run on Overview.
- **Runs** (`/runs`): Start `pipeline`, `collect`, `evaluate`, or `notify` manually, trigger explicit re-evaluations after settings or posting changes, and inspect run, delivery, and AI usage history.

## 3. Daily workflow: Inbox, Want to Apply & Tracking

- **Inbox** (`/`): Positions are triaged into **Selected for you by AI** (`AI match`), **Needs human review**, and **AI mismatch**, plus **Processed**, **Ignored**, and **All positions**. Each card shows cited evidence, a posting summary, and a fit brief.
- **Want to Apply** (`/matches`): Your personal shortlist of positions you plan to apply to.
- **Tracking** (`/tracking`): Record manual or external applications through `Applied → Screening → Interviewing → Offer` and outcomes (`Rejected`, `Ghosted`, `Withdrawn`, `Offer accepted`, `Offer declined`) with a conversion funnel. Job Radar never applies automatically.
- **Notes** (`/companies`, `/position-notes`): Private plain-text notes per application, position, and company with version history. Notes never enter AI prompts.
- **Account & Exports** (`/account`, `/exports`): Manage password, Google linking, timezone, active sessions, account deletion, and JSON exports.
