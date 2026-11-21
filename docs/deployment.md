# Deployment

Production: <https://jobs.valeriizhyla.com>. Anyone may register; access requires admin approval; API keys, Telegram tokens, criteria and rating weights are configured in each account's dashboard.

## Development

Optional test-user email/password/tokens can be provisioned from ignored `.env` without touching production. See [development credentials](development-credentials.md).

Create a branch, then start an isolated stack:

```bash
git switch -c antigravity/my-change # or codex/my-change
sudo ./scripts/develop.sh
sudo ./scripts/develop.sh ps
sudo ./scripts/develop.sh exec web job-radar create-user you@example.com --admin
sudo ./scripts/develop.sh stop
```

Open `http://127.0.0.1:8806` through an SSH tunnel or existing private access. Set `JOB_RADAR_DEV_PORT=8807` for another branch stack. Each branch gets its own image, Compose project and persistent `.development/<branch-hash>/` directory. These stacks have no Caddy network and no production data or credentials. Only explicitly supported runtime fields enter normal services; `TEST_*` fields are imported solely by the opt-in bootstrap. Use a separate development Google client when enabling OAuth. See [Google setup](google-sign-in.md). Stop retains development data.

## Review and automatic release

1. Push the development branch and open a PR into `main`.
2. GitHub runs mocked/offline tests, packaging and Compose validation. Live ingestion, paid AI and Telegram sends are excluded.
3. The current Codex agent (through the ChatGPT subscription, where `codex login status` says ChatGPT) or the current Antigravity agent reviews the PR diff and directly affected behavior. Check security, interfaces, fault tolerance, persistence and isolation where affected; resolve blocking findings. Routine changes use this focused review. Full codebase audits and separate reviewer runs happen on user request. Do not use an AI API key or a GitHub Actions AI review job.
4. Publish the completed review using the infrastructure helper, naming the reviewing agent honestly:

```bash
python3 /opt/personal-infra/scripts/record-agent-review.py \
  --repo ValeriiZhyla/job-radar --pr NUMBER --head FULL_REVIEWED_SHA \
  --reviewer antigravity \
  --report /path/to/completed-review.txt --approve
```

Use `--reviewer codex` for Codex reviews (legacy `/opt/personal-infra/scripts/record-codex-review.py` also remains supported for `codex-review`).

5. Merge the PR (squash recommended). The main-push workflow connects through a restricted deployment key. The VM independently verifies that every commit since the last accepted release belongs to a merged PR with an exact-head `agent-review` or legacy `codex-review` report and passing PR checks. Direct pushes, stale reviews, failed checks and rewritten release history fail closed.

No AI API credential is configured for GitHub Actions. GitHub metadata, CI and deployment use GitHub's normal services. Review recording is an explicit attestation by the trusted repository owner, not an autonomous proof of model execution. Every final head needs a current report/status. After a follow-up commit, review its delta and affected interactions, reuse evidence for unchanged inputs and record the updated report for that exact head. Record the review scope, base/prior reviewed SHAs, checks and reused evidence honestly. A focused review is not an independent full audit. See [0024](0024-focused-reviews-and-proportional-verification.md) and [0091](0091-agent-reviews-codex-and-antigravity.md).

Run affected tests locally; required PR CI supplies the full offline suite, packaging and Compose checks. Use local full-suite runs when broad changes, failures or unavailable CI justify them. Run browser checks for changed user flows. Documentation-only changes need content/link checks, without local application builds or test deployments. Reuse passed checks while their code, dependencies and relevant configuration remain unchanged. Existing main-push CI and automatic production releases remain in place; this policy does not disable release guards.

On the current private-repository plan, GitHub refuses branch protection/rulesets; the VM enforces the production gate, while merge-button protection requires a supporting plan. Keep the repository private.

## Production layout and operations

- Application source/development checkout: `/home/agent/infra/apps/job-radar`.
- Immutable release snapshots: `/opt/job-radar/releases/<main-sha>`; current symlink: `/opt/job-radar/current`.
- Persistent production data/key: original checkout's `data/`, mounted into both containers. Do not move/delete this checkout or directory without a migration.
- Proxy config, release guard source and installer: independent `/opt/personal-infra` repository. Installed executable `/usr/local/libexec/job-radar-release` is root-owned and must be updated explicitly after reviewing infrastructure changes.
- The `cv-parser` helper has no network or account-data mount; only web accesses its private Unix socket. It requires the restricted Linux Compose setup described in [0056](0056-private-cv-and-profile-enrichment.md). Only Caddy publishes public ports. Job Radar web has no host port in production; only it joins `proxy` as `job-radar:8805`. Secure cookies, fixed HTTPS origin and allowed hosts are mandatory.
- Actions uses a dedicated forced-command SSH key, pinned host key and `job-radar-deploy` account with no interactive command/forwarding access. Existing administrator SSH and Tailscale are unchanged. No self-hosted Actions runner executes PR code on this VM.

```bash
cd /opt/job-radar/current
sudo docker compose ps
sudo docker compose exec web job-radar create-user you@example.com --admin
# Interactive password prompt; never put passwords in command arguments.
sudo docker compose exec web job-radar reset-password you@example.com
```

For a fresh installation, prefer a one-time link so the owner chooses the password privately:

```bash
sudo docker compose exec web job-radar bootstrap-admin owner@example.com \
  --origin https://jobs.valeriizhyla.com --output /app/data/initial-account.txt
```

Open the newly written private file through administrator access; do not print its bearer URL in logs, commit it or expose the data directory. It expires in 24 hours and works only before any administrator exists. Running the command again invalidates the previous unused invitation and needs a new output filename. The link creates the first administrator, signs in and opens How it works. The existing create-user command also remains available. Subsequent accounts sign up publicly and need approval under Administration. Configure [service email](signup-and-email.md) for approval notifications. Optional [Google sign-in](google-sign-in.md) reads deployment-level client credentials from the private application `.env`. No default production password or development token is imported.

The release builds before stopping production. It briefly stops web, checks there are no queued/running runs, then stops worker, creates a new private DB+master-key backup and replaces containers. Existing persistent data and sessions survive. This single-VM deployment has a short maintenance interruption. If runs are active, it restarts the existing web and fails the release; rerun **Deploy production** on `main` after the runs finish. This avoids interrupting paid work.

Readiness failure leaves data and the pre-release backup intact. Inspect service health and migration compatibility before recovering; no automatic database downgrade or restore occurs. Do not delete backups, release directories/images or data as routine cleanup. An image rollback may be incompatible with a newer schema; restore only with explicit approval and after preserving the failed state. For a code fix, use a new reviewed PR.

Release credential rotation: rerun the reviewed infrastructure installer after replacing the restricted key securely. It uploads the private key directly into the repository's encrypted Actions secret and pins the VM host key; secrets are never printed or committed. GitHub secrets are `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`; variable `DEPLOY_HOST` is nonsecret. There are no AI review secrets.

The production worker also receives the public dashboard origin so Telegram run links target the production database. This does not join the worker to the public proxy network. Branch workers use their own loopback origin; their run links require private development access. See [Telegram digests](telegram-digests.md).
