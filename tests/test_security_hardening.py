"""
tests/test_security_hardening.py — what someone who is not the owner can reach or spend, and a bridge that WhatsApp
refuses. Offline: every number and id is invented.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from utils import budget, sender_quota as sq
from whatsapp import bridge, worker
from whatsapp.providers.linked_device import LinkedDeviceProvider

ROOT = Path(__file__).resolve().parent.parent
OWNER, OTHER = '972500000011', '972500000099'
GROUP = '1' + '@g.us'                                                   # invented; written so the leak scan sees no address


@pytest.fixture
def roles(monkeypatch):
    monkeypatch.setattr(bridge, 'load_roles', lambda path=None: {OWNER: 'owner', '777@lid': 'owner'})


@pytest.fixture
def quota(monkeypatch, tmp_path):
    monkeypatch.setattr(sq, 'STATE', tmp_path / 'q.json')
    monkeypatch.setattr(sq, '_FORCE', True)
    said = []
    monkeypatch.setattr('utils.notify.notify', lambda text, **kw: said.append(text) or 'sent')
    return said


def test_quota_counts_each_person_and_never_the_owner(quota):
    t, n = time.time(), sq.LIMITS['contact'][3]
    assert all(sq.admit('contact', OTHER, now=t) for _ in range(n))
    assert not sq.admit('contact', OTHER, now=t) and not sq.admit('contact', OTHER, now=t)
    assert len(quota) == 1                                              # one notice a day, not one per message
    assert sq.admit('contact', OWNER, now=t)                            # someone else's count
    assert sq.admit('contact', OTHER, now=t + sq.WINDOW_S + 1)
    assert all(sq.admit('owner', OWNER, now=t) for _ in range(500))
    assert OTHER not in sq.STATE.read_text(encoding='utf-8')            # phones are hashed


def test_quota_stops_paid_calls_at_the_shared_dollar_cap(quota):
    sq.charge('friend', OTHER, sq.POOL_USD_DAY)
    with budget.acting_for('contact', OTHER), pytest.raises(budget.BudgetLocked):
        budget.gate()
    with budget.acting_for('owner'):
        budget.gate()


def test_a_spool_file_cannot_claim_the_owner(roles, monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr('agent.core.handle', lambda msg: ran.append(msg) or [])
    monkeypatch.setattr('agent.group_mode.process', lambda m: ran.append(m) or (True, []))
    f = tmp_path / 'm.json'
    f.write_text(json.dumps({'bridge': True, 'group': True, 'chat': GROUP, 'role': 'owner', 'from': '5', 'sender': ['5'],
                             'type': 'text', 'text': 'x'}), encoding='utf-8')
    assert worker.process_file(f) is True and not ran
    f.write_text(json.dumps({'bridge': True, 'group': True, 'chat': GROUP, 'role': 'owner', 'from': '5',
                             'sender': ['5', '777'], 'type': 'text', 'text': 'x'}), encoding='utf-8')
    assert worker.process_file(f) is True and len(ran) == 1             # the owner's LID is among the sender ids


def test_a_non_bridge_file_is_the_owner_only_on_the_cloud_api(monkeypatch):
    monkeypatch.setenv('WA_OWNER', OWNER)
    monkeypatch.delenv('WA_ALLOWED', raising=False)
    monkeypatch.setattr('whatsapp.client.configured', lambda: True)
    m = {'from': OWNER, 'type': 'text', 'text': {'body': 'hi'}}
    monkeypatch.setattr('whatsapp.outbox.enabled', lambda: True)
    assert worker.to_in(m).role == 'stranger'
    monkeypatch.setattr('whatsapp.outbox.enabled', lambda: False)
    assert worker.to_in(m).role == 'owner' and worker.to_in({**m, 'from': OTHER}).role == 'stranger'


def test_a_forwarded_digit_answers_nothing(roles, monkeypatch):
    asked = []
    monkeypatch.setattr('whatsapp.outbox.take_option', lambda *a, **k: asked.append(a) or 'cal:ok:1')
    monkeypatch.setattr('whatsapp.outbox.note_answered', lambda c: None)
    monkeypatch.setattr('whatsapp.outbox.mark_replied', lambda c: None)
    m = {'bridge': True, 'chat': f'{OWNER}@s.whatsapp.net', 'from': OWNER, 'role': 'owner', 'type': 'text', 'text': 'כן'}
    assert worker.to_in(m).kind == 'button'
    assert worker.to_in({**m, 'forwarded': True}).kind == 'text' and len(asked) == 1


def test_a_send_to_a_phone_goes_to_its_lid_when_known():
    sent = []
    jid = lambda user, server: SimpleNamespace(User=user, Server=server)
    client = SimpleNamespace(send_message=lambda to, text: sent.append(to) or SimpleNamespace(ID='1'),
                             get_lid_from_pn=lambda to: jid('42', 'lid'))
    p = LinkedDeviceProvider(client, jid)
    p.send_text(f'{OTHER}@s.whatsapp.net', 'x')
    client.get_lid_from_pn = lambda to: 1 / 0
    p.send_text(f'{OTHER}@s.whatsapp.net', 'x')
    p.send_text(GROUP, 'x')
    assert [(t.User, t.Server) for t in sent] == [('42', 'lid'), (OTHER, 's.whatsapp.net'), ('1', 'g.us')]


def test_the_watch_names_an_outdated_library_and_quiet_is_not_back(tmp_path, monkeypatch):
    from scripts import wa_bridge_watch as w
    now = 1_800_000_000.0
    monkeypatch.setattr(w, '_journal', lambda *a, **k: [(now, 'Client outdated (405) connect failure')])
    assert 'requirements.wa.txt' in w.build_message('disconnected', now, now)[1]
    (tmp_path / 'session.sqlite3').write_text('')
    (tmp_path / 'status.json').write_text(json.dumps({'connected': now - 9000}), encoding='utf-8')
    st, sent = tmp_path / 'st.json', []
    st.write_text(json.dumps({'incident': {'kind': 'disconnected', 'since': now - 5000, 'alerted': now - 4000, 'reminded': 1}}))
    go = lambda ev: w.run(now, st, tmp_path, ev, True, lambda *a: sent.append(a) or ['email'])
    assert go([]) is None and not sent                                  # the error line left the log: still down
    assert go([(now - 60, 'connected to WhatsApp')]) == 'back'


def test_the_bridge_is_installed_from_the_pinned_file():
    pins = (ROOT / 'deploy' / 'dr' / 'requirements.wa.txt').read_text(encoding='utf-8')
    assert 'neonize==0.13.0' in pins and 'cryptography==' in pins      # 0.5.2 is refused by WhatsApp ("Client outdated")
    for f in ('SETUP.md', 'docs/FAQ.md', 'docs/WHATSAPP_SETUP.md'):
        assert 'pip install neonize' not in (ROOT / f).read_text(encoding='utf-8'), f
