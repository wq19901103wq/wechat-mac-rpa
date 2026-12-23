import hashlib
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import replace
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.models.base import ChatMessage, SenderType
from src.reply.digital_human import DigitalHumanError, DigitalHumanReplyGenerator, load_digital_human_config
from src.reply.exposure_guard import ContextPrefetch, capture_generation, review_replies


def input_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()



def issue(category='hallucination', quote='已经转好了', reply_index=0):
    return dict(category=category, quote=quote, reply_index=reply_index, reason='上下文没有操作完成的依据')


def model_with(result):
    model = Mock(model_name='test-review-model')
    def respond(messages, **kwargs):
        if '独立梳理上下文' in messages[0]['content']:
            return '{"events":[],"targets":[]}'
        return json.dumps(result, ensure_ascii=False)
    model.chat.side_effect = respond
    return model


@pytest.mark.parametrize('primary,verification', [('allow', 'allow'), ('allow', 'block'), ('block', 'allow')])
def test_direct_context_keeps_full_source_and_independent_verification(primary, verification):
    model = model_with(None)
    verdicts = [dict(decision=value, issues=[issue()] if value == 'block' else [])
                for value in (primary, verification)]
    model.chat.side_effect = [json.dumps(value) for value in verdicts]
    context = dict(context=[dict(sender='甲', text='提醒本人设闹钟', is_self=False),
                            dict(sender='本人', text='收到', is_self=True)])
    material = [dict(role='user', content='完整原始资料')]
    result = review_replies(model, ['已经转好了'], context, [0], material, direct_context=True)
    assert result['decision'] == (verification if primary == 'allow' else primary)
    assert model.chat.call_count == (2 if primary == 'allow' else 1)
    payload = dict(conversation=context, target_indices=[0], generation_material=material, replies=['已经转好了'])
    for call in model.chat.call_args_list:
        assert json.loads(call.args[0][1]['content']) == payload
        assert '独立梳理上下文' not in call.args[0][0]['content']
    if primary == 'allow':
        assert '独立质检员' in model.chat.call_args_list[1].args[0][0]['content']
    assert result['context_review'] == dict(skipped=True, seconds=0.0, prefetched=False, wait_seconds=0.0)
    with sqlite3.connect(os.environ['WECHAT_REPLY_TRACE_DB']) as db:
        rows = db.execute('SELECT kind, status, result_json FROM reply_steps ORDER BY started_at').fetchall()
    assert rows[0][:2] == ('review.context', 'skipped')
    assert rows[1][:2] == ('review.primary', 'ok')
    assert json.loads(rows[1][2])['decision'] == primary
    if primary == 'allow':
        assert rows[2][:2] == ('review.verify', 'ok')
        assert json.loads(rows[2][2])['decision'] == verification
    else:
        assert rows[2][:2] == ('review.verify', 'skipped')
        assert json.loads(rows[2][2]) == dict(reason='primary_blocked')


def test_generation_capture_preserves_final_tool_material_and_restores_clients_on_error():
    client = model_with(dict(replies=['草稿']))
    clients = {'private': client, 'group': client}
    first = [dict(role='system', content='身份和人设')]
    final = first + [dict(role='user', content='Wiki 查询结果：本人在北京')]
    with pytest.raises(RuntimeError):
        with capture_generation(clients) as captured:
            clients['group'].chat(first, json_mode=True)
            clients['group'].chat(final, json_mode=True)
            final.append(dict(role='user', content='后续修改'))
            assert captured == final[:-1]
            assert clients['group'].model_name == client.model_name
            raise RuntimeError('generation failed')
    assert clients == {'private': client, 'group': client}


def test_context_prefetch_overlaps_generation_without_inheriting_generation_context():
    barrier = Barrier(2)
    marker = ContextVar('generation_validator', default='outside generation')
    context = dict(chat_type='group', context=[dict(text='问题')])
    material = [dict(role='system', content='原始依据')]
    review = model_with(None)
    def analyze(messages, **kwargs):
        assert marker.get() == 'outside generation'
        barrier.wait(timeout=2)
        return '{"events":[],"targets":[]}'
    review.chat.side_effect = analyze
    generation = model_with(None)
    generation.chat.side_effect = lambda *args, **kwargs: barrier.wait(timeout=2)
    clients = dict(group=generation)
    with ThreadPoolExecutor(max_workers=1) as pool:
        prefetch = ContextPrefetch(pool, review, context, [0])
        token = marker.set('generation only')
        try:
            with capture_generation(clients, prefetch.start) as captured:
                clients['group'].chat(material)
        finally:
            marker.reset(token)
        assert prefetch.future.result()['analysis'] == dict(events=[], targets=[])
        review.chat.side_effect = lambda *args, **kwargs: '{"decision":"allow","issues":[]}'
        result = review_replies(review, ['回复'], context, [0], captured, prefetch=prefetch)
    assert result['context_review']['prefetched'] is True and result['parallel'] is False
    assert review.chat.call_count == 3


class ExposureRuntime:
    def __init__(self, instance, **config):
        self.binding = dict(instance=instance, generator='g-test', data='d-test',
                            config_sha256='a' * 64, sources_sha256='b' * 64)
        self.replies = ['好的', '已经转好了']
        self.model = model_with(dict(decision='block', issues=[issue(reply_index=1)]))
        self.generator = SimpleNamespace(_llm={'private': self.model, 'group': self.model})
        self.closed = False

    def draft(self, request, *, review=None):
        value = request['input']
        generation_messages = []
        if self.replies:
            generation_messages = [
                dict(role='system', content='本人是小钱，尚未进行转账'),
                dict(role='user', content=json.dumps(value, ensure_ascii=False))]
            self.generator._llm[value['chat_type']].chat(generation_messages, json_mode=True)
        return dict(request_id=request['request_id'], binding=dict(self.binding), draft_only=True, sent=False,
                    status='draft' if self.replies else 'silence', replies=list(self.replies), input_sha256='c' * 64,
                    input_payload_sha256=input_digest(value), generation_messages=generation_messages)

    def review(self, client, **review):
        return review_replies(self.generator._llm[client], **review)

    def close(self):
        self.closed = True


def message(**kwargs):
    return replace(ChatMessage('请帮我转账', 'friend', SenderType.OTHER, 'example',
                               chatroom_id='source-test', create_time=100, local_id=17, server_id='19'), **kwargs)


@pytest.fixture
def generator(tmp_path, monkeypatch):
    runtime = ExposureRuntime('test')
    monkeypatch.setattr('src.reply.digital_human._load_runtime', lambda repository: lambda *args, **kwargs: runtime)
    generator = DigitalHumanReplyGenerator(tmp_path, 'test')
    yield generator, runtime
    generator.close()


def test_generator_blocks_entire_turn_from_actual_model_review(generator):
    generator, runtime = generator
    target = message()
    assert generator.generate([target], [target], tick_id=7) == []
    assert generator.last_generation_failed is False
    assert generator.last_exposure_block['rule'] == 'hallucination'
    assert generator.last_exposure_block['replies'] == runtime.replies
    review = generator.last_generation_trace[-1]
    assert review['type'] == 'reply_review' and review['decision'] == 'block'
    assert review['model'] == 'test-review-model'
    assert runtime.model.chat.call_count == 3
    payload = json.loads(runtime.model.chat.call_args.args[0][1]['content'])
    assert payload['target_indices'] == [0]
    assert payload['generation_material'][0]['content'] == '本人是小钱，尚未进行转账'


@pytest.mark.parametrize('fault', ['timeout', 'invalid', 'missing_evidence'])
def test_review_failure_keeps_unread_and_draft_trace_without_closing_runtime(generator, fault):
    generator, runtime = generator
    if fault == 'timeout':
        runtime.model.chat.side_effect = ['draft', TimeoutError('review timed out')]
    elif fault == 'invalid':
        runtime.model.chat.side_effect = None
        runtime.model.chat.return_value = '{"decision":"allow","issues":[{}]}'
    else:
        original_draft = runtime.draft
        def without_evidence(request):
            result = original_draft(request)
            result.pop('generation_messages')
            return result
        runtime.draft = without_evidence
    target = message()
    assert generator.generate([target], [target]) == []
    assert generator.last_generation_failed is True and generator.last_exposure_block is None
    assert generator.last_generation_trace[-1]['type'] == 'reply_review_error'
    assert json.loads(generator.last_raw_response)['replies'] == runtime.replies
    assert not runtime.closed


def test_silence_skips_model_review(generator):
    generator, runtime = generator
    runtime.replies = []
    target = message()
    assert generator.generate([target], [target]) == []
    runtime.model.chat.assert_not_called()
    assert generator.last_generation_failed is False and generator.last_exposure_block is None


def test_targets_are_relative_to_truncated_context_and_later_observed_self_is_preserved(generator):
    generator, runtime = generator
    runtime.model.chat.return_value = '{"decision":"allow","issues":[]}'
    runtime.model.chat.side_effect = lambda messages, **kw: ('{"events":[],"targets":[]}'
        if '独立梳理上下文' in messages[0]['content'] else '{"decision":"allow","issues":[]}')
    prior = [message(text=f'旧消息{i}', observed_at=i + 1) for i in range(203)]
    target = message(observed_at=204)
    later = message(text='已经回复过了', sender_type=SenderType.SELF, observed_at=205)
    assert generator.generate([target], prior + [target, later]) == runtime.replies
    payload = json.loads(runtime.model.chat.call_args.args[0][1]['content'])
    assert len(payload['conversation']['context']) == 200 and payload['target_indices'] == [198]
    assert payload['conversation']['context'][-1]['is_self'] is True
    assert payload['conversation']['context'][-1]['text'] == '已经回复过了'


@pytest.mark.parametrize('chat_type', ['private', 'group'])
def test_selected_review_client_preserves_generation_route_and_evidence(tmp_path, monkeypatch, chat_type):
    runtime = ExposureRuntime('test')
    private = model_with(dict(replies=runtime.replies))
    group = model_with(dict(decision='block', issues=[issue(reply_index=1)]))
    runtime.generator._llm = {'private': private, 'group': group}
    monkeypatch.setattr('src.reply.digital_human._load_runtime', lambda repository: lambda *args, **kwargs: runtime)
    config_path = tmp_path / 'digital_human.json'
    config_path.write_text(json.dumps(dict(repository=str(tmp_path), instance='test',
                                         timeout_seconds=900, review_client='group')))
    with_context = load_digital_human_config(config_path)
    generator = DigitalHumanReplyGenerator(**with_context)
    target = message()
    try:
        assert generator.generate([target], [target], is_group=chat_type == 'group') == []
        assert not generator.last_generation_failed
        assert generator.last_exposure_block['rule'] == 'hallucination'
        assert private.chat.call_count == (1 if chat_type == 'private' else 0)
        assert group.chat.call_count == (2 if chat_type == 'private' else 3)
        generation_call = runtime.generator._llm[chat_type].chat.call_args_list[0]
        payload = json.loads(group.chat.call_args.args[0][1]['content'])
        assert payload['generation_material'] == generation_call.args[0]
        assert payload['conversation']['chat_type'] == chat_type
        assert generator.runtime_config['review_client'] == 'group'
    finally:
        generator.close()


@pytest.mark.parametrize('review_client', ['', 'unknown', True, [], {}])
def test_invalid_review_client_is_rejected_before_runtime_load(tmp_path, monkeypatch, review_client):
    load = Mock()
    monkeypatch.setattr('src.reply.digital_human._load_runtime', load)
    config_path = tmp_path / 'digital_human.json'
    config_path.write_text(json.dumps(dict(repository=str(tmp_path), instance='test',
                                         timeout_seconds=900, review_client=review_client)))
    with pytest.raises(DigitalHumanError, match='审查客户端'):
        DigitalHumanReplyGenerator(**load_digital_human_config(config_path))
    load.assert_not_called()
