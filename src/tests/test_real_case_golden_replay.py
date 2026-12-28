"""Offline golden replay of real frozen candidates through the real dh_worker subprocess.

Strict sequence replay per case + exact prompt comparison so divergences can be
attributed to prompt/input drift vs code logic changes on identical prompts.
Zero private data lives in this file; skips on GitHub CI or when fixtures are absent.
"""
import json
import os
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_FIXTURE = _ROOT / 'data/reply-quality-knowledge/golden-fixtures/golden_g0339.json'

_BOOTSTRAP = r'''
import atexit
import json
import os
import sys
from importlib.machinery import PathFinder

_FIXTURE_PATH = os.environ.get('DH_GOLDEN_FIXTURE', '')
_REPORT_PATH = os.environ.get('GOLDEN_REPORT_PATH', '')
_TOKEN_PATH = os.environ.get('GOLDEN_CASE_TOKEN_FILE', '')
with open(_FIXTURE_PATH, encoding='utf-8') as _f:
    _DATA = json.load(_f)

CASE_MAP = {c['n']: c for c in _DATA['cases']}
STATE = dict(token=None, n=None, ptr=0, reports=[], web=[], browse=[])

def _search_stub(q, timeout=None):
    if STATE['web']:
        return STATE['web'].pop(0)
    return []

def _browse_stub(url, timeout=None):
    if STATE['browse']:
        return STATE['browse'].pop(0)
    return ''

def _live():
    with open('/tmp/golden_live_report.json', 'w', encoding='utf-8') as _f:
        json.dump(STATE['reports'], _f, ensure_ascii=False)
SCORES = {}
for case in _DATA['cases']:
    for k, v in case['pointwise_scores'].items():
        SCORES[k] = v


def _sync_token():
    if not _TOKEN_PATH or not os.path.exists(_TOKEN_PATH):
        return
    tok = open(_TOKEN_PATH, encoding='utf-8').read().strip()
    if tok and tok != STATE['token']:
        STATE['token'] = tok
        STATE['n'] = int(tok)
        STATE['ptr'] = 0
        STATE['web'] = [list(b) for b in CASE_MAP[STATE['n']].get('web_batches', [])]
        STATE['browse'] = list(CASE_MAP[STATE['n']].get('browse_pages', []))
        STATE['reports'].append(dict(n=STATE['n'], prompt_diffs=[], extra_calls=[]))


def _chat_stub(self, turns, json_mode=False, **kwargs):
    _sync_token()
    seq = CASE_MAP[STATE['n']]['seq'] if STATE['n'] in CASE_MAP else []
    ptr = STATE['ptr']
    cur = STATE['reports'][-1]
    sys_raw = "\n".join(m.get('content', '') for m in turns if m.get('role') == 'system')
    sys_now = (sys_raw + "\n只输出合法 JSON，不要输出任何其他文字。").strip()
    non_sys = [dict(role=m.get('role'), content=m.get('content')) for m in turns if m.get('role') != 'system']
    if ptr < len(seq):
        item = seq[ptr]
        if item['system'] != sys_now or list(item['messages']) != non_sys:
            snippet = ''
            try:
                a_u = item['messages'][-1].get('content', '') if item['messages'] else ''
                b_u = non_sys[-1].get('content', '') if non_sys else ''
                pos = next((k for k in range(min(len(a_u), len(b_u))) if a_u[k] != b_u[k]), min(len(a_u), len(b_u)))
                snippet = 'REC: ' + a_u[max(0, pos-80):pos+160] + '  ||  GOT: ' + b_u[max(0, pos-80):pos+160]
            except Exception as e:
                snippet = 'snippet err ' + str(e)
            cur['prompt_diffs'].append(dict(step=ptr, sys_equal=item['system'] == sys_now,
                                           msg_equal=list(item['messages']) == non_sys, diff_snippet=snippet))
        STATE['ptr'] += 1
        _live()
        return item['response']
    cur['extra_calls'].append(sys_now[:40])
    return '{"checks": []}' if sys_now.startswith('审阅未发送') else '{"replies": [], "keep": true}'


def _review_stub(self, online_input, replies, *, trace=None, timeout=None):
    key = json.dumps(list(replies), ensure_ascii=False)
    s = SCORES.get(key)
    if s is None:
        s = 0.001
    blocked = s < self.threshold
    return dict(decision='block' if blocked else 'allow', model=self.judge,
                policy='pointwise', score=s, threshold=self.threshold,
                seconds=0.0, parallel=False, issues=[])


def _report():
    if _REPORT_PATH:
        with open(_REPORT_PATH, 'w', encoding='utf-8') as f:
            json.dump(STATE['reports'], f, ensure_ascii=False)
atexit.register(_report)


class _LoaderWrap:
    def __init__(self, loader, fullname):
        self.loader = loader
        self.fullname = fullname

    def create_module(self, spec):
        if hasattr(self.loader, 'create_module'):
            return self.loader.create_module(spec)
        return None

    def exec_module(self, module):
        self.loader.exec_module(module)
        if self.fullname == 'src.generator.context.kimi_web':
            module.search = _search_stub
            module.browse = _browse_stub
        elif self.fullname == 'src.llm':
            module.ChatClient.chat = _chat_stub
        elif self.fullname == 'src.review.pointwise':
            module.PointwiseReview.review = _review_stub
            module.PointwiseReview.warm = lambda self: None


class _Finder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname not in ('src.llm', 'src.review.pointwise', 'src.generator.context.kimi_web'):
            return None
        spec = PathFinder.find_spec(fullname, path, target)
        if spec is not None and spec.loader is not None:
            spec.loader = _LoaderWrap(spec.loader, fullname)
        return spec


sys.meta_path.insert(0, _Finder())
'''


def _fixture_path():
    return Path(os.environ.get('GOLDEN_REPLAY_FIXTURE', str(_DEFAULT_FIXTURE)))


def _worktree():
    import tempfile
    return Path(os.environ.get('GOLDEN_DH_WORKTREE') or str(Path(tempfile.gettempdir()) / 'dh-quality-v3'))


@pytest.mark.skipif(bool(os.environ.get('CI')) or not _fixture_path().is_file(),
                    reason='仅本地运行：GitHub CI 或未生成本地私有黄金夹具时跳过')
def test_frozen_golden_replay_through_real_worker_matches_recorded(tmp_path):
    import subprocess as _sp
    from src.reply.digital_human import DigitalHumanDraftClient, load_digital_human_config
    from src.reply import pipeline_log

    fixture = _fixture_path()
    worktree = _worktree()
    if not (worktree / '.venv/bin/python').is_file():
        pytest.skip(f'候选 worktree 不存在: {worktree}')

    data = json.loads(fixture.read_text(encoding='utf-8'))
    log_file = tmp_path / 'golden_worker.log'
    report_file = tmp_path / 'golden_report.json'
    token_file = tmp_path / 'case_token.txt'

    dh_worker_path = _ROOT / 'src' / 'reply' / 'dh_worker.py'
    runner_file = tmp_path / 'golden_worker_runner.py'
    runner_file.write_text(
        "import runpy, sys, traceback\n"
        f"sys.path.insert(0, {str(dh_worker_path.parent)!r})\n"
        f"sys.path.insert(0, {str(_ROOT)!r})\n"
        f"_LF = {str(log_file)!r}\n"
        "def _hook(t, v, tb):\n"
        "    open(_LF, 'a', encoding='utf-8').write('EXC: ' + ''.join(traceback.format_exception(t, v, tb)))\n"
        "sys.excepthook = _hook\n" + _BOOTSTRAP +
        f"\nrunpy.run_path({str(dh_worker_path)!r}, run_name='__main__')\n",
        encoding='utf-8')

    orig_popen = _sp.Popen

    def _patched_popen(cmd, *args, **kwargs):
        if isinstance(cmd, (list, tuple)) and any(str(c).endswith('dh_worker.py') for c in cmd):
            cmd = [str(runner_file) if str(c).endswith('dh_worker.py') else str(c) for c in cmd]
            kwargs['env'] = dict(os.environ, DH_GOLDEN_FIXTURE=str(fixture),
                                 GOLDEN_REPORT_PATH=str(report_file),
                                 GOLDEN_CASE_TOKEN_FILE=str(token_file))
        return orig_popen(cmd, *args, **kwargs)

    _sp.Popen = _patched_popen

    cfg = load_digital_human_config()
    cfg['repository'] = worktree.resolve()
    cfg['generator_ref'] = data['candidate']

    mismatches = []
    try:
        with DigitalHumanDraftClient(**cfg) as client:
            assert client.binding['generator'] == data['candidate']
            for case in data['cases']:
                n = case['n']
                token_file.write_text(str(n), encoding='utf-8')
                with pipeline_log.step('golden_replay', dict(n=n), session_id='golden-test', tick_id=n):
                    if case['expect_error']:
                        with pytest.raises(Exception):
                            client.draft(case['input'], keep_worker_on_request_error=True)
                        continue
                    try:
                        resp = client.draft(case['input'], keep_worker_on_request_error=True)
                    except Exception as exc:
                        mismatches.append(dict(n=n, got_error=f'{type(exc).__name__}: {exc}',
                                              want_decision=case['expected']['pipeline'].get('decision')))
                        continue
                    exp = case['expected']
                    got = dict(replies=resp.get('replies'), decision=resp['pipeline'].get('decision'),
                               stage=resp['pipeline'].get('stage'), score=resp['pipeline'].get('score'))
                    want = dict(replies=exp.get('replies'), decision=exp['pipeline'].get('decision'),
                                stage=exp['pipeline'].get('stage'), score=exp['pipeline'].get('score'))
                    same_text = (got['replies'] == want['replies'] and got['decision'] == want['decision']
                                 and got['stage'] == want['stage'])
                    same_score = ((got['score'] is None and want['score'] is None)
                                  or (got['score'] is not None and want['score'] is not None
                                      and abs(got['score'] - want['score']) < 1e-6))
                    if not (same_text and same_score):
                        mismatches.append(dict(n=n, got=got, want=want))
    except Exception:
        if log_file.exists():
            print('WORKER LOG TAIL:\n', log_file.read_text(encoding='utf-8', errors='replace')[-2000:])
        raise
    finally:
        _sp.Popen = orig_popen

    reports = json.loads(report_file.read_text(encoding='utf-8')) if report_file.exists() else []
    report_out = tmp_path / 'golden_seq_report.json'
    report_out.write_text(
        json.dumps(dict(mismatches=mismatches, reports=reports), ensure_ascii=False, indent=2), encoding='utf-8')
    diff_cases = [r for r in reports if r.get('prompt_diffs') or r.get('extra_calls')]
    assert not mismatches and not diff_cases, (
        f"黄金回放差异：结果不一致 {len(mismatches)}/{len(data['cases'])}, 提示词有差异 {len(diff_cases)}/{len(data['cases'])}\n"
        f"结果差异: {json.dumps(mismatches[:4], ensure_ascii=False)}\n"
        f"提示词差异概况: {json.dumps(diff_cases[:6], ensure_ascii=False)}\n"
        f"完整报告: {report_out}"
    )
