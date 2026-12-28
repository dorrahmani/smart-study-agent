---
description: Guided setup of your own WhatsApp personal assistant, step by step, with you
---

# /setup — set up your own WhatsApp assistant, together

You are guiding the user through setting up THEIR OWN copy of this assistant. Work with them, one step at a time:
ask, wait for the answer, do the step (run the commands yourself when you can), check it, then move on. Talk in the
user's language (Hebrew if they write Hebrew). Keep each message short: one step, what to do, why.

Extra context from the user (may be empty): $ARGUMENTS

## Hard rules (from CLAUDE.md, never bend them)

- **Never ask for, accept or echo a secret** (API key, token, password, pairing code, Green API token). The user
  types secrets into `.env` or `config/*.env` themselves, in their own editor. You may check a key is *present* with
  `python scripts/setup_check.py` (it prints names, never values). If they paste a secret anyway: tell them to revoke
  and rotate it now, and do not repeat it.
- Never print or `cat` `.env`, `config/*.env`, `config/secrets/`, token files or anything under `data/` and `logs/`.
- Sign-ins (Google, Oracle, Green API, WhatsApp pairing) are done by the user in their own browser or phone.
- Do not create cloud accounts or buy anything for them; tell them exactly what to click and wait.
- Be honest: say "set up, not yet tested" until a real message has gone through.

## Step 0: where are we?

Run `python scripts/setup_check.py` (if there is no `.env` yet it says so) and `git status`, and read what is
already done. Tell the user in two lines what is ready and what is missing. If you are already on the server, say so.

## Step 1: ask their choices (one question at a time, numbered options)

1. **Path:** (1) the assistant only (≈1 hour) or (2) assistant + the study layer (`SSA_STUDY=1`, +1-2 hours; for
   students; explain it needs their university login, `config/courses.yaml`, Moodle/Panopto, NotebookLM).
2. **Server:** (1) Oracle Cloud Always Free (recommended, $0), (2) a VPS they already have (Ubuntu 22.04+),
   (3) just trying on this computer (the bot answers only while it is on).
3. **WhatsApp connector:** (1) the built-in bridge ($0) or (2) Green API (paid service). Summarize the table in
   `docs/WHATSAPP_SETUP.md#which-connector` in three lines before they choose.
4. Do they have a **dedicated number** for the bot yet? If not, explain: a cheap prepaid SIM/eSIM, never their main
   number (ban risk, and the bot cannot hear its own account). They can continue the other steps meanwhile.
5. Optional: Tailscale for the dashboard, NotebookLM (study path), the Gemini Pro subscription route
   (`SSA_SUBSCRIPTION=1`, off by default; explain the trade-offs in `docs/COSTS.md` §5 before they turn it on).

Write down their answers in a short checklist and show it.

## Step 2: prerequisites they create themselves

- **Gemini API key:** <https://aistudio.google.com/apikey>. Billing on, and a budget alert in Google Cloud Billing
  (Billing → Budgets). Gemini is the only LLM: never suggest another provider.
- **Server** (if chosen): walk `docs/SERVER_SETUP.md` section by section. For Oracle stress the two things people
  miss: pick the home region carefully, and **upgrade to Pay-As-You-Go** (stops idle reclamation, stays free) with a
  **$1 budget alert**.
- **Google Calendar:** `SETUP.md` §A4 (OAuth desktop client; consent screen in production, else the token dies in 7
  days).

## Step 3: install (on the machine that will run it)

```bash
python3.12 -m venv venv && venv/bin/pip install -r requirements.lock.txt   # Windows: venv\Scripts\pip
venv/bin/python scripts/setup_check.py --init   # add --student for path 2; also creates logs/ and data/wa_*
venv/bin/python scripts/install_git_hooks.py    # leak scan before every push
```

From here on run every script with `venv/bin/python` (Windows: `venv\Scripts\python`): the system `python` does not have
the packages.

Then ask the user to open `.env` in their editor and fill in, themselves: `GEMINI_API_KEY`, `WA_OWNER` (their own
number, digits only, e.g. 9725XXXXXXXX), `WA_OWNER_NAME`, `WA_TRANSPORT` (`bridge` or `green_api`), and for the bridge
`WA_BOT_NUMBER`. Recommend `SSA_BRAIN=1`. On a server: `chmod 600 .env`. Run `venv/bin/python scripts/setup_check.py` again.

## Step 4: WhatsApp

Follow `docs/WHATSAPP_SETUP.md` §2a (bridge) or §2b (Green API) for the connector they chose. For the bridge, they
fill in `config/wa_bridge.env` first (`WA_BOT_NUMBER`, and `WA_ALLOWED` = their own number, or it ignores them); the
pairing code appears in `data/wa_bridge/pair_code.txt`: tell them to open that file themselves and type the code on
the bot's phone. For Green API, they create `config/wa_greenapi.env` themselves (you may create an empty template with
only the key names and `chmod 600` it). Install the systemd units from `deploy/systemd/`, adjusting paths if their
user is not `ubuntu`.

## Step 5: scheduling and extras

`crontab deploy/crontab.assistant.txt` (path 1), or the full `deploy/crontab.txt` (path 2). For path 2 continue with
`SETUP.md` part B. Optional: dashboard (`DASHBOARD_PASSWORD`, reach it via Tailscale Serve or an SSH tunnel, never
Funnel), the deploy gate (`deploy/hooks/README.md`), encrypted backups (`docs/DISASTER_RECOVERY.md`).

## Step 6: verify

```bash
PYTHONIOENCODING=utf-8 venv/bin/python -m tests.test_assistant_only
venv/bin/python scripts/setup_check.py               # ends with "✅ ready"
```

Then ask them to send "היי" ("hi") to the bot from their own phone, then "מה מחכה לי" ("what is waiting for me").
Only when the reply arrives say it works. If nothing comes: `cat data/wa_bridge/status.json`, the connector's
`journalctl`, `logs/wa_worker.log` (read them for errors, do not paste secrets), and `docs/FAQ.md`.

## Finish

Summarize what is set up, what is optional and still open, the expected monthly cost (`docs/COSTS.md`), and where
to look when something breaks (`docs/RUNBOOK.md`). If they will push their copy to GitHub: keep it **private**, run
`python scripts/release_scan.py` first (must print `0 finding(s)`).
