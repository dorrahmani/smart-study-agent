"""
utils/sender_quota.py — what one person who isn't the owner can make the bot spend. Two deterministic gates, no model:

    admit(role, sender)        every message of a non-owner, in the worker before anything runs
    take_call(role, sender)    every paid model call made while answering a non-owner (utils/budget.gate), per sender a
                               day and per 10 minutes, and the $ of all of them together
    charge(...)                after the call: its real tokens (or a flat estimate) count against the $ caps

Plus clip() (their text is cut before any prompt) and media_ok() (no transcription / vision of a big file).
The owner and background work ('system') are never counted here; their caps are utils/budget.
Hitting a cap → one quiet notice to the owner per sender per day. Phones are stored hashed. An unreadable state file
starts again: a cap, not the security boundary (that is: these roles reach no tool and no private data, agent/core.handle).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / 'data' / 'sender_quota.json'

WINDOW_S = 600                                   # the short window: 10 minutes
# role: (model calls a day, calls per 10 min, messages a day, messages per 10 min) — per sender
LIMITS = {
    'partner': (100, 25, 150, 20),               # semi-trusted: calendar proposals, shared lists, relay
    'friend': (20, 6, 40, 8),
    'contact': (20, 6, 30, 8),
    'group_member': (20, 6, 60, 10),
    'group_friend': (20, 6, 60, 10),
}
DEFAULT_LIMITS = (10, 4, 20, 5)                  # any other non-owner role
POOL_USD_DAY = 0.20                              # all non-owners except the partner, together
PARTNER_USD_DAY = 0.30                           # the partner, on their own
EST_CALL_USD = 0.003                             # a call whose response carries no usage
GROUNDED_USD = 0.035                             # a call with a tool (Google Search grounding is billed per call)
TEXT_MAX = {'partner': 3000}
TEXT_MAX_DEFAULT = 1000
MEDIA_MAX_BYTES = {'voice': 1_000_000, 'image': 5_000_000, 'document': 0}   # ~6-8 min of a voice note; no documents
EXEMPT = ('owner', 'system', '', None)
LABEL = {'partner': 'בן/בת הזוג', 'contact': 'איש קשר', 'friend': 'חבר שהזמנת', 
         'group_member': 'חבר בקבוצה', 'group_friend': 'חבר בקבוצה'}
_lock = threading.Lock()
_FORCE = False                                   # tests turn it on; the test runner itself (SSA_TESTING=1) is off


def enabled() -> bool:
    return _FORCE or os.environ.get('SSA_TESTING') != '1'


def exempt(role) -> bool:
    return role in EXEMPT


def _key(role: str, sender: str) -> str:
    return f"{role}:{hashlib.sha256((sender or '?').encode()).hexdigest()[:12]}"


def _load(path: Path | None, day: str) -> dict:
    try:
        d = json.loads((path or STATE).read_text(encoding='utf-8'))
        if isinstance(d, dict) and d.get('day') == day:
            d.setdefault('senders', {})
            return d
    except (OSError, ValueError):
        pass
    return {'day': day, 'senders': {}, 'pool_usd': 0.0, 'partner_usd': 0.0, 'alerted': []}


def _save(d: dict, path: Path | None) -> None:
    p = path or STATE
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix('.tmp')
        tmp.write_text(json.dumps(d), encoding='utf-8')
        os.replace(tmp, p)
    except OSError:
        pass


def _row(d: dict, role: str, sender: str) -> dict:
    r = d['senders'].setdefault(_key(role, sender), {})
    for k in ('calls', 'msgs'):
        r.setdefault(k, 0)
    for k in ('call_ts', 'msg_ts'):
        r.setdefault(k, [])
    r.setdefault('usd', 0.0)
    return r


def _recent(ts: list, now: float) -> list:
    return [t for t in ts if now - t < WINDOW_S]


def _alert(d: dict, role: str, sender: str, why: str, now: float, send=None) -> None:
    """Once per sender per day; low priority, held in quiet hours by utils/notify."""
    k = _key(role, sender) if role != 'pool' else 'pool'
    if k in d['alerted']:
        return
    d['alerted'].append(k)
    tail = f" ({str(sender).split('@')[0][-4:]})" if sender and role != 'pool' else ''
    who = 'כל מי שאינו אתה' if role == 'pool' else LABEL.get(role, 'מישהו') + tail
    text = f'🛡️ {who} הגיע/ה היום למכסת השימוש בבוט ({why}). מה שמעבר למכסה לא נענה ולא הועבר, וכלום לא נשלח בשמך.'
    try:
        if send is not None:
            send(text)
        else:
            from utils.notify import notify
            notify(text, key=f"quota:{k}:{d['day']}", priority='low')
    except Exception as e:                              # an alert never breaks the turn
        print(f'  ⚠️ quota alert: {e!r}'[:200])


def admit(role: str, sender: str, now: float | None = None, path: Path | None = None, send=None) -> bool:
    """One more message from this non-owner, or False (past the day / 10-minute cap: nothing runs, nothing is sent)."""
    if exempt(role) or not enabled():
        return True
    now = now or time.time()
    _, _, day_n, win_n = LIMITS.get(role, DEFAULT_LIMITS)
    with _lock:
        d = _load(path, date.fromtimestamp(now).isoformat())
        r = _row(d, role, sender)
        r['msg_ts'] = _recent(r['msg_ts'], now)
        if r['msgs'] >= day_n or len(r['msg_ts']) >= win_n:
            r['blocked'] = r.get('blocked', 0) + 1
            _alert(d, role, sender, f'{day_n} הודעות ביום' if r['msgs'] >= day_n else f'{win_n} הודעות ב-10 דקות',
                   now, send)
            _save(d, path)
            return False
        r['msgs'] += 1
        r['msg_ts'].append(now)
        _save(d, path)
    return True


def take_call(role: str, sender: str, now: float | None = None, path: Path | None = None, send=None) -> str | None:
    """Before a paid model call made for a non-owner → None (counted) or why it is refused."""
    if exempt(role) or not enabled():
        return None
    now = now or time.time()
    day_n, win_n, _, _ = LIMITS.get(role, DEFAULT_LIMITS)
    with _lock:
        d = _load(path, date.fromtimestamp(now).isoformat())
        r = _row(d, role, sender)
        r['call_ts'] = _recent(r['call_ts'], now)
        why = None
        if role == 'partner' and d.get('partner_usd', 0.0) >= PARTNER_USD_DAY:
            why = f'${PARTNER_USD_DAY:.2f} ביום'
        elif role != 'partner' and d.get('pool_usd', 0.0) >= POOL_USD_DAY:
            why = f'${POOL_USD_DAY:.2f} ביום לכולם יחד'
        elif r['calls'] >= day_n:
            why = f'{day_n} קריאות למודל ביום'
        elif len(r['call_ts']) >= win_n:
            why = f'{win_n} קריאות למודל ב-10 דקות'
        if why:
            pool = role != 'partner' and why.endswith('לכולם יחד')
            _alert(d, 'pool' if pool else role, '' if pool else sender, why, now, send)
            _save(d, path)
            return why
        r['calls'] += 1
        r['call_ts'].append(now)
        _save(d, path)
    return None


def cost_of(model: str, resp, kw: dict | None = None) -> float:
    """What one call cost: its usage at list price (utils/usage_tracker), else a flat estimate; + grounding's fee."""
    usd = EST_CALL_USD
    try:
        um = getattr(resp, 'usage_metadata', None)
        if um is not None:
            from utils.usage_tracker import _estimate_cost
            in_t = int(getattr(um, 'prompt_token_count', 0) or 0)
            out_t = int(getattr(um, 'candidates_token_count', 0) or 0) + int(getattr(um, 'thoughts_token_count', 0) or 0)
            usd = max(_estimate_cost(model or '', in_t, out_t), 0.0) or EST_CALL_USD
    except Exception:
        pass
    cfg = (kw or {}).get('config')
    if cfg is not None and getattr(cfg, 'tools', None):
        usd += GROUNDED_USD
    return usd


def charge(role: str, sender: str, usd: float, now: float | None = None, path: Path | None = None) -> None:
    if exempt(role) or not enabled():
        return
    now = now or time.time()
    with _lock:
        d = _load(path, date.fromtimestamp(now).isoformat())
        r = _row(d, role, sender)
        r['usd'] = round(r['usd'] + usd, 6)
        k = 'partner_usd' if role == 'partner' else 'pool_usd'
        d[k] = round(float(d.get(k) or 0.0) + usd, 6)
        _save(d, path)


def clip(role: str, text: str) -> str:
    """A non-owner's text, cut before it reaches any prompt (tokens are money)."""
    if exempt(role) or not text:
        return text or ''
    return text[:TEXT_MAX.get(role, TEXT_MAX_DEFAULT)]


def media_ok(role: str, kind: str, path) -> bool:
    """A non-owner's voice note / image is heard or read only under a small size; a document never."""
    if exempt(role):
        return True
    cap = MEDIA_MAX_BYTES.get(kind, 0)
    if not cap or not path:
        return False
    try:
        return Path(path).stat().st_size <= cap
    except (OSError, TypeError, ValueError):
        return True                                  # no file: nothing to send anywhere, the reader fails on its own
