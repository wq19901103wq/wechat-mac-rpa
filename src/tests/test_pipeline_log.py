import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest

from src.reply import pipeline_log


def records():
    with sqlite3.connect(os.environ['WECHAT_REPLY_TRACE_DB']) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute('SELECT * FROM reply_steps ORDER BY started_at')]


def test_input_is_committed_before_operation_and_full_result_is_retained():
    prompt = '完整提示词' * 5000
    with pipeline_log.step('reply', {'prompt': prompt}, session_id='session-test', tick_id=5) as root:
        running = records()[0]
        assert running['status'] == 'running' and running['ended_at'] is None
        assert json.loads(running['request_json'])['prompt'] == prompt
        with pipeline_log.step('retrieval', {'query': 'test'}) as child:
            child.result = {'selected_ids': ['human-1', 'human-2', 'human-3']}
        root.result = {'replies': ['收到']}
    rows = records()
    assert all(row['status'] == 'ok' and row['ended_at'] >= row['started_at'] for row in rows)
    assert len({row['trace_id'] for row in rows}) == 1
    assert rows[1]['parent_step_id'] == rows[0]['step_id']
    assert all(row['session_id'] == 'session-test' and row['tick_id'] == 5 for row in rows)
    assert json.loads(rows[1]['result_json'])['selected_ids'] == ['human-1', 'human-2', 'human-3']
    assert pipeline_log.context() == {}


def test_failed_operation_preserves_full_error_and_original_exception():
    error = ValueError('bad format: information field missing')
    with pytest.raises(ValueError) as caught:
        with pipeline_log.step('prepare', {'input': 'test'}) as pending:
            pending.result = {'raw': 'invalid response'}
            raise error
    assert caught.value is error
    row = records()[0]
    assert row['status'] == 'failed'
    assert json.loads(row['result_json']) == {'raw': 'invalid response'}
    assert json.loads(row['error_json']) == dict(type='ValueError', message=str(error))
    assert pipeline_log.context() == {}


def test_log_is_private_and_excludes_credentials_and_hidden_thinking():
    @dataclass
    class Payload:
        text: str
        source_elements: list

    secret = 'sk-' + 'synthetic-secret-123456'
    with pipeline_log.step('llm', dict(headers={'Authorization': 'Bearer ' + secret},
            api_key=secret, max_tokens=2500, reasoning_content='private-thinking',
            message=Payload('原文保持完整', ['ui-private']),
            content=[dict(type='text', text='visible'), dict(type='thinking', thinking='hidden')])) as record:
        record.result = dict(text='plain answer', error='Bearer ' + secret + '; password=synthetic-password')
    row = records()[0]
    serialized = row['request_json'] + row['result_json']
    assert all(value not in serialized for value in (secret, 'synthetic-password', 'hidden', 'private-thinking', 'ui-private'))
    request = json.loads(row['request_json'])
    assert request['max_tokens'] == 2500
    assert request['message'] == dict(text='原文保持完整')
    assert request['content'] == [dict(type='text', text='visible')]
    path = Path(os.environ['WECHAT_REPLY_TRACE_DB'])
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


def test_logging_failure_does_not_change_operation(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv('WECHAT_REPLY_TRACE_DB', str(tmp_path))
    with pipeline_log.step('reply', {'test': True}) as record:
        record.result = 'still works'
    assert '数据库写入失败' in caplog.text
    monkeypatch.setenv('WECHAT_REPLY_TRACE_DB', str(tmp_path / 'test.db'))
    circular = {}
    circular['self'] = circular
    with pipeline_log.step('reply', circular) as record:
        record.result = 'complete'
    row = records()[0]
    assert json.loads(row['request_json']) == dict(logging_error='RecursionError')
    assert json.loads(row['result_json']) == 'complete'


def test_native_capture_forwards_previous_sink_and_does_not_duplicate():
    previous_events = []
    tracing = SimpleNamespace(_sink=ContextVar('test-native-sink', default=previous_events.append))
    previous = tracing._sink.get()
    with pipeline_log.step('worker.draft', {}) as root, pipeline_log.capture_native(tracing):
        with pipeline_log.capture_native(tracing):
            event = dict(kind='llm', request=dict(body=dict(messages=['full prompt'])), status='running')
            tracing._sink.get()(event)
            assert records()[-1]['status'] == 'running'
            event.update(status='ok', response={'text': 'answer'})
            tracing._sink.get()(None)
            tracing._sink.get()(dict(kind='fewshot', data={'ids': ['1', '2', '3']}, status='ok'))
        root.result = 'done'
    rows = records()
    assert [row['kind'] for row in rows] == ['worker.draft', 'llm', 'fewshot']
    assert json.loads(rows[1]['result_json']) == dict(text='answer')
    assert json.loads(rows[2]['result_json']) == dict(ids=['1', '2', '3'])
    assert previous_events == [event, None, dict(kind='fewshot', data={'ids': ['1', '2', '3']}, status='ok')]
    assert tracing._sink.get() is previous


def test_native_capture_tracks_failed_and_parallel_calls_in_copied_context():
    tracing = SimpleNamespace(_sink=ContextVar('test-parallel-sink', default=None))
    barrier = Barrier(2)

    def call(index):
        event = dict(kind='llm', request={'index': index}, status='running')
        tracing._sink.get()(event)
        barrier.wait(timeout=5)
        event.update(status='failed' if index else 'ok', response={'index': index})
        if index:
            event['error'] = dict(type='TimeoutError', message='timeout')
        tracing._sink.get()(None)

    with pipeline_log.step('worker.draft', {}, tick_id=12), pipeline_log.capture_native(tracing):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(copy_context().run, call, index) for index in range(2)]
            for future in futures:
                future.result(timeout=10)
    rows = records()
    assert len(rows) == 3 and len({row['trace_id'] for row in rows}) == 1
    calls = sorted(rows[1:], key=lambda row: json.loads(row['request_json'])['index'])
    assert [row['status'] for row in calls] == ['ok', 'failed']
    assert all(row['parent_step_id'] == rows[0]['step_id'] and row['tick_id'] == 12 for row in calls)
    assert json.loads(calls[1]['error_json']) == dict(type='TimeoutError', message='timeout')
