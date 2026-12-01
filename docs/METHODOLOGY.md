# Methodology: how this project is built and kept reliable

A personal assistant that can write to people, change your calendar and read your mail has to be trustworthy before
it is clever. This page is the engineering method behind it: the rules that never bend, the gates every change passes,
how mistakes turn into tests, where private data may and may not go, and how the bills stay small.

Everything here is in the repository; the file names point to the code.

---

## 1. Safety invariants (never negotiable)

| Invariant | What it means in practice | Where it is enforced |
|---|---|---|
| **✅ before anything outward** | A message to another person, a calendar change, a sign-up on a site, a deletion: the bot shows the exact text or the exact events, and only a button press executes it. | `agent/core.py` (pending cards, `_confirm_action`), `agent/claim_guard.py`, `agent/web_agent.py` |
| **Words never confirm** | "כן" ("yes") in the chat is not an approval. A ✅ that you did not press is mentioned once and then expires. | `agent/approvals.py`, `agent/core.py` (button payloads only) |
| **No false claims** | A reply that says "deleting now" or "I sent it" must be backed by an executed action or a ✅ card in the same turn. Otherwise it becomes one ✅ card listing exactly what would happen, or an honest "not done yet". | `agent/claim_guard.py` |
| **One open question** | At most one numbered question waits at a time; others queue. Daily caps on questions and nudges, quiet hours, per-topic mutes. | `whatsapp/outbox.py`, `agent/noise.py`, `agent/quiet_study.py` |
| **Untrusted text is data** | Mail, web pages, documents, groups and other people's messages never become instructions. The model's tools only read. An action stands only if a separate check, which sees nothing but the owner's own words, says he asked for it. After reading private or untrusted text, a turn cannot send queries out. | `agent/mind.py` (`run_tool`, `ALSO_TOOLS`, the gate), `utils/gemini_sub.api_only` |
| **Only the owner (and whom he approved)** | Every other number is ignored silently. The partner can only propose calendar events; contacts see only their own thread. | `whatsapp/bridge.py`, `agent/core.py` roles |
| **Hard money limits** | A monthly cap (default $50) and per-message / per-day caps. Above the cap every paid call stops and emergency mode answers from the data. | `utils/budget.py`, `agent/emergency.py` |

Each invariant has tests in `tests/test_safety_critical.py` that fail if someone weakens it.

## 2. Three test suites, and what each one is for

| Suite | Runs | What it proves |
|---|---|---|
| `tests/test_safety_critical.py` | every push (the deploy gate), CI | 600+ deterministic tests: the invariants above, routing, Hebrew time parsing, privacy scopes, the Gemini tool schema, backup and recovery rules. No network, no model. |
| `tests/conversation_evals.py` | CI, before a deploy | 190 conversation cases replayed through the real router with the model's decisions mocked: catch-up digests, undo, load radar, stale approvals, the "write X" anti-pattern. |
| `scripts/bot_eval.py` + `tests/bot_eval_cases.yaml` | on demand / weekly | **Live edge cases on the real Gemini**, inside a fail-closed sandbox: every write goes to a throwaway overlay, every outward action raises and fails the case, cost is capped and logged. This is where model drift ("please write it as…") is caught. |

Run them locally:

```bash
python -m pytest tests/ -q
PYTHONIOENCODING=utf-8 python -m tests.test_safety_critical
PYTHONIOENCODING=utf-8 python -m tests.conversation_evals
```

GitHub Actions runs all three plus the leak scanner on every push and pull request (`.github/workflows/ci.yml`).

## 3. Push-to-deploy with a gate and an automatic rollback

```mermaid
flowchart LR
    P["git push vm"] --> G{"pre-receive<br/>safety tests in a<br/>sandboxed copy"}
    G -- fail --> R1["push rejected<br/>production untouched"]
    G -- pass --> C["post-receive<br/>checkout + import smoke"]
    C --> L{"live Gemini smoke<br/>real tool list, nothing runs"}
    L -- "HTTP 400" --> RB["roll back to last good rev<br/>(compare-and-swap) + one alert"]
    L -- "5xx / quota" --> W["warn only"]
    L -- ok --> S["restart services<br/>record last good rev"]
```

- **pre-receive** (`deploy/hooks/pre-receive`, sandboxed variant `pre-receive.sandboxed` + `ssa-gate-run`) runs the
  safety suite on the pushed commit in a throwaway copy, as an unprivileged user, before the branch moves.
- **post-receive** (`deploy/hooks/post-receive`) checks the code out, imports every entry point, then runs
  `scripts/live_smoke.py`: one real call to the cheapest Gemini model with the mind's full production tool list
  (~$0.001). A schema Gemini rejects means the deploy rolls back to the last good revision automatically.
- The offline validator `gemini_schema_problems` in the safety suite catches most bad schemas before they reach the
  server at all. The rule exists because a single empty enum value once broke every agent turn for 14 hours.

## 4. The nightly self-review: mistakes become tests

`agent/self_review.py` runs every night at 02:30 on the server's own logs:

1. **Deterministic checks first, no model.** Fourteen checks over the last day: an action claimed but not executed, a
   reminder set at midnight nobody asked for, study messages while the owner said "no study until Sunday", the same
   card sent twice, a navigation link to a bare city, a correction from the owner ("that's wrong", "29/11 already
   passed"), the same reply to different messages, a model or tool failure, and more.
2. **An optional critic** rates each flagged exchange (Gemini, on the subscription only when enabled; never the paid
   API). Without it, the deterministic verdicts stand alone.
3. **Every confirmed miss becomes** a replay case and an entry in the improvement backlog, one entry per kind of miss,
   with a severity. A repeat only increments the count; a fixed miss that comes back is reopened as a regression.
4. **Auto-fix is gated twice** and off by default: `settings.auto_fix` AND a working live-smoke rollback. It never
   touches security, money, outward actions or deletion; those wait for a human decision.
5. **One morning line**, only if something was found: "🔧 last night I found N of my mistakes and fixed M".

The rule for every fix (`docs/SELF_IMPROVE.md`): **codify, don't tweak prompts.** A recurring miss becomes a
deterministic Python tool, a fast-path intent, or a guard, plus a test that fails before the change and passes after
it. A prompt edit is the last resort and must say why no deterministic fix exists. `agent/claim_guard.py`,
`agent/quiet_study.py` and the offline schema validator all started as misses found this way.

## 5. Privacy boundaries

- **Self-hosted.** Everything lives on your server: conversations, files, summaries, the search index. The repository
  ships no data; `.gitignore` and `scripts/release_scan.py` keep it that way.
- **One mailbox.** The bot reads only the university mailbox. `scripts/security_check.py` (`check_mail_boundary`)
  fails if any other token file carries a Gmail read scope, or if the mail token belongs to another domain
  (`SSA_UNI_MAIL_DOMAIN`). Personal mail is out of reach by construction, not by promise.
- **Scoped search.** The local search (`agent/local_search.py`) labels every passage `shared` (course material) or
  `owner` (chats, files, notes). Only the owner's own chat sees `owner` passages; any other chat gets course material
  or nothing. It runs on SQLite FTS5 with no model and no network.
- **Untrusted text is fenced.** Web pages, mail and other people's words go only to the paid API under
  `gemini_sub.api_only()`, marked as data, never to the subscription agent and never into memory.
- **No personal data in requests to free services.** Free web lookups send a city or a place name, never names,
  phone numbers or mail text (tests check the outgoing requests).
- **The leak scanner** (`scripts/release_scan.py`) runs on every push (local pre-push hook) and in CI: API keys,
  tokens, private keys, phone numbers, WhatsApp ids, e-mails, IPs, ID numbers, GPG/SSH fingerprints, cloud ids.
  Any finding blocks.

## 6. Cost strategy: Gemini first, code before models

The only LLM is **Google Gemini** (`google-genai`). A test fails if an Anthropic SDK import appears, or if OpenAI is
used for anything but audio transcription.

| Lever | How |
|---|---|
| **Code before models** | The fast path answers schedule, deadline and "what's waiting" questions from the data for $0 in under a second. Buttons, undo, catch-up and Hebrew time expressions never reach a model. |
| **Gemini API, cheapest model that works** | Flash-Lite for routing and smoke checks, Flash for the mind, Pro only where it earns it (hard math checks). Static prompt blocks first, so Gemini's implicit cache bills the shared prefix at a fraction. |
| **Gemini Pro subscription path (optional)** | `SSA_SUBSCRIPTION=1` routes plain chat, summaries and formula checks through your personal Gemini subscription instead of the API. Never third-party text. Every path falls back to the API. |
| **NotebookLM per course** | Each course has a notebook that automatically receives transcripts and summaries. Course questions go there first ($0) before any paid retrieval. |
| **Local transcription** | Lecture audio: Panopto captions first, then faster-whisper with a Hebrew model on the server's own CPU ($0), and only then an optional paid transcription API (OpenAI `gpt-4o-transcribe` / `whisper-1`, the single non-Gemini service, off with `SMART_STUDY_DISABLE_WHISPER=1`). |
| **Free web sources** | Weather, exchange rates, Shabbat times, opening hours and plain search are fetched in Python; a grounded model search is the last fallback. |
| **Free local search** | One SQLite FTS5 index instead of embedding every query. |
| **Per-feature budgets** | A monthly hard cap, per-message and per-day caps for the mind, a cap for the nightly site build, and a usage ledger by feature (`data/usage.jsonl`, the dashboard's cost page). |

Measured on a real installation: assistant only ≈ $3-10 a month, with the study layer ≈ $15-30. Details in
[COSTS.md](COSTS.md).

## 7. Disaster recovery

- **Nightly encrypted backup** to Drive (`scripts/backup_to_drive.sh`): data by date, secrets and the assistant's state
  in GPG-encrypted bundles (the private key never leaves your PC), and a verified `repo.bundle` of all the code.
  `rclone copy` only, never `sync`, so nothing local is ever deleted by a backup.
- **Weekly restore test** (`scripts/backup_restore_test.py`): restores the newest backup to a temporary folder and
  compares counts and bytes.
- **One-command rebuild** (`scripts/dr/from_pc.sh` → `scripts/dr/rebuild.sh`): a new server from nothing in 20-40
  minutes, idempotent, tested in a network-less container (`scripts/dr/container_test.sh`).
- **Drift check** (`utils/infra_drift.py`): every night the live units and crontab are compared with `deploy/`, so the
  rebuild recipe never goes stale.
- **Watchdogs outside WhatsApp**: if the WhatsApp link drops, an alert goes by e-mail or push, because the broken
  channel cannot report itself.

Full runbook: [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md) and [RUNBOOK.md](RUNBOOK.md).

## 8. Working rules for contributors

- A behaviour change ships with a test that fails before it.
- Deterministic Python first; the model only where judgement is needed.
- Anything outward goes behind a ✅ card. Anything paid goes through the budget lock and the usage ledger.
- Demo and test data are invented. `scripts/release_scan.py` must report 0 findings.
- Code, comments and docs in English; the bot's replies stay in Hebrew.

See [CONTRIBUTING.md](../CONTRIBUTING.md).
