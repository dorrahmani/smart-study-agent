"""
whatsapp/providers — the pluggable WhatsApp connection ("provider").

The rest of the project never talks to WhatsApp directly. It talks to two folders:

  outbound : whatsapp/outbox.py writes one job file per message  → data/wa_outbox/<ts>_<id>.json
             a provider sends it and writes a receipt            → data/wa_outbox/sent/<same name>.json
  inbound  : a provider writes one file per allowed message      → data/wa_spool/<ts>_<id>.json
             whatsapp/worker.py turns it into an agent turn

A provider is a small process that holds the WhatsApp connection and does nothing else (no API keys, no agent):

  bridge     whatsapp/bridge.py               a linked device of the bot's own number (neonize/whatsmeow). Free,
                                              unofficial: the number can be banned.
  green_api  python -m whatsapp.providers.green_api
                                              Green API (green-api.com), a paid hosted service that links the bot's
                                              number for you and exposes an HTTP API. No session on your server.

Choose one with WA_TRANSPORT in .env (the worker and the outbox read it); the provider process is started on its own
(deploy/systemd/). How to add another one: docs/WHATSAPP_SETUP.md, "Adding a provider".

Everything in this package must import with the standard library only (requests is imported lazily): the bridge runs
sandboxed, seeing nothing but whatsapp/ and its own venv.
"""
from .base import RELAY_TRANSPORTS, Provider, deliver, drain_outbox, is_relay, transport

__all__ = ['RELAY_TRANSPORTS', 'Provider', 'deliver', 'drain_outbox', 'is_relay', 'transport']
