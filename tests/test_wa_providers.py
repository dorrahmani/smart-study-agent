"""
tests/test_wa_providers.py — the WhatsApp provider layer (whatsapp/providers): the shared outbox contract, the
linked-device provider with a fake neonize client, and the Green API provider with a mocked HTTP session.
No network, no real WhatsApp: every number and id here is invented.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from whatsapp.providers import base, green_api
from whatsapp.providers.base import Provider, deliver, drain_outbox, is_relay
from whatsapp.providers.green_api import GreenApiProvider, from_green, parse, to_green
from whatsapp.providers.linked_device import LinkedDeviceProvider

OWNER = '972500000011'
TOKEN = 'tk-0000'
STRANGER, PARTNER = '972500000099', '972500000052'
BOT, BOT_LID, FRIEND = '972500000077', '88001122', '972500000063'
GROUP, OTHER_GROUP = '120363-9@g.us', '120363-8@g.us'


# ── the shared contract ─────────────────────────────────────────────────────

class Recorder(Provider):
    name = 'rec'

    def __init__(self, fail_kinds=()):
        self.calls, self.fail_kinds = [], set(fail_kinds)

    def send_text(self, chat, text, quote=None):
        self.calls.append(('text', chat, text, quote))
        return 'T1'

    def send_file(self, chat, path, caption='', kind='document'):
        if kind in self.fail_kinds:
            raise RuntimeError(f'{kind} refused')
        self.calls.append((kind, chat, Path(path).name, caption))
        return 'F1'


def test_relay_transports(monkeypatch):
    for t, want in (('bridge', True), ('green_api', True), ('GREEN_API', True), ('', False), ('cloud', False)):
        monkeypatch.setenv('WA_TRANSPORT', t)
        assert is_relay() is want
    from whatsapp import outbox
    monkeypatch.setenv('WA_TRANSPORT', 'green_api')
    assert outbox.enabled()


def test_deliver_media_falls_back_to_document(tmp_path):
    f = tmp_path / 'clip.mp4'
    f.write_bytes(b'x')
    p = Recorder(fail_kinds={'video'})
    r = deliver(p, {'to': 'c@s.whatsapp.net', 'kind': 'video', 'path': str(f), 'text': 'cap'})
    assert r == {'ok': True, 'id': 'F1'}
    assert p.calls == [('document', 'c@s.whatsapp.net', 'clip.mp4', 'cap')]


def test_deliver_failure_is_a_receipt_not_an_exception():
    class Broken(Provider):
        def send_text(self, chat, text, quote=None):
            raise RuntimeError('down')
    r = deliver(Broken(), {'to': 'c@s.whatsapp.net', 'kind': 'text', 'text': 'hi'})
    assert r['ok'] is False and 'down' in r['error']


def test_drain_outbox_with_the_real_outbox_writer(tmp_path):
    """outbox.py writes the jobs, drain_outbox sends them in order, writes receipts and removes the file copies."""
    from whatsapp import outbox
    ob = tmp_path / 'wa_outbox'
    doc = tmp_path / 'notes.pdf'
    doc.write_bytes(b'%PDF')
    assert outbox.send_text('c@s.whatsapp.net', 'first', outbox=ob)
    outbox.send_document('c@s.whatsapp.net', doc, 'second', wait=0, outbox=ob)
    names = sorted(x.name for x in ob.glob('*.json'))
    p = Recorder()
    assert drain_outbox(p, ob) == 2
    assert [c[0] for c in p.calls] == ['text', 'document']
    assert p.calls[0][2] == 'first' and p.calls[1][3] == 'second'
    assert not list(ob.glob('*.json'))
    assert [json.loads((ob / 'sent' / n).read_text())['ok'] for n in names] == [True, True]
    assert not any(x.is_file() for x in (ob / 'files').rglob('*'))


def test_unreadable_job_gets_a_failed_receipt(tmp_path):
    (tmp_path / '1_x.json').write_text('{not json', encoding='utf-8')
    drain_outbox(Recorder(), tmp_path)
    assert json.loads((tmp_path / 'sent' / '1_x.json').read_text())['ok'] is False


def test_send_buttons_default_is_numbered_text():
    p = Recorder()
    p.send_buttons('c@s.whatsapp.net', 'Add it?', [('✅ Yes', 'y'), ('❌ No', 'n')])
    text = p.calls[0][2]
    assert '1️⃣ ✅ Yes' in text and '2️⃣ ❌ No' in text


# ── the linked-device provider (fake neonize client) ────────────────────────

class Jid:
    def __init__(self, user, server):
        self.User, self.Server = user, server


class Resp:
    ID = 'WAID'


class FakeClient:
    def __init__(self, fail_quote=False):
        self.sent, self.fail_quote = [], fail_quote

    def send_message(self, to, msg):
        if self.fail_quote and isinstance(msg, dict):
            raise RuntimeError('quote refused')
        self.sent.append(('message', to.User, to.Server, msg))
        return Resp()

    def send_document(self, to, path, caption=None, filename=None):
        self.sent.append(('document', to.User, filename, caption))
        return Resp()

    def send_image(self, to, path, caption=None):
        self.sent.append(('image', to.User, caption))
        return Resp()

    def send_video(self, to, path, caption=None):
        raise RuntimeError('video refused')


def test_linked_device_text_quote_and_media(tmp_path):
    c = FakeClient()
    p = LinkedDeviceProvider(c, Jid, lambda text, quote: {'text': text, 'quote': quote['id']})
    assert p.send_text('111@s.whatsapp.net', 'hi', {'id': 'q1'}) == 'WAID'         # private chat: never quoted
    assert c.sent[-1] == ('message', '111', 's.whatsapp.net', 'hi')
    p.send_text('120363-9@g.us', 'answer', {'id': 'q1'})
    assert c.sent[-1][3] == {'text': 'answer', 'quote': 'q1'}
    f = tmp_path / 'v.mp4'
    f.write_bytes(b'x')
    r = deliver(p, {'to': '111', 'kind': 'video', 'path': str(f), 'text': ''})      # video refused → a document
    assert r['ok'] and c.sent[-1] == ('document', '111', 'v.mp4', None)


def test_linked_device_quote_failure_sends_plain():
    c = FakeClient(fail_quote=True)
    p = LinkedDeviceProvider(c, Jid, lambda text, quote: {'text': text})
    assert p.send_text('120363-9@g.us', 'answer', {'id': 'q1'}) == 'WAID'
    assert c.sent[-1][3] == 'answer'


# ── Green API (mocked HTTP) ─────────────────────────────────────────────────

class R:
    def __init__(self, status=200, data=None, content=b''):
        self.status_code, self._data, self._content = status, data, content

    def json(self):
        if self._data is None:
            raise ValueError('no json')
        return self._data

    def iter_content(self, n):
        for i in range(0, len(self._content), n):
            yield self._content[i:i + n]


class FakeHttp:
    def __init__(self, queue=()):
        self.calls, self.queue = [], list(queue)

    def post(self, url, json=None, data=None, files=None, timeout=None):
        self.calls.append(('POST', url, json, data, sorted(files) if files else None))
        if 'downloadFile' in url:
            return R(200, {'downloadUrl': 'https://dl.example.test/quoted'})
        return R(200, {'idMessage': 'GA1'})

    def get(self, url, params=None, timeout=None, stream=False):
        self.calls.append(('GET', url, params))
        if 'receiveNotification' in url:
            return R(200, self.queue.pop(0) if self.queue else None)
        if 'getWaSettings' in url:
            return R(200, {'phone': BOT, 'chatId': f'{BOT_LID}@lid'})
        if 'getStateInstance' in url:
            return R(200, {'stateInstance': 'authorized'})
        return R(200, content=b'OggS-fake-audio')

    def delete(self, url, timeout=None):
        self.calls.append(('DELETE', url))
        return R(200, {'result': True})


def ga(http, tmp_path=None):
    return GreenApiProvider('1101000001', TOKEN, 'https://api.example.test', 'https://media.example.test',
                            session=http, media_dir=tmp_path)


def note(rid, type_message, sender=f'{OWNER}@c.us', **md):
    return {'receiptId': rid, 'body': {'typeWebhook': 'incomingMessageReceived', 'idMessage': f'M{rid}',
                                       'senderData': {'chatId': sender, 'sender': sender},
                                       'messageData': {'typeMessage': type_message, **md}}}


def test_chat_id_mapping():
    assert to_green(f'{OWNER}@s.whatsapp.net') == f'{OWNER}@c.us'
    assert to_green(OWNER) == f'{OWNER}@c.us'
    assert to_green('120363-9@g.us') == '120363-9@g.us'
    assert from_green(f'{OWNER}@c.us') == f'{OWNER}@s.whatsapp.net'


def test_green_send_text_and_file(tmp_path):
    http = FakeHttp()
    p = ga(http)
    assert p.send_text(f'{OWNER}@s.whatsapp.net', 'שלום', {'id': 'Q9'}) == 'GA1'
    method, url, body, _, _ = http.calls[-1]
    assert url == f'https://api.example.test/waInstance1101000001/sendMessage/{TOKEN}'
    assert body == {'chatId': f'{OWNER}@c.us', 'message': 'שלום', 'quotedMessageId': 'Q9'}
    f = tmp_path / 'a.pdf'
    f.write_bytes(b'%PDF')
    assert p.send_file(f'{OWNER}@s.whatsapp.net', f, 'caption') == 'GA1'
    _, url, _, data, files = http.calls[-1]
    assert url.startswith('https://media.example.test/waInstance1101000001/sendFileByUpload/')
    assert data == {'chatId': f'{OWNER}@c.us', 'fileName': 'a.pdf', 'caption': 'caption'} and files == ['file']


def test_green_http_error_raises_without_the_token(tmp_path):
    class Bad(FakeHttp):
        def post(self, *a, **k):
            return R(401, {'message': 'bad'})
    with pytest.raises(RuntimeError) as e:
        ga(Bad()).send_text(OWNER, 'x')
    assert TOKEN not in str(e.value)
    r = deliver(ga(Bad()), {'to': OWNER, 'kind': 'text', 'text': 'x'})
    assert r['ok'] is False and TOKEN not in r['error']


def test_green_receive_text_from_owner_and_ack(tmp_path):
    http = FakeHttp([note(7, 'textMessage', textMessageData={'textMessage': 'מה מחכה לי?'})])
    msgs = ga(http, tmp_path).receive(roles={OWNER: 'owner'})
    assert msgs == [{'bridge': True, 'via': 'green_api', 'id': 'M7', 'chat': f'{OWNER}@s.whatsapp.net', 'role': 'owner',
                     'from': OWNER, 'type': 'text', 'text': 'מה מחכה לי?', 'reply_to': ''}]
    assert http.calls[-1] == ('DELETE', f'https://api.example.test/waInstance1101000001/deleteNotification/{TOKEN}/7')


def test_green_empty_queue():
    http = FakeHttp([])
    assert ga(http).receive(roles={OWNER: 'owner'}) == []
    assert not [c for c in http.calls if c[0] == 'DELETE']


def test_green_ignores_strangers_groups_and_statuses_but_acks_them(monkeypatch, tmp_path):
    """Groups are off here (no gate file): even the owner's tag is deleted from the queue and ignored."""
    from whatsapp import bridge
    monkeypatch.setattr(bridge, 'GATE_FILE', tmp_path / 'none.json')
    http = FakeHttp([note(1, 'textMessage', sender=f'{STRANGER}@c.us', textMessageData={'textMessage': 'hi'}),
                     gnote(2, f'@{BOT} תסכם'),
                     {'receiptId': 3, 'body': {'typeWebhook': 'outgoingMessageStatus'}}])
    p = ga(http)
    assert [p.receive(roles={OWNER: 'owner'}) for _ in range(3)] == [[], [], []]
    assert len([c for c in http.calls if c[0] == 'DELETE']) == 3


def test_green_quote_forward_reaction_and_unsupported():
    roles = {OWNER: 'owner'}
    q = parse(note(1, 'quotedMessage', extendedTextMessageData={'text': '2', 'stanzaId': 'S1'},
                   quotedMessage={'stanzaId': 'S1'})['body'], roles)
    assert q['type'] == 'text' and q['reply_to'] == 'S1'
    fw = parse(note(2, 'extendedTextMessage', extendedTextMessageData={'text': 'do X', 'isForwarded': True})['body'], roles)
    assert fw['forwarded'] is True
    rx = parse(note(3, 'reactionMessage', extendedTextMessageData={'text': '👍'}, quotedMessage={'stanzaId': 'S2'})['body'],
               roles)
    assert rx['type'] == 'reaction' and rx['text'] == '👍' and rx['reply_to'] == 'S2'
    assert parse(note(4, 'videoMessage')['body'], roles)['type'] == 'unsupported'


def test_green_voice_note_is_downloaded_into_media_dir(tmp_path):
    http = FakeHttp([note(5, 'audioMessage', fileMessageData={'downloadUrl': 'https://dl.example.test/a', 'mimeType': 'audio/ogg'})])
    m = ga(http, tmp_path).receive(roles={OWNER: 'owner'})[0]
    assert m['type'] == 'voice' and Path(m['media']).parent == tmp_path
    assert Path(m['media']).read_bytes() == b'OggS-fake-audio'


def test_green_spool_message_passes_the_workers_role_check(tmp_path, monkeypatch):
    """What the Green API provider writes is read by the worker exactly like a bridge message."""
    from whatsapp import bridge, worker
    monkeypatch.setenv('WA_ALLOWED', OWNER)
    monkeypatch.setattr(bridge, 'ALLOWED_FILE', tmp_path / 'allowed.json')
    m = parse(note(1, 'textMessage', textMessageData={'textMessage': 'hi'})['body'], bridge.load_roles())
    assert worker.trusted_role(m) == 'owner'
    m['role'] = 'owner'
    m['from'] = m['chat'] = '972500000099@s.whatsapp.net'   # a forged spool file claiming to be the owner
    assert worker.trusted_role(m) == 'contact'


def test_green_pair_secret_enrolls(tmp_path, monkeypatch):
    from whatsapp import bridge
    monkeypatch.setattr(bridge, 'ALLOWED_FILE', tmp_path / 'allowed.json')
    monkeypatch.setattr(bridge, 'BRIDGE', tmp_path)
    monkeypatch.setenv('WA_PAIR_SECRET', 'pair-me-0000')
    monkeypatch.delenv('WA_ALLOWED', raising=False)
    http = FakeHttp([note(1, 'textMessage', sender=f'{PARTNER}@c.us', textMessageData={'textMessage': 'pair-me-0000'})])
    p = ga(http)
    assert p.receive(roles=bridge.load_roles()) == []
    assert bridge.load_roles(tmp_path / 'allowed.json') == {'972500000052@s.whatsapp.net': 'owner'}
    assert any(c[0] == 'POST' and 'sendMessage' in c[1] for c in http.calls)     # the "you're enrolled" reply


# ── Green API in groups: the bridge's rules ─────────────────────────────────

def gnote(rid, text, sender=f'{OWNER}@c.us', chat=GROUP, age=0, **md):
    """A group notification: the group in chatId, the person in sender (Green API's documented shape)."""
    n = note(rid, md.pop('kind', 'textMessage'), **({} if md else {'textMessageData': {'textMessage': text}}), **md)
    n['body'].update(timestamp=int(time.time()) - age, instanceData={'wid': f'{BOT}@c.us'},
                     senderData={'chatId': chat, 'sender': sender, 'chatName': 'Group', 'senderName': 'Dana'})
    return n


def greply(rid, text, quoted, **k):
    return gnote(rid, text, kind='quotedMessage', quotedMessage=quoted,
                 extendedTextMessageData={'text': text, 'stanzaId': quoted['stanzaId']}, **k)


@pytest.fixture
def gate(tmp_path, monkeypatch):
    """SSA_GROUPS on and GROUP turned on, as agent/group_mode.py writes it."""
    from whatsapp import bridge
    f = tmp_path / 'group_gate.json'
    monkeypatch.setattr(bridge, 'GATE_FILE', f)
    monkeypatch.setattr(bridge, 'ALLOWED_FILE', tmp_path / 'allowed.json')
    monkeypatch.setenv('WA_ALLOWED', OWNER)
    monkeypatch.delenv('WA_BOT_NUMBER', raising=False)

    def write(**k):
        f.write_text(json.dumps({'on': True, 'groups': [GROUP], **k}), encoding='utf-8')
    write()
    return write


def pull(tmp_path, *notes):
    """Every notification through receive() → (messages, http); each one must have been deleted from the queue."""
    http = FakeHttp(notes)
    p = ga(http, tmp_path)
    out = [m for _ in notes for m in p.receive(roles={OWNER: 'owner', PARTNER: 'partner'})]
    assert len([c for c in http.calls if c[0] == 'DELETE']) == len(notes)
    return out, http


def test_green_group_owner_tag_reaches_the_agent(gate, tmp_path):
    from whatsapp import worker
    (m,), _ = pull(tmp_path, gnote(1, f'@{BOT} מה מחכה לי?'))
    assert m == {'bridge': True, 'via': 'green_api', 'id': 'M1', 'chat': GROUP, 'group': True, 'role': 'owner',
                 'from': OWNER, 'sender': [OWNER], 'type': 'text', 'text': 'מה מחכה לי?', 'reply_to': '',
                 'context': '', 'targets': []}
    assert worker.trusted_role(m) == 'owner'
    m['from'], m['sender'] = STRANGER, [STRANGER]              # the worker checks the person again, not the group
    assert worker.trusted_role(m) == 'contact'
    (m,), _ = pull(tmp_path, gnote(2, f'@{BOT_LID} שלום'))     # WhatsApp may write the bot's LID in the tag
    assert m['text'] == 'שלום'


def test_green_group_untagged_is_ignored_and_kept_only_as_context(gate, tmp_path):
    out, _ = pull(tmp_path, gnote(1, 'סתם הודעה'), gnote(2, f'@{STRANGER} ראית?'), gnote(3, 'בוט, מה קורה?'),
                  gnote(4, 'נפגשים בשש', sender=f'{FRIEND}@c.us'))
    assert out == []
    (m,), _ = pull(tmp_path, gnote(5, 'נפגשים בשש', sender=f'{FRIEND}@c.us'), gnote(6, f'@{BOT} תסכם'))
    assert m['id'] == 'M6' and 'Dana: נפגשים בשש' in m['context']


def test_green_group_unknown_sender_is_ignored(gate, tmp_path, monkeypatch):
    """A tag from anyone but the owner does nothing, and nobody is enrolled from a group."""
    from whatsapp import bridge
    monkeypatch.setenv('WA_PAIR_SECRET', 'pair-me-0000')
    no_sender, as_group = gnote(4, f'@{BOT} היי', sender=''), gnote(5, f'@{BOT} היי', sender=GROUP)
    out, http = pull(tmp_path, gnote(1, f'@{BOT} תסכם', sender=f'{STRANGER}@c.us'),
                     gnote(2, f'@{BOT} תסכם', sender=f'{PARTNER}@c.us'),
                     gnote(3, 'pair-me-0000', sender=f'{STRANGER}@c.us'), no_sender, as_group,
                     gnote(6, f'@{BOT} היי', sender=f'{BOT}@c.us'))
    assert out == [] and not [c for c in http.calls if c[0] == 'POST']
    assert not bridge.ALLOWED_FILE.exists()
    roles = {OWNER: 'owner', GROUP: 'owner'}                   # even an allowlisted group id gives its members nothing
    assert parse(gnote(7, f'@{BOT} תסכם', sender=f'{STRANGER}@c.us')['body'], roles, ga(FakeHttp())) is None


def test_green_group_off_forwarded_edited_or_old_is_ignored(gate, tmp_path):
    fw = gnote(1, '', kind='extendedTextMessage', extendedTextMessageData={'text': f'@{BOT} תסכם', 'isForwarded': True})
    ed = gnote(2, '', kind='editedMessage', editedMessageData={'textMessage': f'@{BOT} תסכם', 'stanzaId': 'S1'})
    fw_file = gnote(3, '', kind='imageMessage', fileMessageData={'caption': f'@{BOT} מה זה', 'isForwarded': True})
    out, _ = pull(tmp_path, fw, ed, fw_file, gnote(4, f'@{BOT} תסכם', age=3600), gnote(5, f'@{BOT} תסכם', chat=OTHER_GROUP))
    assert out == []
    (m,), _ = pull(tmp_path, gnote(6, f'@{BOT} תפעיל כאן', chat=OTHER_GROUP))     # the one request that turns a group on
    assert m['text'] == 'תפעיל כאן' and m['chat'] == OTHER_GROUP
    gate(on=False)
    assert pull(tmp_path, gnote(7, f'@{BOT} תסכם'))[0] == []


def test_green_group_quoted_reply(gate, tmp_path):
    theirs = {'stanzaId': 'S1', 'participant': f'{FRIEND}@c.us', 'typeMessage': 'textMessage', 'textMessage': 'טקסט'}
    (m,), _ = pull(tmp_path, greply(1, f'@{BOT} מה דעתך?', theirs))
    assert (m['type'], m['text'], m['reply_to'], m['targets']) == ('text', 'מה דעתך?', 'S1', [FRIEND])
    mine = {**theirs, 'participant': f'{BOT}@c.us'}
    assert pull(tmp_path, greply(2, 'ומה עוד?', mine))[0] == []                   # a reply to the bot is not a tag
    assert pull(tmp_path, greply(3, f'@{BOT} כן', mine, sender=f'{STRANGER}@c.us'))[0] == []


def test_green_group_reply_to_a_file_reads_that_file(gate, tmp_path):
    q = {'stanzaId': 'S5', 'participant': f'{FRIEND}@c.us', 'typeMessage': 'imageMessage', 'downloadUrl': ''}
    (m,), http = pull(tmp_path, greply(1, f'@{BOT} מה כתוב כאן?', q))
    assert m['type'] == 'image' and m['text'] == 'מה כתוב כאן?' and Path(m['media']).parent == tmp_path
    assert [c[2] for c in http.calls if 'downloadFile' in c[1]] == [{'chatId': GROUP, 'idMessage': 'S5'}]
    (m,), http = pull(tmp_path, greply(2, f'@{BOT} מה הוא אמר?', {**q, 'typeMessage': 'audioMessage'}))
    assert m['type'] == 'text' and 'media' not in m                               # a friend's voice never becomes a command


def test_green_group_friend_and_debate(gate, tmp_path):
    """The two people the owner can let in are known by their sender id; the answer can quote the friend's message."""
    gate(friends={GROUP: {'on': True, 'allow': [FRIEND]}})
    out, _ = pull(tmp_path, gnote(1, 'איך מקימים?', sender=f'{FRIEND}@c.us'), gnote(2, 'איך מקימים?', sender=f'{STRANGER}@c.us'))
    (m,) = out
    assert m['role'] == 'group_friend' and m['participant'] == f'{FRIEND}@s.whatsapp.net' and m['sender'] == [FRIEND]
    assert not m['tagged'] and not m['reply_to_bot']
    q = {'stanzaId': 'S1', 'participant': f'{BOT}@c.us', 'typeMessage': 'textMessage'}
    assert pull(tmp_path, greply(3, 'ואז?', q, sender=f'{FRIEND}@c.us'))[0][0]['reply_to_bot']
    gate(sessions={GROUP: {'target': [FRIEND], 'until': time.time() + 600}})
    (m,), _ = pull(tmp_path, gnote(4, 'לא נכון', sender=f'{FRIEND}@c.us'))
    assert m['role'] == 'group_member' and m['debate'] and m['text'] == 'לא נכון'


def test_green_network_errors_never_carry_the_token(tmp_path, caplog):
    """A requests error quotes the URL, and the URL holds the token: not in the log, a receipt or the error itself."""
    class Down:
        def _fail(self, url, **_):
            raise OSError(f'Max retries exceeded with url: {url}')
        get = post = delete = _fail
    p = ga(Down(), tmp_path)
    assert p.status() == 'unknown' and p.own_ids() == set() and p.file_url(GROUP, 'S1') == ''
    f = tmp_path / 'a.pdf'
    f.write_bytes(b'x')
    receipts = [base.deliver(p, {'to': OWNER, 'text': 'hi'}),
                base.deliver(p, {'to': OWNER, 'kind': 'image', 'path': str(f)})]
    errors = []
    for call in (p.receive, lambda: p.ack(1)):
        with pytest.raises(RuntimeError) as e:
            call()
        errors.append(repr(e.getrepr(style='long')) + str(e.value))
        assert e.value.__context__ is None
    assert not any(r['ok'] for r in receipts)
    assert p.download(f'https://dl.example.test/{TOKEN}', 'M1', 'a.jpg') == ''
    assert TOKEN not in caplog.text + json.dumps(receipts) + ''.join(errors)


def test_green_status_feeds_the_link_watch(tmp_path):
    assert ga(FakeHttp()).status() == 'connected'
    base.write_status('connected', tmp_path, 123.0)
    assert json.loads((tmp_path / 'status.json').read_text()) == {'connected': 123.0}


def test_green_requires_credentials():
    with pytest.raises(ValueError):
        GreenApiProvider('', '', session=FakeHttp())


def test_providers_import_with_stdlib_only():
    """The bridge's sandbox has neither requests nor the project: base and linked_device must not import them."""
    import ast
    root = Path(green_api.__file__).parent
    for name in ('__init__.py', 'base.py', 'linked_device.py'):
        tree = ast.parse((root / name).read_text(encoding='utf-8'))
        mods = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level}
        assert not mods & {'requests', 'whatsapp', 'agent', 'utils', 'dotenv', 'neonize'}, (name, mods)
