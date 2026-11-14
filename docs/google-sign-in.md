# Google sign-in and account approval

Password login remains the default. Email signup verifies the mailbox before password setup and administrator approval. **Administration** separates unfinished email verification from verified pending, active and disabled accounts. Admins cannot approve or re-enable an unverified account. Approval queues an email linking to normal sign-in. There are no user invitations. Admins do not gain access to other users' jobs, notes or credentials.

## Configure Google

1. In Google Cloud / Google Auth Platform, create a **Web application** OAuth client and configure the app audience/consent branding. While in Testing, add the intended Google accounts as test users. Use separate production and development projects/clients.
2. Add these authentication scopes only:
   - `openid`
   - `email` (the Google Console may display `https://www.googleapis.com/auth/userinfo.email`).
   No `profile`, Gmail, Drive, Calendar or offline access is required.
3. Register this exact production authorized redirect URI:
   `https://jobs.valeriizhyla.com/auth/google/callback`
4. Set the application's private, ignored `/home/agent/infra/apps/job-radar/.env` (mode 0600):

   ```ini
   GOOGLE_CLIENT_ID='your-web-client.apps.googleusercontent.com'
   GOOGLE_CLIENT_SECRET='your-client-secret'
   ```

5. Recreate through the normal reviewed release process (rerun **Deploy production** on `main` after configuring the fields). Credentials are read at startup, not live-reloaded. The installed personal-infra guard reads the operator's `.env` for Compose interpolation before generated release controls; only web receives the Google fields. The worker and normal services never receive `TEST_*` credentials. If either Google field is blank, Google buttons/routes are disabled and password login still works. Do not print rendered Compose configuration or commit credentials.

For branch development, supply a separate `JOB_RADAR_DEV_ENV_FILE` and register its exact loopback callback, such as `http://127.0.0.1:8819/auth/google/callback` for `JOB_RADAR_DEV_PORT=8819`. The helper fixes the matching public origin. For direct CLI runtime, export the two Google fields, set `JOB_RADAR_PUBLIC_ORIGIN` and use `JOB_RADAR_SECURE_COOKIES=true` on HTTPS; the CLI does not load `.env` automatically. No authorized JavaScript origin or Google frontend SDK is needed by this server redirect flow.

## Signup and existing accounts

All new accounts need explicit administrator approval, including verified Google emails. Gmail and Google Workspace identities with authoritative verified-domain proof can proceed directly to approval without another email. A Google account using a third-party mailbox is not authoritative proof of current mailbox ownership: a new user receives a verification email, sets a local password and waits for approval, then can connect Google deliberately from Account. No Google identity is implicitly bound on this fallback path. Old invitations never activate an account. The pending screen explains that an approval email will follow; the operator configures [SMTP service email](signup-and-email.md).

Existing password users with a verified email can choose **Continue with Google** directly when Google authoritatively verifies the same Gmail or Google Workspace address. This connects Google to their original workspace and preserves their password, private data and approval status. No extra scopes or setup are needed. Pending users still wait for approval; disabled users cannot sign in. An existing different Google connection is never replaced by an email match. For third-party Google mailboxes, or a legacy unverified local email, sign in with the password once and use **Account → Google sign-in → Connect Google**. An authoritative Google identity can reclaim an unverified pending email claim, clearing the previous password; the account still needs approval. Disabled users need explicit re-enabling by an administrator.

Google-only users confirm sensitive changes with their connected Google account, then submit the change again. Google may reuse an existing Google session. They can add a password under Account; a password is required before disconnecting Google. Disconnecting removes the current link and signs out devices; choosing Google again can reconnect it when the verified-email conditions hold. Sessions retain the same trusted/shared-device limits and revocation controls. Provider failure, denial, expired/replayed callbacks or revoked sessions do not create access. There is no access/refresh-token storage or background Google API use.

First administrator setup still uses `bootstrap-admin` and its private one-time link, including explicit bearer proof for Google. This is operator setup only. Pending registrations do not block it. Do not send client secrets through chat or put passwords in shell arguments. Server password recovery remains available through `reset-password`; see [deployment](deployment.md).

Protocol references: [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect), [Google backend verification and email authority](https://developers.google.com/identity/sign-in/web/backend-auth), [PyJWT verification API](https://pyjwt.readthedocs.io/en/stable/api.html).
