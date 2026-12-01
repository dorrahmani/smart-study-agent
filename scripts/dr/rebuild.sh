#!/bin/bash
# scripts/dr/rebuild.sh — rebuild the whole Smart Study VM on a fresh Ubuntu 22.04 (ARM) server (20/11/2026).
# Idempotent: safe to re-run; every step checks first and only does what is missing. docs/DISASTER_RECOVERY.md has
# the full story (what the owner does by hand, what this does). Normally started by scripts/dr/from_pc.sh from the PC.
#
#   bash rebuild.sh [--secrets DIR] [--repo-bundle FILE] [--backup-remote R] [--backup-date YYYY-MM-DD]
#                   [--dry-run] [--skip-apt] [--skip-ollama|--with-ollama] [--skip-models] [--skip-tests] [--no-data] [--restore-data]
#                   [--force-secrets] [--apply-security] [--lock-ssh-to-tailnet] [--container-test]
#
#   --secrets DIR    the decrypted secrets.tar.gz.gpg + state.tar.gz.gpg (from_pc.sh puts them in ~/dr_secrets_incoming).
#                    Paths under .config/ and .notebooklm/ go to $HOME, the rest into the checkout. Never overwrites a
#                    file that exists (--force-secrets does). Values are NEVER printed — only names and counts.
#   --dry-run        print what would be done; changes nothing, needs no sudo and no network.
#   --container-test inside a throwaway container (auto-detected): no firewall / ssh / tailscale / swap, services not
#                    started when systemd is not running (they are enabled and start at boot).
#
# Never: `set -x`, printing a secret file, `rclone sync`, deleting user data (old copies are moved aside).
set -uo pipefail
umask 022

T0=$(date +%s)
DRY=0; SECRETS=""; BUNDLE=""; REMOTE=""; BDATE=""; SKIP_APT=0; SKIP_OLLAMA=1; SKIP_MODELS=0; SKIP_TESTS=0
NO_DATA=0; RESTORE_DATA=0; FORCE_SECRETS=0; APPLY_SEC=0; LOCK_TS=0; CT=0
while [ $# -gt 0 ]; do
    case "$1" in
        --secrets) SECRETS="${2:-}"; shift ;;
        --repo-bundle) BUNDLE="${2:-}"; shift ;;
        --backup-remote) REMOTE="${2:-}"; shift ;;
        --backup-date) BDATE="${2:-}"; shift ;;
        --dry-run) DRY=1 ;;
        --skip-apt) SKIP_APT=1 ;;
        --skip-ollama) SKIP_OLLAMA=1 ;;
        --with-ollama) SKIP_OLLAMA=0 ;;      # the optional local fallback LLM (off by default: the bot is Gemini-only)
        --skip-models) SKIP_MODELS=1 ;;
        --skip-tests) SKIP_TESTS=1 ;;
        --no-data) NO_DATA=1 ;;
        --restore-data) RESTORE_DATA=1 ;;
        --force-secrets) FORCE_SECRETS=1 ;;
        --apply-security) APPLY_SEC=1 ;;
        --lock-ssh-to-tailnet) LOCK_TS=1 ;;
        --container-test) CT=1 ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) echo "unknown option: $1 (--help)"; exit 2 ;;
    esac
    shift
done

U=$(id -un)
WORK="$HOME/smart_study_agent"
GITDIR="$HOME/smart_study_agent.git"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." 2>/dev/null && pwd)"
VAULT="$HOME/Documents/Obsidian Vault/Smart Study Agent"
LOGF="$HOME/dr_rebuild.log"
REPORT="$HOME/dr_rebuild_report.txt"
[ "$(id -u)" = 0 ] && SUDO="" || SUDO="sudo"
RS="$SUDO"; [ "$DRY" = 1 ] && RS=""      # read-only checks: never sudo (or a password prompt) in a dry run
NICE="nice -n 10"
command -v ionice >/dev/null 2>&1 && NICE="$NICE ionice -c2 -n7"
export DEBIAN_FRONTEND=noninteractive PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONIOENCODING=utf-8

if command -v systemd-detect-virt >/dev/null 2>&1 && systemd-detect-virt -cq 2>/dev/null; then CT=1; fi
[ -n "${container:-}" ] && CT=1
SYSD=0; [ -d /run/systemd/system ] && SYSD=1

TODO=(); STEPS=()
log()  { echo "[$(date '+%H:%M:%S')] $*"; [ "$DRY" = 1 ] || echo "[$(date -Is)] $*" >> "$LOGF" 2>/dev/null || true; }
warn() { log "⚠️  $*"; }
todo() { TODO+=("$*"); }
run()  { if [ "$DRY" = 1 ]; then echo "    [dry] $*"; else "$@"; fi; }
root() { if [ "$DRY" = 1 ]; then echo "    [dry] ${SUDO:+sudo }$*"; else $SUDO "$@"; fi; }
have() { command -v "$1" >/dev/null 2>&1; }
deploy_root() { if [ -f "$WORK/deploy/dr/install_map.tsv" ]; then echo "$WORK"; else echo "$SRC"; fi; }
step() {  # step <name> <function>
    local s; s=$(date +%s); log "── $1"
    if "$2"; then STEPS+=("$(printf '%-12s ok    %4ss' "$1" $(( $(date +%s) - s )))")
    else STEPS+=("$(printf '%-12s FAIL  %4ss' "$1" $(( $(date +%s) - s )))"); warn "step $1 failed — continuing"; fi
}

# ── 1. preflight ───────────────────────────────────────────────────────────────────────────────────────────────────
preflight() {
    [ "$U" = root ] && { echo "run as the normal user (ubuntu), not root"; return 1; }
    if [ "$DRY" = 0 ] && [ -n "$SUDO" ] && ! sudo -n true 2>/dev/null; then echo "needs passwordless sudo"; return 1; fi
    local os arch free
    os=$( (. /etc/os-release 2>/dev/null; echo "${VERSION_ID:-?}") ); arch=$(uname -m)
    log "user=$U os=$os arch=$arch container=$CT systemd=$SYSD dry=$DRY"
    [ "$os" = 22.04 ] || warn "expected Ubuntu 22.04, got $os (may still work)"
    [ "$arch" = aarch64 ] || warn "expected aarch64, got $arch (wheels differ)"
    free=$(df -Pk "$HOME" 2>/dev/null | awk 'NR==2{print int($4/1048576)}')
    [ -n "$free" ] && [ "$free" -lt 25 ] && warn "only ${free}GB free; a full rebuild needs ~25GB"
    if [ -n "$SECRETS" ] && [ ! -d "$SECRETS" ]; then echo "--secrets $SECRETS: no such directory"; return 1; fi
    return 0
}

# ── 2. apt ─────────────────────────────────────────────────────────────────────────────────────────────────────────
apt_step() {
    [ "$SKIP_APT" = 1 ] && { log "skipped (--skip-apt)"; return 0; }
    local D pk; D="$(deploy_root)"
    [ -f "$D/deploy/dr/apt-packages.txt" ] || { warn "no deploy/dr/apt-packages.txt in $D"; return 1; }
    pk=$(grep -vE '^\s*(#|$)' "$D/deploy/dr/apt-packages.txt" | awk '{print $1}' | tr '\n' ' ')
    if [ "$DRY" = 0 ]; then
        echo "iptables-persistent iptables-persistent/autosave_v4 boolean false" | $SUDO debconf-set-selections 2>/dev/null
        echo "iptables-persistent iptables-persistent/autosave_v6 boolean false" | $SUDO debconf-set-selections 2>/dev/null
    fi
    root apt-get update -qq || return 1
    root apt-get install -y -qq curl ca-certificates gnupg software-properties-common >/dev/null || return 1
    if ! ls /etc/apt/sources.list.d/ 2>/dev/null | grep -q deadsnakes; then root add-apt-repository -y ppa:deadsnakes/ppa || return 1; fi
    if [ ! -f /etc/apt/sources.list.d/tailscale.list ]; then
        if [ "$DRY" = 1 ]; then echo "    [dry] add the tailscale apt repo (pkgs.tailscale.com, jammy)"
        else
            curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/jammy.noarmor.gpg | $SUDO tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null &&
            curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/jammy.tailscale-keyring.list | $SUDO tee /etc/apt/sources.list.d/tailscale.list >/dev/null || return 1
        fi
    fi
    root apt-get update -qq || return 1
    # shellcheck disable=SC2086 — mirrors / the PPA answer 503 now and then (seen in the 20/11 test): retry, then once more
    root apt-get install -y -qq -o Acquire::Retries=5 --no-install-recommends $pk ||
      { [ "$DRY" = 0 ] && sleep 30 && root apt-get update -qq && root apt-get install -y -qq -o Acquire::Retries=5 --no-install-recommends $pk; } || return 1
    return 0
}

swap_step() {
    [ "$CT" = 1 ] && { log "container: no swap"; return 0; }
    if [ -n "$(swapon --show 2>/dev/null)" ]; then log "swap present"; return 0; fi
    root fallocate -l "${SWAP_GB:-4}G" /swapfile && root chmod 600 /swapfile && root mkswap /swapfile >/dev/null && root swapon /swapfile || return 1
    grep -q '^/swapfile' /etc/fstab || { if [ "$DRY" = 1 ]; then echo "    [dry] add /swapfile to /etc/fstab"; else echo '/swapfile  none  swap  sw  0  0' | $SUDO tee -a /etc/fstab >/dev/null; fi; }
}

# ── 3. users (isolated helpers; no sudo for any of them) ──────────────────────────────────────────────────────────
users_step() {
    id -u claudeagent >/dev/null 2>&1 || root useradd --system --create-home --home-dir /home/claudeagent --shell /bin/bash claudeagent || return 1
    id -u geminiagent >/dev/null 2>&1 || root useradd --create-home --shell /bin/bash geminiagent || return 1
    id -u ssa-gate >/dev/null 2>&1 || root useradd --system --no-create-home --shell /usr/sbin/nologin ssa-gate || return 1
    root install -d -m 750 -o claudeagent -g claudeagent /home/claudeagent
    root install -d -m 775 -o claudeagent -g claudeagent /home/claudeagent/ws /home/claudeagent/jobs /home/claudeagent/inbox
    root install -d -m 750 -o geminiagent -g geminiagent /home/geminiagent
    root install -d -m 700 -o geminiagent -g geminiagent /home/geminiagent/empty /home/geminiagent/.gemini
    root install -d -m 750 -o root -g geminiagent /home/geminiagent/bin
    root chmod 750 "$HOME"
    return 0
}

# ── 4. code: bare repo (push-to-deploy) + the live checkout ──────────────────────────────────────────────────────
load_versions() {
    local D; D="$(deploy_root)"
    [ -f "$D/deploy/dr/versions.sh" ] || { warn "no deploy/dr in $D — the code step must run first"; return 1; }
    . "$D/deploy/dr/versions.sh"
    REMOTE="${REMOTE:-${BACKUP_REMOTE_DEFAULT:-gdrive:smart-study-agent-backup}}"
    log "deploy files from $D · backup remote $REMOTE"
}
code_step() {
    have git || root apt-get install -y -qq git >/dev/null || return 1
    if [ ! -d "$GITDIR" ]; then
        if [ -n "$BUNDLE" ]; then run git clone --quiet --bare "$BUNDLE" "$GITDIR" || return 1
        else run git init --quiet --bare "$GITDIR" || return 1; fi
    fi
    run git --git-dir="$GITDIR" symbolic-ref HEAD refs/heads/main
    if ! git --git-dir="$GITDIR" rev-parse -q --verify refs/heads/main >/dev/null 2>&1; then
        if [ -n "$BUNDLE" ]; then run git --git-dir="$GITDIR" fetch --quiet "$BUNDLE" main:main || return 1
        elif [ "$DRY" = 1 ]; then log "(dry) no main in $GITDIR yet — from_pc.sh pushes it first"; return 0
        else echo "no code yet: from the PC run  bash scripts/dr/from_pc.sh ubuntu@<host>  (it pushes main first)"; return 1; fi
    elif [ -n "$BUNDLE" ]; then
        run git --git-dir="$GITDIR" fetch --quiet "$BUNDLE" main:main || warn "bundle main is not a fast-forward of main — kept main"
    fi
    run mkdir -p "$WORK"
    run git --git-dir="$GITDIR" --work-tree="$WORK" checkout -f main 2>/dev/null || return 1
    [ "$DRY" = 1 ] || log "checkout: $(git --git-dir="$GITDIR" log -1 --format='%h %s' main | cut -c1-90)"
    return 0
}

# ── 5. python: venvs (hash-stamped: re-run = no-op unless requirements changed) ───────────────────────────────────
_venv() {  # _venv <dir> <owner|-> <req files...>
    local dir="$1" owner="$2"; shift 2
    local want have_h as=()
    want=$(cat "$@" | sha256sum | cut -c1-16)
    [ "$owner" != "-" ] && [ "$DRY" = 0 ] && as=($SUDO -u "$owner" -H)
    have_h=$("${as[@]}" cat "$dir/.dr_reqs" 2>/dev/null || true)
    if [ -x "$dir/bin/python" ] && [ "$have_h" = "$want" ]; then log "$dir: up to date"; return 0; fi
    if [ "$DRY" = 1 ]; then echo "    [dry] ${PYTHON:-python3.12} -m venv $dir && pip install -r $*"; return 0; fi
    [ -x "$dir/bin/python" ] || "${as[@]}" "${PYTHON:-python3.12}" -m venv "$dir" || return 1
    local args=(); for r in "$@"; do args+=(-r "$r"); done
    # pip unpacks multi-GB wheels in TMPDIR; /tmp can be a small tmpfs (containers, some images) → a real disk folder
    local tmpd="$HOME/tmp/pip"; [ "$owner" != "-" ] && tmpd="/home/$owner/tmp"
    "${as[@]}" mkdir -p "$tmpd" 2>/dev/null
    $NICE "${as[@]}" env TMPDIR="$tmpd" "$dir/bin/pip" install -q "${args[@]}" || return 1
    echo "$want" | "${as[@]}" tee "$dir/.dr_reqs" >/dev/null
    log "$dir: installed ($("${as[@]}" "$dir/bin/pip" list 2>/dev/null | tail -n +3 | wc -l) packages)"
}
python_step() {
    local D; D="$(deploy_root)"
    [ -f "$D/requirements.lock.txt" ] || { warn "no checkout yet"; return 1; }
    _venv "$WORK/venv312" - "$D/requirements.lock.txt" "$D/deploy/dr/requirements.extra.txt" || return 1
    if [ ! -e "$WORK/venv" ]; then run ln -s venv312 "$WORK/venv"; fi
    _venv "$WORK/venv_wa" - "$D/deploy/dr/requirements.wa.txt" || return 1
    _venv "$HOME/venv_asr" - "$D/deploy/dr/requirements.asr.txt" || return 1
    if ls "$HOME"/.cache/ms-playwright/chromium-* >/dev/null 2>&1; then log "playwright chromium present"
    else run $NICE "$WORK/venv/bin/python" -m playwright install chromium || warn "playwright chromium download failed"
         root "$WORK/venv/bin/python" -m playwright install-deps chromium >/dev/null || warn "playwright install-deps failed"; fi
    # claudeagent's own venv (its jobs run the tests in ~/ws); it can't read /home/ubuntu → requirements via /tmp
    local req="$D/requirements.lock.txt"
    if [ "$DRY" = 0 ]; then req=/tmp/dr_claudeagent_requirements.txt; cp "$D/requirements.lock.txt" "$req" && chmod 644 "$req"; fi
    _venv /home/claudeagent/venv claudeagent "$req" || warn "claudeagent venv failed"
    return 0
}

node_step() {
    if [ -x /opt/node22/bin/node ]; then log "node $(/opt/node22/bin/node --version) present"; return 0; fi
    local a; case "$(uname -m)" in aarch64) a=arm64 ;; x86_64) a=x64 ;; *) warn "no node build for $(uname -m)"; return 0 ;; esac
    local v="${NODE_VERSION:-22.23.3}" f="node-v${NODE_VERSION:-22.23.3}-linux-$a.tar.xz" tmp
    if [ "$DRY" = 1 ]; then echo "    [dry] download nodejs.org/dist/v$v/$f, check SHA256, extract to /opt/node22"; return 0; fi
    tmp=$(mktemp -d)
    curl -fsSL "https://nodejs.org/dist/v$v/$f" -o "$tmp/$f" && curl -fsSL "https://nodejs.org/dist/v$v/SHASUMS256.txt" -o "$tmp/SUMS" &&
      (cd "$tmp" && grep " $f\$" SUMS | sha256sum -c --quiet) || { warn "node download/checksum failed"; return 1; }
    $SUDO mkdir -p /opt/node22 && $SUDO tar -xJf "$tmp/$f" -C /opt/node22 --strip-components=1 || return 1
    for b in node npm npx; do $SUDO ln -sfn "/opt/node22/bin/$b" "/usr/local/bin/$b"; done
    log "node $(/opt/node22/bin/node --version) installed"
}

# ── 6. folders the services expect (the bridge unit refuses to start without its BindPaths) ──────────────────────
dirs_step() {
    run mkdir -p "$WORK/logs" "$WORK/backups" "$WORK/data/wa_bridge" "$WORK/data/wa_spool" "$WORK/data/wa_outbox" \
        "$WORK/data/wa_media" "$HOME/tmp" "$VAULT" "$HOME/.config/rclone"
    run chmod 700 "$WORK/config" "$WORK/logs" "$HOME/tmp" "$HOME/.config/rclone" 2>/dev/null
    return 0
}

# ── 7. secrets + assistant state from the decrypted backup (names only, never values) ────────────────────────────
secrets_step() {
    local D; D="$(deploy_root)"
    if [ -f "$D/deploy/dr/backup-pubkey.asc" ] && have gpg; then
        # (gpg creates ~/.gnupg just by listing — a dry run must not write, so it only looks when the keyring exists)
        if [ -d "$HOME/.gnupg" ] && [ -n "${BACKUP_GPG_FPR:-}" ] && gpg --list-keys "$BACKUP_GPG_FPR" >/dev/null 2>&1; then log "backup public key present"
        else run gpg --batch --quiet --import "$D/deploy/dr/backup-pubkey.asc"; fi
    fi
    if [ -z "$SECRETS" ]; then warn "no --secrets: services that need keys will not work yet"; todo "secrets: run from_pc.sh (decrypts the backup on the PC) or rerun with --secrets DIR"; secrets_report; return 0; fi
    local n_new=0 n_kept=0 rel dest
    while IFS= read -r -d '' f; do
        rel="${f#"$SECRETS"/}"
        case "$rel" in .config/*|.notebooklm/*) dest="$HOME/$rel" ;; *) dest="$WORK/$rel" ;; esac
        if [ -e "$dest" ] && [ "$FORCE_SECRETS" = 0 ]; then n_kept=$((n_kept + 1)); continue; fi
        if [ "$DRY" = 1 ]; then n_new=$((n_new + 1)); continue; fi
        install -D -m 600 "$f" "$dest" || return 1
        n_new=$((n_new + 1))
    done < <(find "$SECRETS" -type f -print0 2>/dev/null)
    log "$([ "$DRY" = 1 ] && echo "would restore" || echo restored) $n_new file(s) from the backup, kept $n_kept that already existed (contents not shown)"
    if [ -f "$SECRETS/config/claude_agent.env" ]; then
        if ! $RS test -s /home/claudeagent/.claude_token.env 2>/dev/null || [ "$FORCE_SECRETS" = 1 ]; then
            root install -m 600 -o claudeagent -g claudeagent "$SECRETS/config/claude_agent.env" /home/claudeagent/.claude_token.env
        fi
    fi
    for p in "$WORK/.env" "$WORK/config/wa_bridge.env" "$HOME/.config/rclone/rclone.conf"; do [ -f "$p" ] && run chmod 600 "$p"; done
    [ -d "$WORK/config/secrets" ] && run chmod 700 "$WORK/config/secrets"
    secrets_report
}
secrets_report() {
    local miss=() p
    for p in .env config/wa_bridge.env config/gmail_token.pickle config/gcal_token.json config/tau_mail_token.json \
             config/secrets/dashboard_password.txt; do [ -s "$WORK/$p" ] || [ -s "$SECRETS/$p" ] || miss+=("$p"); done
    for p in .config/rclone/rclone.conf .notebooklm/profiles/default/storage_state.json; do
        [ -s "$HOME/$p" ] || [ -s "$SECRETS/$p" ] || miss+=("~/$p"); done
    if [ -n "$(ls -A "$WORK/data/wa_bridge" 2>/dev/null)" ] || [ -n "$(ls -A "$SECRETS/data/wa_bridge" 2>/dev/null)" ]; then :; else miss+=("data/wa_bridge (WhatsApp session)"); fi
    [ ${#miss[@]} -gt 0 ] && { warn "missing: ${miss[*]}"; todo "missing secret files: ${miss[*]}"; }
    # .env: compare key NAMES with deploy/dr/env_keys.txt (prints names only)
    local envf="$WORK/.env"; [ -f "$envf" ] || envf="$SECRETS/.env"
    if [ -f "$envf" ] && [ -f "$(deploy_root)/deploy/dr/env_keys.txt" ]; then
        local want got missing
        want=$(awk '/^# file: /{f=$3} !/^#/ && NF && f==".env"{print $1}' "$(deploy_root)/deploy/dr/env_keys.txt" | sort -u)
        got=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' "$envf" | tr -d '=' | sort -u)
        missing=$(comm -23 <(echo "$want") <(echo "$got") | tr '\n' ' ')
        if [ -n "${missing// /}" ]; then warn ".env lacks: $missing"; else log ".env: all $(echo "$want" | wc -l) expected key names present"; fi
    fi
    return 0
}

# ── 8. data from Drive (rclone COPY --update: never older-over-newer, never sync) ────────────────────────────────
data_step() {
    [ "$NO_DATA" = 1 ] && { log "skipped (--no-data)"; return 0; }
    local mark="$WORK/data/.dr_restored"
    if [ -f "$mark" ] && [ "$RESTORE_DATA" = 0 ]; then log "data already restored ($(cat "$mark")); --restore-data to repeat"; return 0; fi
    if [ "$DRY" = 1 ]; then echo "    [dry] rclone copy --update $REMOTE/<latest>/ → $WORK (+ obsidian-vault → $VAULT)"; return 0; fi
    have rclone || { warn "rclone missing"; return 1; }
    local d="$BDATE"
    [ -z "$d" ] && d=$(rclone lsf --dirs-only "$REMOTE" 2>/dev/null | tr -d / | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' | sort | tail -1)
    [ -z "$d" ] && { warn "no backup found at $REMOTE (rclone.conf restored?)"; todo "data: restore from Drive — rerun with --restore-data once rclone works"; return 1; }
    log "restoring backup $d from $REMOTE"
    $NICE rclone copy "$REMOTE/$d" "$WORK" --update --transfers 8 --quiet \
        --exclude 'obsidian-vault/**' --exclude '*.gpg' --exclude 'repo.bundle' || return 1
    if rclone lsf "$REMOTE/$d/obsidian-vault" --max-depth 1 >/dev/null 2>&1; then
        $NICE rclone copy "$REMOTE/$d/obsidian-vault" "$VAULT" --update --transfers 8 --quiet || return 1
    fi
    echo "$d $(date -Is)" > "$mark"
    log "data: $(find "$WORK/data" -type f | wc -l) files, vault: $(find "$VAULT" -type f | wc -l) files"
}

# ── 9. Ollama + local models (free fallback LLM, local Hebrew ASR) ───────────────────────────────────────────────
ollama_step() {
    [ "$SKIP_OLLAMA" = 1 ] && { log "skipped (off by default; --with-ollama installs the optional local fallback)"; return 0; }
    if ! have ollama; then
        if [ "$DRY" = 1 ]; then echo "    [dry] official installer: curl -fsSL https://ollama.com/install.sh | sh"
        else curl -fsSL https://ollama.com/install.sh -o /tmp/ollama_install.sh && $NICE sh /tmp/ollama_install.sh >/dev/null || return 1; fi
    fi
    [ "$SKIP_MODELS" = 1 ] && { log "models skipped (--skip-models)"; return 0; }
    if [ "$SYSD" = 0 ]; then log "no systemd running: models are pulled on a real boot (rerun)"; todo "ollama models: rerun rebuild.sh after boot"; return 0; fi
    for m in ${OLLAMA_MODELS:-}; do
        ollama list 2>/dev/null | awk '{print $1}' | grep -qx "$m" && { log "ollama $m present"; continue; }
        run $NICE ollama pull "$m" >/dev/null || warn "ollama pull $m failed"
    done
    return 0
}
asr_step() {
    [ "$SKIP_MODELS" = 1 ] && { log "skipped (--skip-models)"; return 0; }
    local dir="$HOME/${ASR_MODEL_DIR:-asr_models/ivrit-turbo-ct2}"
    [ -s "$dir/model.bin" ] && { log "ASR model present"; return 0; }
    run $NICE "$HOME/venv_asr/bin/python" -c "from huggingface_hub import snapshot_download as s; s('${ASR_MODEL_REPO:-ivrit-ai/whisper-large-v3-turbo-ct2}', local_dir='$dir')" >/dev/null || return 1
}

# ── 10. the sandboxed deploy gate (deploy/hooks/README.md) ───────────────────────────────────────────────────────
gate_step() {
    [ -f "$WORK/venv312/.dr_reqs" ] || [ "$DRY" = 1 ] || { warn "the main venv is not complete — no gate copy of it"; return 1; }
    if [ -x /opt/ssa-gate/venv/bin/python3 ]; then log "gate venv present (refresh by hand when requirements change: deploy/hooks/README.md)"
    else root mkdir -p /opt/ssa-gate && root cp -a "$WORK/venv312" /opt/ssa-gate/venv && root chown -R root:root /opt/ssa-gate &&
         root chmod -R go-w /opt/ssa-gate || return 1; fi
    local line="$U ALL=(ssa-gate) NOPASSWD: /usr/local/bin/ssa-gate-run"
    if $RS grep -qxF "$line" /etc/sudoers.d/ssa-gate 2>/dev/null; then log "gate sudoers present"; return 0; fi
    if [ "$DRY" = 1 ]; then echo "    [dry] /etc/sudoers.d/ssa-gate ← '$line' (visudo -cf checked)"; return 0; fi
    local t; t=$(mktemp); echo "$line" > "$t"
    $SUDO visudo -cf "$t" >/dev/null && $SUDO install -m 440 -o root -g root "$t" /etc/sudoers.d/ssa-gate; local rc=$?; rm -f "$t"; return $rc
}

# ── 11. every file outside the checkout, from deploy/dr/install_map.tsv ──────────────────────────────────────────
UNITS_CHANGED=0; ENABLE_UNITS=(); CHANGED_UNITS=()
map_step() {
    local D src dest mode own flags n=0 same=0; D="$(deploy_root)"
    while read -r src dest mode own flags; do
        case "$src" in ''|\#*) continue ;; esac
        [ -f "$D/$src" ] || { warn "map: $src missing in repo"; continue; }
        if [[ "$dest" == */ollama.service ]] && ! have ollama && [ "$DRY" = 0 ]; then continue; fi
        if [[ ",$flags," == *,security,* ]] && $RS test -e "$dest" && [ "$APPLY_SEC" = 0 ]; then
            $RS cmp -s "$D/$src" "$dest" || log "security file differs, left as is (--apply-security): $dest"; continue
        fi
        if $RS cmp -s "$D/$src" "$dest" 2>/dev/null; then same=$((same + 1))
        else
            root install -D -m "$mode" -o "${own%%:*}" -g "${own##*:}" "$D/$src" "$dest" || { warn "install $dest failed"; continue; }
            n=$((n + 1))
            if [[ ",$flags," == *,unit,* || ",$flags," == *,dropin,* ]]; then UNITS_CHANGED=1
                local unit="${dest##*/}"; [[ ",$flags," == *,dropin,* ]] && unit="$(basename "$(dirname "$dest")" .d)"
                CHANGED_UNITS+=("$unit"); fi
        fi
        [[ ",$flags," == *,enable,* ]] && ENABLE_UNITS+=("${dest##*/}")
    done < "$D/deploy/dr/install_map.tsv"
    log "installed/updated $n file(s), $same already identical"
    if [ "$UNITS_CHANGED" = 1 ] && [ "$SYSD" = 1 ]; then root systemctl daemon-reload; fi
    for u in "${ENABLE_UNITS[@]}"; do
        [ "$(systemctl is-enabled "$u" 2>/dev/null)" = enabled ] || root systemctl enable "$u" 2>/dev/null || warn "enable $u failed"
    done
    return 0
}

# ── 12. crontab (deploy/crontab.txt; the old one is kept as ~/crontab.backup.dr-*) ────────────────────────────────
_jobs() { grep -vE '^\s*(#|$)' | sed 's/[[:space:]]\+/ /g; s/ $//' | sort; }
cron_step() {
    local D cur; D="$(deploy_root)"
    have crontab || { [ "$DRY" = 1 ] && { echo "    [dry] crontab $D/deploy/crontab.txt"; return 0; }; warn "no crontab binary"; return 1; }
    cur=$(crontab -l 2>/dev/null || true)
    if [ "$(echo "$cur" | _jobs)" = "$(_jobs < "$D/deploy/crontab.txt")" ]; then log "crontab already matches ($(_jobs < "$D/deploy/crontab.txt" | wc -l) jobs)"; return 0; fi
    if [ -n "$cur" ]; then
        if [ "$DRY" = 1 ]; then echo "    [dry] keep the current crontab as ~/crontab.backup.dr-<ts>"; else (umask 077; echo "$cur" > "$HOME/crontab.backup.dr-$(date +%Y%m%d-%H%M%S)"); fi
    fi
    run crontab "$D/deploy/crontab.txt" || return 1
    log "crontab installed ($(_jobs < "$D/deploy/crontab.txt" | wc -l) jobs)"
}

# ── 13. security: a NEW server only (never re-applied on a live one without --apply-security) ─────────────────────
security_step() {
    [ "$CT" = 1 ] && { log "container: firewall/ssh/fail2ban skipped"; return 0; }
    [ "$DRY" = 1 ] && { echo "    [dry] sshd -t + reload, fail2ban on, ufw only if inactive (deny in; 22/tcp on tailscale0, public 22 until tailscale is up), claudeagent firewall"; return 0; }
    if [ ! -s "$HOME/.ssh/authorized_keys" ]; then warn "no ~/.ssh/authorized_keys — refusing to touch sshd"; return 1; fi
    if $SUDO sshd -t 2>/dev/null; then $SUDO systemctl reload ssh 2>/dev/null; else
        warn "sshd -t failed — moving 00-hardening.conf aside"; root mv /etc/ssh/sshd_config.d/00-hardening.conf "/etc/ssh/00-hardening.conf.bad-$(date +%s)"; fi
    [ "$(systemctl is-active fail2ban 2>/dev/null)" = active ] || root systemctl enable --now fail2ban
    local ts_up=0; tailscale status >/dev/null 2>&1 && ip -4 addr show tailscale0 2>/dev/null | grep -q 'inet 100\.' && ts_up=1
    if $SUDO ufw status 2>/dev/null | grep -q '^Status: active'; then
        log "ufw already active — rules left as they are"
    else
        root ufw default deny incoming && root ufw default allow outgoing &&
        root ufw allow in on tailscale0 to any port 22 proto tcp comment 'ssh via tailnet only' || return 1
        if [ "$ts_up" = 0 ]; then
            root ufw allow 22/tcp comment 'rebuild: temporary until tailscale is up'
            todo "ssh is still open publicly (key-only + fail2ban): after 'sudo tailscale up', rerun with --lock-ssh-to-tailnet"
        fi
        root ufw --force enable || return 1
    fi
    if [ "$LOCK_TS" = 1 ]; then
        local client="${SSH_CONNECTION%% *}"
        if [ "$ts_up" = 1 ] && [[ "$client" == 100.* ]]; then root ufw delete allow 22/tcp; log "ssh: tailnet only now"
        else warn "--lock-ssh-to-tailnet: tailscale not up or this session is not over the tailnet ($client) — not locking"; fi
    fi
    [ "$(systemctl is-active claudeagent-firewall 2>/dev/null)" = active ] || root systemctl start claudeagent-firewall || warn "claudeagent firewall did not start"
    return 0
}
tailscale_step() {
    [ "$CT" = 1 ] && { log "container: skipped"; return 0; }
    have tailscale || { warn "tailscale not installed"; return 1; }
    if tailscale status >/dev/null 2>&1; then log "tailscale up: $(tailscale ip -4 2>/dev/null | head -1)"
    else todo "tailscale: sudo tailscale up --hostname=${TS_HOSTNAME:-smart-study}  (log in with the owner's account; then in the admin console give it the old IP <your-tailscale-ip> or update the PC scripts)"; fi
    return 0
}

# ── 14. services ─────────────────────────────────────────────────────────────────────────────────────────────────
services_step() {
    if [ "$SYSD" = 0 ]; then log "no systemd running here: units are enabled and start at boot"; return 0; fi
    local u
    for u in claudeagent-firewall dashboard smart-study-wa-worker smart-study-wa-bridge ollama; do
        systemctl cat "$u" >/dev/null 2>&1 || continue
        if [ "$u" = smart-study-wa-bridge ] && [ ! -f "$WORK/config/wa_bridge.env" ]; then todo "WhatsApp bridge: config/wa_bridge.env missing"; continue; fi
        if [[ " ${CHANGED_UNITS[*]} " == *" $u.service "* || " ${CHANGED_UNITS[*]} " == *" $u "* ]]; then root systemctl restart "$u"
        elif [ "$(systemctl is-active "$u" 2>/dev/null)" != active ]; then root systemctl start "$u"; fi
    done
    return 0
}

# ── 15. verify ───────────────────────────────────────────────────────────────────────────────────────────────────
VERIFY=()
verify_step() {
    [ "$DRY" = 1 ] && { log "(dry) verification skipped"; return 0; }
    local ok=1
    if (cd "$WORK" && $NICE venv/bin/python3 -c "import main, collectors.panopto_collector, generators.summarizer, utils.notify, agent.core, whatsapp.worker" >/dev/null 2>&1); then
        VERIFY+=("smoke import: ok"); else VERIFY+=("smoke import: FAIL"); ok=0; fi
    if [ "$SKIP_TESTS" = 0 ]; then
        # like the deploy gate: on a clean `git archive` of main (in the live tree the code scans would walk the venvs)
        local out g; g=$(mktemp -d "$HOME/tmp/dr_gate_XXXXXX")
        git --git-dir="$GITDIR" archive main | tar -x -C "$g"
        out=$(cd "$g" && PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 $NICE timeout 900 "$WORK/venv/bin/python3" -m tests.test_safety_critical 2>&1 | tail -1)
        case "$g" in "$HOME"/tmp/dr_gate_*) rm -rf "$g" ;; esac
        VERIFY+=("safety tests: ${out:0:80}")
        [[ "$out" =~ ^([0-9]+)/([0-9]+)\ passed ]] && [ "${BASH_REMATCH[1]}" = "${BASH_REMATCH[2]}" ] || ok=0
    fi
    if [ "$SYSD" = 1 ]; then
        local u; for u in dashboard smart-study-wa-worker smart-study-wa-bridge ollama claudeagent-firewall cron; do
            systemctl cat "$u" >/dev/null 2>&1 && VERIFY+=("$u: $(systemctl is-active "$u" 2>/dev/null)"); done
    fi
    VERIFY+=("crontab: $(crontab -l 2>/dev/null | _jobs | wc -l) jobs")
    VERIFY+=("drift: $(cd "$WORK" && venv/bin/python3 -m utils.infra_drift --summary 2>/dev/null || echo '?')")
    [ -s "$HOME/.notebooklm/profiles/default/storage_state.json" ] || todo "NotebookLM: log in again (scripts/vnc_notebooklm_login.sh) if the restored session is stale"
    $RS test -x /home/claudeagent/.local/bin/claude 2>/dev/null || todo "Claude Code for claudeagent: sudo -u claudeagent -H bash -c 'curl -fsSL https://claude.ai/install.sh | bash' then scripts/set_claude_token.ps1 from the PC"
    $RS test -x /home/geminiagent/bin/agy 2>/dev/null || todo "agy (Antigravity CLI) for geminiagent: install to /home/geminiagent/bin/agy (root:geminiagent 750) and log in (docs/DISASTER_RECOVERY.md)"
    [ -n "$(ls "$WORK"/data/wa_bridge/*.db 2>/dev/null)" ] || todo "WhatsApp: no bridge session — pair again (docs/RUNBOOK.md, 'הגשר של וואטסאפ התנתק')"
    [ "$ok" = 1 ]
}

# ── run ──────────────────────────────────────────────────────────────────────────────────────────────────────────
log "=== Smart Study rebuild $(date -Is) ==="
preflight || { echo "preflight failed, nothing changed"; exit 1; }
step code code_step
step versions load_versions
step apt apt_step
step swap swap_step
step users users_step
step python python_step
step node node_step
step dirs dirs_step
step secrets secrets_step
step data data_step
step ollama ollama_step
step asr asr_step
step gate gate_step
step files map_step
step cron cron_step
step security security_step
step tailscale tailscale_step
step services services_step
step verify verify_step

TOTAL=$(( $(date +%s) - T0 ))
SUMMARY=$(
    echo "=== rebuild summary ($(date -Is), ${TOTAL}s total, dry=$DRY, container=$CT) ==="
    printf '  %s\n' "${STEPS[@]}"
    if [ ${#VERIFY[@]} -gt 0 ]; then echo "verify:"; printf '  %s\n' "${VERIFY[@]}"; fi
    if [ ${#TODO[@]} -gt 0 ]; then echo "still by hand:"; printf '  - %s\n' "${TODO[@]}"; else echo "nothing left by hand"; fi
)
echo "$SUMMARY"
[ "$DRY" = 1 ] || echo "$SUMMARY" > "$REPORT"
printf '%s\n' "${STEPS[@]}" | grep -q ' FAIL ' && exit 1
exit 0
