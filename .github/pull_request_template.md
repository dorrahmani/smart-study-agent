## What and why

<!-- One or two sentences. Link the issue if there is one. -->

## Checklist

- [ ] `python -m pytest tests/ -q` passes
- [ ] `PYTHONIOENCODING=utf-8 python -m tests.test_safety_critical` passes (the deploy gate)
- [ ] `PYTHONIOENCODING=utf-8 python -m tests.conversation_evals` passes
- [ ] `python scripts/release_scan.py` reports 0 findings (no keys, tokens, phone numbers, e-mails or personal data)
- [ ] A behaviour change comes with a test that fails before it and passes after it
- [ ] Any new LLM call goes through Gemini (`google-genai`) and the budget lock; nothing outward happens without a ✅ button
- [ ] Demo / test data is invented
