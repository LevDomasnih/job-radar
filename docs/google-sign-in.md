# Google sign-in and account approval

Password login remains the default. Sign up creates an account awaiting administrator approval. **Administration** lists pending, active and disabled accounts and open invitations; admins can approve/reject, disable/re-enable, invite an email and revoke an unused invitation. An unverified email is clearly marked; verify the person before approving it. Admins do not gain access to other users' jobs, notes or credentials.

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

## Invitations and existing accounts

- An admin invites an **email**. An invited Gmail or verified Google Workspace user can simply continue with that Google account; the valid invitation is accepted by matching email, without pasting its link.
- For password signup, open the private invitation link and choose a password. Merely typing an invited email creates a pending account, because it does not prove mailbox ownership. The link can activate that pending claim and replace its earlier unverified password safely.
- Google accounts using third-party email without Google Workspace need the invitation link or admin approval; Google's historical email verification alone does not establish current mailbox ownership. Continue with Google from the invitation page to carry its proof.
- A valid invitation never reactivates a disabled account. An admin must use **Enable account** deliberately.
- Existing password users sign in normally, open **Account → Google sign-in → Connect Google** and choose the matching Google email. This keeps their original workspace and credentials. No automatic linking to an established password account happens by email alone.

Google-only users confirm sensitive changes with their connected Google account, then submit the change again. Google may reuse an existing Google session. They can add a password under Account; a password is required before disconnecting Google. Sessions retain the same trusted/shared-device limits and revocation controls. Provider failure, denial, expired/replayed callbacks or revoked sessions do not create access. There is no access/refresh-token storage or background Google API use.

First administrator setup still uses `bootstrap-admin` and its private one-time link. Pending registrations do not block it. Do not send client secrets through chat or put passwords in shell arguments. Server password recovery remains available through `reset-password`; see [deployment](deployment.md).

Protocol references: [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect), [Google backend verification and email authority](https://developers.google.com/identity/sign-in/web/backend-auth), [PyJWT verification API](https://pyjwt.readthedocs.io/en/stable/api.html).
