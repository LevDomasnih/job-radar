# Signup, approval and email

Anyone can create an account at `/register`, with a password or optional Google sign-in. The account waits for administrator approval. After approval, the user signs in, completes their profile and supplies their own OpenRouter key and optional Telegram connection. There are no user invitations.

Under **Administration → Pending approval**, check the person/email and choose **Approve & email** or **Reject**. **Active accounts** shows the approval-email state and lets you disable access. Disabling revokes sessions and cancels queued runs and approval emails. **Disabled** lets you re-enable deliberately. Administration does not reveal private jobs, notes, assessments or credentials.

## Configure service email

Use an SMTP-capable mailbox or transactional mail provider. Set these fields in the deployment's private `.env` (0600); never commit them or paste credentials into chat:

```ini
SMTP_HOST='smtp.your-provider.example'
SMTP_PORT=587
SMTP_USERNAME='your-provider-username'
SMTP_PASSWORD='your-provider-password-or-app-password'
SMTP_FROM='jobs@your-verified-domain.example'
```

The sender must be authorized by your provider. Configure the provider's SPF/DKIM and recommended DMARC records for its sending domain. This is outgoing service mail, separate from personal AI and Telegram keys. No Gmail OAuth scope is needed. Standard ASCII mailbox addresses are supported for service mail. Authenticated SMTP is typical; username and password must either both be present or both blank for an approved TLS relay.

Port 465 uses implicit TLS; other ports require STARTTLS. Certificates and hostnames are verified, with no plaintext fallback. SMTP operation timeouts are ten seconds. The production Compose overlay sets the public HTTPS origin used in the email's normal `/login` link. For direct CLI runtime, export mail settings and `JOB_RADAR_PUBLIC_ORIGIN`; the CLI does not load `.env` itself.

Only the worker receives SMTP credentials. Recreate through the reviewed release process after changing `.env`, or rerun **Deploy production** on the current `main` when only configuration changed. Do not print full rendered Compose configuration. For development, select `.env.example` or a separate private `JOB_RADAR_DEV_ENV_FILE` with sandbox SMTP credentials; do not use production mail in branch stacks.

## Delivery states

- **Queued**: persisted, awaiting the worker/configuration/backoff or completion of an active job run.
- **Sending**: one worker has claimed it.
- **Accepted by mail provider**: SMTP accepted the message. This does not confirm arrival in the user's inbox.
- **Failed**: permanent rejection, invalid address/settings, or three definite temporary failures. Correct configuration/recipient issues, then use **Retry approval email**.
- **Delivery unknown**: connection lost during DATA or worker stopped during an attempt. It may have been accepted. Check the provider's mail logs first; retry requires acknowledging the possible duplicate.
- **Cancelled**: account disabled before sending. Re-enable the account and retry explicitly if a notice is still needed.

Approvals work even if mail is unconfigured. Their intent is retained; configuring and restarting the worker resumes due queued mail. Already approved accounts are not bulk-emailed on deployment. Repeated approval requests cannot create duplicate notices. Retries reuse the Message-ID, but SMTP cannot guarantee deduplication or delivery. Raw SMTP replies, credentials and addresses from exceptions are not logged or shown as errors.

The operator's private `bootstrap-admin` setup link is retained solely for establishing the first administrator. It is not a public invitation mechanism. Existing setup files remain valid until used or expired; see [deployment](deployment.md). Optional Google setup and deliberate linking remain in [Google sign-in](google-sign-in.md).
