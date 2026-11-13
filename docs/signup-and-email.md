# Signup, approval and email

Anyone can start at `/register`: enter an email, open the verification link, choose and confirm a password, then wait for administrator approval. Passwords are never accepted from the initial email request. Opening the link alone does not consume it, so mail scanners cannot activate an account. The link works on another device and redirects to a clean password-setup URL. Verification never signs the user in or grants access. After approval, the user signs in, completes their profile and supplies their own OpenRouter key and optional Telegram connection. There are no user invitations.

Google sign-in skips the email/password step only when Google provides authoritative email ownership proof (Gmail or a verified hosted-domain claim). Other new Google emails follow email verification and password setup; they can explicitly connect Google from Account after approval. See [Google sign-in](google-sign-in.md).

Under **Administration → Pending approval**, review verified registrations and choose **Approve & email** or **Reject**. **Awaiting verification** contains unfinished signups: admins can reject or request a new bounded verification email, but cannot bypass ownership proof. **Active accounts** shows approval-email status and lets you disable access. Disabling revokes sessions, cancels queued runs/mail and invalidates verification links. **Disabled** permits verified accounts to be re-enabled; unfinished signups can only be reopened for verification. Approval and re-enabling require both verified email and a usable password or linked Google identity. Administration does not reveal private jobs, notes, assessments or credentials.

Verification links expire after 24 hours and work once. Completion invalidates all other links for that account and removes any credentials/identities left by an earlier unverified claimant. Resends wait at least 60 seconds and allow at most five messages per address in 24 hours; an existing queued/in-flight message suppresses duplicates. Earlier unused links stay valid until completion or expiry so a stranger cannot invalidate the mailbox owner's link by requesting another. Public responses are the same for new and existing addresses. Additional IP/global throttles protect requests and password submissions.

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

Port 465 uses implicit TLS; other ports require STARTTLS. Certificates and hostnames are verified, with no plaintext fallback. SMTP operation timeouts are ten seconds. The production Compose overlay sets the public HTTPS origin used in the email's verification link and normal approval `/login` link. For direct CLI runtime, export mail settings and `JOB_RADAR_PUBLIC_ORIGIN`; the CLI does not load `.env` itself.

Only the worker receives SMTP credentials. Its single mail thread owns a separate database connection and sends verification, approval and optional job digest messages independently of long job-processing runs. Shutdown joins that thread before releasing the worker lock. Recreate through the reviewed release process after changing `.env`, or rerun **Deploy production** on the current `main` when only configuration changed. Do not print full rendered Compose configuration. For development, select `.env.example` or a separate private `JOB_RADAR_DEV_ENV_FILE` with sandbox SMTP credentials; do not use production mail in branch stacks.

## Delivery states

- **Queued**: persisted, awaiting the mail thread/configuration/backoff.
- **Sending**: one worker has claimed it.
- **Accepted by mail provider**: SMTP accepted the message. This does not confirm arrival in the user's inbox.
- **Failed**: permanent rejection, invalid address/settings, or three definite temporary failures. Correct configuration/recipient issues, then use **Retry approval email**.
- **Delivery unknown**: connection lost during DATA or worker stopped during an attempt. It may have been accepted. Check the provider's mail logs first; retry requires acknowledging the possible duplicate.
- **Cancelled**: account disabled before sending. Re-enable the account and retry explicitly if a notice is still needed.

Verification stores only a token hash for lookup, plus a purpose/account/message-bound encrypted payload until delivery. Successful, terminal or uncertain attempts erase that encrypted bearer payload. The database and master key must be backed up together; startup refuses to replace a missing key when encrypted verification messages exist. An expired queue is cleaned even without SMTP configuration. No verification URL, password or SMTP reply is logged.

Verification failures/unknown outcomes are not automatically replayed beyond the bounded definite retries. The user or admin can request a fresh link subject to the same limits. Approval-email retries use the explicit controls below.

Approvals for already verified registrations work even if mail is unconfigured. Their intent is retained; configuring and restarting the worker resumes due queued mail. Already approved accounts are not bulk-emailed on deployment. Repeated approval requests cannot create duplicate notices. Retries reuse the Message-ID, but SMTP cannot guarantee deduplication or delivery. Raw SMTP replies, credentials and addresses from exceptions are not logged or shown as errors.

The operator's private `bootstrap-admin` setup link is retained solely for establishing the first administrator. It is not a public invitation mechanism. Existing setup files remain valid until used or expired; see [deployment](deployment.md). Optional Google setup and deliberate linking remain in [Google sign-in](google-sign-in.md).

## Optional job digests

The same worker-only SMTP service also delivers [opt-in vacancy digests](notifications.md) to each account’s verified sign-in email. No extra environment keys or Google scopes are required. Migration does not enable email or send old results. Digest status/retry controls belong to the owner’s Runs & delivery pages, separate from administrator approval mail. The mail loop services verification and approval before digest work; digest-specific throttling does not delay account email.

All outgoing email includes **Unsubscribe**, with anonymous confirmation. Opt-out stops job digests and automatic account notices, cancels queued mail and preserves Telegram/schedules. Explicit registration requests can still receive verification mail without clearing automatic-mail suppression. See [0039](0039-scheduled-pipelines-and-email-opt-out.md).
