# 0081: Single-column connections and status colors

Status: Accepted

Date: 2026-11-19

## Context

The user finds the Execution area, particularly Connections & budget, hard to scan. Side-by-side connection cards and gray configuration badges obscure the setup state.

## Decision

Stack OpenRouter and Telegram cards in one column at every viewport width. Stack grouped fields within Connections & budget vertically as well, retaining the shared control sizes and wrapping actions.

Use the shared connection status macro and existing palette: ochre for Not configured, peach for Saved · not verified, sage for a checked key, coral for rejected/expired credentials or insufficient credit, and peach for blocked/unavailable checks or exhausted limits. Labels remain explicit; missing optional credentials do not imply an execution error. Unknown statuses stay neutral. This supersedes only the missing/unchecked gray connection treatment in [0070](0070-restrained-semantic-color-accents.md).

## Consequences

The page is taller and has a predictable reading order. Status color is supplementary and does not assert provider health for a merely saved key. Existing credential-revision checks, owner boundaries, write-only secret fields, native forms, recent-auth requirements, provider checks and paid-work admission remain unchanged. No migration, provider request or notification is introduced.
