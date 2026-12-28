"""
whatsapp/providers/green_api.py — the 'green_api' provider: WhatsApp through Green API (https://green-api.com).

Green API is a paid hosted service: you link the bot's WhatsApp number to an "instance" in their console (scan a QR
code once, on their site), and it gives you an HTTP API. Nothing holds a WhatsApp session on your server, no port is
opened (inbound messages are fetched by polling), and only this process sees the instance token.

    sendMessage        POST {api}/waInstance{id}/sendMessage/{token}          {"chatId", "message", "quotedMessageId"}
    sendFileByUpload   POST {media}/waInstance{id}/sendFileByUpload/{token}   multipart: chatId, file, fileName, caption
    receiveNotification GET {api}/waInstance{id}/receiveNotification/{token}?receiveTimeout=N  → {receiptId, body} | null
    deleteNotification DELETE {api}/waInstance{id}/deleteNotification/{token}/{receiptId}
    getStateInstance   GET  {api}/waInstance{id}/getStateInstance/{token}     → {"stateInstance": "authorized" | ...}
    getWaSettings      GET  {api}/waInstance{id}/getWaSettings/{token}        → {"phone", "chatId": the bot's LID, ...}
    downloadFile       POST {api}/waInstance{id}/downloadFile/{token}         {"chatId", "idMessage"} → {"downloadUrl"}

Env (keep them in their own file, config/wa_greenapi.env, chmod 600 — not in .env with the API keys):
    GREEN_API_ID_INSTANCE, GREEN_API_TOKEN_INSTANCE     from the instance page in the Green API console
    GREEN_API_URL        default https://api.green-api.com   (the console shows your instance's apiUrl; use it)
    GREEN_API_MEDIA_URL  default https://media.green-api.com (the console's mediaUrl)
    WA_ALLOWED           the owner's number (and any others allowed), as for the bridge; WA_PAIR_SECRET optional
In the instance settings turn ON "Receive webhooks on incoming messages" (incomingWebhook) — receiveNotification
reads that queue — and leave the webhook URL empty (this provider polls; no public endpoint).

Run:  python -m whatsapp.providers.green_api      (systemd: deploy/systemd/smart-study-wa-greenapi.service)
In .env for the worker: WA_TRANSPORT=green_api.

Groups follow the bridge's rules (whatsapp/bridge.group_event, the same function): off until SSA_GROUPS=1 and the owner's
"תפעיל כאן" in that group, then only the owner's own message that tags the bot, or a person he let in. Who wrote it is
senderData.sender, never the group's chatId. Green API documents no list of mentioned people, so a tag is read from the
text, where WhatsApp writes it as "@<number or LID>", and compared with the bot's own ids. Everything else in a group is
deleted from the queue and ignored; recent text of a group that is on is kept in memory only.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import threading
import time
from pathlib import Path

from .base import Provider, drain_outbox, write_status

log = logging.getLogger('wa_greenapi')

DEFAULT_API = 'https://api.green-api.com'
DEFAULT_MEDIA = 'https://media.green-api.com'
UNREADABLE = {'videoMessage': 'סרטון', 'locationMessage': 'מיקום', 'pollMessage': 'סקר', 'liveLocationMessage': 'מיקום'}
DOC_MAX = 15 * 1024 * 1024


def to_green(chat: str) -> str:
    """Project chat id → Green API chatId ('9725…@s.whatsapp.net' → '9725…@c.us'; groups unchanged)."""
    user, _, server = (chat or '').partition('@')
    if server == 'g.us':
        return chat
    return f"{re.sub(r'[^0-9]', '', user)}@c.us"


def from_green(chat_id: str) -> str:
    user, _, server = (chat_id or '').partition('@')
    return chat_id if server == 'g.us' else f'{user}@s.whatsapp.net'


class GreenApiProvider(Provider):
    name = 'green_api'

    def __init__(self, id_instance: str, token: str, api_url: str = DEFAULT_API, media_url: str = DEFAULT_MEDIA,
                 session=None, receive_timeout: int = 20, media_dir: Path | None = None):
        if not id_instance or not token:
            raise ValueError('GREEN_API_ID_INSTANCE and GREEN_API_TOKEN_INSTANCE are required')
        self.id, self.token = str(id_instance).strip(), str(token).strip()
        self.api, self.media = (api_url or DEFAULT_API).rstrip('/'), (media_url or DEFAULT_MEDIA).rstrip('/')
        self.receive_timeout = receive_timeout
        self.media_dir = media_dir
        if session is None:
            import requests
            session = requests.Session()
        self.http = session
        self.groups: dict[str, list] = {}              # group → recent (ts, name, text), memory only
        self._own: set[str] = set()
        self._own_at = 0.0                             # when getWaSettings was last tried

    @classmethod
    def from_env(cls, **kw) -> 'GreenApiProvider':
        e = os.environ.get
        return cls(e('GREEN_API_ID_INSTANCE', ''), e('GREEN_API_TOKEN_INSTANCE', ''),
                   e('GREEN_API_URL') or DEFAULT_API, e('GREEN_API_MEDIA_URL') or DEFAULT_MEDIA, **kw)

    def _url(self, method: str, base: str | None = None, *extra: str) -> str:
        return '/'.join([f'{base or self.api}/waInstance{self.id}/{method}/{self.token}', *extra])

    def _call(self, method: str, url: str, **kw):
        """Every request goes through here: the text of a requests error holds the URL, and the URL holds the token."""
        try:
            return getattr(self.http, method)(url, **kw)
        except Exception as e:
            why = type(e).__name__
        raise RuntimeError(f'green api: {why}')       # outside the except: no original error attached to it

    @staticmethod
    def _json(r) -> dict:
        if r.status_code >= 400:                      # never put the URL (it holds the token) in the error
            raise RuntimeError(f'green api HTTP {r.status_code}')
        try:
            return r.json() or {}
        except ValueError:
            return {}

    # ── sending ──────────────────────────────────────────────────────────────

    def send_text(self, chat: str, text: str, quote: dict | None = None) -> str:
        body = {'chatId': to_green(chat), 'message': text}
        if quote and quote.get('id'):
            body['quotedMessageId'] = str(quote['id'])
        return str(self._json(self._call('post', self._url('sendMessage'), json=body, timeout=30)).get('idMessage') or '')

    def send_file(self, chat: str, path, caption: str = '', kind: str = 'document') -> str:
        p = Path(path)
        mime = mimetypes.guess_type(p.name)[0] or 'application/octet-stream'
        with open(p, 'rb') as f:
            r = self._call('post', self._url('sendFileByUpload', self.media),
                           data={'chatId': to_green(chat), 'fileName': p.name, 'caption': caption or ''},
                           files={'file': (p.name, f, mime)}, timeout=180)
        return str(self._json(r).get('idMessage') or '')

    # ── receiving ────────────────────────────────────────────────────────────

    def status(self) -> str:
        try:
            st = self._json(self._call('get', self._url('getStateInstance'), timeout=20)).get('stateInstance', '')
        except Exception as e:
            log.warning('getStateInstance failed: %s', e)
            return 'unknown'
        return 'connected' if st == 'authorized' else 'logged_out' if st in ('notAuthorized', 'blocked') else 'unknown'

    def own_ids(self) -> set[str]:
        """The bot's own number and LID, digits only. Asked once; after a failure, again at most every 5 minutes."""
        if not self._own and (not self._own_at or time.time() - self._own_at > 300):
            self._own_at = time.time()
            try:
                d = self._json(self._call('get', self._url('getWaSettings'), timeout=20))
                self._own = {u for u in (_user(d.get('phone')), _user(d.get('chatId'))) if u}
            except Exception as e:
                log.warning('getWaSettings failed: %s', type(e).__name__)      # a requests error can hold the URL
        return set(self._own)

    def file_url(self, chat_id: str, msg_id: str) -> str:
        """The download link of a file sent earlier (a quoted one often comes without a link). '' on failure."""
        try:
            r = self._call('post', self._url('downloadFile'), json={'chatId': chat_id, 'idMessage': msg_id}, timeout=60)
            return str(self._json(r).get('downloadUrl') or '')
        except Exception as e:
            log.warning('downloadFile failed: %s', type(e).__name__)
            return ''

    def next_notification(self) -> dict | None:
        r = self._call('get', self._url('receiveNotification'), params={'receiveTimeout': self.receive_timeout},
                       timeout=self.receive_timeout + 15)
        data = self._json(r)
        return data if data and data.get('receiptId') is not None else None

    def ack(self, receipt_id) -> None:
        self._json(self._call('delete', self._url('deleteNotification', None, str(receipt_id)), timeout=20))

    def download(self, url: str, msg_id: str, name: str) -> str:
        """A file from the message into data/wa_media (the only folder the worker reads media from). '' on failure."""
        if not (url and self.media_dir):
            return ''
        safe_id = re.sub(r'[^A-Za-z0-9]', '_', msg_id)
        safe_name = re.sub(r'[^\w.\- ]', '_', os.path.basename(name))[:80] or 'file'
        out = self.media_dir / f'{safe_id}__{safe_name}'
        try:
            self.media_dir.mkdir(parents=True, exist_ok=True)
            r = self._call('get', url, timeout=120, stream=True)
            if r.status_code >= 400:
                raise RuntimeError(f'HTTP {r.status_code}')
            size = 0
            with open(out, 'wb') as f:
                for chunk in r.iter_content(65536):
                    size += len(chunk)
                    if size > DOC_MAX:                 # too big to read: an empty file, the agent says it can't
                        f.truncate(0)
                        break
                    f.write(chunk)
            return str(out)
        except Exception as e:
            log.warning('media download failed: %s', e)
            return ''

    def receive(self, roles: dict | None = None) -> list[dict]:
        """One long-poll: at most one notification, always deleted from the queue once handled."""
        n = self.next_notification()
        if not n:
            return []
        try:
            msg = parse(n.get('body') or {}, roles if roles is not None else _roles(), self)
            return [msg] if msg else []
        finally:
            self.ack(n['receiptId'])


def _roles() -> dict:
    from whatsapp import bridge
    return bridge.load_roles()


def _user(jid) -> str:
    """'9725…@c.us' / '1555…@lid' / a bare number → its digits."""
    return re.sub(r'[^0-9]', '', str(jid or '').split('@')[0].split(':')[0])


def _jid(green_id: str) -> str:
    """A person's id in a group → the project's form. A LID stays a LID: it is not a phone number."""
    return green_id if green_id.endswith('@lid') else from_green(green_id)


def _content(md: dict) -> tuple[str, str]:
    """(kind, text or caption) of a messageData."""
    tm = md.get('typeMessage') or ''
    ext, fmd = md.get('extendedTextMessageData') or {}, md.get('fileMessageData') or {}
    if tm == 'textMessage':
        return 'text', (md.get('textMessageData') or {}).get('textMessage', '')
    if tm in ('extendedTextMessage', 'quotedMessage'):
        return 'text', ext.get('text', '')
    if tm == 'imageMessage':
        return 'image', fmd.get('caption', '')
    if tm == 'audioMessage':
        return 'voice', ''
    if tm == 'documentMessage':
        return 'document', fmd.get('caption', '')
    if tm == 'contactMessage':
        c = md.get('contactMessageData') or {}
        return 'contact', f"{c.get('displayName', '')}\n{c.get('vcard', '')}"
    if tm == 'reactionMessage':
        return 'reaction', ext.get('text', '')
    if tm in UNREADABLE:
        return 'unsupported', UNREADABLE[tm]
    return 'other', ''


def _forwarded(md: dict) -> bool:
    parts = (md, md.get('extendedTextMessageData') or {}, md.get('fileMessageData') or {})
    return any(p.get('isForwarded') or p.get('forwardingScore') for p in parts)


def _attach(provider: GreenApiProvider | None, msg: dict, kind: str, fmd: dict) -> None:
    if kind not in ('image', 'voice', 'document') or provider is None:
        return
    ext_name = {'image': '.jpg', 'voice': '.ogg'}.get(kind, '')
    name = fmd.get('fileName') or 'file'
    path = provider.download(fmd.get('downloadUrl', ''), msg['id'], name if kind == 'document' else f'media{ext_name}')
    if path:
        msg['media'] = path


def parse(body: dict, roles: dict, provider: GreenApiProvider | None = None) -> dict | None:
    """A Green API notification body → a spool message (base.py), or None (not a message, not allowed, a group message
    that isn't for the bot). An unknown chat that sends the pairing secret or a one-time invite is enrolled, as with the
    bridge (never from a group)."""
    from whatsapp import bridge
    if body.get('typeWebhook') != 'incomingMessageReceived':
        return None
    sd, md = body.get('senderData') or {}, body.get('messageData') or {}
    chat_id = str(sd.get('chatId') or '')
    if not chat_id:
        return None
    if chat_id.endswith('@g.us'):
        return _parse_group(body, roles, provider)
    msg_id = str(body.get('idMessage') or '')
    phone = bridge.digits(chat_id.split('@')[0])
    chat = from_green(chat_id)
    ids = {phone, chat, chat_id}
    quoted = str((md.get('quotedMessage') or {}).get('stanzaId')
                 or (md.get('extendedTextMessageData') or {}).get('stanzaId') or '')
    kind, text = _content(md)
    role = bridge.role_of(ids, roles)
    if role is None:
        if kind == 'text' and provider is not None:
            _maybe_enroll(provider, chat, text or '')
        return None
    if kind == 'reaction':
        return ({'bridge': True, 'via': 'green_api', 'id': msg_id, 'chat': chat, 'role': role, 'from': phone,
                 'type': 'reaction', 'text': text, 'reply_to': quoted} if text and quoted else None)
    msg = {'bridge': True, 'via': 'green_api', 'id': msg_id, 'chat': chat, 'role': role, 'from': phone, 'type': kind,
           'text': text or '', 'reply_to': quoted}
    if _forwarded(md):
        msg['forwarded'] = True                       # someone else's words: content, never a command
    if role == 'contact':
        msg['key'] = next((i for i in ids if roles.get(i) == 'contact'), '')
    _attach(provider, msg, kind, md.get('fileMessageData') or {})
    return msg


TAG_RX = re.compile(r'@(\d{6,})')


def _parse_group(body: dict, roles: dict, provider: GreenApiProvider | None) -> dict | None:
    """One group message, by the same rules as whatsapp/bridge.group_message. None = ignore it."""
    from types import SimpleNamespace

    from whatsapp import bridge
    gate = bridge.load_gate()
    if not gate.get('on'):
        return None
    sd, md = body.get('senderData') or {}, body.get('messageData') or {}
    gid, author = str(sd.get('chatId') or ''), str(sd.get('sender') or '')
    if not _user(author) or author.endswith('@g.us'):  # no person named: the group's id never stands in for one
        return None
    participant = _jid(author)
    sender = {_user(author), participant}
    own = {_user((body.get('instanceData') or {}).get('wid')), bridge.digits(os.environ.get('WA_BOT_NUMBER', ''))}
    own = (own | (provider.own_ids() if provider is not None else set())) - {''}
    if sender & own:
        return None
    msg_id = str(body.get('idMessage') or '')
    kind, text = _content(md)
    fmd, q = md.get('fileMessageData') or {}, md.get('quotedMessage') or {}
    mentioned = TAG_RX.findall((fmd.get('caption') if fmd else text) or '')
    role = bridge.role_of(sender, roles)
    event = bridge.group_event(role, mentioned, own, text or '', sender, gid, gate, kind, _forwarded(md),
                               md.get('typeMessage') == 'editedMessage', old=bridge.stale(body.get('timestamp')))
    quoted_author = str(q.get('participant') or '')
    quoted_author = '' if quoted_author.endswith('@g.us') else _user(quoted_author)
    users = sorted({_user(s) for s in sender})
    base = {'bridge': True, 'via': 'green_api', 'id': msg_id, 'chat': gid, 'group': True, 'sender': users}
    if event is None:
        on = gid in (gate.get('groups') or [])
        if role == 'owner' and mentioned:              # ids only, never the text
            log.info('group %s: %s', gid[:8], f'owner tag not matched (tagged={[m[-6:] for m in mentioned]} '
                     f'own={[o[-6:] for o in own]})' if on else 'not turned on here')
        if on and provider is not None and kind == 'text' and text:
            buf = provider.groups.setdefault(gid, [])
            buf.append((time.time(), sd.get('senderName') or users[0][-4:], text[:1000]))
            del buf[:-bridge.GROUP_KEEP_N]
        return None
    if event[0] == 'debate':                           # the one person of a live debate: their words, nothing else
        return {**base, 'role': 'group_member', 'debate': True, 'type': 'text', 'text': event[1]}
    if event[0] == 'friend':
        return {**bridge.friend_spool(msg_id, gid, set(users), participant, event[1], mentioned, own,
                                      SimpleNamespace(participant=quoted_author)), 'via': 'green_api'}
    log.info('group %s: owner tagged the bot', gid[:8])
    quoted_id = str(q.get('stanzaId') or (md.get('extendedTextMessageData') or {}).get('stanzaId') or '')
    msg = {**base, 'role': 'owner', 'from': _user(author), 'type': kind, 'text': event[1], 'reply_to': quoted_id,
           'context': bridge.group_context(provider.groups.get(gid, []) if provider is not None else []),
           'targets': bridge.group_targets(mentioned, own, quoted_author)}
    qkind = _content(q)[0] if kind == 'text' else ''
    if qkind in ('image', 'document'):                 # a tag in reply to a file is about that file (never a voice note)
        msg['type'] = kind = qkind
        fmd = {**q, 'downloadUrl': q.get('downloadUrl')
               or (provider.file_url(gid, quoted_id) if provider is not None and quoted_id else '')}
    _attach(provider, msg, kind, fmd)
    return msg


_TRIES: dict[str, int] = {}


def _maybe_enroll(provider: GreenApiProvider, chat: str, text: str) -> None:
    from whatsapp import bridge
    if bridge.INVITE_RX.search(text) and _TRIES.get(chat, 0) < 5:             # ≤5 guesses per chat
        inv = bridge.redeem_invite(text, chat)
        _TRIES[chat] = _TRIES.get(chat, 0) + (0 if inv else 1)
        if inv:
            bridge.enroll(chat, role=inv.get('role') or 'friend')
            provider.send_text(chat, f"✅ היי {inv.get('name', '')}! מעכשיו אפשר לדבר איתי. כתוב/כתבי \"היי\" כדי לראות מה אפשר.")
            return
    for role, key in (('owner', 'WA_PAIR_SECRET'), ('partner', 'WA_PAIR_SECRET_PARTNER')):
        sec = (os.environ.get(key) or '').strip()
        if sec and text.strip() == sec:
            bridge.enroll(chat, role=role)
            provider.send_text(chat, '✅ נרשמת. כתוב "היי" כדי לראות מה אפשר.')
            return


def main() -> int:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
    for noisy in ('urllib3', 'httpx', 'httpcore'):     # their request logs would carry the URL, and the URL holds the token
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        from dotenv import load_dotenv                 # local runs; under systemd the env file is already loaded
        load_dotenv(os.environ.get('GREEN_API_ENV_FILE') or Path(__file__).resolve().parents[2] / 'config' / 'wa_greenapi.env')
    except ImportError:
        pass
    from whatsapp import bridge
    for d in (bridge.BRIDGE, bridge.SPOOL, bridge.OUTBOX / 'sent', bridge.MEDIA):
        d.mkdir(parents=True, exist_ok=True)
    p = GreenApiProvider.from_env(media_dir=bridge.MEDIA)
    state = p.status()
    write_status(state, bridge.BRIDGE, time.time())
    log.info('green api instance state: %s', state)

    def _outbox_loop():
        while True:
            try:
                drain_outbox(p, bridge.OUTBOX)
            except Exception as e:
                log.warning('outbox: %s', e)
            time.sleep(0.5)

    threading.Thread(target=_outbox_loop, daemon=True).start()
    last_state = time.time()
    while True:
        try:
            for m in p.receive():
                bridge.spool_write(m)
        except Exception as e:
            log.warning('receive failed: %s', e)
            time.sleep(5)
        if time.time() - last_state > 300:             # the link watch reads this file
            state = p.status()
            write_status(state, bridge.BRIDGE, time.time())
            last_state = time.time()


if __name__ == '__main__':
    raise SystemExit(main())
