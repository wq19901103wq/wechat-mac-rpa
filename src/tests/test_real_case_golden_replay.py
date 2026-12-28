"""Offline golden replay of real frozen candidates through the real dh_worker subprocess.

Strict sequence replay per case + exact prompt comparison so divergences can be
attributed to prompt/input drift vs code logic changes on identical prompts.
Web/browse results are replayed from recorded FIFO batches (queries/URLs not re-compared)
and pointwise scores from per-case draft-tuple lookup (call order not re-compared);
native tool calls are counted and fail strict checks. Failure messages never print
raw prompt/reply text, and every assert only evaluates precomputed scalars (booleans,
ints, non-private strings) so pytest assertion introspection cannot expand reply containers.
Zero private data lives in this file; skips on GitHub CI or when fixtures are absent.
"""
import json
import os
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_FIXTURE = _ROOT / 'data/reply-quality-knowledge/golden-fixtures/golden_g0339.json'
# Verified deterministic pointwise call counts per case across repeated frozen g-0339 runs.
EXPECTED_REVIEWS = {1: 4, 2: 4, 3: 4, 4: 4, 5: 5, 6: 0, 7: 4, 8: 1, 9: 5, 10: 2, 11: 3, 12: 2, 13: 1}

_BOOTSTRAP = r'''
import atexit
import hashlib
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


def _write_report():
    if not _REPORT_PATH:
        return
    for rep in STATE['reports']:
        if rep.get('n') == STATE['n']:
            rep['consumed'] = STATE['ptr']
            rep['unconsumed_web'] = len(STATE['web'])
            rep['unconsumed_browse'] = len(STATE['browse'])
    tmp = _REPORT_PATH + f'.{os.getpid()}.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(STATE['reports'], f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, _REPORT_PATH)


def _search_stub(q, timeout=None):
    _sync_token()
    if STATE['web']:
        out = STATE['web'].pop(0)
        _write_report()
        return out
    if STATE['reports']:
        STATE['reports'][-1]['extra_web'] += 1
        _write_report()
    return []


def _browse_stub(url, timeout=None):
    _sync_token()
    if STATE['browse']:
        out = STATE['browse'].pop(0)
        _write_report()
        return out
    if STATE['reports']:
        STATE['reports'][-1]['extra_browse'] += 1
        _write_report()
    return ''


def _sync_token():
    if not _TOKEN_PATH or not os.path.exists(_TOKEN_PATH):
        return
    with open(_TOKEN_PATH, encoding='utf-8') as f:
        tok = f.read().strip()
    if tok and tok != STATE['token']:
        STATE['token'] = tok
        STATE['n'] = int(tok)
        STATE['ptr'] = 0
        STATE['web'] = [list(b) for b in CASE_MAP[STATE['n']].get('web_batches', [])]
        STATE['browse'] = list(CASE_MAP[STATE['n']].get('browse_pages', []))
        STATE['reports'].append(dict(
            n=STATE['n'], prompt_diffs=[], extra_calls=[], score_misses=[],
            extra_web=0, extra_browse=0, review_calls=0, native_tools=0,
            unconsumed_web=0, unconsumed_browse=0,
            consumed=0, expected_calls=len(CASE_MAP[STATE['n']]['seq'])))
        _write_report()


def _chat_stub(self, turns, json_mode=False, **kwargs):
    _sync_token()
    seq = CASE_MAP[STATE['n']]['seq'] if STATE['n'] in CASE_MAP else []
    ptr = STATE['ptr']
    cur = STATE['reports'][-1]
    native = kwargs.get('tools') is not None
    if native:
        cur['native_tools'] += 1
    sys_raw = "\n".join(m.get('content', '') for m in turns if m.get('role') == 'system')
    # Mirror ChatClient.chat (anthropic branch): append JSON instruction only when json_mode and not native.
    sys_now = (sys_raw + "\n只输出合法 JSON，不要输出任何其他文字。").strip() if (json_mode and not native) else sys_raw
    non_sys = [dict(role=m.get('role'), content=m.get('content')) for m in turns if m.get('role') != 'system']
    if ptr < len(seq):
        item = seq[ptr]
        if item['system'] != sys_now or list(item['messages']) != non_sys:
            a_u = str(item['messages'][-1].get('content', '')) if item['messages'] else ''
            b_u = str(non_sys[-1].get('content', '')) if non_sys else ''
            pos = next((k for k in range(min(len(a_u), len(b_u))) if a_u[k] != b_u[k]), min(len(a_u), len(b_u)))
            cur['prompt_diffs'].append(dict(
                step=ptr, sys_equal=item['system'] == sys_now, msg_equal=list(item['messages']) == non_sys,
                first_diff_pos=pos, rec_sys_sha=hashlib.sha256(item['system'].encode()).hexdigest()[:12],
                got_sys_sha=hashlib.sha256(sys_now.encode()).hexdigest()[:12]))
        STATE['ptr'] += 1
        _write_report()
        return item['response']
    cur['extra_calls'].append(len(cur['extra_calls']) + 1)
    _write_report()
    raise AssertionError('unexpected extra LLM call beyond recorded sequence')


def _review_stub(self, online_input, replies, *, trace=None, timeout=None):
    _sync_token()
    cur = STATE['reports'][-1]
    cur['review_calls'] += 1
    key = json.dumps(list(replies), ensure_ascii=False)
    scores = CASE_MAP[STATE['n']]['pointwise_scores']
    if key not in scores:
        cur['score_misses'].append(hashlib.sha256(key.encode()).hexdigest()[:12])
        _write_report()
        raise AssertionError('unrecorded pointwise draft tuple for this case')
    s = scores[key]
    blocked = s < self.threshold
    return dict(decision='block' if blocked else 'allow', model=self.judge,
                policy='pointwise', score=s, threshold=self.threshold,
                seconds=0.0, parallel=False, issues=[])


atexit.register(_write_report)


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

    from src.reply import pipeline_log
    from src.reply.dh_runtime import WorkerRequestError
    from src.reply.digital_human import DigitalHumanDraftClient, load_digital_human_config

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
    runner_src = (
        "import runpy, sys, traceback, os\n"
        f"sys.path.insert(0, {str(dh_worker_path.parent)!r})\n"
        f"sys.path.insert(0, {str(_ROOT)!r})\n"
        f"_LF = {str(log_file)!r}\n"
        "def _hook(t, v, tb):\n"
        "    _fd = os.open(_LF, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)\n"
        "    with os.fdopen(_fd, 'a', encoding='utf-8') as _f: _f.write('EXC: ' + ''.join(traceback.format_exception(t, v, tb)))\n"
        "sys.excepthook = _hook\n" + _BOOTSTRAP +
        f"\nrunpy.run_path({str(dh_worker_path)!r}, run_name='__main__')\n"
    )
    compile(runner_src, str(runner_file), 'exec')
    runner_file.write_text(runner_src, encoding='utf-8')
    runner_file.chmod(0o600)
    _fd = os.open(str(token_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.close(_fd)
    token_file.chmod(0o600)

    orig_popen = _sp.Popen

    def _patched_popen(cmd, *args, **kwargs):
        if isinstance(cmd, (list, tuple)) and any(str(c).endswith('dh_worker.py') for c in cmd):
            cmd = [str(runner_file) if str(c).endswith('dh_worker.py') else str(c) for c in cmd]
            kwargs['env'] = dict(os.environ, DH_GOLDEN_FIXTURE=str(fixture),
                                 GOLDEN_REPORT_PATH=str(report_file),
                                 GOLDEN_CASE_TOKEN_FILE=str(token_file),
                                 PYTHONDONTWRITEBYTECODE='1')
        return orig_popen(cmd, *args, **kwargs)

    _sp.Popen = _patched_popen

    cfg = load_digital_human_config()
    if os.environ.get('GOLDEN_DH_INSTANCES_ROOT'):
        cfg['instances_root'] = Path(os.environ['GOLDEN_DH_INSTANCES_ROOT'])
    if os.environ.get('GOLDEN_DH_ENV_FILE'):
        cfg['env_file'] = Path(os.environ['GOLDEN_DH_ENV_FILE'])
    cfg['repository'] = worktree.resolve()
    cfg['generator_ref'] = data['candidate']

    mismatches = []
    cases_seen = []
    try:
        with DigitalHumanDraftClient(**cfg) as client:
            binding_ok = client.binding['generator'] == data['candidate']
            assert binding_ok
            worker_proc = client._runtime._process
            for case in data['cases']:
                n = case['n']
                cases_seen.append(n)
                token_file.write_text(str(n), encoding='utf-8')
                with pipeline_log.step('golden_replay', dict(n=n), session_id='golden-test', tick_id=n):
                    if case['expect_error']:
                        with pytest.raises(WorkerRequestError) as exc_info:
                            client.draft(case['input'], keep_worker_on_request_error=True)
                        remote_type = exc_info.value.remote_type
                        assert remote_type == 'DraftRejected'
                        worker_alive = worker_proc.poll() is None
                        assert worker_alive, f'case {n} worker crashed'
                        continue
                    resp = client.draft(case['input'], keep_worker_on_request_error=True)
                    draft_only_ok = resp.get('sent') is False and resp.get('draft_only') is True
                    assert draft_only_ok, f'case {n} not draft-only'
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
            all_workers_alive = worker_proc.poll() is None
            assert all_workers_alive
    except Exception:
        print(f'Worker private log file path (contents not printed): {log_file}')
        raise
    finally:
        _sp.Popen = orig_popen

    expected_ns = [c['n'] for c in data['cases']]
    ns_ok = expected_ns == list(range(1, 14)) and cases_seen == expected_ns
    err_ns_ok = [c['n'] for c in data['cases'] if c['expect_error']] == [12]
    rep_exists_ok = report_file.is_file() and report_file.stat().st_size > 0
    assert ns_ok and err_ns_ok and rep_exists_ok, 'golden case/report coverage invariant failed'

    reports = json.loads(report_file.read_text(encoding='utf-8'))
    by_n = {}
    duplicate_ns = []
    for r in reports:
        if r['n'] in by_n:
            duplicate_ns.append(r['n'])
        by_n[r['n']] = r

    report_out = tmp_path / 'golden_seq_report.json'
    _rfd = os.open(str(report_out), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(_rfd, 'w', encoding='utf-8') as _rf:
        json.dump(dict(mismatches=mismatches, reports=reports), _rf, ensure_ascii=False, indent=2)
    report_out.chmod(0o600)

    seq_problems = []
    for case in data['cases']:
        n = case['n']
        rep = by_n.get(n)
        if rep is None:
            seq_problems.append(dict(n=n, problem='missing_report'))
            continue
        for field in ('prompt_diffs', 'extra_calls', 'score_misses'):
            if rep.get(field) != []:
                cnt = len(rep[field]) if isinstance(rep[field], list) else -1
                seq_problems.append(dict(n=n, problem=field, count=cnt))
        for field in ('extra_web', 'extra_browse', 'native_tools', 'unconsumed_web', 'unconsumed_browse'):
            if rep.get(field) != 0:
                seq_problems.append(dict(n=n, problem=field, count=rep.get(field)))
        if rep.get('review_calls') != EXPECTED_REVIEWS.get(n):
            seq_problems.append(dict(n=n, problem='review_calls', count=rep.get('review_calls')))
        if rep.get('consumed') != len(case['seq']) or rep.get('expected_calls') != len(case['seq']):
            seq_problems.append(dict(n=n, problem='consumed_calls', count=rep.get('consumed'),
                                    want=len(case['seq'])))

    coverage_ok = (not duplicate_ns and set(by_n) == set(expected_ns) and len(reports) == len(expected_ns))
    total_errors = len(mismatches) + len(seq_problems)
    mismatch_summary = [dict(n=m['n'], got_decision=m['got']['decision'], want_decision=m['want']['decision'],
                             got_stage=m['got']['stage'], want_stage=m['want']['stage']) for m in mismatches[:4]]
    summary_text = json.dumps(dict(seq_problems=seq_problems[:12], decision_summary=mismatch_summary),
                              ensure_ascii=False)
    assert coverage_ok, f'worker case coverage mismatch: report_out={report_out}'
    assert total_errors == 0, (
        f'黄金回放差异（题号/计数/决策摘要，不含私聊原文）: {summary_text}；私有详情见本地 0600 文件: {report_out}'
    )
