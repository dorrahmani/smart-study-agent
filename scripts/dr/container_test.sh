#!/bin/bash
# scripts/dr/container_test.sh — prove scripts/dr/rebuild.sh on a FRESH Ubuntu 22.04 without a new cloud VM (20/11/2026).
# Runs ON the VM: Canonical's Ubuntu 22.04 ARM cloud image unpacked under ~/tmp/dr_ct, then in a systemd-nspawn container
#   phase 1  rebuild.sh as `ubuntu` (shared network for apt/pip; no CAP_NET_ADMIN, so it can't touch the host
#            firewall; rebuild.sh detects the container and skips firewall/ssh/tailscale anyway) — timed;
#   phase 1b rebuild.sh again — must be a quick no-op (idempotent);
#   phase 2  BOOT the container with --private-network (no network at all, so nothing can leave it), cron masked,
#            and check the services really start: dashboard answers HTTP, the worker runs, drift = none.
# Dummy secrets only (DUMMY values, a fake "gdrive" remote = a local folder). Low priority all the way:
# CPUWeight/IOWeight 20 (live services have 100), nice 19, ionice best-effort 7, MemoryMax. Never touches the live tree.
#   bash scripts/dr/container_test.sh [--fresh] [--skip-ollama] [--bundle F]   (needs sudo; ~15 GB in ~/tmp/dr_ct)
#   --bundle F  test this code (a git bundle with a `main` branch) instead of the deployed main
# The rootfs is left in place for a re-run (remove it by hand when done: sudo rm -rf ~/tmp/dr_ct).
set -uo pipefail
B="$HOME/tmp/dr_ct"; R="$B/rootfs"; M=ssa-dr-test; FRESH=0; EXTRA=(); BUNDLE=""
while [ $# -gt 0 ]; do case "$1" in --fresh) FRESH=1 ;; --skip-ollama) EXTRA+=(--skip-ollama) ;; --bundle) BUNDLE="$2"; shift ;; esac; shift; done
SLICE=(systemd-run --quiet --scope -p CPUWeight=20 -p IOWeight=20 -p MemoryMax=8G)
LOW=(nice -n 19 ionice -c2 -n7)       # best-effort lowest (idle class starved it behind the night ASR job)
say() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$B/report.txt"; }
mkdir -p "$B"; : > "$B/report.txt"

for p in systemd-container; do dpkg -s "$p" >/dev/null 2>&1 || sudo apt-get install -y -qq "$p" >/dev/null; done

# ── fresh rootfs = Canonical's own Ubuntu 22.04 ARM cloud image (what a new Oracle VM boots from), SHA256-checked ──
if [ "$FRESH" = 1 ] && [ -d "$R" ]; then sudo mv "$R" "$B/rootfs.old.$(date +%s)"; fi
# the same apt mirror a new Oracle VM gets (its region's cloud mirror)
MIRROR=$(awk '/^deb /{print $2; exit}' /etc/apt/sources.list 2>/dev/null); MIRROR="${MIRROR:-http://ports.ubuntu.com/ubuntu-ports}"
IMG=https://cloud-images.ubuntu.com/releases/22.04/release; TAR=ubuntu-22.04-server-cloudimg-arm64-root.tar.xz
if [ ! -f "$R/etc/os-release" ]; then
    t=$(date +%s)
    [ -f "$B/$TAR" ] || curl -fsSL "$IMG/$TAR" -o "$B/$TAR" || { echo "image download failed"; exit 1; }
    curl -fsSL "$IMG/SHA256SUMS" -o "$B/SHA256SUMS" && (cd "$B" && grep " \*\?$TAR\$" SHA256SUMS | sha256sum -c --quiet) ||
        { echo "image checksum failed"; exit 1; }
    sudo mkdir -p "$R" && sudo "${LOW[@]}" tar -xJf "$B/$TAR" -C "$R" || { echo "extract failed"; exit 1; }
    for s in jammy jammy-updates jammy-security; do echo "deb $MIRROR $s main restricted universe multiverse"; done |
        sudo tee "$R/etc/apt/sources.list" >/dev/null
    sudo touch "$R/etc/cloud/cloud-init.disabled"                      # no cloud datasource in a container
    sudo chroot "$R" useradd -m -u "$(id -u)" -s /bin/bash -G sudo ubuntu 2>/dev/null || true
    echo 'ubuntu ALL=(ALL) NOPASSWD:ALL' | sudo tee "$R/etc/sudoers.d/90-cloud-init-users" >/dev/null
    sudo chmod 440 "$R/etc/sudoers.d/90-cloud-init-users"
    sudo rm -f "$R/etc/resolv.conf"; sudo cp /run/systemd/resolve/resolv.conf "$R/etc/resolv.conf"
    echo "$M" | sudo tee "$R/etc/hostname" >/dev/null
    LOOP="127.0.1"; echo "${LOOP}.1 $M $M-p1" | sudo tee -a "$R/etc/hosts" >/dev/null
    say "rootfs: Ubuntu 22.04 cloud image in $(( $(date +%s) - t ))s ($(sudo du -sh "$R" | cut -f1))"
fi
UH="$R/home/ubuntu"

# ── what from_pc.sh would bring: the code (a bundle of the deployed main), dummy secrets, a fake Drive ──
G="$HOME/smart_study_agent.git"
if [ -n "$BUNDLE" ]; then rm -rf "$B/src.git"; git clone -q --bare "$BUNDLE" "$B/src.git" || exit 1; G="$B/src.git"; fi
git --git-dir="$G" bundle create "$B/ssa.bundle" main 2>/dev/null
sudo install -m 644 "$B/ssa.bundle" "$UH/ssa.bundle"
git --git-dir="$G" show main:scripts/dr/rebuild.sh | sudo tee "$UH/dr_rebuild.sh" >/dev/null
S="$B/secrets"; rm -rf "$S"; (umask 077; mkdir -p "$S/config/secrets" "$S/.config/rclone" "$S/data/wa_bridge")
# 29/11: dummy values, but named like the real ones: 600 like the real ones, so the nightly modes check stays quiet
touch "$S/.env" "$S/config/wa_bridge.env" "$S/.config/rclone/rclone.conf" && chmod 600 "$S/.env" "$S/config/wa_bridge.env" "$S/.config/rclone/rclone.conf"
git --git-dir="$G" show main:deploy/dr/env_keys.txt |
    awk '/^# file: /{f=$3} !/^#/ && NF{print f" "$1}' | while read -r f k; do
        case "$k" in
            WA_TRANSPORT) v=bridge ;; SSA_PROACTIVE|SSA_BOT_VIA_GEMINI_SUB|SSA_GROUPS) v=0 ;; SSA_NOTIFY_CHANNEL) v=none ;;
            OBSIDIAN_VAULT_PATH|SMART_STUDY_VAULT) v="C:/Program Files/Git/home/ubuntu/vault/Smart Study Agent" ;;
            *) v="DUMMY_${k}" ;;
        esac
        if [ "$f" = .env ]; then echo "$k=$v" >> "$S/.env"; else echo "$k=000" >> "$S/config/wa_bridge.env"; fi
    done
echo DUMMY_dashboard > "$S/config/secrets/dashboard_password.txt"
printf '[gdrive]\ntype = alias\nremote = /srv/fake_drive\n' > "$S/.config/rclone/rclone.conf"
sudo rm -rf "$UH/dr_secrets_incoming"; sudo cp -a "$S" "$UH/dr_secrets_incoming"
FD="$R/srv/fake_drive/smart-study-agent-backup/$(date -u +%F)"
sudo mkdir -p "$FD/data/summaries/demo" "$FD/config" "$FD/obsidian-vault/demo"
echo '# demo summary' | sudo tee "$FD/data/summaries/demo/2026-11-01.md" >/dev/null
echo '[]' | sudo tee "$FD/config/sent_log.json" >/dev/null
echo '# demo note' | sudo tee "$FD/obsidian-vault/demo/note.md" >/dev/null
sudo chroot "$R" chown -R ubuntu:ubuntu /home/ubuntu /srv/fake_drive

NS=(systemd-nspawn -q -D "$R" --machine="$M-p1" -u ubuntu --chdir=/home/ubuntu)
ARGS=(bash dr_rebuild.sh --repo-bundle /home/ubuntu/ssa.bundle --secrets /home/ubuntu/dr_secrets_incoming --skip-models --container-test "${EXTRA[@]}")

# ── phase 1: the rebuild itself ──
t=$(date +%s)
sudo "${SLICE[@]}" "${LOW[@]}" "${NS[@]}" "${ARGS[@]}" > "$B/phase1.log" 2>&1; rc1=$?
P1=$(( $(date +%s) - t ))
say "phase 1 (fresh rebuild): exit $rc1 in ${P1}s"; sed -n '/=== rebuild summary/,$p' "$B/phase1.log" | tee -a "$B/report.txt"

# ── phase 1b: idempotency ──
t=$(date +%s)
sudo "${SLICE[@]}" "${LOW[@]}" "${NS[@]}" "${ARGS[@]}" > "$B/phase1b.log" 2>&1; rc2=$?
say "phase 1b (re-run): exit $rc2 in $(( $(date +%s) - t ))s · $(grep -c '\[' "$B/phase1b.log") log lines"
grep -E 'installed/updated|crontab already|up to date|restored .* file|data already' "$B/phase1b.log" | sed 's/^/    /' | tee -a "$B/report.txt"

# ── phase 2: boot it, offline, and see the services come up ──
sudo ln -sfn /dev/null "$R/etc/systemd/system/cron.service"           # no cron jobs in the test box
sudo systemd-run --quiet --unit=ssa-dr-boot -p CPUWeight=20 -p IOWeight=20 -p MemoryMax=6G \
    systemd-nspawn -q -b -D "$R" --machine="$M" --private-network >/dev/null
for i in $(seq 1 90); do
    st=$(sudo systemctl -M "$M" is-system-running 2>/dev/null); case "$st" in running|degraded) break ;; esac; sleep 2
done
say "phase 2 (boot, no network): system $st after ~$((i * 2))s"
sleep 25                                                               # streamlit takes a few seconds
for u in dashboard smart-study-wa-worker smart-study-wa-bridge claudeagent-firewall ollama ssh-failsafe; do
    say "    $u: $(sudo systemctl -M "$M" is-active "$u" 2>/dev/null) ($(sudo systemctl -M "$M" is-enabled "$u" 2>/dev/null))"
done
say "    dashboard HTTP: $(sudo systemd-run -M "$M" --quiet --wait --pipe curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8501/ 2>/dev/null)"
say "    worker log: $(sudo tail -n 3 "$UH/smart_study_agent/logs/wa_worker.log" 2>/dev/null | tr '\n' ' ' | cut -c1-200)"
say "    drift inside: $(sudo systemd-run -M "$M" --quiet --wait --pipe --uid=ubuntu -p WorkingDirectory=/home/ubuntu/smart_study_agent venv/bin/python3 -m utils.infra_drift --summary 2>/dev/null)"
say "    failed units: $(sudo systemctl -M "$M" --failed --no-legend 2>/dev/null | awk '{print $2}' | tr '\n' ' ')"
sudo machinectl poweroff "$M" 2>/dev/null; sleep 8; sudo systemctl stop ssa-dr-boot 2>/dev/null
say "rootfs size: $(sudo du -sh "$R" | cut -f1) · logs: $B/phase1.log $B/phase1b.log"
exit $rc1
