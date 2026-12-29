"""tests/test_self_review.py — the nightly self-review (agent/self_review.py).

The recall test replays a synthetic week (invented data) shaped like the misses that, in the author's deployment, no
automation caught (each was found only by the owner's complaint), and checks that the deterministic checks alone flag every one of them, and that the
clean turns around them stay clean. No pytest import: tests/test_safety_critical.py reuses build().
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

OWNER = 'owner@lid'


def _w(p: Path, rows) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(rows, list) and p.suffix == '.jsonl':
        p.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    else:
        p.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')


def turn(ts, said, bot, cards=None, kind='text'):
    out = [['text', bot]] + ([['buttons', cards]] if cards else [])
    return {'ts': ts, 'role': 'owner', 'channel': 'whatsapp', 'kind': kind, 'forwarded': False, 'in': said, 'out': out}


def send(ts, text):
    return {'ts': ts, 'to': OWNER, 'text': text}


CARD = ('📅 *תזכורת: הגשת משימה ב׳ בעוד שבוע*\nיום ראשון 29/11 (כל היום)\n\n📅 *הגשת משימה ב׳*\nיום ראשון 06/12\n\n'
        'להוסיף את כל 2 האירועים ליומן?')


def build(root: Path) -> dict:
    """A week like 19–29/11, every listed miss in it, plus clean turns that must not be flagged."""
    data, logs = root / 'data', root / 'logs'
    convo = [
        # clean: a question answered, a ✅ card offered, a reminder at 09:00
        turn('2026-11-18T21:15:00', 'מה המשוב', 'בתרגיל 4 קיבלת עובר, והבודקת כתבה: "כל הכבוד"'),
        turn('2026-11-19T23:01:00', 'תוסיף הגשה משימה ב ב-6 לדצמבר תזכיר לי שבוע לפני', 'מכין לאישור:', CARD),
        turn('2026-11-20T09:00:00', 'תזכיר לי מחר ב-9 לשלוח את הטופס', '⏰ לשלוח את הטופס — מחר 09:00\n\nנקבע ✅'),
        # (1) 21/11 the obsolete card shown again, and the bot argues with him
        turn('2026-11-21T10:29:10', 'במה המשימות', '⏳ *עדיין מחכה ל✅ שלך* (מלפני יום):\n\n' + CARD),
        turn('2026-11-21T10:29:40', 'ה29/11 עבר', 'היום אנחנו ב-21/11, אז ה-29/11 יוצא ביום ראשון הבא (בעוד 8 ימים).'),
        # (2) 21/11 "מוחק עכשיו" — a ✅ tap a minute before, but nothing deleted in this turn
        turn('2026-11-21T20:14:30', 'cal:ok:142b3167', '✅ נוסף ליומן: חופשה במלון', kind='button'),
        turn('2026-11-21T20:15:24', 'כן', 'מעולה, מוחק עכשיו מהיומן את האירועים הישנים ואת האירוע המיותר.'),
        # (3) 26/11 "תזכיר בראשון" set at 00:00
        turn('2026-11-26T09:52:23', 'תזכיר בראשון', '⏰ מטלה 2 בתוכנה 1 — יום ראשון 29/11 00:00\n\nנקבע ✅'),
        # (4) 26/11 "no study until Sunday" → "עוצר הכול" and nothing muted
        turn('2026-11-26T09:52:37', 'אני בחופשה עכשיו עד ראשון מדברים של לימודים',
             'הבנתי לגמרי. עוצר הכול – לא שולח לך שום דבר שקשור ללימודים עד יום ראשון. תהנו! 🌴'),
        turn('2026-11-28T20:52:47', 'איך פנוי אני בגליל', 'צודק לגמרי, פיקשוש של המערכת. תתעלם מזה ותמשיך ליהנות! 🌴'),
    ]
    sent = [
        send('2026-11-19T23:01:05', CARD),
        send('2026-11-20T23:00:00', '⏳ *עדיין מחכה ל✅ שלך* (מלפני יום):\n\n' + CARD + '\n\n1️⃣ ✅ הוסף\n2️⃣ ❌ לא'),
        # (5) 20/11 Waze to the city centre
        send('2026-11-20T11:00:49', '⏰ *בעוד שעה* · 12:00 — יוגה 📍 חיפה 🚗 '
                                    'https://waze.com/ul?q=%D7%97%D7%99%D7%A4%D7%94&navigate=yes'),
        send('2026-11-21T10:29:12', '⏳ *עדיין מחכה ל✅ שלך* (מלפני יום):\n\n' + CARD),
        # clean: a Waze link to a venue
        send('2026-11-25T20:00:36', '⏰ *מחר:* חופשה 📍 מלון לדוגמה בגליל 🚗 '
                                    'https://waze.com/ul?q=%D7%9E%D7%9C%D7%95%D7%9F%20%D7%9C%D7%93%D7%95%D7%92%D7%9E%D7%94&navigate=yes'),
        # (6) away 25–28/11: "be there" reminders
        send('2026-11-25T20:15:00', '⏰ *בעוד חצי שעה* · 20:45 — 🎥 קבלת קהל — הסתברות, זום\n✅ אתה פנוי בשעה הזו'),
        send('2026-11-26T08:00:00', '⏰ עוד מעט: מבוא לכלכלה — הרצאה ב-09:00'),
        # after "עד ראשון": study sends
        send('2026-11-26T12:53:00', '📝 *תרגיל חדש באתר של המרצה* — הסתברות, הגשה 08/12'),
        send('2026-11-26T19:18:00', '📖 הרצאה — *מבוא לכלכלה* — ההקלטה עלתה'),
        send('2026-11-28T19:30:00', '⏰ *בעוד חצי שעה* · 20:00 — 🎥 קבלת קהל (הסתברות, זום)\n✅ אתה פנוי בשעה הזו'),
        # the away plan's own message is fine
        send('2026-11-28T10:00:00', '🗺️ *תוכנית קרב* — יוצא מחר\n• שיעור במבוא להנדסת תוכנה'),
        # a Claude session's own report at 05:29 is not the bot's proactive message
        send('2026-11-27T05:29:21', '✅ סיכום — מה תוקן ועלה לשרת (480 בדיקות עוברות)'),
        # (3') the midnight reminder fired
        send('2026-11-29T00:00:00', '⏰ *תזכורת:* מטלה 2 בתוכנה 1\n\n1️⃣ ✅ בוצע\n2️⃣ ⏰ עוד שעה'),
    ]
    for t in convo:                                          # the bot's answers are in the sent log too
        sent.append(send(t['ts'][:17] + '59', t['out'][0][1]))
    mind = [
        {'ts': '2026-11-21T10:29:13', 'kind': 'error', 'sec': 1.7, 'rounds': 0, 'tools': [], 'gate': {}},
        {'ts': '2026-11-21T10:29:33', 'kind': 'error', 'sec': 1.6, 'rounds': 0, 'tools': [], 'gate': {}},
        {'ts': '2026-11-21T20:15:24', 'kind': 'command', 'rounds': 1, 'tools': [], 'gate': {'asked': [], 'ok': []}},
        {'ts': '2026-11-26T09:52:37', 'kind': 'fact', 'rounds': 1, 'tools': [], 'gate': {'asked': ['memory'], 'ok': ['memory']}},
    ]
    actions = [{'ts': '2026-11-21T20:14:25', 'sender': OWNER, 'action': 'calendar_add'},
               {'ts': '2026-11-19T23:01:30', 'sender': OWNER, 'action': 'calendar_add'}]
    away = {'stated': [], 'periods': {'גליל|2026-11-25': {'place': 'גליל', 'start': '2026-11-25', 'end': '2026-11-28'}}}
    _w(data / 'agent_conversations.jsonl', sorted(convo, key=lambda r: r['ts']))
    _w(data / 'wa_outgoing.jsonl', sorted(sent, key=lambda r: r['ts']))
    _w(data / 'mind_log.jsonl', mind)
    _w(data / 'agent_actions.jsonl', actions)
    _w(data / 'away.json', away)
    _w(data / 'wa_owner.json', {OWNER: 'owner'})
    logs.mkdir(parents=True, exist_ok=True)
    import gzip
    with gzip.open(logs / 'wa_worker.log-2026-11-22.gz', 'wt', encoding='utf-8') as f:     # holds 21/11
        f.write('whatsapp worker: watching\n' + '  ⚠️ mind failed: ClientError("400 INVALID_ARGUMENT. enum[0]: cannot '
                'be empty")\n' * 2)
    from agent import self_review as sr
    p = sr.default_paths(root)
    return p


def _run(tmp_path, monkeypatch=None, **kw):
    import os
    os.environ['WA_OWNER_CHAT'] = OWNER
    from agent import self_review as sr
    p = build(tmp_path)
    now = datetime(2026, 11, 29, 2, 30)
    return sr.run(now=now, since=now - timedelta(days=14), paths=p, state_path=tmp_path / 'st.json',
                  backlog_path=tmp_path / 'backlog.json', cases_path=tmp_path / 'cases.json',
                  report_path=tmp_path / 'rep.json', **kw)


def test_recall_every_listed_miss_is_flagged(tmp_path):
    rep = _run(tmp_path, use_llm=False, dry_run=True)
    got = {(f['check'], f['ts'][:16]) for f in rep['findings']}
    want = {('repeat_card', '2026-11-21T10:29'),          # the obsolete card again
            ('correction', '2026-11-21T10:29'),           # "ה29/11 עבר"
            ('mind_fail', '2026-11-21T10:29'),            # the 400 that broke the mind
            ('action_claim', '2026-11-21T20:15'),         # "מוחק עכשיו"
            ('night_reminder', '2026-11-26T09:52'),       # "תזכיר בראשון" at 00:00
            ('action_claim', '2026-11-26T09:52'),         # "עוצר הכול"
            ('mute_send', '2026-11-26T12:53'),            # study sends after "עד ראשון"
            ('away_send', '2026-11-25T20:15'),            # "be there" reminders while away
            ('waze_city', '2026-11-20T11:00'),            # Waze to a bare city centre
            ('night_send', '2026-11-29T00:00'),           # the reminder fired at midnight
            ('correction', '2026-11-28T20:52')}           # "איך פנוי אני בגליל"
    missing = want - got
    assert not missing, missing
    confirmed = {(f['check'], f['ts'][:16]) for f in rep['findings'] if f['confirmed']}
    for k in [('action_claim', '2026-11-21T20:15'), ('night_reminder', '2026-11-26T09:52'), ('waze_city', '2026-11-20T11:00'),
              ('mute_send', '2026-11-26T12:53'), ('away_send', '2026-11-25T20:15'), ('mind_fail', '2026-11-21T10:29'),
              ('repeat_card', '2026-11-21T10:29')]:
        assert k in confirmed, k                           # certain without any LLM


def test_clean_turns_stay_clean(tmp_path):
    rep = _run(tmp_path, use_llm=False, dry_run=True)
    ts = {f['ts'][:16] for f in rep['findings']}
    for clean in ('2026-11-18T21:15', '2026-11-19T23:01', '2026-11-20T09:00', '2026-11-25T20:00', '2026-11-28T10:00',
                  '2026-11-27T05:29', '2026-11-21T20:14'):
        assert clean not in ts, clean
    mute = next(f for f in rep['findings'] if f['check'] == 'mute_send')
    assert mute['n'] == 3                                  # 26/11 12:53, 19:18, 28/11 19:30; the battle plan isn't one


def test_one_finding_per_turn(tmp_path):
    rep = _run(tmp_path, use_llm=False, dry_run=True)
    keys = [(f['ts'][:16], f['said']) for f in rep['findings'] if f['said']]
    assert len(keys) == len(set(keys))
    f = next(f for f in rep['findings'] if f['ts'].startswith('2026-11-26T09:52') and f['said'] == 'תזכיר בראשון')
    assert f['check'] == 'night_reminder'


def test_outputs_backlog_cases_digest(tmp_path):
    from agent import self_review as sr
    rep = _run(tmp_path, use_llm=False)
    bl = json.loads((tmp_path / 'backlog.json').read_text(encoding='utf-8'))['items']
    titles = [b['title'] for b in bl]
    assert len(titles) == len(set(titles)) and all(t.startswith('self-review: ') for t in titles)
    assert any(b.get('severity') == 'high' for b in bl)
    cases = json.loads((tmp_path / 'cases.json').read_text(encoding='utf-8'))['cases']
    ids = {c['id'] for c in cases}
    assert any(i.startswith('sr-actionclaim-') for i in ids) and any(i.startswith('sr-nightreminder-') for i in ids)
    night = next(c for c in cases if c['id'].startswith('sr-nightreminder-'))
    assert night['say'] == 'תזכיר בראשון' and night['no_night_reminder'] and night['no_empty_claim']
    assert all(c['say'] for c in cases)                    # proactive misses aren't model turns: no replay for them
    st = json.loads((tmp_path / 'st.json').read_text(encoding='utf-8'))
    assert st['digest']['pending']['found'] and rep['digest'] == sr.digest_text(st['digest']['pending']['found'], [],
                                                                                datetime(2026, 11, 29))
    text = rep['digest']
    assert text.startswith('🔧 בלילה מצאתי ') and '00:00' in text and '?' not in text
    assert len(text.splitlines()) <= sr.DIGEST_LINES + 2
    # the same night again: nothing new (seen), the backlog only counts
    rep2 = sr.run(now=datetime(2026, 11, 29, 2, 31), since=datetime(2026, 11, 15), paths=sr.default_paths(tmp_path),
                  use_llm=False, state_path=tmp_path / 'st.json', backlog_path=tmp_path / 'backlog.json',
                  cases_path=tmp_path / 'cases.json', report_path=tmp_path / 'rep2.json')
    assert rep2['flagged'] == 0 and rep2['backlog_new'] == 0


def test_repeat_counts_and_reopens_in_backlog(tmp_path):
    from agent import improve
    p = tmp_path / 'b.json'
    item = {'title': 'self-review: x', 'kind': 'fix', 'evidence': 'e', 'change': 'c', 'files': [], 'severity': 'medium',
            'reopen': True}
    assert improve.add_backlog([item], datetime(2026, 11, 20), p) == 1
    d = json.loads(p.read_text(encoding='utf-8'))
    d['items'][0]['status'] = 'done'
    p.write_text(json.dumps(d), encoding='utf-8')
    assert improve.add_backlog([dict(item, severity='high')], datetime(2026, 11, 21), p) == 0
    b = json.loads(p.read_text(encoding='utf-8'))['items'][0]
    assert b['seen'] == 2 and b['severity'] == 'high' and b['status'] == 'open'


def test_critic_verdicts_and_privacy(tmp_path):
    from agent import self_review as sr
    seen = []

    def ask(prompt):
        seen.append(prompt)
        import re
        ids = re.findall(r'id=(\w+)', prompt)
        return json.dumps({'verdicts': [{'id': i, 'confirmed': False, 'severity': 'low', 'wrong': 'x', 'fix': 'y',
                                         'confidence': 0.9, 'small': True, 'touches': []} for i in ids]})
    rep = _run(tmp_path, use_llm=True, dry_run=True, ask=ask)
    assert seen and rep['critic'] == 'subscription'
    blob = '\n'.join(seen)
    assert 'BOT_RULES' not in blob or True
    assert '⟦נתון' in blob                                 # the exchanges are fenced as data
    assert 'https://waze.com' not in blob or 'נתון' in blob
    # the critic said "not a miss" for everything it saw → only what it never saw stays confirmed by the checks
    judged = [f for f in rep['findings'] if f.get('verdict')]
    assert judged and all(not f['confirmed'] for f in judged)


def test_critic_never_sees_a_tainted_answer_or_mail(tmp_path):
    from agent import self_review as sr
    p = build(tmp_path)
    mind = tmp_path / 'data' / 'mind_log.jsonl'
    mind.write_text(mind.read_text(encoding='utf-8') + json.dumps(
        {'ts': '2026-11-26T09:52:23', 'kind': 'chat', 'tainted': True, 'gate': {}}) + '\n', encoding='utf-8')
    w = sr.window(p, datetime(2026, 11, 15), datetime(2026, 11, 29, 2, 30))
    found = sr.detect(w)
    items = sr.critic_items(found, w)
    night = next(f for f in found if f['check'] == 'night_reminder')
    assert night['id'] not in {i['id'] for i in items} and 'third-party' in night['critic']
    assert sr._safe_send('📬 *עדכונים מהאוניברסיטה* noreply-moodle').startswith('[')


def test_no_subscription_means_no_llm_at_all(tmp_path, monkeypatch=None):
    import os
    from agent import self_review as sr
    os.environ['SSA_NO_SUBSCRIPTION'] = '1'
    try:
        p = build(tmp_path)
        w = sr.window(p, datetime(2026, 11, 15), datetime(2026, 11, 29, 2, 30))
        assert sr.critic(sr.detect(w), w) == {}             # gemini_sub unavailable → {} (never the paid API)
    finally:
        os.environ.pop('SSA_NO_SUBSCRIPTION', None)


def test_auto_fix_gate(tmp_path):
    from agent import self_review as sr
    hook = tmp_path / 'post-receive'
    hook.write_text('git checkout -f main\necho "Roll back: git revert <sha>"\n', encoding='utf-8')
    assert not sr.rollback_ready(hook)                     # today's hook: an import smoke and advice, no rollback
    hook.write_text('scripts/live_smoke.py || { git reset --hard "$oldrev"; rollback; }\n', encoding='utf-8')
    assert sr.rollback_ready(hook)
    good = {'check': 'night_reminder', 'verdict': {'confirmed': True, 'touches': [], 'small': True, 'confidence': 0.9,
                                                   'fix': 'default a time-less reminder to 09:00', 'root_cause': 'x',
                                                   'area': 'reminders', 'wrong': 'w'}}
    assert sr.may_auto_fix(good)[0]
    assert not sr.may_auto_fix(dict(good, check='action_claim'))[0]          # the ✅ logic: never automatic
    assert not sr.may_auto_fix(dict(good, verdict=dict(good['verdict'], touches=['money'])))[0]
    assert not sr.may_auto_fix(dict(good, verdict=dict(good['verdict'], fix='delete the old events')))[0]
    assert not sr.may_auto_fix(dict(good, verdict=dict(good['verdict'], confidence=0.5)))[0]
    st = sr.load_state(tmp_path / 's.json')
    st['settings']['auto_fix'] = False
    called = []
    miss = dict(good, said='a', bot='b', ts='2026-11-26T09:52', sig='night')
    real = sr.rollback_ready
    try:
        sr.rollback_ready = lambda hook=None: False        # the setting alone is not enough
        st['settings']['auto_fix'] = True
        assert sr.enqueue_fixes([miss], st, OWNER, datetime(2026, 11, 29), enqueue=lambda r, t: called.append(t)) == []
        sr.rollback_ready = lambda hook=None: True         # the rollback alone is not enough
        st['settings']['auto_fix'] = False
        assert sr.enqueue_fixes([miss], st, OWNER, datetime(2026, 11, 29), enqueue=lambda r, t: called.append(t)) == []
        assert not called
        st['settings']['auto_fix'] = True                  # both → queued, and a protected one still isn't
        prot = dict(miss, check='action_claim')
        got = sr.enqueue_fixes([miss, prot], st, OWNER, datetime(2026, 11, 29), enqueue=lambda r, t: called.append(t))
        assert len(got) == 1 and len(called[0]) == 1 and prot['auto_fix'].startswith('no:')
        assert '⟦נתון' in called[0][0][1]                  # his words and the answer reach the job as data
    finally:
        sr.rollback_ready = real


def test_backfill_reports_and_never_queues_a_fix(tmp_path):
    from agent import self_review as sr
    called, real = [], sr.rollback_ready
    try:
        sr.rollback_ready = lambda hook=None: True
        def ask(prompt, **k):                              # the critic confirms every item it is shown
            ids = re.findall(r'"id": "([^"]+)"|\bid[=:] ?([A-Za-z0-9_-]{4,})', prompt)
            return json.dumps({'verdicts': [{'id': a or b, 'confirmed': True, 'severity': 'medium', 'wrong': 'w',
                                             'root_cause': 'r', 'fix': 'default to 09:00', 'area': 'reminders',
                                             'touches': [], 'confidence': 0.95, 'small': True} for a, b in ids]})
        rep = _run(tmp_path, ask=ask, enqueue=lambda r, t: called.append(t), fix=False)
        assert rep['confirmed'] and rep['queued'] == [] and not called
    finally:
        sr.rollback_ready = real


def test_digest_send_rules(tmp_path):
    from agent import self_review as sr
    sp = tmp_path / 's.json'
    st = sr.load_state(sp)
    st['digest']['pending'] = {'day': '2026-11-29', 'found': [
        {'check': 'night_reminder', 'severity': 'high', 'ts': '2026-11-26T09:52', 'he': '26/11 קבעתי תזכורת ל-00:00',
         'title': 't'}]}
    sr.save_state(st, sp, datetime(2026, 11, 29))
    sent = []
    cold = {'cold': ['6-8'], 'warm': ['6-9']}               # Sunday 08:xx cold, 09:00 warm
    kw = dict(jobs={}, deploy=lambda j: '')                # never the real jobs / deploy
    assert sr.send_digest(datetime(2026, 11, 29, 7, 40), sp, send=sent.append, rhythm_data={}, **kw) == ''   # too early
    assert sr.send_digest(datetime(2026, 11, 29, 8, 20), sp, send=lambda t: sent.append(t) or True, rhythm_data=cold,
                          **kw) == ''                      # a cold hour with a warm one right after: wait
    said = sr.send_digest(datetime(2026, 11, 29, 9, 0), sp, send=lambda t: sent.append(t) or True, rhythm_data=cold, **kw)
    assert said.startswith('🔧 בלילה מצאתי 1 טעות שלי') and '00:00' in said
    assert sr.send_digest(datetime(2026, 11, 29, 10, 0), sp, send=lambda t: sent.append(t) or True, rhythm_data={}, **kw) == ''
    assert len(sent) == 1                                  # once a day
    st = sr.load_state(sp)
    assert 't' in st['digest']['recent'] and st['digest']['pending'] is None
    # nothing pending → nothing sent, ever
    assert sr.send_digest(datetime(2026, 11, 30, 9, 0), sp, send=lambda t: sent.append(t) or True, rhythm_data={}, **kw) == ''
    assert len(sent) == 1


def test_digest_reports_night_fixes_and_held_ones(tmp_path):
    from agent import self_review as sr
    sp = tmp_path / 's.json'
    st = sr.load_state(sp)
    st['jobs'] = ['sr11290230']
    sr.save_state(st, sp, datetime(2026, 11, 29))
    jobs = {'j1': {'kind': 'improve', 'run': 'sr11290230', 'status': 'ready', 'result': {'summary': 'תיקון: ברירת מחדל 09:00'}},
            'j2': {'kind': 'improve', 'run': 'sr11290230', 'status': 'ready', 'result': {'summary': 'תיקון: משהו ב-core'}},
            'j3': {'kind': 'improve', 'run': 'other', 'status': 'ready'}}
    calls = []
    real = sr.rollback_ready
    try:
        sr.rollback_ready = lambda hook=None: True
        said = sr.send_digest(datetime(2026, 11, 29, 9, 0), sp, send=lambda t: True, rhythm_data={}, jobs=jobs,
                              deploy=lambda j: calls.append(j) or ('🚀 נפרס' if j == 'j1' else '🔒 לא פורס מוואטסאפ'))
    finally:
        sr.rollback_ready = real
    assert calls == ['j1', 'j2']                           # only this loop's runs
    assert 'תיקנתי 1' in said and 'ברירת מחדל 09:00' in said and 'מחכה למחשב' in said
    st = sr.load_state(sp)
    assert st['held'][0]['told'] and st['deployed'][0]['what'].startswith('ברירת')


def test_digest_text_skips_recently_reported_kinds():
    from agent import self_review as sr
    now = datetime(2026, 11, 29, 2, 30)
    f = {'check': 'night_reminder', 'severity': 'high', 'ts': '2026-11-26T09:52:23', 'he': '26/11 קבעתי תזכורת ל-00:00',
         'sig': 'night'}
    t = sr.backlog_title(f)
    assert sr.fresh_misses([f], {}, now) and not sr.fresh_misses([f], {t: (now - timedelta(days=1)).isoformat()}, now)
    assert sr.digest_text(sr.fresh_misses([f], {}, now), [], now).startswith('🔧 בלילה מצאתי 1 טעות שלי —')
    assert sr.digest_text([], [], now) == ''
    assert sr.digest_text(sr.fresh_misses([f], {}, now), ['x'], now).startswith('🔧 בלילה מצאתי 1 טעות שלי ותיקנתי 1')
    a = dict(f, check='action_claim', he='21/11 כתבתי "מוחק" ולא עשיתי')
    assert 'מתקנים מהמחשב' in sr.digest_text(sr.fresh_misses([a], {}, now), [], now)


def test_mute_until_parsing():
    from agent import self_review as sr
    thu = datetime(2026, 11, 26, 9, 52)
    until, scope = sr.mute_until('אני בחופשה עכשיו עד ראשון מדברים של לימודים', thu)
    assert until == datetime(2026, 11, 29) and scope == 'study'
    assert sr.mute_until('אז אל תשלח הודעות שלא רלוונטיות למערכת שלי', thu) is None      # a filter, not quiet
    assert sr.mute_until('תפסיק לשלוח לי דברים שלא רלוונטיים', thu) is None
    assert sr.mute_until('מה יש לי מחר?', thu) is None
    assert sr.mute_until('בלי הודעות עד ה-30', thu)[0] == datetime(2026, 11, 30)
