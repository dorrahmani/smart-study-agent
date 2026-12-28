"""
scripts/serve_site.py — open the study site on this computer only (http://127.0.0.1:8080/learn/).

    python scripts/serve_site.py --demo     a sample course, to see what it looks like: no key, no login, no server
    python scripts/serve_site.py            your own site, after scripts/build_course_site.py

From your phone or another computer: docs/SIMPLE_GUIDE.md §3 (Tailscale Serve). Never put it on the open internet: it
holds your course material.
"""
from __future__ import annotations

import argparse
import functools
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DEMO = 'demo_course'
SAMPLE = '''# שיעור לדוגמה: ביקוש והיצע

## 🎯 תקציר
מה קורה למחיר כשיותר אנשים רוצים את אותו מוצר.

## תוכן ההרצאה

### ביקוש
כשהמחיר עולה, קונים פחות: $Q_d = 100 - 2P$.

### היצע
כשהמחיר עולה, כדאי למכור יותר: $Q_s = 3P$.

### שיווי משקל
הנקודה שבה הכמויות שוות: $100 - 2P = 3P$, ולכן $P = 20$ ו-$Q = 60$.

## 🎯 חידון
1. מה קורה למחיר אם הביקוש גדל וההיצע לא משתנה?
'''


class Handler(SimpleHTTPRequestHandler):
    """The pages link to /learn/…, as they do behind Tailscale; here /learn/ is the site's folder."""

    def do_GET(self):
        if self.path in ('/', '/learn'):
            self.send_response(302)
            self.send_header('Location', '/learn/')
            self.end_headers()
            return
        super().do_GET()

    def translate_path(self, path: str) -> str:
        return super().translate_path(path[len('/learn'):] if path.startswith('/learn/') else '/no-such-page')

    def log_message(self, *a):
        pass


def build_demo() -> Path:
    os.environ.update(SSA_STUDY='1', SSA_ACTIVE_COURSES=DEMO, GEMINI_API_KEY='', GOOGLE_API_KEY='')
    from collectors.course_files import SEMESTER_START
    from config.paths import COURSE_NAMES
    from scripts.build_course_site import build
    COURSE_NAMES[DEMO] = 'קורס לדוגמה'
    f = ROOT / 'data' / 'summaries' / DEMO / 'lectures' / f'{SEMESTER_START.isoformat()} - שיעור לדוגמה.md'
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(SAMPLE, encoding='utf-8')
    out = ROOT / 'data' / 'site_demo'            # never over your real site
    build(out=out, api_usd=0.0)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description='open the study site on this computer only')
    ap.add_argument('--demo', action='store_true', help='build and show a sample course (no key needed)')
    ap.add_argument('--port', type=int, default=8080)
    a = ap.parse_args()
    site = build_demo() if a.demo else ROOT / 'data' / 'site'
    if not (site / 'index.html').exists():
        print('There is no site yet. Build it: python scripts/build_course_site.py  (or try --demo)')
        return 1
    print(f'\nOpen http://127.0.0.1:{a.port}/learn/   (Ctrl+C to stop)')
    try:
        ThreadingHTTPServer(('127.0.0.1', a.port), functools.partial(Handler, directory=str(site))).serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except AttributeError:
        pass
    sys.exit(main())
