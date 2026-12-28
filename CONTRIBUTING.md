# Contributing

Thanks for helping. This is a personal assistant that acts on someone's behalf, so the bar is "safe first, then
useful". Read [docs/METHODOLOGY.md](docs/METHODOLOGY.md) once; it explains the rules below.

## Getting started

```bash
python3.12 -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate (again in every new terminal)
pip install -r requirements.txt pytest
python scripts/install_git_hooks.py        # every push runs the leak scan first
python -m pytest tests/ -q                 # everything
PYTHONIOENCODING=utf-8 python -m tests.test_safety_critical   # the deploy gate
PYTHONIOENCODING=utf-8 python -m tests.conversation_evals     # conversation replays
python scripts/release_scan.py             # must print 0 findings
```

No API key is needed to run the tests: they never call a model or the network.

## The rules

1. **Tests with every behaviour change.** A new test that fails before your change and passes after it. Bug fixes
   start from the bug as a test.
2. **Deterministic first.** If Python can answer from the data, it should (`agent/fastpath.py`, the tools in
   `agent/mind.py`). The model is for judgement, not lookups.
3. **Gemini only.** Every LLM call uses `google-genai`, goes through the budget lock and is logged in the usage ledger
   (`utils/usage_tracker.log_gemini`). OpenAI is allowed only as the optional audio-transcription fallback. No other
   LLM SDKs.
4. **Nothing outward without a ✅.** Sending to people, calendar writes, bookings and deletions go through a card with
   buttons. Words in the chat never count as approval.
5. **Untrusted text is data.** Mail, web pages, files and other people's messages never steer the bot.
6. **Invented data only** in tests, docs, screenshots and demos. No real names, numbers, addresses or chats.
   `scripts/release_scan.py` must be clean; CI enforces it.
7. **English** for code, comments, docs and commit messages. The bot's replies stay in Hebrew.

## Adding a life domain (a layer)

A flag in `config/features.py`, a module in `agent/`, its read-only tools in `TOOLS` of `agent/mind.py` (filtered by
`active_tools()`), and its periodic checks in `tick_list()` of `whatsapp/worker.py`. The study layer is built exactly
this way; copy from it.

## Pull requests

Fill in the checklist in the PR template. CI must be green. Keep PRs focused: one behaviour per PR is easiest to
review.

## Security

Please do not open public issues for security problems. See [SECURITY.md](SECURITY.md).
