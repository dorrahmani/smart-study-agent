"""
docs/demo/render.py: re-render the README demo from docs/demo/demo.html. All text lives in scenes.he.js
(the main, all-Hebrew video) and scenes.js (the same chats with English captions).

    pip install playwright && python -m playwright install chromium     # once
    python docs/demo/render.py                  # Hebrew → docs/assets/demo.mp4, docs/assets/demo.gif
    python docs/demo/render.py --lang en        # English captions → docs/assets/demo.en.mp4, demo.en.gif, social-preview.png
    python docs/demo/render.py --fps 15 --gif-width 960

It first runs scripts/release_scan.py (the demo text must be free of secrets and personal data), then drives the page
headless frame by frame (renderAt(t) is deterministic, so every run gives the same video), and encodes with ffmpeg.
Needs ffmpeg on PATH. Nothing here calls a model or the network.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
ASSETS = ROOT / 'docs' / 'assets'


def scan() -> None:
    r = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'release_scan.py')], cwd=ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    if r.returncode != 0:
        print(r.stdout[-2000:])
        sys.exit('release_scan found something: fix it before rendering')


def frames(out: Path, fps: int, lang: str) -> float:
    from playwright.sync_api import sync_playwright
    url = (HERE / 'demo.html').as_uri()
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={'width': 1280, 'height': 720}, device_scale_factor=1)
        page.goto(url + f'?frames=1&lang={lang}')
        page.wait_for_function('window.DEMO_TOTAL > 0')
        page.evaluate('document.fonts.ready')
        total = float(page.evaluate('window.DEMO_TOTAL'))
        n = int(total * fps)
        for i in range(n):
            page.evaluate(f'renderAt({i / fps:.4f})')
            page.screenshot(path=str(out / f'f{i:05d}.png'))
        if lang == 'en':        # the social preview stays English (link previews are seen everywhere)
            poster = b.new_page(viewport={'width': 1280, 'height': 640}, device_scale_factor=1)
            poster.goto(url + '?poster=1')
            poster.wait_for_timeout(300)
            poster.screenshot(path=str(ASSETS / 'social-preview.png'))
        b.close()
    return total


def encode(tmp: Path, fps: int, gif_width: int, gif_fps: int, stem: str) -> None:
    ff = shutil.which('ffmpeg') or sys.exit('ffmpeg is not on PATH')
    src = ['-framerate', str(fps), '-i', str(tmp / 'f%05d.png')]
    subprocess.run([ff, '-y', '-loglevel', 'error', *src, '-c:v', 'libx264', '-preset', 'slow', '-crf', '24',
                    '-pix_fmt', 'yuv420p', '-r', '30', '-movflags', '+faststart', str(ASSETS / f'{stem}.mp4')], check=True)
    vf = (f'fps={gif_fps},scale={gif_width}:-1:flags=lanczos,split[a][b];'
          f'[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle')
    subprocess.run([ff, '-y', '-loglevel', 'error', *src, '-vf', vf, '-loop', '0', str(ASSETS / f'{stem}.gif')], check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--fps', type=int, default=15)
    ap.add_argument('--gif-width', type=int, default=960)
    ap.add_argument('--gif-fps', type=int, default=8)
    ap.add_argument('--lang', choices=('he', 'en'), default='he')
    ap.add_argument('--no-scan', action='store_true')
    a = ap.parse_args()
    if not a.no_scan:
        scan()
    ASSETS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        total = frames(tmp, a.fps, a.lang)
        stem = 'demo' if a.lang == 'he' else 'demo.en'
        encode(tmp, a.fps, a.gif_width, a.gif_fps, stem)
    for f in (f'{stem}.mp4', f'{stem}.gif') + (('social-preview.png',) if a.lang == 'en' else ()):
        print(f'{f}: {(ASSETS / f).stat().st_size / 1e6:.2f} MB')
    print(f'length: {total:.1f} s')


if __name__ == '__main__':
    main()
