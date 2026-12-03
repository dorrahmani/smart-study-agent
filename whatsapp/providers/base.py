"""
whatsapp/providers/base.py — the provider interface and the outbox contract every provider shares.

A provider implements four calls (send_text, send_file, send_buttons, receive) and the shared code here turns
outbox job files into those calls and writes the receipts. Standard library only.

Job file (written by whatsapp/outbox.py):
    {"to": "<chat id>", "kind": "text" | "document" | "image" | "video", "text": "...",
     "path": "<file, for document/image/video>", "quote": {"id", "participant", "text"} (optional)}
Receipt (data/wa_outbox/sent/<job name>):
    {"ok": true, "id": "<WhatsApp message id>"}   or   {"ok": false, "error": "..."}
Inbound message (data/wa_spool/<ts>_<id>.json), as whatsapp/worker.py reads it:
    {"bridge": true, "id": "<message id>", "chat": "<digits>@s.whatsapp.net", "from": "<digits>",
     "role": "owner" | "partner" | "friend" | "contact", "type": "text" | "image" | "voice" | "document" |
     "contact" | "reaction" | "unsupported" | "other", "text": "...", "reply_to": "<quoted id>",
     "media": "<path under data/wa_media>" (optional), "forwarded": true (optional)}
    ("bridge": true means "relay format", whichever provider wrote it; the worker re-checks the role itself.)
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

RELAY_TRANSPORTS = ('bridge', 'green_api')
DIGITS = ['1️⃣', '2️⃣', '3️⃣', '4️⃣', '5️⃣', '6️⃣', '7️⃣', '8️⃣', '9️⃣']

log = logging.getLogger('wa_provider')


def transport() -> str:
    return os.environ.get('WA_TRANSPORT', '').strip().lower()


def is_relay(name: str | None = None) -> bool:
    """True when messages go through the outbox/spool folders (every provider in this package)."""
    return (transport() if name is None else name.strip().lower()) in RELAY_TRANSPORTS


class Provider:
    """One WhatsApp connection. Subclasses implement the sends; a polling provider also implements receive().

    Every send returns the new message's id ('' if the service gives none) and RAISES on failure, so the receipt
    says what went wrong. Chat ids are WhatsApp JIDs as the rest of the project uses them: '<digits>@s.whatsapp.net'
    for a person, '<id>@g.us' for a group. A provider translates to its own format.
    """
    name = 'base'
    streaming = False          # True: messages arrive through callbacks (the linked device), not receive()

    def send_text(self, chat: str, text: str, quote: dict | None = None) -> str:
        raise NotImplementedError

    def send_file(self, chat: str, path: str | Path, caption: str = '', kind: str = 'document') -> str:
        """kind: 'document', 'image' or 'video'. Raise if the service refuses (deliver() retries as a document)."""
        raise NotImplementedError

    def send_buttons(self, chat: str, text: str, buttons: list[tuple[str, str]]) -> str:
        """Interactive buttons are not available to linked devices: numbered options, as whatsapp/outbox.py does
        (outbox.send_options remembers the payloads and maps the reply digit back)."""
        lines = [text, ''] + [f'{DIGITS[i]} {label}' for i, (label, _payload) in enumerate(buttons[:9])]
        return self.send_text(chat, '\n'.join(lines + ['', 'השב במספר.']))

    def receive(self) -> list[dict]:
        """Inbound messages in the spool format above (allowed senders only). Polling providers implement this."""
        return []

    def status(self) -> str:
        """'connected' | 'logged_out' | 'unknown' (written to data/wa_bridge/status.json for scripts/wa_bridge_watch.py)."""
        return 'unknown'


def deliver(provider: Provider, job: dict) -> dict:
    """One outbox job → the provider → a receipt dict. Never raises."""
    try:
        to, kind, text = job['to'], job.get('kind') or 'text', job.get('text') or ''
        if kind in ('image', 'video'):                 # playable media; if WhatsApp refuses it, send it as a file
            try:
                return {'ok': True, 'id': provider.send_file(to, job['path'], text, kind) or ''}
            except Exception as e:
                log.warning('%s send failed, sending as a document: %s', kind, e)
                kind = 'document'
        if kind == 'document':
            return {'ok': True, 'id': provider.send_file(to, job['path'], text, 'document') or ''}
        return {'ok': True, 'id': provider.send_text(to, text, job.get('quote') or None) or ''}
    except Exception as e:
        log.warning('send failed: %s', e)
        return {'ok': False, 'error': str(e)[:200]}


def drain_outbox(provider: Provider, outbox: Path) -> int:
    """Send every waiting job in name order (outbox.py names them by time), write its receipt, remove the job and the
    per-job copy of its file. Returns how many jobs were handled."""
    n = 0
    (outbox / 'sent').mkdir(parents=True, exist_ok=True)
    for f in sorted(outbox.glob('*.json')):
        try:
            job = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            job, receipt = {}, {'ok': False, 'error': f'unreadable job: {e}'[:200]}
        else:
            receipt = deliver(provider, job)
        (outbox / 'sent' / f.name).write_text(json.dumps(receipt), encoding='utf-8')
        f.unlink(missing_ok=True)
        n += 1
        try:
            dp = Path(job.get('path', ''))
            if job.get('path') and dp.is_file() and (outbox / 'files') in dp.parents:
                dp.unlink()
                dp.parent.rmdir()
        except OSError:
            pass
    return n


def write_status(state: str, bridge_dir: Path, now: float) -> None:
    """The same file the linked-device bridge writes, so the WhatsApp-link watch works for every provider."""
    if state not in ('connected', 'logged_out'):
        return
    bridge_dir.mkdir(parents=True, exist_ok=True)
    (bridge_dir / 'status.json').write_text(json.dumps({state: now}), encoding='utf-8')
