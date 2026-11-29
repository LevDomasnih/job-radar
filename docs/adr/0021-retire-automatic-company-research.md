# Retire automatic company research

Status: Accepted; company/growth ranking superseded by [0035](0035-posting-fit-without-company-or-growth-scores.md)
Date: 2026-11-11
Supersedes: research portions of [0017](0017-company-product-evidence-library.md), [0018](0018-employer-review-and-pay-sources.md), company-specific behavior in [0019](0019-provider-contracts-and-private-diagnostics.md), and [0020](0020-staged-company-research.md).

## Context

Bounded web-search research produced sparse official claims and no usable workplace/pay metrics in the live samples, despite successful API transport. Search highlights, employer identity and complete metric context require maintenance disproportionate to this vacancy-discovery MVP. The user chose to remove company research and focus on processing new positions. No replacement data provider is approved.

## Decision

Remove the official/review search and extraction adapters, settings, budgets, source controls and research actions. The evaluator supports only Jev screening and vacancy text assessment; web tools/plugins are rejected before credentials or spending. New company research runs and reservations are rejected. Collection, assessment and Telegram delivery continue through the existing durable queue with posting-age priority and configured account limits.

Keep the small company directory and private manual notes/products. Previously generated public observations/products remain an archive and never enter new evaluations. Company dimensions without evidence are dormant rather than reducing vacancy match coverage; explicit manual ratings still count. Career growth and product interest may use evidence in the vacancy and fresh private notes, with existing evidence and preference gates.

Migration 013 removes seven exact retired keys from current settings and cancels queued research. Retain all source rows, private overlays, encrypted credentials, master keys, research attempts, usage/reservations and completed run/configuration snapshots. The settings reader discards retired keys from old snapshots without accepting arbitrary unknown fields. A defensive execution guard cancels late legacy actions without requests or delivery. Worker restart still finalizes interrupted historical attempts; it never replays them.

Evaluator 3.4 and screening 2.4 mark old assessments stale without starting work. Stale inbox assessments use a pending rules baseline rather than ranking jobs with retired inputs; previous results remain available in history. Weight-only changes still reuse matching caches.

## Consequences

A pipeline makes no company-research requests, incurs no research charges and never waits for company enrichment. Users can evaluate positions with no company data. Existing budgets, tenant boundaries, idempotent collection, recency queue, independent screening cache, failure isolation and durable Telegram behavior remain in force.

The system no longer discovers employer ratings, company financials or named products. Any future structured data feed requires a separate decision, verified API access and coverage testing; no web/LLM fallback is implied. Historical migration files and diagnostic schemas remain for compatibility, not as live research functionality.
