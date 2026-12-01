# deploy/dr/versions.sh — what the reference VM ran when this was captured (20/11/2026). Sourced by scripts/dr/rebuild.sh.
# No secrets here, ever (tests/test_safety_critical.py checks).
UBUNTU_EXPECTED=22.04
ARCH_EXPECTED=aarch64
PYTHON=python3.12
NODE_VERSION=22.23.3
OLLAMA_MODELS=""            # optional local fallback LLM, OFF by default (Gemini only); e.g. "qwen2.5:7b" with --with-ollama
ASR_MODEL_REPO=ivrit-ai/whisper-large-v3-turbo-ct2
ASR_MODEL_DIR=asr_models/ivrit-turbo-ct2
SWAP_GB=4
BACKUP_REMOTE_DEFAULT=gdrive:smart-study-agent-backup
BACKUP_GPG_FPR=""          # your backup key's fingerprint (gpg --list-keys); empty = skip the check
TS_HOSTNAME=smart-study
