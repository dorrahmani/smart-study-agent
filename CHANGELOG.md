# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project uses [Semantic Versioning](https://semver.org/).

## [1.0.4] - 2026-12-29

### Added
- **Groups over Green API**, by the bridge's rules: off until `SSA_GROUPS=1` and your "תפעיל כאן" in the group, then only
  your own message that tags the bot. Replies to a message, an image or a document work too. Green API lists no mentions,
  so the tag is read from the text and compared with the bot's own number and LID. Tested offline only, not against a
  live instance. See [WHATSAPP_SETUP.md](docs/WHATSAPP_SETUP.md#groups).

### Security
- Green API: when the network failed, the error in the log and in the send receipt held the request's address, and with it
  the instance token. Now only the kind of error is written. If you ran the Green API connector before this version, issue
  a new instance token in their console.

### Fixed
The from-scratch install was practiced in a clean Ubuntu, and what broke is fixed. RUNBOOK §3 says exactly what was tested.

- Green API: a forwarded image, voice note or document marked only with `isForwarded` is now treated as forwarded.
- The nightly self-review dropped old entries by today's date even when it reviewed another day, so two of its tests began
  to fail 30 days after the date they use.
- `requirements.txt` had no `google-genai` (the only LLM library) and no `streamlit`, and its `openai` pin crashed with the
  current `httpx`. It now follows the versions in `requirements.lock.txt`.
- The services did not start on a new server: `setup_check.py --init` now creates `logs/` and `data/wa_*`, and
  `setup_check.py` checks `config/wa_bridge.env` (without `WA_ALLOWED` there, the bridge ignores its owner).
- `setup_check.py` says so when it runs outside the project's venv, instead of asking to install packages again.
- `backup_to_drive.sh` never read `BACKUP_GPG_RECIPIENT` from `.env`, so the encrypted backup failed from cron. It also
  backs up `config/wa_greenapi.env` now.
- `backup_restore_test.py` no longer fails on an install without studies or a vault, or with a key that encrypts to a subkey.
- `scripts/dr/from_pc.sh` works in a clone whose branch is `main`.
- Docs: the venv is activated before `python`, the folder is `smart_study_agent` everywhere, `libmagic1` for the bridge, and
  RUNBOOK §3 installs the deploy gate after the venv it needs (before, the first push was always rejected).

## [1.0.3] - 2026-12-28

### Added
- **[The simple guide](docs/SIMPLE_GUIDE.md)** (also [in Hebrew](docs/SIMPLE_GUIDE.he.md)): the WhatsApp assistant with
  the built-in bridge or Green API, the study system and the study website, in plain words.
- `scripts/serve_site.py`: opens the study website on your own computer only. `--demo` shows a sample course without a key.

### Fixed
- `SSA_COURSE_SITE_URL` is now used by the site, the dashboard and the bot's "site" link (it was a placeholder address).
- `SSA_SEMESTER_START` sets the first day of your semester, and a course you add in `config/courses.yaml` shows its name
  without a code change.
- The website's greeting no longer ends with a placeholder name.

## [1.0.2] - 2026-12-28

**Upgrade if you use the linked-device bridge.** WhatsApp now refuses the old library with "Client outdated (405)", so an
install with neonize 0.5.2 cannot connect. After `git pull`:
`venv_wa/bin/pip install -r deploy/dr/requirements.wa.txt`, then restart `smart-study-wa-bridge`. The pairing is kept.

### Security
- **Libraries with known vulnerabilities:** pillow 13, pypdf 7.4.2, certifi, soupsieve 4.1, urllib3, filelock, requests,
  python-dotenv, markdown and tqdm. The recovery files in `deploy/dr/` now pin the same versions that run.
- **Per-person limits** (`utils/sender_quota.py`): anyone who is not the owner has a cap on messages and paid model calls,
  per day and per 10 minutes, and all of them together have a dollar cap. Long texts are cut; big media is not read.
- **Who wrote it is checked again in the worker:** a spool file cannot claim to be the owner, in a group or over the Meta
  webhook; a forwarded "1" or "yes" no longer answers an open question.
- **Bridge:** files are downloaded only for the owner and the partner; the pairing secret allows 5 guesses per chat and is
  compared in constant time; the forward flag of a document with a caption is read.
- A contact's messages are passed on only within 30 days of the last task with them.

### Fixed
- neonize 0.13.0, installed from a pinned file (the setup guides said `pip install neonize`).
- A message to a phone number whose chat lives on a WhatsApp LID goes to the LID; before, it could report success and
  never be seen.
- The bridge watch names an outdated library and how to fix it, no longer says "back" only because the error left the
  log, and repeats a night alert once in the morning.
- The deploy gate prints the failing tests first.

## [1.0.1] - 2026-12-02

### Added
- **Claude-first onboarding:** the README starts with "open this repo in Claude Code and say *I want to set this
  up*", plus a prerequisites table. `.claude/commands/setup.md` (`/setup`) is the guided setup Claude runs with you:
  it asks your choices, does the steps with you and never handles your secrets.
- **`docs/SERVER_SETUP.md`:** Oracle Cloud Always Free step by step (home region, the A1 shape, why Pay-As-You-Go
  avoids idle reclamation while staying free, a $1 budget alert), any Ubuntu 22.04+ VPS, optional Tailscale.
- **`docs/WHATSAPP_SETUP.md`:** getting a dedicated number, the two connectors compared (cost, ban risk, setup) and
  how to add another one.
- **Pluggable WhatsApp providers** (`whatsapp/providers/`): one interface (send text / files / buttons, receive) and
  the shared outbox/spool contract. The linked-device bridge is now one provider; **Green API** is a new one
  (`WA_TRANSPORT=green_api`, polling `receiveNotification`, `sendMessage`, `sendFileByUpload`; credentials in
  `config/wa_greenapi.env`; sandboxed systemd unit `smart-study-wa-greenapi.service`). Tests with mocked HTTP.
- **Narrated demo:** the main video has a Hebrew voice-over (edge-tts, he-IL-HilaNeural) and the English version an
  English one; the narration lines live in `docs/demo/narration.*.json`, and `render.py` fits scene timing to them.
  The GIFs stay silent.

### Changed
- `scripts/setup_check.py` checks the chosen connector (`WA_BOT_NUMBER` only for the bridge).

## [1.0.0] - 2026-11-30

The first public release: a self-hosted personal assistant in WhatsApp, with Smart Study as its first life domain.

### Added
- **The secretary core:** Google Calendar from plain Hebrew, reminders that escalate, tasks, approvals and undo,
  "what did I miss" catch-up, load radar, trip plans, kept files, web questions answered in Python first.
- **Smart Study layer** (`SSA_STUDY=1`): Moodle obligations and the deadline ladder, grades and feedback, exam
  statistics, lecture summaries (captions → local transcription → paid API last), NotebookLM per course, only your
  group's mail and Moodle messages, campus walks.
- **Local search** (`agent/local_search.py`): one free SQLite FTS5 index over chats, files, notes, mail digests,
  transcripts and Moodle, with citations and owner-only privacy scopes; "where did I see…" is answered without a model.
- **Claim guard** (`agent/claim_guard.py`): a reply that claims an action with nothing done becomes one ✅ card or an
  honest "not done yet".
- **Quiet study** (`agent/quiet_study.py`): while away, or after "no study until Sunday", nothing about studies is
  sent; own reminders, exams and urgent deadlines still go.
- **Nightly self-review** (`agent/self_review.py`): 14 deterministic checks over the day's logs turn misses into
  backlog entries and replay cases, with a double-gated, off-by-default auto-fix.
- **Live Gemini smoke + automatic rollback** in the deploy hook (`scripts/live_smoke.py`), and an offline Gemini
  tool-schema validator in the safety suite.
- **Disaster recovery:** one-command rebuild (`scripts/dr/`), encrypted state and code bundles in the nightly backup,
  a nightly drift check (`utils/infra_drift.py`), docs in `docs/DISASTER_RECOVERY.md`.
- **Mail boundary check** in `scripts/security_check.py`: only the university mailbox may be read.
- An animated demo (`docs/demo/`, all Hebrew, rendered to `docs/assets/demo.mp4` / `demo.gif`; an English-caption version in `demo.en.*`), `docs/METHODOLOGY.md`, CI on
  every push and pull request, issue and PR templates, Dependabot, MIT license.

### Changed
- Gemini is the only LLM. The OpenAI chat and embedding paths were removed (OpenAI remains only as the optional
  audio-transcription fallback), the Anthropic billing view was retired, and the local Ollama fallback is opt-in
  (`SSA_LOCAL_LLM=1`). A safety test enforces this.
- Dependencies: pillow 13, oauthlib 4, soupsieve 4, filelock 4, GitPython 3.2, streamlit 1.66; the unused
  openai-whisper / torch / CUDA stack was dropped from the lock file.

### Fixed
- A conversation eval depended on the wall clock (the catch-up digest case); it now holds items relative to now.

[1.0.4]: ../../releases/tag/v1.0.4
[1.0.2]: ../../releases/tag/v1.0.2
[1.0.1]: ../../releases/tag/v1.0.1
[1.0.0]: ../../releases/tag/v1.0.0
