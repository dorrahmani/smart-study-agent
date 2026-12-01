#!/bin/bash
# Headless coding agent for the optional "קלוד: <task>" developer jobs (agent/claude_job.py). Developer tooling only:
# it never answers the owner's messages (the bot's own LLM is Gemini only). Token = the owner's own Claude
# subscription (setup-token), never an API key. Runs as the isolated `claudeagent` user.
set -a; . ~/.claude_token.env; set +a
unset ANTHROPIC_API_KEY
cd ~/ws
exec ~/.local/bin/claude "$@"
