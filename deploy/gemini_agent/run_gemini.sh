#!/bin/bash
# Gemini CLI for the bot's background jobs, on the owner's own Google AI Pro subscription — run as the isolated
# `geminiagent` user (no sudo, can't read /home/ubuntu, .env or keys; no localhost / tailnet — claudeagent-firewall.sh).
# The prompt comes on stdin; read-only "plan" mode in an empty folder: the model can't run commands or write files.
#   run_gemini.sh <model>        → the JSON of `gemini -o json` on stdout
set -u
cd "$HOME/empty" || exit 1
unset GEMINI_API_KEY GOOGLE_API_KEY GOOGLE_GENAI_USE_VERTEXAI
exec timeout 300 /usr/local/bin/gemini -m "${1:-gemini-2.5-flash}" --approval-mode plan -o json -p ""
