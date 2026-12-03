# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project uses [Semantic Versioning](https://semver.org/).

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

[1.0.1]: ../../releases/tag/v1.0.1
[1.0.0]: ../../releases/tag/v1.0.0
