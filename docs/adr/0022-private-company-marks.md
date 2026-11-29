# Private company labels and ratings

Status: Accepted; company/growth ranking superseded by [0035](0035-posting-fit-without-company-or-growth-scores.md)
Date: 2026-11-12
Extends: [0021](0021-retire-automatic-company-research.md).

## Context

Sourced observations are useful for checked company facts but cumbersome for a user's personal opinion. Users need a quick way to label an employer and assign company metrics once for all its vacancies, without requiring a URL or generating paid requests.

## Decision

Add account-owned company marks: up to 20 free-form labels, a brief personal note and optional 0–10 ratings for engineering quality, career value, compensation reputation and prestige. Blank ratings use the assessment; an explicit `unknown` suppresses that company factor. Zero is a valid score. Existing criterion weights and enabled flags govern their ranking contribution.

Migration 014 adds `company_marks`, keyed by user and company; it does not rewrite existing data. Marks follow the vacancy's resolved employer, including source aliases and private employer associations. They never inherit from parent companies or transfer another user's judgment. Shared identity administration remains separate.

The precedence is vacancy correction, then personal company rating, then assessment. The inbox, company tier, individual-rating sort, queue priority, run snapshots, export and new digest selection use the same precedence. Completed run and delivery snapshots retain their original marks/ranking. Editing marks does not send Telegram messages or create work; a later explicit run can select newly eligible notifications under normal deduplication rules.

Labels and notes are private organization tools. They and the manual ratings never enter AI prompts or source lists, never invalidate screening/final caches and never trigger provider requests. Checked facts still belong in the existing sourced-observation form. Personal marks do not expire automatically; the user clears or edits them explicitly.

## Consequences

Users can mark a company directly from Company notes and see its labels/notes on linked vacancies. Company search includes only the current user's labels and notes; inbox label filtering also includes their company labels. Rating changes recalculate match locally. Four built-in company rating dimensions are supported here; arbitrary custom company metrics and company-wide requirement overrides are outside this change. Vacancy criteria remain extendible through the existing dashboard.

Unknown company factors remain dormant; missing company information cannot hold up vacancy processing. A manual company opinion does not establish job eligibility, salary or product association. Historical research remains archived and excluded from new evaluations.
