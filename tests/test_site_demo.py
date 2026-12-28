"""The study website from a clean clone: the demo builds without a key and the local viewer serves only the site."""
import functools
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_demo_builds_without_a_key_and_only_the_site_is_served():
    code = 'from scripts.serve_site import build_demo; build_demo()'
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONPATH': str(ROOT)}
    r = subprocess.run([sys.executable, '-c', code], cwd=ROOT, env=env, capture_output=True, timeout=120)
    assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[-800:]
    site = ROOT / 'data' / 'site_demo'
    assert 'קורס לדוגמה' in (site / 'index.html').read_text(encoding='utf-8')
    from scripts.serve_site import Handler
    srv = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def get(path):
        try:
            return urllib.request.urlopen(f'http://127.0.0.1:{srv.server_port}{path}', timeout=10).status
        except urllib.error.HTTPError as e:
            return e.code
    try:
        assert [get(p) for p in ('/', '/learn/', '/learn/demo_course/lesson-1.html', '/learn/assets/app.js')] == [200] * 4
        assert [get(p) for p in ('/index.html', '/learn/../../.env.example', '/learn/%2e%2e/%2e%2e/.env.example')] == [404] * 3
    finally:
        srv.shutdown()


def test_the_site_settings_come_from_the_environment():
    code = ("from scripts.build_course_site import URL; from collectors.course_files import SEMESTER_START; "
            "print(URL, SEMESTER_START)")
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONPATH': str(ROOT),
           'SSA_COURSE_SITE_URL': 'https://example.com/learn/', 'SSA_SEMESTER_START': '2027-03-01'}
    r = subprocess.run([sys.executable, '-c', code], cwd=ROOT, env=env, capture_output=True, timeout=60)
    assert r.stdout.decode().split() == ['https://example.com/learn/', '2027-03-01'], r.stderr.decode('utf-8', 'replace')[-500:]
