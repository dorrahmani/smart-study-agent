#!/bin/bash
# scripts/backup_to_drive.sh — Daily backup of critical data to Google Drive.
# Runs from cron 04:00 UTC = 07:00 Israel daily.
set -e

REPO="/home/ubuntu/smart_study_agent"
REMOTE="${BACKUP_REMOTE:-gdrive:smart-study-agent-backup}"  # override for test runs
DATESTAMP=$(date -u +'%Y-%m-%d')

# ── Folders to backup ─────────────────────────────────────────────────────
BACKUP_PATHS=(
  "data/summaries"
  "data/homework"
  "data/assignments"
  "data/chat_history.json"
  "data/vault_index.tfidf.json"
  "data/sent_log.json"
  "config/sent_log.json"
  "config/courses.yaml"
  "config/professors.yaml"
  "config/notebooklm_notebooks.json"
)

# ── Secrets: NEVER uploaded in plaintext ──────────────────────────────────
# Until 09/2026 .env (TAU password + every API key) and the Gmail token went to
# Drive as-is. Now they are tarred and GPG-encrypted to a public key; the
# PRIVATE key exists only on the owner's PC (see docs/RUNBOOK.md, "restore secrets").
# Missing key → the backup FAILS (alert) instead of falling back to plaintext.
# your GPG key fingerprint (gpg --list-keys), from .env: cron does not load that file, so it is read here
BACKUP_GPG_RECIPIENT="${BACKUP_GPG_RECIPIENT:-$(sed -n 's/^BACKUP_GPG_RECIPIENT=//p' "$REPO/.env" 2>/dev/null | tail -1 | sed 's/ #.*//' | tr -d "\"' \r")}"
SECRET_REPO_PATHS=(".env" "config/secrets" "config/gmail_token.pickle" "config/gcal_token.json" "config/wa_bridge.env" "config/wa_greenapi.env" "data/wa_bridge"
                   "config/tau_mail_token.json" "config/claude_agent.env")   # 20/11: the last two were never backed up
SECRET_HOME_PATHS=(".config/rclone/rclone.conf" ".notebooklm/profiles/default/storage_state.json" ".notebooklm/storage_state.json"
                   ".notebooklm/profiles/default/master_token.json" ".notebooklm/config.json")

# ── Assistant state (20/11, disaster recovery): obligations, tasks, conversations, closed items, rhythm, contacts,
# dedup/"already sent" stores… — none of it was backed up before, so a lost VM meant a bot with amnesia that re-sends
# old announcements. Personal data of the owner and of people he talks to → encrypted like the secrets, never plaintext.
# Big rebuildable indexes stay out (vault_index.*, *_index.json are rebuilt by their scripts).
STATE_DIRS=("data/feedback" "data/mastery" "data/exam_plan" "data/exam_topics" "data/agent_docs" "data/claude_sessions"
            "data/my_files" "data/topic_guides" "data/tutor_cache" "data/reference" "data/quizzes" "data/practice")
STATE_CONFIG=("config/budget_caps.json" "config/api_budget.json" "config/approval_log.json" "config/reviewer_sent_log.json"
              "config/recipients.json" "config/recipients_full.json" "config/sent_log.json" "config/notebooklm_notebooks.json")

echo "[$(date '+%H:%M:%S')] === Daily backup to $REMOTE/$DATESTAMP ==="

cd "$REPO"

# Each path keeps its own place in the backup (restore = copy it straight back).
# `rclone copy DIR DEST` copies DIR's *contents*, so a directory goes to
# DEST/<its own path>; a file goes to DEST/<its parent dir>. Until 09/2026 every
# directory was dumped into its parent (summaries + homework + assignments all
# merged under data/, secrets merged into config/, .env under a mangled "．" dir).
FAILED=0
for p in "${BACKUP_PATHS[@]}"; do
  [ -e "$p" ] || continue
  if [ -d "$p" ]; then
    dest="$REMOTE/$DATESTAMP/$p"
  else
    rel_dir=$(dirname "$p")
    if [ "$rel_dir" = "." ]; then dest="$REMOTE/$DATESTAMP"; else dest="$REMOTE/$DATESTAMP/$rel_dir"; fi
  fi
  echo "  ⬆️  $p"
  if ! rclone copy "$p" "$dest" --transfers 4 --quiet 2>&1; then
    echo "    ⚠️  rclone failed for $p"
    FAILED=$((FAILED + 1))
  fi
done

# Obsidian vault ("second brain") — lives outside the repo; was never backed up
# until 09/2026 (the Gemini concept-enrichment layer can't be rebuilt for free).
VAULT_DIR="$HOME/Documents/Obsidian Vault/Smart Study Agent"
if [ -d "$VAULT_DIR" ]; then
  echo "  ⬆️  obsidian-vault"
  if ! rclone copy "$VAULT_DIR" "$REMOTE/$DATESTAMP/obsidian-vault" --transfers 8 --quiet          --exclude ".obsidian/workspace*" 2>&1; then
    echo "    ⚠️  rclone failed for obsidian-vault"; FAILED=$((FAILED + 1))
  fi
fi

# encrypted secrets bundle
SECRETS_OUT=$(mktemp /tmp/secrets_XXXXXX.tar.gz.gpg)
rm -f "$SECRETS_OUT"   # gpg refuses to overwrite; mktemp only reserved a unique name
repo_items=(); for s in "${SECRET_REPO_PATHS[@]}"; do [ -e "$REPO/$s" ] && repo_items+=("$s"); done
home_items=(); for s in "${SECRET_HOME_PATHS[@]}"; do [ -e "$HOME/$s" ] && home_items+=("$s"); done
echo "  🔐 secrets (${#repo_items[@]} repo + ${#home_items[@]} home items) → secrets.tar.gz.gpg"
set -o pipefail   # a tar failure must fail the pipeline, not just gpg's exit code
if tar -czf - -C "$REPO" "${repo_items[@]}" -C "$HOME" "${home_items[@]}" |
     gpg --batch --yes --trust-model always --encrypt \
         --recipient "$BACKUP_GPG_RECIPIENT" -o "$SECRETS_OUT" &&
   [ -s "$SECRETS_OUT" ] &&
   rclone copyto "$SECRETS_OUT" "$REMOTE/$DATESTAMP/secrets.tar.gz.gpg" --quiet; then
  :
else
  echo "    ⚠️  encrypted secrets backup FAILED (key $BACKUP_GPG_RECIPIENT imported? gpg --list-keys)"
  FAILED=$((FAILED + 1))
fi
rm -f "$SECRETS_OUT"

# encrypted assistant-state bundle (same key, same rules as the secrets)
STATE_OUT=$(mktemp /tmp/state_XXXXXX.tar.gz.gpg)
rm -f "$STATE_OUT"
state_items=()
while IFS= read -r f; do state_items+=("$f"); done < <(find data -maxdepth 1 -type f \( -name '*.json' -o -name '*.jsonl' \) \
    ! -name 'vault_index*' ! -name '*_index.json' ! -name '*.lock' | sort)
for s in "${STATE_DIRS[@]}" "${STATE_CONFIG[@]}"; do [ -e "$s" ] && state_items+=("$s"); done
echo "  🔐 assistant state (${#state_items[@]} items) → state.tar.gz.gpg"
if [ "${#state_items[@]}" -gt 0 ] &&
   tar -czf - -C "$REPO" "${state_items[@]}" |
     gpg --batch --yes --trust-model always --encrypt --recipient "$BACKUP_GPG_RECIPIENT" -o "$STATE_OUT" &&
   [ -s "$STATE_OUT" ] &&
   rclone copyto "$STATE_OUT" "$REMOTE/$DATESTAMP/state.tar.gz.gpg" --quiet; then
  :
else
  echo "    ⚠️  encrypted state backup FAILED"
  FAILED=$((FAILED + 1))
fi
rm -f "$STATE_OUT"

# the code itself (20/11, disaster recovery): the bare repo is the only copy of what is deployed, and the PC can be
# behind it. One bundle at the remote's root (not per day — it carries the whole history anyway), verified first.
GIT_DIR_BARE="$HOME/smart_study_agent.git"
if [ -d "$GIT_DIR_BARE" ]; then
  BUNDLE=$(mktemp /tmp/repo_XXXXXX.bundle); rm -f "$BUNDLE"
  echo "  📦 code → repo.bundle"
  if git --git-dir="$GIT_DIR_BARE" bundle create "$BUNDLE" --all --quiet 2>/dev/null &&
     git --git-dir="$GIT_DIR_BARE" bundle verify --quiet "$BUNDLE" >/dev/null 2>&1 &&
     rclone copyto "$BUNDLE" "$REMOTE/repo.bundle" --quiet; then
    :
  else
    echo "    ⚠️  repo bundle FAILED"; FAILED=$((FAILED + 1))
  fi
  rm -f "$BUNDLE"
fi

# ── Cleanup: keep last 14 days of daily backups ───────────────────────────
echo "[$(date '+%H:%M:%S')] Cleaning old backups (>14 days)..."
CUTOFF=$(date -u -d '14 days ago' +'%Y-%m-%d')
rclone lsd "$REMOTE/" 2>/dev/null | awk '{print $NF}' | while read -r d; do
  if [[ "$d" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && [[ "$d" < "$CUTOFF" ]]; then
    echo "  🗑️  removing $d"
    rclone purge "$REMOTE/$d" --quiet 2>&1 || true
  fi
done

if [ "$FAILED" -gt 0 ]; then
  # non-zero exit → run_with_alert.sh sends a WhatsApp alert (was silent before)
  echo "[$(date '+%H:%M:%S')] ❌ Backup finished with $FAILED failed path(s)"; exit 1
fi
echo "[$(date '+%H:%M:%S')] ✅ Backup complete"
