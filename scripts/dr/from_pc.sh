#!/bin/bash
# scripts/dr/from_pc.sh — the ONE command the owner runs (Git Bash on his PC) to rebuild a lost VM on a fresh server (20/11/2026).
#
#   bash scripts/dr/from_pc.sh ubuntu@<new-server-ip> [--key ~/.ssh/smart_study.key] [--date YYYY-MM-DD]
#                              [--secrets-dir DIR] [--remote gdrive:smart-study-agent-backup] [-- <rebuild.sh options>]
#
# 1. pushes the code (the newer of vm/main and your main / master) into a bare repo on the server (push-to-deploy comes back);
# 2. downloads secrets.tar.gz.gpg + state.tar.gz.gpg from the newest Drive backup and decrypts them HERE (the private
#    key lives only on this PC; gpg asks for its passphrase) — or takes an already-decrypted --secrets-dir;
# 3. streams them to ~/dr_secrets_incoming on the server (700, over ssh — never printed);
# 4. runs scripts/dr/rebuild.sh there, then removes the staged plaintext copy on the server and here.
# docs/DISASTER_RECOVERY.md: what to do before (create the VM) and after (Tailscale, WhatsApp).
set -uo pipefail
HOST="${1:-}"; [ -z "$HOST" ] || [[ "$HOST" == -* ]] && { sed -n '2,13p' "$0"; exit 2; }
shift
KEY="$HOME/.ssh/smart_study.key"; DATE=""; SDIR=""; REMOTE="gdrive:smart-study-agent-backup"; REST=()
while [ $# -gt 0 ]; do
    case "$1" in
        --key) KEY="$2"; shift ;;
        --date) DATE="$2"; shift ;;
        --secrets-dir) SDIR="$2"; shift ;;
        --remote) REMOTE="$2"; shift ;;
        --) shift; REST=("$@"); break ;;
        *) echo "unknown option: $1"; exit 2 ;;
    esac
    shift
done
SSH=(ssh -i "$KEY" -o ConnectTimeout=20 -o StrictHostKeyChecking=accept-new "$HOST")
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
T0=$(date +%s)
say() { echo "[$(date '+%H:%M:%S')] $*"; }

"${SSH[@]}" true || { echo "cannot ssh to $HOST"; exit 1; }

# ── 1. code ──
cd "$REPO" || exit 1
git fetch -q vm main 2>/dev/null || true          # the old server may be gone; then this just fails quietly
REF=main; git rev-parse -q --verify refs/heads/main >/dev/null || REF=master     # a public clone has main
if git rev-parse -q --verify refs/remotes/vm/main >/dev/null; then
    if git merge-base --is-ancestor "$REF" refs/remotes/vm/main; then REF=refs/remotes/vm/main; fi
fi
say "code: pushing $REF ($(git log -1 --format='%h %ad %s' --date=short "$REF" | cut -c1-80)) → main"
"${SSH[@]}" 'command -v git >/dev/null || sudo apt-get install -y -qq git >/dev/null; [ -d ~/smart_study_agent.git ] || git init -q --bare ~/smart_study_agent.git' || exit 1
GIT_SSH_COMMAND="ssh -i $KEY -o StrictHostKeyChecking=accept-new" git push -q "${HOST}:smart_study_agent.git" "$REF:refs/heads/main" || exit 1

# ── 2. secrets (decrypted on this PC only) ──
TMP=""
cleanup() { [ -n "$TMP" ] && [ -d "$TMP" ] && rm -rf "$TMP"; }
trap cleanup EXIT
if [ -z "$SDIR" ]; then
    TMP=$(mktemp -d); chmod 700 "$TMP"; SDIR="$TMP/s"; mkdir -p "$SDIR"
    [ -z "$DATE" ] && DATE=$(rclone lsf --dirs-only "$REMOTE" | tr -d / | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' | sort | tail -1)
    [ -z "$DATE" ] && { echo "no backup at $REMOTE (rclone on this PC configured?)"; exit 1; }
    say "secrets: backup $DATE → decrypting here (gpg may ask for the key's passphrase)"
    for b in secrets state; do
        rclone copyto "$REMOTE/$DATE/$b.tar.gz.gpg" "$TMP/$b.gpg" --quiet || { [ "$b" = state ] && { say "no state bundle in $DATE (older backup) — skipped"; continue; }; exit 1; }
        gpg --quiet --decrypt "$TMP/$b.gpg" | tar -xzf - -C "$SDIR" || { echo "decrypting $b failed"; exit 1; }
        rm -f "$TMP/$b.gpg"
    done
fi
say "secrets: $(find "$SDIR" -type f | wc -l) files → $HOST:~/dr_secrets_incoming (contents not shown)"
tar -C "$SDIR" -czf - . | "${SSH[@]}" 'umask 077; rm -rf ~/dr_secrets_incoming; mkdir -p ~/dr_secrets_incoming && tar -xzf - -C ~/dr_secrets_incoming' || exit 1

# ── 3. rebuild ──
say "rebuild: running scripts/dr/rebuild.sh on $HOST (20-40 min on a fresh server)"
"${SSH[@]}" "git --git-dir=\$HOME/smart_study_agent.git show main:scripts/dr/rebuild.sh > \$HOME/dr_rebuild.sh && bash \$HOME/dr_rebuild.sh --secrets \$HOME/dr_secrets_incoming ${REST[*]:-}"
RC=$?
"${SSH[@]}" 'rm -rf ~/dr_secrets_incoming'        # the staged plaintext copy; the installed files stay
say "done in $(( ($(date +%s) - T0) / 60 )) min, rebuild exit $RC — the report: ssh $HOST cat dr_rebuild_report.txt"
exit $RC
