"""
tests/test_fresh_install.py — what broke when the from-scratch install was practised in a clean Ubuntu (28/12/2026).
Offline; every number here is invented.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from scripts import setup_check as sc

ROOT = Path(__file__).resolve().parent.parent


def _bash(script: str) -> str:
    return subprocess.run(['bash', '-c', script], capture_output=True, text=True, check=True).stdout


def test_requirements_install_every_package_setup_check_asks_for():
    names = {re.split(r'[=<>~! ]', ln, maxsplit=1)[0].lower()
             for ln in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines() if ln and ln[0] != '#'}
    pip_name = {'dotenv': 'python-dotenv', 'yaml': 'pyyaml', 'google.genai': 'google-genai', 'bs4': 'beautifulsoup4'}
    for module in sc.PACKAGES + sc.STUDENT_PACKAGES:
        assert pip_name.get(module, module) in names, module


def test_init_creates_every_folder_the_services_need(tmp_path, monkeypatch):
    (tmp_path / '.env.example').write_text('SSA_STUDY=0\n', encoding='utf-8')
    monkeypatch.setattr(sc, 'ROOT', tmp_path)
    sc.init(student=False)
    home = '/home/ubuntu/smart_study_agent/'
    needed = set()
    for unit in ('dashboard', 'smart-study-wa-worker', 'smart-study-wa-bridge', 'smart-study-wa-greenapi'):
        text = (ROOT / 'deploy' / 'systemd' / f'{unit}.service').read_text(encoding='utf-8')
        needed |= set(re.findall(rf'^BindPaths={home}(\S+)', text, re.M))
        needed |= {str(Path(p).parent) for p in re.findall(rf'^Standard\w+=append:{home}(\S+)', text, re.M)}
    assert {'logs', 'data/wa_spool'} <= needed
    for d in needed:
        assert (tmp_path / d).is_dir(), d


def test_bridge_needs_its_own_env_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sc, 'ROOT', tmp_path)
    env = {'WA_TRANSPORT': 'bridge', 'WA_BOT_NUMBER': '972500000001'}
    assert sc._check_transport(env) == 1
    f = tmp_path / 'config' / 'wa_bridge.env'
    f.parent.mkdir()
    f.write_text('WA_BOT_NUMBER=972500000001\nWA_ALLOWED=\n', encoding='utf-8')
    assert sc._check_transport(env) == 1
    f.write_text('WA_BOT_NUMBER=972500000001\nWA_ALLOWED=972500000002\n', encoding='utf-8')
    assert sc._check_transport(env) == 0
    assert '9725' not in capsys.readouterr().out            # names only, never values


def test_backup_reads_its_key_from_dotenv(tmp_path):
    line = next(ln for ln in (ROOT / 'scripts' / 'backup_to_drive.sh').read_text(encoding='utf-8').splitlines()
                if ln.startswith('BACKUP_GPG_RECIPIENT='))
    (tmp_path / '.env').write_text('X=1\nBACKUP_GPG_RECIPIENT="AB12 CD34"   # my key\n', encoding='utf-8')
    show = f'REPO="{tmp_path}"; {line}; echo "$BACKUP_GPG_RECIPIENT"'
    assert _bash('unset BACKUP_GPG_RECIPIENT; ' + show).strip() == 'AB12CD34'
    assert _bash('BACKUP_GPG_RECIPIENT=FROMENV; ' + show).strip() == 'FROMENV'


def test_restore_test_accepts_a_key_that_encrypts_to_its_subkey(monkeypatch):
    from scripts import backup_restore_test as brt
    listing = (':pubkey enc packet: version 3, algo 18, keyid 1111222233334444\n'
               ':encrypted data packet:\n\tmdc_method: 2\n')
    colons = 'pub:u:255:22:AAAABBBBCCCCDDDD:::::::scESC:\nsub:u:255:18:1111222233334444:::::::e:\n'
    monkeypatch.setattr(brt, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, colons, ''))
    recipient = '0' * 24 + 'AAAABBBBCCCCDDDD'
    assert brt.gpg_packet_check(listing, recipient, brt.key_ids(recipient))[0] == brt.OK
    assert brt.gpg_packet_check(listing.replace('1111', '9999'), recipient, brt.key_ids(recipient))[0] == brt.FAIL


def test_restore_test_expects_only_what_this_install_has(tmp_path, monkeypatch):
    from scripts import backup_restore_test as brt
    monkeypatch.setattr(brt, 'ROOT', tmp_path)
    monkeypatch.setattr(brt, '_vault_dir', lambda: None)
    assert brt.expected_top() == ['secrets.tar.gz.gpg']
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config' / 'courses.yaml').write_text('{}', encoding='utf-8')
    (tmp_path / 'data' / 'summaries').mkdir(parents=True)
    assert brt.expected_top() == ['config', 'data', 'secrets.tar.gz.gpg']


def test_docs_install_the_system_library_the_bridge_needs():
    for f in ('SETUP.md', 'docs/SERVER_SETUP.md', 'docs/RUNBOOK.md'):
        assert 'libmagic1' in (ROOT / f).read_text(encoding='utf-8'), f
