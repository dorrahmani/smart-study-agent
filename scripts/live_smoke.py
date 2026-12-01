"""
scripts/live_smoke.py - ONE cheap real Gemini call with the mind's full tool list, run by the deploy hook after every
push (21/11/26: a deploy put '' in a tool enum; Gemini answered 400 to every mind call for ~14 hours and the worker
quietly used the old path).

It sends exactly what production sends (agent.mind.tool_list / tool_config, the owner's full set incl. `finish`), with the
cheapest model and a tiny prompt. Nothing executes: the reply is never looked at, no tool runs, nothing is sent.

Exit codes (the hook reads them):
    0  ok
    1  HARD: Gemini rejected the request itself (HTTP 400) and a plain control call without tools succeeded, so the
       tool schema is the culprit -> the hook rolls the deploy back
    2  unverified: 5xx / timeout / quota / auth / unknown (retried twice) -> warn, never roll back
The last stdout line is a one-line reason (no secrets). Cost ~ the tool list's tokens on the lite model; it is logged in
data/usage.jsonl as op 'deploy.live_smoke'.

Test hook: data/live_smoke_fault (untracked, never in git) makes the smoke send a deliberately broken schema once
(an empty enum value) and consumes the file; used to rehearse the rollback on the real server.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODEL = os.environ.get('SSA_SMOKE_MODEL', 'gemini-3.1-flash-lite')
PROMPT = 'smoke test: call finish with kind=answer and reply=ok'
RETRIES = 2                                  # transient failures: two more tries
FAULT = ROOT / 'data' / 'live_smoke_fault'


def classify(err: BaseException) -> str:
    """'schema' (HTTP 400: the request itself is wrong) or 'transient' (anything else: do not blame the deploy)."""
    code = getattr(err, 'code', None)
    if code is None:
        code = getattr(err, 'status_code', None)
    return 'schema' if code == 400 else 'transient'


def one_line(err: BaseException) -> str:
    """The first useful line of an API error, no keys: Gemini's own message names the offending path."""
    txt = str(err).replace('\\n', ' ').replace('\n', ' ')
    for key in (os.environ.get('GEMINI_API_KEY'), os.environ.get('GOOGLE_API_KEY')):
        if key:
            txt = txt.replace(key, '***')
    return ' '.join(txt.split())[:240]


def _tools(fault: bool):
    from agent import mind
    tools = mind.tool_list(True)
    if fault:                                # rehearsal only: the same shape of break as the 21/11 incident
        from google.genai import types as T
        bad = T.FunctionDeclaration(name='smoke_fault', description='x', parameters={
            'type': 'OBJECT', 'properties': {'source': {'type': 'STRING', 'enum': ['all', '']}}})
        tools = [T.Tool(function_declarations=list(tools[0].function_declarations) + [bad])]
    return tools


def _call(client, cfg_kwargs: dict, tools, with_tools: bool):
    from google.genai import types as T
    from agent import mind
    kw = dict(cfg_kwargs)
    if with_tools:
        kw.update(tools=tools, tool_config=mind.tool_config(['finish']))
    return client.models.generate_content(model=MODEL, contents=PROMPT, config=T.GenerateContentConfig(**kw))


def run(sleep=time.sleep) -> tuple[int, str]:
    from utils.env import load_env_dotfile
    load_env_dotfile()
    key = os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY')
    if not key:
        return 2, 'unverified: no Gemini key in the environment'
    fault = FAULT.exists()
    if fault:
        try:
            FAULT.unlink()
        except OSError:
            pass
    import google.genai as genai
    from google.genai import types as T
    from utils.usage_tracker import log_gemini
    client = genai.Client(api_key=key, http_options=T.HttpOptions(timeout=25_000))
    cfg = {'temperature': 0.0, 'max_output_tokens': 200}
    last = None
    for attempt in range(RETRIES + 1):
        try:
            tools = _tools(fault)
            resp = _call(client, cfg, tools, True)
            log_gemini(resp, MODEL, op='deploy.live_smoke')
            return 0, f'ok ({MODEL}, {len(tools[0].function_declarations)} declarations)'
        except Exception as e:                                       # noqa: BLE001
            last = e
            if classify(e) == 'schema':
                break                                                # a 400 does not get better by retrying
            if attempt < RETRIES:
                sleep(3 * (attempt + 1))
    if classify(last) == 'schema':
        try:                                                         # control: the same call without tools
            log_gemini(_call(client, cfg, None, False), MODEL, op='deploy.live_smoke_control')
        except Exception as e:                                       # noqa: BLE001
            return 2, f'unverified: even the control call failed ({one_line(e)})'
        return 1, one_line(last)
    return 2, f'unverified: {type(last).__name__}: {one_line(last)}'


if __name__ == '__main__':
    code, why = run()
    print(why)
    sys.exit(code)
