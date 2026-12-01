"""
scripts/local_search_index.py — bring the free local search index (agent/local_search) up to date.

Incremental: only notes / transcripts / files / rows that changed since the last run are re-read; what's gone is dropped.
Cron every 20 minutes under nice / ionice (deploy/crontab.txt). No model, no network.

    venv/bin/python3 scripts/local_search_index.py            # incremental
    venv/bin/python3 scripts/local_search_index.py --only chat,files
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str]) -> int:
    from agent import local_search
    only = None
    if '--only' in argv:
        only = tuple(x for x in argv[argv.index('--only') + 1].split(',') if x)
    stats = local_search.build(only=only)
    changed = {k: v for k, v in stats.items() if isinstance(v, dict) and (v['changed'] or v['gone'])}
    print(json.dumps({'sec': stats['sec'], 'changed': changed}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
