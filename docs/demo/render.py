"""
docs/demo/render.py: re-render the README demo from docs/demo/demo.html. All text lives in scenes.he.js
(the main, all-Hebrew video) and scenes.js (the same chats with English captions); the voice-over lines live in
narration.he.json and narration.en.json.

    pip install playwright && python -m playwright install chromium     # once
    pip install edge-tts                                                  # once, for the voice-over (a scratch venv is fine)
    python docs/demo/render.py                  # Hebrew → docs/assets/demo.mp4 (narrated), docs/assets/demo.gif (silent)
    python docs/demo/render.py --lang en        # English → docs/assets/demo.en.mp4, demo.en.gif, social-preview.png
    python docs/demo/render.py --silent         # no voice-over track
    python docs/demo/render.py --tts-python path/to/venv/bin/python      # edge-tts installed in another venv

Voice-over: each line of narration.<lang>.json is synthesized for free with edge-tts (Microsoft's online neural voices,
e.g. he-IL-HilaNeural / he-IL-AvriNeural, en-US-AvaNeural) and placed at the start of its part (intro, each scene,
outro). A part whose line needs more time than its chat animation is lengthened to fit it. The GIF is always silent.

It first runs scripts/release_scan.py (the demo text must be free of secrets and personal data), then drives the page
headless frame by frame (renderAt(t) is deterministic, so every run gives the same video), and encodes with ffmpeg.
Needs ffmpeg and ffprobe on PATH. Nothing here calls a model; only the voice-over step uses the network (edge-tts).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
ASSETS = ROOT / 'docs' / 'assets'
LEAD, TAIL = 0.25, 0.6          # seconds of quiet before a narration line starts in its part, and after it ends
MAX_LEN = 60.0                  # the README promises a demo of a minute at most

# runs under --tts-python (edge-tts may live in a separate venv); the service drops connections now and then
TTS_SCRIPT = '''
import asyncio, json, sys, time, edge_tts
job = json.loads(open(sys.argv[1], encoding='utf-8').read())
async def one(text, out):
    await edge_tts.Communicate(text, job['voice'], rate=job.get('rate', '+0%')).save(out)
for text, out in job['lines']:
    for attempt in range(8):
        try:
            asyncio.run(one(text, out))
            break
        except Exception:
            if attempt == 7:
                raise
            time.sleep(2 + 2 * attempt)
'''


def scan() -> None:
    r = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'release_scan.py')], cwd=ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    if r.returncode != 0:
        print(r.stdout[-2000:])
        sys.exit('release_scan found something: fix it before rendering')


def duration(path: Path) -> float:
    fp = shutil.which('ffprobe') or sys.exit('ffprobe is not on PATH')
    r = subprocess.run([fp, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def narrate(tmp: Path, lang: str, tts_python: str) -> tuple[list[Path], dict] | None:
    """narration.<lang>.json → one mp3 per part (intro, scenes…, outro) and the least time each part needs."""
    src = HERE / f'narration.{lang}.json'
    if not src.exists():
        return None
    n = json.loads(src.read_text(encoding='utf-8'))
    lines = [n['intro'], *n['scenes'], n['outro']]
    outs = [tmp / f'voice{i:02d}.mp3' for i in range(len(lines))]
    job = tmp / 'tts_job.json'
    job.write_text(json.dumps({'voice': n['voice'], 'rate': n.get('rate', '+0%'),
                               'lines': [[t, str(o)] for t, o in zip(lines, outs)]}, ensure_ascii=False), encoding='utf-8')
    r = subprocess.run([tts_python, '-c', TTS_SCRIPT, str(job)], capture_output=True, text=True, encoding='utf-8',
                       errors='replace')
    if r.returncode != 0:
        print(r.stderr[-1500:])
        sys.exit('edge-tts failed: `pip install edge-tts` (or pass --tts-python), or render with --silent')
    need = [round(duration(o) + LEAD + TAIL, 2) for o in outs]
    return outs, {'intro': need[0], 'scenes': need[1:-1], 'outro': need[-1]}


def frames(out: Path, fps: int, lang: str, hold: dict | None = None) -> tuple[float, dict]:
    from playwright.sync_api import sync_playwright
    url = (HERE / 'demo.html').as_uri()
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={'width': 1280, 'height': 720}, device_scale_factor=1)
        if hold:
            page.add_init_script(f'window.DEMO_HOLD = {json.dumps(hold)};')
        page.goto(url + f'?frames=1&lang={lang}')
        page.wait_for_function('window.DEMO_TOTAL > 0')
        page.evaluate('document.fonts.ready')
        total = float(page.evaluate('window.DEMO_TOTAL'))
        times = page.evaluate('window.DEMO_TIMES')
        if total > MAX_LEN:
            sys.exit(f'the demo would be {total:.1f}s (over {MAX_LEN:.0f}s): shorten a narration line or a scene')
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
    return total, times


def encode(tmp: Path, fps: int, gif_width: int, gif_fps: int, stem: str,
           voice: list[Path] | None = None, times: dict | None = None) -> None:
    ff = shutil.which('ffmpeg') or sys.exit('ffmpeg is not on PATH')
    src = ['-framerate', str(fps), '-i', str(tmp / 'f%05d.png')]
    video = tmp / 'video.mp4' if voice else ASSETS / f'{stem}.mp4'
    subprocess.run([ff, '-y', '-loglevel', 'error', *src, '-c:v', 'libx264', '-preset', 'slow', '-crf', '24',
                    '-pix_fmt', 'yuv420p', '-r', '30', '-movflags', '+faststart', str(video)], check=True)
    if voice:                   # each line starts LEAD seconds into its part
        starts = [times['intro'], *times['scenes'], times['outro']]
        ins, chains = [], []
        for k, (f, t0) in enumerate(zip(voice, starts)):
            ins += ['-i', str(f)]
            ms = int((t0 + LEAD) * 1000)
            chains.append(f'[{k + 1}:a]aresample=48000,adelay={ms}|{ms}[v{k}]')
        mix = (';'.join(chains) + ';' + ''.join(f'[v{k}]' for k in range(len(voice)))
               + f'amix=inputs={len(voice)}:normalize=0,apad,atrim=0:{times["total"]:.2f}[a]')
        subprocess.run([ff, '-y', '-loglevel', 'error', '-i', str(video), *ins, '-filter_complex', mix,
                        '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k', '-ac', '2',
                        '-shortest', '-movflags', '+faststart', str(ASSETS / f'{stem}.mp4')], check=True)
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
    ap.add_argument('--silent', action='store_true', help='no voice-over track in the MP4')
    ap.add_argument('--tts-python', default=sys.executable, help='a python that has edge-tts installed')
    a = ap.parse_args()
    if not a.no_scan:
        scan()
    ASSETS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        voice = None if a.silent else narrate(tmp, a.lang, a.tts_python)
        total, times = frames(tmp, a.fps, a.lang, voice[1] if voice else None)
        stem = 'demo' if a.lang == 'he' else 'demo.en'
        encode(tmp, a.fps, a.gif_width, a.gif_fps, stem, voice[0] if voice else None, times)
    for f in (f'{stem}.mp4', f'{stem}.gif') + (('social-preview.png',) if a.lang == 'en' else ()):
        print(f'{f}: {(ASSETS / f).stat().st_size / 1e6:.2f} MB')
    print(f'length: {total:.1f} s' + (' · with voice-over' if voice else ' · silent'))


if __name__ == '__main__':
    main()
