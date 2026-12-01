"""
agent/claim_guard.py — the model never says it did something it didn't do (21/11). Deterministic, no LLM.

The incident that led to it: the owner said "כן" ("yes") to "למחוק את שני האירועים הכפולים?" ("delete the two duplicate
events?") and the reply was "מעולה, מוחק עכשיו מהיומן…" ("great, deleting them from the calendar now…"), but nothing was
deleted. The verb was in the present tense ("מוחק"), which neither the improvement loop's PROMISE nor core's CLAIM_RX knew.

    rule      a reply of the model's turn that claims an action — I delete / add / send / update / set ("מוחק", "הוספתי",
              "שלחתי", "עדכנתי", "קבעתי", "אמחק"…) — must be backed in the same turn by an executed action (the turn's
              action ran) or a ✅ card (an Out with buttons). Otherwise the reply is rewritten:
                • a delete / clean-up of calendar events → ONE ✅ card listing exactly the events it would remove
                  (kind 'delete_many' in core's edits store, ce:ok / ce:no) — found by the names the claim says
                • anything else → "רגע — את זה עוד לא עשיתי בפועל" and one question
    never     executes anything; the card's ✅ is the button.
"""
from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta

# first person past / future: anywhere · the present ("מוחק עכשיו") only as the sentence's own verb — at its start (after
# "מעולה," / "אז" / "אני") — since "בת הזוג שולחת לך" / "המודל מעדכן" are someone else's
PAST_FUT = (r'מחקתי|אמחק|ניקיתי|אנקה|הוספתי|אוסיף|שלחתי|אשלח|עדכנתי|אעדכן|קבעתי|אקבע|ביטלתי|אבטל|הזזתי|אזיז|העברתי|'
            r'אעביר|הסרתי|אסיר')
PRESENT = r'מוחק|מוחקת|מנקה|מוסיף|מוסיפה|שולח|שולחת|מעדכן|מעדכנת|קובע|קובעת|מבטל|מבטלת|מזיז|מזיזה|מעביר|מעבירה|מסיר'
LEAD = r'^\s*(?:(?:מעולה|סבבה|אוקיי|אוקי|בסדר|טוב|יופי|בשמחה|הבנתי)[,!.]?\s+)?(?:אז\s+)?(?:אני\s+)?'
ACT_RX = re.compile(rf'(?<![א-תa-z])(?:{PAST_FUT})(?![א-ת])|{LEAD}(?:{PRESENT})(?![א-ת])|(?<![א-ת])אני\s+(?:{PRESENT})(?![א-ת])')
NEG_RX = re.compile(r'(?:לא|אל|בלי|עוד\s+לא|לפני\s+ש)\s*\S{0,3}\s*$')
QUESTION_RX = re.compile(r'\?\s*$')
DELETE_RX = re.compile(r'(?<![א-ת])(?:מוחק(?:ת)?|מחקתי|אמחק|מנקה|ניקיתי|אנקה|להסיר|מסיר|הסרתי)(?![א-ת])')
STOP = {'עכשיו', 'מהיומן', 'היומן', 'ביומן', 'ליומן', 'אירועי', 'אירוע', 'האירוע', 'האירועים', 'המיותר', 'מיותר', 'הכפול',
        'כפול', 'הישן', 'הישנים', 'מעולה', 'אוקיי', 'בסדר', 'וגם', 'שלך', 'כולם', 'הכול', 'הכל', 'יישאר', 'שיישאר', 'רק',
        'במקום', 'כדי', 'אחרי', 'לפני', 'מוחק', 'מוחקת', 'אמחק', 'מחקתי', 'מנקה', 'אנקה', 'ואת', 'את'}
NOT_DONE = 'רגע — את זה עוד לא עשיתי בפועל'


def claim(text: str) -> str:
    """The first sentence of the bot's own text that claims an action ('' = none). Questions and negations don't."""
    from agent import mind
    t = mind._QUOTED.sub(' ', text or '')
    for sent in re.split(r'(?<=[.!?\n])\s*', t):
        if QUESTION_RX.search(sent):
            continue
        m = ACT_RX.search(sent)
        if m and not NEG_RX.search(sent[:m.start()]):
            return sent.strip()
    return ''


def _ev_day(ev: dict) -> date | None:
    st = ev.get('start') or {}
    try:
        return date.fromisoformat(str(st.get('dateTime') or st.get('date') or '')[:10])
    except ValueError:
        return None


def _days_near(text: str, at: int, now: datetime) -> set[date]:
    """Dates written right after a name in the claim ("ארוחה ב-28–30/11" → {28/11})."""
    out = set()
    m = re.match(r'\s*(?:ב-?|מ-?|של\s+)?\s*(\d{1,2})(?:[/.](\d{1,2}))?(?:\s*[–\-]\s*\d{1,2})?[/.](\d{1,2})', text[at:at + 30])
    if m:
        try:
            out.add(date(now.year, int(m.group(2) or m.group(3)), int(m.group(1))))
        except ValueError:
            pass
    return out


def delete_targets(text: str, events: list[dict], now: datetime | None = None) -> list[dict]:
    """The calendar events a delete claim names: each name word of the claim (≥3 letters, not a filler) → the events
    whose title has it; a date written right after the name narrows it to the event starting that day. Our own
    deadline-sync events (ssa_src=obligation) are never in it. Capped at 8."""
    now = now or datetime.now()
    out: list[dict] = []
    for m in re.finditer(r'[א-תA-Za-z][א-תA-Za-z"\'׳]{2,}', text or ''):
        w = m.group(0)
        if w in STOP or DELETE_RX.fullmatch(w) or re.fullmatch(PAST_FUT + '|' + PRESENT, w):
            continue
        stem = re.sub(r'^(?:ו|ה|ב|ל|מ|ש)(?=[א-ת]{3,})', '', w)
        days = _days_near(text, m.end(), now)
        for ev in events:
            title = ev.get('summary') or ''
            priv = (ev.get('extendedProperties') or {}).get('private') or {}
            if priv.get('ssa_src') == 'obligation' or stem not in title:
                continue
            if days and _ev_day(ev) not in days:
                continue
            if ev not in out:
                out.append(ev)
    return out[:8]


def card_text(events: list[dict]) -> str:
    from integrations import gcal
    lines = '\n'.join(f"• {ev.get('summary', '')} — {gcal.when_text(ev)}" for ev in events)
    return f'🗑️ *למחוק מהיומן* ({len(events)}):\n{lines}\n\nלמחוק בדיוק את אלה?'


def delete_card(u: dict, events: list[dict], why: str = '') -> tuple[str, list]:
    """ONE ✅ card for several deletes (core's edits store, kind 'delete_many')."""
    pid = secrets.token_hex(3)
    u.setdefault('edits', {})[pid] = {'kind': 'delete_many', 'events': events, 'why': why,
                                      'ts': datetime.now().isoformat(timespec='seconds')}
    return card_text(events), [('🗑️ למחוק', f'ce:ok:{pid}'), ('❌ לא', f'ce:no:{pid}')]


def check(u: dict, outs: list, acted: bool, find_events=None, now: datetime | None = None) -> list:
    """The model's turn → the same outs, or the claim rewritten (see the module doc). Never raises."""
    try:
        if acted or any(getattr(o, 'kind', '') == 'buttons' for o in outs or []):
            return outs
        from agent.core import Out
        fixed = []
        for o in outs or []:
            said = claim(o.text or '') if getattr(o, 'kind', '') == 'text' else ''
            if not said:
                fixed.append(o)
                continue
            print(f'  ⚠️ claim guard: "{said[:80]}" with nothing done')
            if DELETE_RX.search(said):
                evs = []
                try:
                    if find_events is None:
                        from agent import calendar_edit
                        found = calendar_edit.upcoming(days=60)
                    else:
                        found = find_events()
                    evs = delete_targets(said, found, now)
                except Exception as e:
                    print(f'  ⚠️ claim guard calendar: {e!r}'[:160])
                if evs:
                    text, buttons = delete_card(u, evs, said[:200])
                    fixed.append(Out('buttons', text, buttons=buttons))
                    continue
            rest = '\n'.join(ln for ln in (o.text or '').splitlines() if not claim(ln)).strip()
            fixed.append(Out('text', (rest + '\n\n' if rest else '') + f'{NOT_DONE}. לעשות את זה עכשיו?'))
        return fixed
    except Exception as e:
        print(f'  ⚠️ claim guard: {e!r}'[:200])
        return outs
