# Disaster recovery: the server is gone, rebuild it

> If the server disappears (Oracle's Always Free tier reclaims idle machines, a failure, a mistake), you rebuild a new
> one with one command from your computer, plus a few steps only you can do (logins). The script was tested on
> 20/11/2026 on a clean Ubuntu 22.04 inside a container (see "The test" below).

## In short

1. **Cloud console** → a new instance: Ubuntu 22.04, Ampere A1 (ARM) 4 OCPU / 24 GB, a 200 GB disk, the public key of
   `~/.ssh/smart_study.key`. Note the public IP.
2. **From your computer (Git Bash, in the project folder):**
   ```bash
   bash scripts/dr/from_pc.sh ubuntu@<public-ip>
   ```
   gpg asks for the backup key's passphrase once. 20 to 40 minutes. At the end a report says what ran and what is
   still manual.
3. **The manual steps** (the report lists which of them are actually missing):
   - **Tailscale**: `ssh ubuntu@<ip> sudo tailscale up --hostname=smart-study`, then open the link and log in. In the
     Tailscale console, delete the old machine and give the new one the old tailnet IP (Machine → Edit IPv4), or
     update the IP in `git remote vm`, in your PC scripts and in the dashboard shortcut. Then
     `ssh ubuntu@<your-tailscale-ip> bash ~/dr_rebuild.sh --lock-ssh-to-tailnet` (closes public SSH).
   - **WhatsApp**: if the bridge wrote `logged_out`, pair it again with a code (RUNBOOK → "the WhatsApp bridge
     disconnected"). The session is restored from the encrypted backup, so usually this is not needed.
   - **Optional coding agent** (`claudeagent`, developer jobs only): install the CLI for that user and run
     `scripts/set_claude_token.ps1` from your PC. Skip it if you don't use coding jobs.
   - **Optional Gemini subscription runner** (`agy` as `geminiagent`): install the Antigravity CLI to
     `/home/geminiagent/bin/agy` (root:geminiagent, 750) and log in as `geminiagent`. Until then the bot uses the
     regular Gemini API.
   - **NotebookLM / Gmail / Moodle**: the sessions are restored; if one expired, see RUNBOOK section 2.
4. **Check**: the report (`ssh … cat dr_rebuild_report.txt`), the 🩺 system page on the dashboard, and a message to the bot.

## What the script does (`scripts/dr/rebuild.sh`, idempotent: safe to run again)

| Step | What | From |
|---|---|---|
| apt | system packages, python3.12 (deadsnakes), tailscale, ffmpeg, Hebrew fonts, Xvfb/VNC, bubblewrap | `deploy/dr/apt-packages.txt` |
| swap | a 4 GB swapfile | `deploy/dr/versions.sh` |
| users | `claudeagent`, `geminiagent`, `ssa-gate` (no sudo) and their folders | — |
| code | the bare repo `~/smart_study_agent.git` + a checkout in `~/smart_study_agent` (push-to-deploy is back) | a push from your PC / `repo.bundle` |
| python | `venv312` (+ `venv` → symlink), `venv_wa`, `~/venv_asr`, Playwright chromium | `requirements.lock.txt`, `deploy/dr/requirements.*.txt` |
| node | Node 22 in `/opt/node22` (SHA256 checked) | nodejs.org |
| secrets | `.env`, tokens, `rclone.conf`, the NotebookLM session, the WhatsApp session and the **assistant's state**. Never overwrites an existing file, never prints a value | `secrets.tar.gz.gpg` + `state.tar.gz.gpg` (decrypted on your PC) |
| data | summaries, assignments, the Obsidian vault: `rclone copy --update` (never `sync`, never old-over-new) | Drive: `smart-study-agent-backup/<date>` |
| asr | the local transcription model `ivrit-ai/whisper-large-v3-turbo-ct2` (1.6 GB) | Hugging Face |
| ollama | **off by default** (the project is Gemini-only). `--with-ollama` installs an optional local fallback model | ollama.com |
| gate | the isolated test gate: `/opt/ssa-gate/venv`, sudoers, `ssa-gate-run` | `deploy/hooks/` |
| files | every unit, drop-in, hook, logrotate file, the egress firewall and the SSH failsafe, then `systemctl enable` | `deploy/dr/install_map.tsv` |
| cron | the crontab (the previous one is kept as `~/crontab.backup.dr-*`) | `deploy/crontab.txt` |
| security | **only on a new server**: sshd hardening (after `sshd -t`), fail2ban, ufw (22 only on tailscale0; public until Tailscale is up) | `deploy/ssh`, `deploy/fail2ban` |
| services | starts the dashboard, the worker and the bridge | — |
| verify | smoke import, `tests.test_safety_critical`, service status, crontab, drift | — |

Options: `--dry-run` (shows only, no sudo and no network) · `--skip-models` · `--with-ollama` · `--no-data` ·
`--restore-data` (from Drive again) · `--force-secrets` · `--apply-security` (re-apply the security files on an
existing server, only by your decision) · `--backup-date YYYY-MM-DD`.

On a **live** server it does not change the firewall, sshd or fail2ban (it only reports differences), does not
overwrite secrets and does not restore data that is already there.

Set `BACKUP_GPG_FPR` in `deploy/dr/versions.sh` to your backup key's fingerprint (`gpg --list-keys`) and put your
public key in `deploy/dr/backup-pubkey.asc` (not shipped in this repo).

## What is kept where

| Part | In git | In the Drive backup | Note |
|---|---|---|---|
| Code | ✔ | `repo.bundle` (all history, refreshed nightly) | your PC can be behind the server, hence the bundle |
| Units / drop-ins / hooks / cron | ✔ `deploy/` | — | compared with the server every night (drift) |
| `.env` + tokens (Calendar, university mail), `rclone.conf`, NotebookLM, WhatsApp session | ✘ | `secrets.tar.gz.gpg` | encrypted to your backup key; **the private key lives only on your PC** |
| The assistant's state: obligations, tasks, conversations, closed items, rhythm, contacts, "already sent" | ✘ | `state.tar.gz.gpg` | encrypted; without it the bot "forgets" and re-sends old messages |
| Summaries, assignments, vault, config | ✘ | the dated folder | 14 days back |
| venvs, models, chromium | ✘ | — | rebuilt (pinned) |
| The names of the `.env` keys (no values) | ✔ `deploy/dr/env_keys.txt` | — | the script prints only the missing names |

**Not backed up on purpose:** old venvs, `/tmp/*.log`, `data/vault_index.*` and `*_index.json` (rebuilt), the `agy`
session (log in again), old coding-agent jobs.

## If your computer is gone too

The GPG private key is the single point of failure: without it the secrets and the assistant's state cannot be opened.
**Do this once:** `gpg --armor --export-secret-keys <your-fingerprint> > backup-key.asc` → a password manager or a USB
stick, then delete it from the disk. On a new computer: `gpg --import backup-key.asc`, clone from `repo.bundle`
(`rclone copy gdrive:smart-study-agent-backup/repo.bundle .` → `git clone repo.bundle smart_study_agent`), then step 2.

## Drift check: the copy in the repo must not go stale

`utils/infra_drift.py` runs every night from the consistency check (02:50) and compares, **read-only**, every file in
`install_map.tsv` with its live copy (ignoring comments and blank lines), that the units are enabled, and the crontab's
jobs (ignoring order and comments). The result goes to `data/infra_drift.json` and the "server vs repo" line on the 🩺
page. WhatsApp only if a difference lasts 3 nights, and once per difference.
- By hand: `venv/bin/python3 -m utils.infra_drift` (a table, writes nothing).
- **Fix**: changed a unit or cron on the server? Copy it into `deploy/` and commit it (e.g. `crontab -l > deploy/crontab.txt`).
  Changed it in the repo? Install it on the server (`bash ~/dr_rebuild.sh --skip-apt --no-data` installs only what is
  missing or different).

## The test

`scripts/dr/container_test.sh` runs on the server itself without touching the live services: a debootstrap of a clean
Ubuntu 22.04 into `~/tmp/dr_ct`, then `systemd-nspawn` at low priority (CPUWeight 20, nice 19, ionice idle) with dummy
secrets and a fake local "Drive":
1. a full `rebuild.sh` run (without models), timed;
2. a second run, which must be a fast no-op;
3. a boot of the container **with no network at all**, checking that the services come up (the dashboard answers HTTP,
   the worker runs, no drift).

Results: `~/tmp/dr_ct/report.txt`. Run it again after a large change to `rebuild.sh`:
`bash scripts/dr/container_test.sh` (or `--fresh` for a completely clean server).

The weekly `scripts/backup_restore_test.py` (Sunday) restores the newest Drive backup into a temporary folder and
compares counts and bytes, so a silently broken backup is noticed within a week.
