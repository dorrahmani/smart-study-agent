"""
scripts/local_search_replay.py — how much of the owner's recent paid traffic the free local search (agent/local_search) covers.

Offline, read only, no model: replays his own text questions of the last N days (data/agent_conversations.jsonl) against
the index as it stood before each question (`before=` the question's time, so a turn never finds its own answer), and
matches each to its agent turn in data/mind_log.jsonl (cost, tools).

    venv/bin/python3 scripts/local_search_replay.py [--days 14] [--json]

    latency      p50 / p95 / max of search() over the replayed questions (ms)
    fastpath     questions the Gemini-free recall answer would have taken (cited, every word found)
    covered      paid turns whose answer's checkable details (dates, times, numbers, codes, links) were already in the
                 top-3 passages: the search alone held the answer, or one round of the agent with it would have
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_NUM = re.compile(r'(?<![\d:/.])\d{2,}(?![\d:/])')
_CODE = re.compile(r'\b(?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{4,}\b')


def details(text: str) -> set[str]:
    from agent.mind import specifics
    return specifics(text) | set(_NUM.findall(text or '')) | set(_CODE.findall(text or ''))


def _rows(path: Path, since: datetime) -> list[dict]:
    out = []
    for ln in path.read_text(encoding='utf-8').splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if (r.get('role') == 'owner' and not r.get('forwarded') and r.get('kind') in ('text', 'voice')
                and str(r.get('ts', '')) >= since.isoformat() and len(str(r.get('in') or '').strip()) >= 4):
            out.append(r)
    return out


def _mind(path: Path) -> list[dict]:
    try:
        return [json.loads(ln) for ln in path.read_text(encoding='utf-8').splitlines() if ln.strip()]
    except (OSError, ValueError):
        return []


def _turn_of(ts: str, mind: list[dict]) -> dict | None:
    t = datetime.fromisoformat(ts)
    best = None
    for m in mind:
        try:
            d = abs((datetime.fromisoformat(m['ts']) - t).total_seconds())
        except (KeyError, ValueError):
            continue
        if d <= 90 and (best is None or d < best[0]):
            best = (d, m)
    return best[1] if best else None


def replay(days: int = 14) -> dict:
    from agent import local_search as ls
    since = datetime.now() - timedelta(days=days)
    rows = _rows(ROOT / 'data' / 'agent_conversations.jsonl', since)
    mind = _mind(ROOT / 'data' / 'mind_log.jsonl')
    lat, out = [], []
    for r in rows:
        q, ts = str(r['in']).strip(), str(r['ts'])
        reply = ' / '.join(str(o[1]) for o in (r.get('out') or []) if isinstance(o, (list, tuple)) and len(o) > 1)
        t0 = time.perf_counter()
        hits = ls.search(q, owner=True, before=ts[:16], k=6, refresh=False)
        lat.append((time.perf_counter() - t0) * 1000)
        fast = ls.recall_answer(q, '', before=ts[:16], owner=True)
        turn = _turn_of(ts, mind)
        want = details(reply)
        top = ' '.join(h['snippet'] + ' ' + h['title'] + ' ' + h['date'] for h in hits[:3])
        have = details(top) | {d for d in want if d in top}
        got = want & have
        covered = bool(want) and len(got) >= max(1, (len(want) + 1) // 2)
        out.append({'ts': ts[:16], 'q': q[:70], 'paid': round(float((turn or {}).get('cost') or 0), 5),
                    'tools': (turn or {}).get('tools') or [], 'fast': bool(fast), 'covered': covered,
                    'top': ls.cite(hits[0])[:80] if hits else ''})
    paid = [x for x in out if x['paid'] > 0]
    lat.sort()
    pick = lambda p: round(lat[min(len(lat) - 1, int(p * len(lat)))], 1) if lat else 0.0
    return {'days': days, 'questions': len(out), 'paid_turns': len(paid),
            'paid_usd': round(sum(x['paid'] for x in paid), 4),
            'latency_ms': {'p50': pick(0.5), 'p95': pick(0.95), 'max': round(lat[-1], 1) if lat else 0.0},
            'fastpath_would_answer': sum(x['fast'] for x in out),
            'fastpath_paid_saved_usd': round(sum(x['paid'] for x in paid if x['fast']), 4),
            'paid_covered_by_search': sum(x['covered'] for x in paid),
            'paid_covered_usd': round(sum(x['paid'] for x in paid if x['covered']), 4),
            'paid_with_lookup_tools': sum(bool(set(x['tools']) & {'memory', 'my_files', 'mail', 'lecture_notes',
                                                                   'course_search'}) for x in paid),
            'rows': out}


def main(argv: list[str]) -> int:
    days = int(argv[argv.index('--days') + 1]) if '--days' in argv else 14
    r = replay(days)
    if '--json' in argv:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    rows = r.pop('rows')
    print(json.dumps(r, ensure_ascii=False, indent=1))
    for x in rows:
        flag = ('F' if x['fast'] else ' ') + ('C' if x['covered'] else ' ') + ('$' if x['paid'] else ' ')
        print(f"{flag} {x['ts']} {x['q'][:50]:<50} → {x['top'][:60]}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
