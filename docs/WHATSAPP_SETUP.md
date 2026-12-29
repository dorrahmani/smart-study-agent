# 📱 WhatsApp setup

The assistant is its own WhatsApp account. You talk to it from your normal number (`WA_OWNER`); it lives on a
**second, dedicated number**, connected to your server by a **connector** (a "provider", `WA_TRANSPORT` in `.env`).

## 1. Get a dedicated number

- Buy a **cheap prepaid SIM** (or an eSIM from your carrier) and register WhatsApp on it once, on any phone. Keep the
  SIM active (a top-up now and then) so the number is not recycled.
- **Never use your main number.** Both connectors below are unofficial ways to use WhatsApp, so the number can be
  banned, and the bot does not hear messages sent from its own account anyway.
- Virtual / VoIP numbers are cheaper, but WhatsApp often refuses to register them or bans them faster; a real SIM is
  the reliable choice.
- Use the number normally for a few days first (a profile photo, a couple of chats). Brand-new numbers that start
  sending automated messages right away are more likely to be flagged.

## Which connector

| | **Bridge** (built in, `WA_TRANSPORT=bridge`) | **Green API** (`WA_TRANSPORT=green_api`) |
|---|---|---|
| What it is | Your server becomes a *linked device* of the bot's number (like WhatsApp Web), through the open-source neonize/whatsmeow library | A hosted service ([green-api.com](https://green-api.com)) holds the linked session for you and gives you an HTTP API |
| Cost | $0 | A paid monthly plan per number (a limited free developer tier exists; check their current pricing) |
| Ban risk | Unofficial: the number can be banned. Low for a personal bot that mostly answers you | Also unofficial (it uses the same WhatsApp Web protocol): similar risk. The service adds its own monitoring and support |
| Where the session lives | On your server (`data/wa_bridge/`, 600) | At Green API. They can technically read the bot number's messages: you trust a third party |
| Setup | Pair once with a code from the bot's phone. A separate venv with neonize | Create an instance in their console, scan a QR code there, put two credentials in a file |
| Your server | No open port; sandboxed process with no access to `.env` | No open port (it polls); sandboxed process; holds only the Green API token |
| Features | Everything, including groups (when tagged) | Private chats: text, voice notes, images, documents, reactions, replies. Groups (when tagged), by the same rules as the bridge; see [Groups](#groups) |
| Best for | Most people; full control, no extra service | If the bridge keeps disconnecting on your server, or you prefer not to keep a WhatsApp session yourself |

For both: the bot obeys only `WA_OWNER`, ignores everyone not allowed, and sends nothing to another person without
your ✅. Buttons appear as numbered options (`1️⃣ 2️⃣ …`; you reply with the digit), because linked devices cannot send
WhatsApp's interactive buttons.

(The official **Meta WhatsApp Cloud API** is a third path that needs a Meta Business account, a public webhook and
paid templates for messages outside a 24-hour window; it is kept in the code, see `docs/RUNBOOK.md` §7, but the two
connectors above are what this project is set up and tested with.)

## 2a. The bridge

Full steps: [SETUP.md §A3](../SETUP.md#a3-whatsapp-your-number). In short:

1. `.env`: `WA_TRANSPORT=bridge`, `WA_OWNER=<your number, digits>`, `WA_BOT_NUMBER=<the bot's number, digits>`.
2. Its own venv, with no access to `.env`: `python3.12 -m venv venv_wa && venv_wa/bin/pip install -r deploy/dr/requirements.wa.txt`.
3. `config/wa_bridge.env` (chmod 600) with only `WA_BOT_NUMBER`, `WA_ALLOWED=<your number>` (and optionally
   `WA_PAIR_SECRET`).
4. First run (`(set -a; . config/wa_bridge.env; venv_wa/bin/python whatsapp/bridge.py)`) writes a pairing code to `data/wa_bridge/pair_code.txt`. On the **bot's** phone: WhatsApp → Linked
   devices → Link a device → "Link with phone number instead" → type the code. Once it is connected, stop it with Ctrl+C.
5. Install `deploy/systemd/smart-study-wa-bridge.service` (+ its hardening drop-in) and `smart-study-wa-worker.service`.

## 2b. Green API

1. Sign up at <https://green-api.com> and **create an instance** (choose a plan; the developer tier is enough to try).
2. On the instance page, link the bot's number: scan the QR code with the **bot's** phone (WhatsApp → Linked devices
   → Link a device). The instance status should become *authorized*.
3. In the instance **settings**: turn **on** "Receive webhooks on incoming messages" (`incomingWebhook`), leave the
   webhook URL **empty** (the assistant polls the queue; nothing is exposed), and turn off outgoing-message webhooks
   you do not need.
4. On the server, create `config/wa_greenapi.env` and `chmod 600` it. You type the values in yourself (from the
   instance page); never paste the token into a chat or a commit:
   ```bash
   GREEN_API_ID_INSTANCE=<idInstance>
   GREEN_API_TOKEN_INSTANCE=<apiTokenInstance>
   GREEN_API_URL=<apiUrl shown on the instance page, e.g. https://api.green-api.com>
   GREEN_API_MEDIA_URL=<mediaUrl shown on the instance page, e.g. https://media.green-api.com>
   WA_ALLOWED=<your own number, digits only>
   ```
5. In `.env`: `WA_TRANSPORT=green_api` and `WA_OWNER=<your number>`. `WA_BOT_NUMBER` is not needed.
6. A venv for the connector (it needs only `requests`) and the service:
   ```bash
   python3.12 -m venv venv_wa && venv_wa/bin/pip install requests
   sudo cp deploy/systemd/smart-study-wa-greenapi.service deploy/systemd/smart-study-wa-worker.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now smart-study-wa-greenapi smart-study-wa-worker
   ```
   To try it in the foreground first: `venv/bin/python -m whatsapp.providers.green_api` (it reads
   `config/wa_greenapi.env`).
7. `python scripts/setup_check.py` → the WhatsApp line should be ✅. Send "היי" ("hi") to the bot from your number.

Switching back to the bridge later: stop `smart-study-wa-greenapi`, set `WA_TRANSPORT=bridge`, start the bridge.
Only one connector may run at a time (both drain the same outbox).

## Groups

The rules are the same with both connectors. Groups are **off** until you turn them on, twice:

1. `SSA_GROUPS=1` in `.env`, then restart the worker.
2. Add the bot's number to the group, tag it and write "תפעיל כאן" ("turn on here"). "תכבה כאן" turns it off.

From then on it acts only on **your own** message that tags it. You can also reply to someone's message, or to an image or
a document, and tag the bot there: it then works on that message. Who wrote a message is decided by the sender's number,
never by the group. Untagged messages, tags by anyone else, and forwarded, edited or old messages do nothing. The only
others it can answer are people you let in yourself ("תענה לחברים כאן", see [FEATURES.md](FEATURES.md)).

With Green API:

- Its [notifications](https://green-api.com/en/docs/api/receiving/notifications-format/incoming-message/Webhook-IncomingMessageReceived/)
  carry no list of the people tagged. The connector looks for `@<the bot's number or LID>` in the text instead, and gets
  both ids from `getWaSettings`. So typing the bot's number after an `@` by hand counts as a tag too, from you only.
- If your instance uses LID mode, your messages may arrive under a LID (`...@lid`) and not your number, and are then
  ignored. Add the digits of that LID to `WA_ALLOWED` in `config/wa_greenapi.env` and in `.env`.
- Group support was written from Green API's documentation and is covered by offline tests; it has not been tried against
  a live instance yet.

## 3. Check it works

- `cat data/wa_bridge/status.json` shows `connected` (both connectors write it; `scripts/wa_bridge_watch.py` alerts
  you outside WhatsApp when the link drops).
- `journalctl -u smart-study-wa-bridge -n 50` (or `-u smart-study-wa-greenapi`) for the connector's log;
  `logs/wa_worker.log` for the assistant's side.

## Adding a provider

All the rest of the project knows about WhatsApp is two folders (the contract is in `whatsapp/providers/base.py`):

- **outbound**: `whatsapp/outbox.py` writes one JSON job per message to `data/wa_outbox/`; the provider sends it and
  writes a receipt with the same name to `data/wa_outbox/sent/` (`{"ok": true, "id": "<message id>"}`).
- **inbound**: the provider writes one JSON file per message from an allowed sender to `data/wa_spool/`, in the format
  documented in `base.py`; `whatsapp/worker.py` turns it into an assistant turn and re-checks the sender's role.

To add one (say, another hosted WhatsApp API):

1. `whatsapp/providers/<name>.py`: a `Provider` subclass with `send_text(chat, text, quote)`,
   `send_file(chat, path, caption, kind)` (raise on failure; `deliver()` retries photos and videos as documents), and
   either `receive()` (polling; return spool dicts, allowed senders only, use `whatsapp.bridge.load_roles()` /
   `role_of()`) or your own callbacks that call `whatsapp.bridge.spool_write()`. `send_buttons()` already falls back to
   numbered text. Translate chat ids at the edge: the project uses `<digits>@s.whatsapp.net` and `<id>@g.us`.
2. A `main()` that loops `drain_outbox(provider, OUTBOX)` and your receive, and writes `status.json` with
   `write_status()` so the link watch works. Run it in its own sandboxed systemd unit (copy
   `smart-study-wa-greenapi.service`), with its credentials in its own env file, never in `.env`.
3. Add the name to `RELAY_TRANSPORTS` in `base.py` (that switches the worker and the outbox to it) and to
   `scripts/setup_check.py`.
4. Tests with a mocked HTTP session, no real calls: copy `tests/test_wa_providers.py`.
