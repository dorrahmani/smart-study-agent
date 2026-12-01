"""
utils/infra_drift.py — is the live server still what the repo says it is? (20/11/2026, disaster recovery)

scripts/dr/rebuild.sh rebuilds the VM from deploy/ (deploy/dr/install_map.tsv + deploy/crontab.txt). That only works
while those copies match the live ones — a unit edited on the server, or a cron line added there and never committed,
silently drops out of the next rebuild. This compares, READ-ONLY:
  • every install_map.tsv file (not 'nodrift') with its live copy, ignoring comment-only lines and blank lines;
  • that the map's 'enable' units are enabled (`systemctl is-enabled`, a read-only query);
  • enabled smart-study-*/dashboard units that the map doesn't know (extra = would be lost);
  • the crontab's jobs (`crontab -l`), as a set of active lines (order, comments and spacing don't count).
It never changes a unit, the crontab or any file of the system. The only thing it ever writes is data/infra_drift.json,
and only through save() (scripts/consistency_check.py calls it nightly; the 🩺 health page reads it).
No LLM, no network, no secrets (it reads unit files and the crontab, never .env).

Drift that persists PERSIST_DAYS nights in a row becomes one WhatsApp line (utils.notify; dedup per drift set) — a
one-night difference (a deploy in progress) never does.

    venv/bin/python3 -m utils.infra_drift            # table, read-only, writes nothing
    venv/bin/python3 -m utils.infra_drift --summary  # one line (rebuild.sh's verify step)
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / 'deploy' / 'dr' / 'install_map.tsv'
CRON = ROOT / 'deploy' / 'crontab.txt'
STATUS = ROOT / 'data' / 'infra_drift.json'
PERSIST_DAYS = 3
UNIT_DIR = '/etc/systemd/system'
OURS = re.compile(r'^(smart-study-[\w-]+|dashboard|claudeagent-firewall|ssh-failsafe)\.service$')

# the ONLY commands this module runs — both are read-only queries
_READ_ONLY_CMDS = (('crontab', '-l'), ('systemctl', 'is-enabled'))


def _query(cmd: list[str], timeout: int = 15) -> tuple[int, str] | None:
    if tuple(cmd[:2]) not in _READ_ONLY_CMDS:
        raise ValueError(f'infra_drift runs read-only queries only, not {cmd[:2]}')
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors='replace')
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.returncode, r.stdout


def read_map(path: Path = MAP) -> list[dict]:
    out = []
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return out
    for line in lines:
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        flags = set(parts[4].split(',')) if len(parts) > 4 else set()
        out.append({'src': parts[0], 'dest': parts[1], 'mode': parts[2], 'owner': parts[3], 'flags': flags})
    return out


def normalize(text: str) -> list[str]:
    """Content that matters: no comment-only / blank lines, no trailing spaces (the shebang stays)."""
    out = []
    for i, line in enumerate(text.replace('\r\n', '\n').split('\n')):
        s = line.rstrip()
        if not s.strip() or (s.lstrip().startswith('#') and not (i == 0 and s.startswith('#!'))):
            continue
        out.append(s)
    return out


def cron_jobs(text: str) -> set[str]:
    return {re.sub(r'\s+', ' ', l.strip()) for l in (text or '').splitlines() if l.strip() and not l.lstrip().startswith('#')}


def _job_name(line: str) -> str:
    m = re.search(r'run_with_alert\.sh "([^"]+)"', line) or re.search(r'scripts/([\w.-]+)', line)
    return (m.group(1) if m else line)[:40]


def check(prefix: str = '', crontab_text: str | None = None, query_systemd: bool = True,
          repo: Path = ROOT, map_path: Path | None = None) -> dict:
    """Read-only. prefix = a fake filesystem root (tests); crontab_text = skip `crontab -l` (tests)."""
    items: list[dict] = []
    entries = read_map(map_path or repo / 'deploy' / 'dr' / 'install_map.tsv')
    mapped_units = set()
    for e in entries:
        dest_name = e['dest'].rsplit('/', 1)[-1]
        if 'unit' in e['flags']:
            mapped_units.add(dest_name)
        if 'nodrift' in e['flags']:
            continue
        if dest_name == 'ollama.service' and not Path(prefix + '/usr/local/bin/ollama').exists():
            continue                                               # optional component, not installed here
        key = f"file:{e['dest']}"
        try:
            want = (repo / e['src']).read_text(encoding='utf-8', errors='replace')
        except OSError:
            items.append({'key': key, 'kind': 'file', 'path': e['dest'], 'status': 'repo-missing', 'detail': e['src']})
            continue
        try:
            have = Path(prefix + e['dest']).read_text(encoding='utf-8', errors='replace')
        except FileNotFoundError:
            items.append({'key': key, 'kind': 'file', 'path': e['dest'], 'status': 'missing', 'detail': 'not installed'})
            continue
        except OSError:
            items.append({'key': key, 'kind': 'file', 'path': e['dest'], 'status': 'unreadable', 'detail': ''})
            continue
        a, b = normalize(want), normalize(have)
        if a == b:
            items.append({'key': key, 'kind': 'file', 'path': e['dest'], 'status': 'same', 'detail': ''})
        else:
            diff = len(set(a) ^ set(b)) or abs(len(a) - len(b))
            items.append({'key': key, 'kind': 'file', 'path': e['dest'], 'status': 'differs',
                          'detail': f'{diff} line(s) differ from {e["src"]}'})
    if query_systemd:
        for e in entries:
            if 'enable' not in e['flags']:
                continue
            unit = e['dest'].rsplit('/', 1)[-1]
            if unit == 'ollama.service' and not Path(prefix + '/usr/local/bin/ollama').exists():
                continue
            r = _query(['systemctl', 'is-enabled', unit])
            if r is None:
                continue
            state = (r[1] or '').strip() or 'unknown'
            if state not in ('enabled', 'static', 'enabled-runtime', 'alias'):
                items.append({'key': f'enabled:{unit}', 'kind': 'unit', 'path': unit, 'status': 'not-enabled', 'detail': state})
        try:
            live_units = sorted(p.name for p in Path(prefix + UNIT_DIR).glob('*.service') if OURS.match(p.name))
        except OSError:
            live_units = []
        for unit in live_units:
            if unit in mapped_units:
                continue
            r = _query(['systemctl', 'is-enabled', unit])
            if r and (r[1] or '').strip() == 'enabled':
                items.append({'key': f'extra:{unit}', 'kind': 'unit', 'path': unit, 'status': 'extra',
                              'detail': 'enabled on the server, not in deploy/dr/install_map.tsv'})
    # crontab
    if crontab_text is None:
        r = _query(['crontab', '-l'])
        crontab_text = r[1] if r and r[0] == 0 else None
    cron = {'status': 'unknown', 'live_only': [], 'repo_only': []}
    if crontab_text is not None:
        try:
            want = cron_jobs((repo / 'deploy' / 'crontab.txt').read_text(encoding='utf-8'))
        except OSError:
            want = set()
        have = cron_jobs(crontab_text)
        cron = {'status': 'same' if want == have else 'differs', 'jobs': len(have),
                'live_only': sorted(_job_name(l) for l in have - want), 'repo_only': sorted(_job_name(l) for l in want - have)}
        if want != have:
            items.append({'key': 'crontab', 'kind': 'cron', 'path': 'crontab', 'status': 'differs',
                          'detail': f"only live: {', '.join(cron['live_only']) or '-'} · only in repo: {', '.join(cron['repo_only']) or '-'}"})
    drift = [i for i in items if i['status'] not in ('same', 'unreadable')]
    return {'ts': datetime.now().astimezone().isoformat(timespec='seconds'), 'items': items, 'drift': drift, 'cron': cron,
            'checked': len([i for i in items if i['kind'] == 'file'])}


def merge_state(result: dict, prev: dict | None, now: datetime | None = None) -> dict:
    """Carry first_seen per drift key across nights; persisted = drifting for PERSIST_DAYS days or more."""
    now = now or datetime.now()
    first = dict((prev or {}).get('first_seen') or {})
    keys = {d['key'] for d in result['drift']}
    first = {k: v for k, v in first.items() if k in keys}
    for k in keys:
        first.setdefault(k, now.isoformat(timespec='seconds'))
    cut = now - timedelta(days=PERSIST_DAYS)
    persisted = sorted(k for k, v in first.items() if datetime.fromisoformat(v) <= cut)
    out = dict(result)
    out.update(first_seen=first, persisted=persisted, alerted=(prev or {}).get('alerted') or '')
    return out


def alert_text(state: dict) -> tuple[str, str] | None:
    """(text, signature): one short line for The owner, only for drift that persisted, only once per drift set."""
    p = state.get('persisted') or []
    if not p:
        return None
    sig = hashlib.sha1('|'.join(p).encode()).hexdigest()[:10]
    if state.get('alerted') == sig:
        return None
    names = ', '.join(k.split(':', 1)[-1].rsplit('/', 1)[-1] for k in p[:3]) + (f' ועוד {len(p) - 3}' if len(p) > 3 else '')
    return (f'🧩 השרת שונה מהעותק ב-repo כבר {PERSIST_DAYS}+ ימים ({names}) — שחזור אחרי אסון יפספס את זה. '
            f'פרטים בדף 🩺 מערכת; לתקן: לעדכן את deploy/ מהשרת (docs/DISASTER_RECOVERY.md).'), sig


def save(state: dict, path: Path = STATUS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)


def load(path: Path = STATUS) -> dict | None:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def nightly(send: bool = True, notify_fn=None, path: Path = STATUS) -> dict:
    """consistency_check.py's step: check, merge, save; notify once if drift persisted. Returns the state."""
    state = merge_state(check(), load(path))
    got = alert_text(state)
    if got and send:
        text, sig = got
        if notify_fn is None:
            from utils import notify as _n
            notify_fn = _n.notify
        res = notify_fn(text, key=f'infra-drift:{sig}')
        if res in ('sent', 'queued', 'dup'):
            state['alerted'] = sig
    save(state, path)
    return state


def summary(res: dict) -> str:
    d = res['drift']
    if not d:
        return f"no drift ({res['checked']} files, crontab {res['cron'].get('status')})"
    return f"{len(d)} drift: " + ', '.join(f"{i['path'].rsplit('/', 1)[-1]}={i['status']}" for i in d[:5])


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    res = check()
    if '--summary' in argv:
        print(summary(res))
        return 0
    for i in res['items']:
        print(f"  {i['status']:<12} {i['path']}  {i['detail']}")
    print(summary(res))
    return 0


if __name__ == '__main__':
    sys.exit(main())
