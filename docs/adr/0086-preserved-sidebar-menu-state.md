# 0086: Preserve sidebar menu expansion

Status: Accepted (mobile `More` persistence refined by [0124](0124-mobile-navigation-and-responsive-polish.md))  
Date: 2026-11-19

## Context

Enhanced navigation kept the sidebar DOM but reset every disclosure from the destination page. Full document loads also discarded manually opened groups. Users repeatedly had to reopen unrelated menus while moving between views.

## Decision

Keep expanded Search customization, Execution, Notes and Settings groups across enhanced navigation and Back/Forward. Open the destination's active group without closing other groups. An explicit close stays closed until the user opens it or navigates into that group. Preserve the mobile More disclosure too.

Persist only the fixed group IDs, More boolean and owner identifier in one bounded, validated sessionStorage record. Restore it on full navigation, reload and native form responses in the same browser tab. Discard another owner's state; signed-out documents clear the record. No private HTML, URLs, filters, drafts, credentials or workspace data enter browser storage. This extends [0031](0031-progressive-workspace-navigation.md) without changing its private-content storage prohibition or authenticated navigation proof.

Storage errors and malformed records must never block initialization, controls or navigation. Enhanced navigation still retains the live disclosure state if storage is blocked. Without JavaScript, native details and server-selected active groups remain usable. No settings writes, migrations, provider calls, paid work or session-policy changes are introduced.

## Verification

Exercise multiple expanded groups, explicit closure, navigation, history, reload, native form save, mobile More and logout/account switching. Retain phone/WebKit/desktop, keyboard and 200% text checks; cover blocked/malformed/other-owner storage and existing owner/UI navigation guards.
