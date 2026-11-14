# 0044 — Google sign-in for existing password accounts

Status: Accepted

Date: 2026-11-14

## Context

The Google login button rejected existing password accounts until the user signed in with a password and manually connected Google in Account. Verified password users should be able to choose Google directly and retain the same workspace.

## Decision

After normal Google signature, issuer, audience, expiry, nonce, browser-state and PKCE verification, use an existing Google subject binding first. For a previously unbound subject, automatically add the Google authentication method only when Google is authoritative for the exact normalized email (Gmail, or verified Google Workspace hosted-domain claim), the existing local email is already verified, the account has a password, and it has no other Google subject binding. Serialize lookup and binding under the existing immediate transaction and database uniqueness constraints.

Preserve the owner ID, password/hash, roles, admission state, settings, private data, keys and existing sessions. Active approved users receive the ordinary configured device session and requested local destination. Verified pending users may connect the identity but remain inactive and wait for approval. Disabled or inactive approved accounts cannot link or sign in. Never overwrite a different Google connection or merge workspaces by changed email; subsequent sign-ins use the stable Google subject.

For third-party mailboxes where Google is not authoritative, retain deliberate password-authenticated linking in Account and show that recovery path directly rather than putting an existing verified user back into registration. Unverified established accounts also keep that explicit linking path. Existing reclamation of unverified pending signup claims still removes the untrusted password and grants no approval. New-account admission and operator bootstrap rules remain unchanged.

No migration, new scopes, client secret changes or Google tokens in storage. Keep the existing authenticated Connect/Disconnect controls. Disconnect removes the stored subject and revokes devices; a later explicit Google sign-in can connect it again if the automatic-link conditions hold. It is not a permanent prohibition on Google as an authentication method.

## Consequences

Verified Gmail/Workspace password users can select **Continue with Google** directly. Their original password continues to work. Authentication trusts current Google authority for the mailbox; a stale third-party Google email assertion alone cannot access an established workspace. Google client configuration stays optional.

This supersedes only the explicit-link-only rule for established verified password accounts in [0027](0027-google-sign-in-and-account-approval.md). Other admission, verification and identity-binding protections remain in force. The authority distinction follows [Google's ID-token verification guidance](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token).
