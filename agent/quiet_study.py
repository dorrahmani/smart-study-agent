"""
agent/quiet_study.py — while the owner is away, or said "no study until X", nothing about studies reaches him (26/11).

The incident: the owner was away on a trip (data/away.json had the dates) and the 08:00 lecture primer still came
("⏰ עוד מעט: …"). He then wrote "אני בחופשה עכשיו עד ראשון מדברים של לימודים" ("I'm on vacation now, no study talk until
Sunday") and the model promised to stop everything, but nothing was recorded, and two days later an office-hours
reminder said "✅ אתה פנוי בשעה הזו" ("you are free at this hour").

    quiet      a period of data/away.json (his trips / work course: start..end, whole days) or a study mute he stated
               (data/study_mute.json {chat: {until, said, ts}}; "עד ראשון" → until that day 06:00; no end said → 4 days)
    blocked    study-kind proactive messages to him: lecture primers, lesson / office-hours reminders ("אתה פנוי"), new
               summaries / recordings, university digests, new-in-Moodle, new exercises, the weekly study summary, free
               time to study, walks between buildings, catch-up digests of those. NOT: reminders he set, anything 🚨
               about an exam, failures only he can fix, his personal events, his partner's messages.
    deadlines  a deadline nudge goes only when its date is inside the period or ≤ AFTER days after it, and then at
               most one a day (the ladder's urgent h6 / h2 always go).
    gate       blocked(text, now) — called by agent/noise.blocked's callers for the OWNER's chat: the worker's batch,
               utils/notify (cron scripts: the lecture primer, the weekly summary), whatsapp/summary_push, the
               deferred-question release, and agent/catchup's digest.
No LLM. Expires by itself.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MUTE = ROOT / 'data' / 'study_mute.json'
AWAY = None                    # agent/away's state (None = its own) — tests point it away
AFTER = 3                      # a deadline this many days after he's back still matters during the trip
DEFAULT_DAYS = 4
WEEKDAYS = {'ראשון': 6, 'שני': 0, 'שלישי': 1, 'רביעי': 2, 'חמישי': 3, 'שישי': 4, 'שבת': 5}

# "אני בחופשה עכשיו עד ראשון מדברים של לימודים" · "בלי לימודים עד יום ראשון" · "אל תשלח לי כלום על לימודים עד ה-5/12"
# · "תפסיק עם הלימודים עד שאחזור" · "אני בחופש, בלי שיעורים ומטלות"
SAY_RX = re.compile(
    r'(?:(?:בלי|אל\s+ת(?:שלח|שלוח|כתוב|דבר)(?:\s+לי)?(?:\s+(?:כלום|שום\s+דבר|דברים))?(?:\s+(?:על|של|מ|ב))?|תפסיק(?:\s+עם)?|'
    r'(?:לא|אין)\s+(?:רוצה\s+)?(?:לשמוע|לקבל|לדבר)(?:\s+על)?|מ(?:דברים|כל\s+מה)\s+(?:של|ש)|בחופש(?:ה)?\s+מ)\s*(?:ה)?'
    r'(?:לימודים|שיעורים|מטלות|הרצאות|תואר|אוניברסיטה|דברים\s+של\s+לימודים)|'
    r'(?:בחופש(?:ה)?|בטיול|בחו["״]ל|במילואים|בקורס)\s+(?:עכשיו\s+)?עד\s+\S+.{0,30}לימודים)')
UNTIL_RX = re.compile(r'עד\s+(?:יום\s+)?(?:ה-?)?(?P<wd>ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת)(?![א-ת])|'
                      r'עד\s+(?:ה-?|ל-?)?(?P<d>\d{1,2})[/.](?P<m>\d{1,2})|עד\s+(?P<tom>מחר|מחרתיים)|'
                      r'עד\s+(?:ש)?(?:אחזור|נחזור|אגיד|אכתוב)')
END_RX = re.compile(r'^\s*(?:חזרתי|אני\s+חוזר\s+ללימודים|אפשר\s+(?:לחזור\s+)?(?:ל)?(?:לימודים|עדכוני\s+לימודים)\s*(?:שוב)?|'
                    r'תחזיר\s+(?:את\s+)?(?:ה)?(?:לימודים|עדכונים)|חזרנו)\s*[.!]*\s*$')

STUDY_RX = re.compile(
    r'^\s*(?:⏰\s*עוד מעט:|📝 תרגול —|📖 הרצאה —|📝 \*תרגיל חדש|🆕 \*חדש במודל|📬 \*עדכונים מהאוניברסיטה|📊 \*סיכום שבועי|'
    r'🎥|🚶|📚|🧪 עדיין פתוח|📄 יצא|💬 יש משוב|🗺️ \*תוכנית קרב|🎓)|'
    r'אתה פנוי בשעה הזו|קבלת קהל|זמן פנוי ל(?:ימוד|למוד)|שעה פנויה|הרצאה ב-?\d|— שיעור|– שיעור|תרגול\s+\d|'
    r'(?<![א-ת])(?:להשלים|השלמת)\s+(?:את\s+)?(?:ה)?(?:הרצאה|שיעור)')
DEADLINE_RX = re.compile(r'^\s*(?:🗓️|📌|⏰|☀️|🚨)[^\n]{0,80}(?:הגשה|להגיש|מטלה|תרגיל|בוחן|Assignment|Quiz)|'
                         r'^\s*⏳[^\n]{0,30}(?:הגשה|מטלה|תרגיל)', re.I)
URGENT_DEADLINE_RX = re.compile(r'^\s*🚨')
_PARTNER = re.escape(os.environ.get('WA_PARTNER_NAME', 'בת הזוג'))      # the partner's messages always go through
ALWAYS_RX = re.compile(r'^\s*⏰ \*תזכורת|מבחן|בחינה|מועד\s+[אבג][׳\']|^\s*(?:⚠️|⛔)|' + rf'💬 {_PARTNER}|{_PARTNER}:')
DATE_RX = re.compile(r'(?<![\d/])(\d{1,2})[/.](\d{1,2})(?![\d])')


# ── his words ───────────────────────────────────────────────────────────────

def _load(path: Path | None = None) -> dict:
    try:
        d = json.loads((path or MUTE).read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict, path: Path | None = None) -> None:
    p = path or MUTE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, p)


def until_of(text: str, now: datetime) -> datetime:
    """"עד ראשון" → the coming Sunday 06:00 (back by then) · "עד 5/12" → that day 06:00 · "עד מחר" → tomorrow 06:00 ·
    none → DEFAULT_DAYS from now."""
    m = UNTIL_RX.search(text or '')
    if m and m.group('wd'):
        wd = WEEKDAYS[m.group('wd')]
        days = (wd - now.weekday()) % 7 or 7
        d = now.date() + timedelta(days=days)
    elif m and m.group('d'):
        try:
            d = date(now.year, int(m.group('m')), int(m.group('d')))
            if d < now.date() - timedelta(days=30):
                d = d.replace(year=d.year + 1)
        except ValueError:
            d = now.date() + timedelta(days=DEFAULT_DAYS)
    elif m and m.group('tom'):
        d = now.date() + timedelta(days=1 if m.group('tom') == 'מחר' else 2)
    else:
        return now + timedelta(days=DEFAULT_DAYS)
    return datetime(d.year, d.month, d.day, 6, 0)


def route(chat: str, text: str, now: datetime | None = None, path: Path | None = None) -> str | None:
    """His "no study until X" → recorded, and said back with its end. "חזרתי" → lifted. None = not that."""
    now = now or datetime.now()
    t = (text or '').strip()
    if len(t) > 160:
        return None
    if END_RX.match(t):
        d = _load(path)
        if chat in d and datetime.fromisoformat(d[chat]['until']) > now:
            d.pop(chat)
            _save(d, path)
            return '👋 ברוך שובך — עדכוני הלימודים חוזרים כרגיל.'
        return None
    if not SAY_RX.search(t) or '?' in t or re.match(r'\s*(?:מה|מתי|איפה|למה|האם|יש)(?![א-ת])', t):
        return None
    if not UNTIL_RX.search(t) and not re.search(r'חופש|לימודים|שיעורים|הרצאות|תואר|אוניברסיטה', t):
        return None     # a bare "בלי מטלות" is the standing coursework mute (agent/noise), not a stretch off
    until = until_of(t, now)
    d = _load(path)
    d[chat] = {'until': until.isoformat(timespec='minutes'), 'said': t[:200], 'ts': now.isoformat(timespec='minutes')}
    _save(d, path)
    from agent import obligations as ob
    day = 'מחר' if until.date() == now.date() + timedelta(days=1) else f"יום {ob.WEEKDAY_HE[until.weekday()]} {until:%d/%m}"
    return (f'🌴 סגור — עד {day} לא שולח לך כלום על לימודים (שיעורים, סיכומים, מודל, עדכונים).\n'
            'רק תזכורות שביקשת בעצמך, ודדליין שנופל ממש בזמן הזה — פעם אחת. חוזר קודם? "חזרתי" ואני מחזיר הכול.')


# ── is he in a quiet stretch now ────────────────────────────────────────────

def _periods(away_path: Path | None = None) -> list[tuple[date, date, str]]:
    try:
        from agent import away
        st = away._load(away_path or AWAY)
    except Exception:
        return []
    out = []
    for p in (st.get('periods') or {}).values():
        try:
            out.append((date.fromisoformat(p['start']), date.fromisoformat(p['end']), p.get('place', '')))
        except (KeyError, ValueError, TypeError):
            continue
    return out


def active(chat: str = '', now: datetime | None = None, path: Path | None = None,
           away_path: Path | None = None) -> dict | None:
    """{'why': 'away'|'said', 'end': datetime, 'place': …} while quiet, else None."""
    now = now or datetime.now()
    if not chat:
        try:
            from whatsapp import outbox
            chat = outbox.owner_chat()
        except Exception:
            chat = ''
    m = _load(path).get(chat) if chat else None
    if m:
        try:
            until = datetime.fromisoformat(m['until'])
            if until > now:
                return {'why': 'said', 'end': until, 'place': ''}
        except (KeyError, ValueError):
            pass
    for a, b, place in _periods(away_path):
        if a <= now.date() <= b:
            return {'why': 'away', 'end': datetime(b.year, b.month, b.day) + timedelta(days=1), 'place': place}
    return None


def _dates(text: str, now: datetime) -> list[date]:
    out = []
    for d, m in DATE_RX.findall(text or ''):
        try:
            x = date(now.year, int(m), int(d))
            if x < now.date() - timedelta(days=60):
                x = x.replace(year=x.year + 1)
            out.append(x)
        except ValueError:
            continue
    return out


def blocked(text: str, now: datetime | None = None, chat: str = '', path: Path | None = None,
            away_path: Path | None = None) -> str:
    """'' = send. 'quiet_study' / 'quiet_deadline' = he's away or said no study: hold it back. Never raises."""
    try:
        now = now or datetime.now()
        q = active(chat, now, path, away_path)
        if not q or not text:
            return ''
        first = text.strip()
        if BRIEF_RX.match(first):
            return ''                               # the morning brief goes, its lesson lines scrubbed (scrub())
        if ALWAYS_RX.search(first.split('\n')[0]) and not STUDY_RX.search(first.split('\n')[0]):
            return ''
        if DEADLINE_RX.search(first):
            if URGENT_DEADLINE_RX.match(first):
                return ''
            ds = _dates(first, now)
            last = q['end'].date() + timedelta(days=AFTER)
            if ds and min(ds) <= last and _deadline_budget(chat, now, path):
                return ''
            return 'quiet_deadline'
        if STUDY_RX.search(first):
            return 'quiet_study'
        return ''
    except Exception as e:
        print(f'  ⚠️ quiet study: {e!r}'[:160])
        return ''


BRIEF_RX = re.compile(r'^\s*☀️ \*בוקר טוב')
LESSON_LINE_RX = re.compile(r'(?:–|—|-)\s*(?:שיעור|תרגול|הרצאה)(?![א-ת])|\(קב׳\s*\d+\)|קבלת קהל')


def scrub(text: str, now: datetime | None = None, chat: str = '', path: Path | None = None,
          away_path: Path | None = None) -> str:
    """While quiet: the morning brief without its lessons / office hours (it once listed a 09:00 lesson during a
    trip). Anything else unchanged."""
    try:
        if not BRIEF_RX.match(text or '') or not active(chat, now, path, away_path):
            return text
        return '\n'.join(ln for ln in text.splitlines() if not LESSON_LINE_RX.search(ln))
    except Exception:
        return text


def _deadline_budget(chat: str, now: datetime, path: Path | None = None) -> bool:
    """One deadline nudge a day while quiet. Counts it when it says yes."""
    d = _load(path)
    key = f'_dl|{chat}'
    day = now.date().isoformat()
    if d.get(key) == day:
        return False
    d[key] = day
    _save(d, path)
    return True
