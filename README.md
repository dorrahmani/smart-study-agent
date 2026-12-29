# 📲 Your personal assistant, in WhatsApp

**A self-hosted assistant that lives in WhatsApp: your calendar, reminders that chase you, tasks and studies, on your
own number and your own server. Nothing goes out without your ✅.**

*העוזר האישי שלך בוואטסאפ — יומן, תזכורות שרודפות אחריך, משימות ולימודים. רץ על השרת שלך, ושום דבר לא יוצא בלי ✅ שלך.* · [עברית](README.he.md)

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)
![LLM: Gemini only](https://img.shields.io/badge/LLM-Gemini%20only-4285F4)
![Self-hosted](https://img.shields.io/badge/self--hosted-your%20server-2ea44f)
![Every outward action behind ✅](https://img.shields.io/badge/outward%20actions-behind%20%E2%9C%85-orange)

<a id="demo"></a>

![An animated demo in Hebrew: six short chats with the assistant](docs/assets/demo.gif)

*Demo with invented data, under a minute, in Hebrew (the bot speaks Hebrew). **[Watch the MP4 with a Hebrew
voice-over](docs/assets/demo.mp4)** · [English version with English narration](docs/assets/demo.en.mp4)
([GIF](docs/assets/demo.en.gif)) · re-render either from [docs/demo/](docs/demo/).*

> **New here? Read [the simple guide](docs/SIMPLE_GUIDE.md)**: the WhatsApp assistant (built-in bridge **or Green API**),
> the study system and the **study website**, in plain words. To see the website on your computer with a sample course,
> no key needed: `python scripts/serve_site.py --demo`

## 🚀 Start here: set it up with Claude

This repo is made for people who use **[Claude Code](https://claude.com/claude-code)**. Clone it, open the folder in
Claude Code and say:

> **I want to set this up**

(or type `/setup`). Claude walks you through it step by step: it asks your choices (server, WhatsApp connector,
assistant only or with studies), runs the commands with you, checks each step with `scripts/setup_check.py`, and
never asks you to paste a key or password into the chat: you put those in `.env` yourself. The guide it follows is
[.claude/commands/setup.md](.claude/commands/setup.md), and the rules it keeps are in [CLAUDE.md](CLAUDE.md).

### Prerequisites

| You need | Why | Cost | Guide |
|---|---|---|---|
| **Claude Code** | runs the guided setup with you | your Claude plan | [claude.com/claude-code](https://claude.com/claude-code) |
| **A Google account + a [Gemini API key](https://aistudio.google.com/apikey)** | Gemini is the only LLM the assistant uses | ~$3-10/month for the assistant, hard caps built in | [COSTS](docs/COSTS.md) · optional [Gemini Pro subscription path](docs/COSTS.md#5-the-subscription-option-optional-off-by-default) |
| **A server that is always on** | the bot must stay online | $0 on Oracle Cloud Always Free (ARM), or any Ubuntu 22.04+ VPS | [docs/SERVER_SETUP.md](docs/SERVER_SETUP.md) |
| **A dedicated WhatsApp number for the bot** | the bot is its own WhatsApp account; you write to it from your own number | a cheap prepaid SIM (or eSIM) | [docs/WHATSAPP_SETUP.md](docs/WHATSAPP_SETUP.md) |
| **A WhatsApp connector**: the built-in linked-device bridge, or Green API | how the server talks to that number | bridge $0 · Green API: a paid plan | [docs/WHATSAPP_SETUP.md](docs/WHATSAPP_SETUP.md#which-connector) |
| **Google Calendar** | events, reminders, deadlines | $0 | [SETUP.md §A4](SETUP.md#a4-google-calendar) |
| Tailscale *(optional)* | reach the dashboard privately, no open ports | $0 personal plan | [SERVER_SETUP §6](docs/SERVER_SETUP.md#6-optional-tailscale) |
| NotebookLM *(optional, study layer)* | a notebook per course for study questions | $0 | [SETUP.md §B4](SETUP.md#b4-notebooklm) |

Use a **separate number** for the bot, never your main one: both connectors are unofficial ways to use WhatsApp, so the
number can be banned, and the bot does not hear messages from its own account anyway.

## Why

Assistants that live in a separate app get forgotten; reminders you can swipe away get ignored; and an AI that can
message people or change your calendar on its own is a liability. This one:

- **Lives where you already are.** You write to it in WhatsApp in plain Hebrew; it answers in seconds.
- **Chases what matters.** Deadlines from Moodle and email land in your calendar, and reminders escalate until you
  submit. Trips, busy weeks and things you said "remind me" about are planned ahead.
- **Never acts behind your back.** Every message to another person, calendar change or sign-up shows you the exact
  text first; only the ✅ button executes it. Words in the chat never count as approval.
- **Is yours.** It runs on your own (free-tier) server. Your chats, files and notes never leave it, and the only LLM
  is Google Gemini, with hard monthly cost caps.

**Who it is for:** anyone comfortable running a small Python service on a Linux server who wants a personal secretary
in WhatsApp. Students get the most: the Smart Study layer (built and used over a real semester at Tel Aviv
University) tracks every assignment, quiz, grade and lecture recording.

## Manual quick start

Prefer to do it yourself? Path **A**, the assistant only, takes about an hour once you have the prerequisites above.

```bash
git clone <your fork or this repo URL> smart_study_agent && cd smart_study_agent
python3.12 -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate (again in every new terminal)
pip install -r requirements.txt
python scripts/setup_check.py --init       # creates .env from the template (assistant only: SSA_STUDY=0)
#  → fill in .env (GEMINI_API_KEY, WA_OWNER, WA_BOT_NUMBER), then:
python scripts/setup_check.py              # tells you exactly what is still missing on your path
PYTHONIOENCODING=utf-8 python -m tests.test_assistant_only   # the assistant-only checks, offline
```

Then follow [SETUP.md](SETUP.md) (WhatsApp connector, Google Calendar, the server, the deploy gate).

**Gemini is the default and only LLM.** Optional ways to spend less on it: a personal
[Gemini Pro subscription path](docs/COSTS.md#5-the-subscription-option-optional-off-by-default) (`SSA_SUBSCRIPTION=1`),
a [NotebookLM](https://notebooklm.google.com) notebook per course for study questions, and local transcription on
the server's CPU. The only non-Gemini service is an optional paid audio-transcription fallback (OpenAI), off with
`SMART_STUDY_DISABLE_WHISPER=1`.

> **Docs:** [SETUP](SETUP.md) · [Server](docs/SERVER_SETUP.md) · [WhatsApp](docs/WHATSAPP_SETUP.md) · [Features](docs/FEATURES.md) · [Architecture](docs/ARCHITECTURE.md) ·
> [**Methodology**](docs/METHODOLOGY.md) · [Costs](docs/COSTS.md) · [FAQ](docs/FAQ.md) · [Runbook](docs/RUNBOOK.md) ·
> [Disaster recovery](docs/DISASTER_RECOVERY.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) ·
> [Changelog](CHANGELOG.md)

## A day with it

An invented example, but this is what it looks like. The assistant talks Hebrew; the chat is shown as it appears, with English glosses in parentheses.

```text
07:45  🤖  ☀️ בוקר טוב! היום: 10:00 רופא שיניים, 18:30 אימון.
           📌 פתוח: להחזיר ספרים לספרייה (עד מחר).
           📝 מטלה 4 בהסתברות, הגשה ביום חמישי. עוד לא הוגשה.
           (Good morning! Today: 10:00 dentist, 18:30 workout. Open: return library
            books by tomorrow. Probability assignment 4 is due Thursday, not submitted.)

09:12  me  תוסיף ליומן חמישי ב-20 ארוחה אצל ההורים, ותזכיר לי ביום רביעי לקנות פרחים
           (Add to the calendar Thursday at 20:00 dinner at my parents', and remind me
            on Wednesday to buy flowers)
09:12  🤖  📅 חמישי 20:00–22:00 · ארוחה אצל ההורים
           ⏰ רביעי 18:00 · לקנות פרחים
           [✅ Add]  [✏️ Change]

11:30  me  [contact card: Example Hotel]  תיצור איתם קשר ותבטל את ההזמנה מחר
           (Contact them and cancel the booking for tomorrow)
11:30  🤖  מה מספר ההזמנה? בלי זה לא אוכל לבטל.
           (What is the booking number? I can't cancel without it.)
11:31  me  AB-77
11:31  🤖  זה מה שיישלח למלון לדוגמה:
           "שלום, כאן העוזר האישי של ישראל. נבקש לבטל את הזמנה AB-77 לתאריך מחר. תודה!"
           (This is what will be sent to Example Hotel: "Hello, this is Israel's personal
            assistant. Please cancel booking AB-77 for tomorrow's date. Thanks!")
           [✅ Send]  [✏️ Edit]  [❌ No]

14:05  🤖  🔔 תזכורת (🚨 חשוב): להתקשר לביטוח עד 15:00
           (Reminder (important): call the insurance company by 15:00)
14:20  🤖  🔔 שוב, כי סימנת שזה חשוב.  [✅ Seen]  [⏰ In an hour]
           (Again, because you marked it as important.)

16:40  🤖  📬 מהאוניברסיטה: התרגול שלך ביום שלישי עובר לחדר 305.
           (2 הודעות על קבוצות אחרות סיננתי.)
           (From the university: your Tuesday tutorial moves to room 305.
            I filtered out 2 messages about other groups.)

21:10  me  מה מחכה לי?   (What is waiting for me?)
21:10  🤖  ⏳ 1. מטלה 4 בהסתברות (חמישי)  2. להחזיר ספרים (מחר)
           3. המלון ענה? עוד אין תשובה, אבדוק שוב מחר ב-09:00.
           (1. Probability assignment 4 (Thursday) 2. Return books (tomorrow)
            3. Did the hotel answer? Not yet, I will check again tomorrow at 09:00.)
```

## What it does for you: three layers

### 1. The core: the secretary (always on)

| | |
|---|---|
| 📅 **Google Calendar** | "Add to the calendar...", "move the meeting to tomorrow", several events in one message. A calendar clash is shown before you approve |
| ⚡ **Instant answers, no model** | "What is my schedule tomorrow?", "what is waiting for me?", "when is the next deadline?" are answered from the data in under a second, for $0 |
| ⏰ **Reminders that do not give up** | "Remind me tomorrow morning..." is understood in code (Israel time). What you marked important and did not answer gets another message, then a calendar alert |
| ⏳ **Tasks, approvals, undo** | Everything that is open in one place. "I cancelled the hotel" closes the item. A ✅ you did not press is mentioned once. "Undo what you did" reverses the bot's last action |
| 🤝 **Messages, coordination and bookings** | "Tell mom that...", a contact card and then "contact them", signing up on a site in a real browser up to just before payment. All after ✅ |
| 📎 **Keeps your files** | A PDF, photo or link is saved with a summary and identifiers, so "what is the hotel booking number?" works weeks later |
| 🧳 **Thinks ahead** | A trip or a busy period in your calendar or a booking, and you get one plan: what to finish and by when, and what you will miss |
| 🌐 **Web questions, cheaply** | Weather, exchange rates, Shabbat times, news and opening hours in Python code, for $0. A general question: search and read, and one small model call with sources |
| 🔕 **Quiet when needed** | One open question at a time, quiet hours, a daily cap. "Stop sending me X" mutes it. When you were unavailable, everything waits for a single "what did I miss". It learns when you answer |
| 🛟 **Does not fall over** | Gemini is down or the budget is spent: emergency mode answers from the data. A nightly consistency check, an alert outside WhatsApp when the link drops, a weekly backup-restore test and a health page |
| 🛠️ **Improves itself** | 👍/👎 on answers and a weekly summary. A recurring task becomes a Python tool. Every fix passes all the tests and waits for your ✅ |

### 2. Study: Smart Study (`SSA_STUDY=1`)

Built and tested over a real semester at Tel Aviv University, which remains the example. Another university is configured in the `config/` files.

| | |
|---|---|
| ✅ **All obligations** | Every assignment and quiz from Moodle, per course: open, submitted, exams. An assignment mentioned in an email or a Moodle message is tracked within 15 minutes |
| 🪜 **Deadline ladder** | 7 days, 3, a day before, in the morning, 6 hours and 2 hours before, until you submit. If you want, every deadline is also in your calendar, updated automatically |
| 📊 **Grades and feedback** | The grade and the grader's comments in one message. A weakness profile only on request: "what should I focus on?" |
| 🎯 **Exam statistics** | The percentage of questions per topic and what recurs every year, from past exams, without a model |
| 🎥 **Lecture summaries** | The recordings of your group: captions first, then local transcription on the server ($0), and a paid service only as a last resort. A Hebrew summary including board reading, as a PDF by email and WhatsApp |
| 📓 **NotebookLM first** | A question about the material goes first to the course notebook, which automatically receives the transcripts and summaries |
| 📬 **Only your group** | Email and Moodle are filtered by your day, hour and teaching assistant. Room and time changes are included in every answer about the schedule |
| 🚶 **Campus walks** | Two back-to-back classes in distant buildings get one message a day |

### 3. Second brain: Obsidian (optional)

The assistant writes its own area in the vault: people, documents, what is open, this week, a daily journal and maps for each course and domain. The search (BM25 in Hebrew) runs over the notes you wrote yourself. Your notes are never overwritten or deleted (`rclone copy` only), and phone numbers, emails and identifiers are scrubbed from every note.

Every capability, how to turn it on and what it costs: [docs/FEATURES.md](docs/FEATURES.md). A message's route and the safety gates: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Built in layers

One secretary core, and life domains that you switch on with a flag. Each domain brings its own tools that the model may use, its periodic checks and its settings. A domain that is off is not loaded at all: the model does not see its tools, and the worker does not run its checks.

```mermaid
flowchart LR
    U["📱 You on WhatsApp<br/>(+ partner, contacts)"] <--> B["WhatsApp provider<br/>bridge or Green API · sandboxed · no keys"]
    B <--> W["Worker<br/>queue · ticks · catch-up · quiet hours"]
    W <--> C["Core<br/>buttons · fast path · emergency"]
    C <--> M["Mind (Gemini)<br/>read-only tools · caps"]
    M --> F["Fact check"] --> O["Outbox<br/>one open question"]
    C --- S["🎓 Smart Study<br/>SSA_STUDY=1"]
    C --- V["🧠 Obsidian<br/>second brain"]
    C -.- N["＋ your next layer<br/>config/features.py"]
```

**Adding a layer of your own:** a flag in `config/features.py`, a module in `agent/`, its tools in `TOOLS` of `agent/mind.py` (they are filtered by `active_tools()`), and its periodic checks in `tick_list()` of `whatsapp/worker.py`. The study layer is built exactly this way, so you can copy from it.

## What it costs

Assistant only: roughly $3-10 a month. With studies: roughly $15-30. The numbers were measured on a real installation. Details and ways to save: [docs/COSTS.md](docs/COSTS.md).

| What | Cost |
|---|---|
| A message to the mind (Gemini) | $0.005-0.015 (cap of $0.10 per message, $1 per day) |
| A fast-path schedule question, reminders, buttons, undo, "what did I miss" | $0 |
| A web question | $0 built-in · ~$0.0005 general · ~$0.04 only as a fallback |
| A question about the system itself | under $0.01 (the same question on the same commit: $0) |
| A lecture summary: captions or local transcription / a paid transcription service | ~$0.08 / ~$0.40-0.50 |
| Pre-class primer · nightly site build | ~$0.001 · up to $0.10 |
| Grades, exam statistics, vault, backup, consistency check, emergency mode | $0 |
| Oracle Cloud Always Free server | $0 |
| A personal Gemini subscription instead of part of the API | **off by default**, `SSA_SUBSCRIPTION=1`. Explained in COSTS |

A hard monthly cap (default $50, configurable per month in `config/budget_caps.json`). Above it every paid call stops.

## Setup: two paths

| | Path | What you need |
|---|---|---|
| **A** | **The assistant only** (about an hour) | A Gemini key, an extra WhatsApp number for the bot (SIM/eSIM) with a connector (bridge or Green API), that you write to from your own number, Google Calendar |
| **B** | **+ Smart Study** (optional, also later) | University login, `config/courses.yaml`, Moodle and Panopto, email, NotebookLM |

```bash
python3.12 -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate (again in every new terminal)
pip install -r requirements.txt
python scripts/setup_check.py --init       # .env from the template (SSA_STUDY=0)
python scripts/setup_check.py              # what is still missing on your path
python scripts/install_git_hooks.py        # every push runs the leak scan first
PYTHONIOENCODING=utf-8 python -m tests.test_assistant_only
```

Everything, step by step: [SETUP.md](SETUP.md). FAQ, the troubleshooting table and the variable dictionary: [docs/FAQ.md](docs/FAQ.md).

## How it stays reliable

Every push to the server runs **600+ safety tests** in a sandbox before the code goes live, then one real Gemini call
with the production tool list; a bad deploy rolls itself back. Every night the bot reviews its own day for misses
(claims without actions, reminders at midnight, messages after "quiet please") and turns each one into a test and a
backlog entry. The full method, including the privacy boundaries and the cost strategy, is in
[docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## ⚖️ Use responsibly

- The project is for **personal use** and is provided **as is, without any warranty**. Whatever you run, you run at your own risk.
- **WhatsApp:** both connectors (the bridge, a linked device through an unofficial library, and the Green API service) are unofficial ways to use WhatsApp. This may not comply with WhatsApp's terms of use, and the number may be banned. A separate number is therefore required.
- **University:** use only your own accounts, and check that it is permitted under your institution's rules. The tool is not meant to bypass access, to share course materials with people who have no access to them, or to do anything in your place in exams and assignments where help is not allowed.
- **The language model** can be wrong. Check before you trust a date, an amount or a submission.
- **Privacy:** all the data stays with you, on your server. Do not upload `.env`, the login files or `data/` to GitHub.

## Security model

- **Nothing goes out without ✅:** a message to another person, a calendar event, a sign-up on a site. Words in the chat do not count as approval, only the button does.
- **Prompt-injection defense:** text from an email, a site, a document or another person is data, not a command. The model's tools only read. An action counts only if a separate check, which sees only your own messages, confirms that you asked for it. After reading an email, queries cannot be sent out in the same turn.
- **Only you (and whoever you approved):** every other number is silently rejected. The WhatsApp bridge runs in a separate environment, with no access to the keys.
- **Signing up on sites:** it never types a password, credit card, ID number or SMS code, and never clicks "pay". It hands the CAPTCHA back to you.
- **Hard cost cap:** default $50 a month, above which everything stops and a message arrives. There is also a daily cap on conversations.
- **On the server:** key-only SSH, fail2ban, a nightly security check without an LLM that alerts on every new failure, and a deploy gate that runs 600+ safety tests before every update, then a live Gemini smoke with automatic rollback.
- **No secrets in the code:** everything is in `.env` and in token files listed in `.gitignore`. Before every push `scripts/release_scan.py` runs (a local hook plus GitHub Actions), and every finding blocks.

Details in [SECURITY.md](SECURITY.md).

## Layout

| Folder | What |
|---|---|
| `agent/` | The brain: understanding messages, calendar, reminders, tasks, "what is waiting for me", coordination, memory, the improvement loop |
| `whatsapp/` | The providers (`providers/`: linked-device bridge, Green API), the queue, the worker |
| `config/features.py` | Which layers are on |
| `integrations/` | Google Calendar, search. For studies: the university email, my.tau, the relevance filter |
| `collectors/` · `generators/` · `pipelines/` | Smart Study: Panopto, Moodle, summaries, NotebookLM, site |
| `deploy/` | systemd, crontab (`crontab.assistant.txt` for the assistant only), the deploy gate, hardening, git hooks |
| `tests/` | `test_safety_critical.py` (the gate), `conversation_evals.py`, `test_self_review.py`, `test_assistant_only.py` |
| `docs/FEATURES.md` · `docs/ARCHITECTURE.md` · `docs/COSTS.md` | Every capability and how to turn it on · a message's route and the safety gates · costs and how to save |
| `vault_sync/` | The second brain: the assistant's area in the vault, maps, search over your notes, privacy scrubbing |
| `docs/FAQ.md` | FAQ, the `setup_check` troubleshooting table, the `.env` variable dictionary, what the assistant can do |
| `docs/RUNBOOK.md` · `docs/DISASTER_RECOVERY.md` | Server operations: failures and how to fix them · rebuilding a lost server |
| `docs/METHODOLOGY.md` | How the project is built and kept reliable |
| `docs/demo/` | The demo video's source (HTML, `scenes.he.js` / `scenes.js`, the voice-over lines in `narration.he.json` / `narration.en.json`) and `render.py` |
| `.claude/commands/setup.md` | The guided setup Claude Code runs when you say "I want to set this up" |
