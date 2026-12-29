# 🖥️ Server setup

The assistant must stay online, so it runs on a small always-on Linux server. Two options:

| Option | Cost | Notes |
|---|---|---|
| **Oracle Cloud Always Free**, Ampere A1 (ARM) VM | $0 | Up to 4 OCPUs and 24 GB RAM free. What this project was built and measured on. Sections 1-4 below |
| **Any Ubuntu 22.04+ VPS** (Hetzner, DigitalOcean, a home mini-PC…) | ~$4-6/month | 2 GB RAM is enough for the assistant (4 GB with the study layer). Skip to section 4 |

Everything below uses placeholders: `<server-ip>` is your server's public address, `ubuntu` is the default user on
Oracle's Ubuntu image. Never paste your server's address, keys or account details into an issue or a commit.

## 1. Create the Oracle Cloud account

1. Go to <https://signup.cloud.oracle.com> and sign up. A credit card is required to verify identity; Always Free
   resources are not charged.
2. **Choose the home region carefully**: it cannot be changed later, and Always Free ARM capacity exists only in your
   home region. Pick one near you. If it is popular, ARM capacity may be scarce at first (see §2, "Out of capacity").
3. Wait for the "account is ready" email, then sign in to the console.

## 2. Create the VM

Console → **Compute → Instances → Create instance**:

| Setting | Value |
|---|---|
| Name | anything, e.g. `assistant` |
| Image | **Canonical Ubuntu 22.04** or 24.04 (not "Minimal") |
| Shape | **Ampere → VM.Standard.A1.Flex**, 2 OCPU + 12 GB RAM (or all 4 OCPU + 24 GB; both are inside Always Free) |
| Networking | the default new VCN with a **public subnet**, "Assign a public IPv4 address" on |
| SSH keys | **Paste your public key** (`ssh-keygen -t ed25519` on your computer, then the contents of `~/.ssh/id_ed25519.pub`). Never upload a private key |
| Boot volume | the default 47 GB is fine (Always Free includes 200 GB in total) |

**"Out of capacity for shape VM.Standard.A1.Flex"**: common in busy regions. Try another availability domain in the
same form, a smaller shape (1 OCPU + 6 GB), or try again at a different hour. After the Pay-As-You-Go upgrade (§3)
capacity is usually easier to get.

When it is running, copy its public IP from the instance page and connect:

```bash
ssh ubuntu@<server-ip>
```

The default security list opens only port 22 (SSH). Keep it that way: the assistant needs **no open inbound port**
(both WhatsApp connectors connect outward).

## 3. Upgrade to Pay-As-You-Go (stays free) and set a $1 budget alert

**Why:** Oracle reclaims *idle* Always Free instances. An Always Free VM whose CPU, network and memory stay low for 7
days can be stopped and reclaimed, and a personal assistant is idle most of the time. Accounts on **Pay-As-You-Go are
not subject to idle reclamation**, and Always Free resources stay free on Pay-As-You-Go: you pay only if you create
something beyond the free limits.

1. Console → **Billing & Cost Management → Upgrade and Manage Payment → Upgrade to Pay As You Go**. Oracle may place a
   small temporary authorization on the card.
2. **Set a budget alert so any accidental paid resource is noticed at once:** Billing & Cost Management →
   **Budgets → Create Budget**: target = your root compartment, monthly amount **$1**, alert rule "Actual spend" at
   **100%** (and optionally "Forecast" at 100%), your email as the recipient.
3. Stay inside Always Free: one A1 VM (≤4 OCPU / 24 GB in total), boot volumes ≤200 GB in total, no paid shapes,
   no extra block volumes beyond the free total, no load balancers beyond the free one. The budget alert is your
   safety net if something slips.

## 4. Prepare Ubuntu (any server)

```bash
sudo apt update && sudo apt -y upgrade
# Ubuntu 22.04 only (it has no python3.12 package):
#   sudo apt -y install software-properties-common && sudo add-apt-repository -y ppa:deadsnakes/ppa && sudo apt update
sudo apt -y install git python3.12 python3.12-venv ffmpeg libmagic1 fail2ban unattended-upgrades
sudo timedatectl set-timezone Asia/Jerusalem      # or your own time zone; the bot's times follow it
sudo dpkg-reconfigure -plow unattended-upgrades   # automatic security updates
```

**The two steps below use files from the repo: do them from its folder, after the clone in §5.**

A small swap file keeps a 1-2 GB VPS from running out of memory (not needed with 12 GB+):
`bash scripts/setup_swap.sh`.

**SSH hardening** (recommended; keep a second SSH session open while you test, so you cannot lock yourself out):

```bash
sudo cp deploy/ssh/00-hardening.conf /etc/ssh/sshd_config.d/   # keys only, no root login, only the user `ubuntu`
sudo sshd -t                                                   # must print nothing
sudo cp deploy/fail2ban/sshd-local.conf /etc/fail2ban/jail.d/
sudo systemctl restart ssh fail2ban
```

If your user is not `ubuntu`, change `AllowUsers` in that file first, or you lock yourself out.

On Oracle images the host firewall (iptables) already allows only SSH; on other VPSs `sudo ufw allow OpenSSH && sudo
ufw enable` gives the same.

## 5. Install the assistant

```bash
cd ~ && git clone <your fork or this repo URL> smart_study_agent && cd smart_study_agent
python3.12 -m venv venv && venv/bin/pip install -r requirements.lock.txt
venv/bin/python scripts/setup_check.py --init     # creates .env, logs/ and data/wa_*
nano .env && chmod 600 .env
```

The systemd units in `deploy/systemd/` assume the user `ubuntu` and the folder `~/smart_study_agent`. If yours
differ, edit the paths in the unit files before copying them. Then continue with [SETUP.md](../SETUP.md) §A2 (keys)
and §A3 / [WHATSAPP_SETUP.md](WHATSAPP_SETUP.md) (the WhatsApp connector).

Easier: run Claude Code on the server itself (or on your computer over SSH) and say "I want to set this up".

## 6. Optional: Tailscale

[Tailscale](https://tailscale.com) (free personal plan) puts your computer and the server on a private network, so you
can open the dashboard without opening any port:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up                    # sign in with the link it prints
sudo tailscale serve --bg 8501       # the dashboard, reachable only from your own devices
```

Use `tailscale serve` (your devices only), **never `tailscale funnel`** (that publishes it to the internet). Without
Tailscale, use an SSH tunnel: `ssh -L 8501:127.0.0.1:8501 ubuntu@<server-ip>`, then open <http://127.0.0.1:8501>.

## 7. Afterwards

- Deploy gate (every `git push` runs the safety tests before going live): `deploy/hooks/README.md`.
- Encrypted backups and rebuilding a lost server: [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md).
- Day-to-day operations and fixes: [RUNBOOK.md](RUNBOOK.md).
- The nightly security check: `scripts/security_check.py --dry` on the first run; adjust the constants at its top
  (ports, users) to your server.
