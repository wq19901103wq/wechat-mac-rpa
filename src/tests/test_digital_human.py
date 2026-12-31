import hashlib
import json
import importlib.util
import io
import os
import sys
import time
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.models.base import ChatMessage, PerceptionResult, SenderType
from src.reply.digital_human import (
    DigitalHumanDraftClient, DigitalHumanError, DigitalHumanReplyGenerator,
    load_digital_human_config, messages_input,
)
from src.reply.exposure_guard import review_replies
from src.reply.dh_review import default_repository

def input_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@pytest.mark.parametrize('bound_account', [None, 'self-a', 'self-b'])
def test_worker_raw_chat_ids_follow_explicit_account_and_preserve_existing_mappings(monkeypatch, bound_account):
    worker_path = Path(__file__).parents[1] / 'reply/dh_worker.py'
    monkeypatch.syspath_prepend(str(worker_path.parent))
    spec = importlib.util.spec_from_file_location('test_dh_worker', worker_path)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    mapping = {
        'imported-group': {'group:self-a:123@chatroom', 'group:self-b:123@chatroom'},
        'imported-private': {'private:self-a:wxid_friend'},
        'imported-heldout': {'group:self-a:heldout@chatroom'},
        'imported-conflict': {'group:self-a:existing@chatroom'},
        'existing@chatroom': {'group:self-b:existing@chatroom'},
        'ambiguous': {'group:self-a:123@chatroom', 'group:self-b:123@chatroom'},
        'imported-collision': {'group:self-a:collision', 'private:self-a:collision'},
    }
    original = {key: set(value) for key, value in mapping.items()}
    inputs = SimpleNamespace(_source_chats=mapping, self_account_binding=(
        dict(account=bound_account) if bound_account else None))
    runtime = SimpleNamespace(inputs=inputs, binding=dict(generator='g-test'))
    worker.bind_raw_chat_ids(runtime)
    assert mapping == original
    for key, value in original.items():
        assert inputs._source_chats[key] == value
    assert 'unknown' not in inputs._source_chats
    assert 'same display name' not in inputs._source_chats
    if bound_account is None:
        assert inputs._source_chats is mapping
        assert 'raw_chat_ids' not in runtime.binding
        return
    assert inputs._source_chats['123@chatroom'] == {f'group:{bound_account}:123@chatroom'}
    if bound_account == 'self-a':
        assert inputs._source_chats['wxid_friend'] == {'private:self-a:wxid_friend'}
        assert inputs._source_chats['heldout@chatroom'] == {'group:self-a:heldout@chatroom'}
        assert inputs._source_chats['collision'] == original['imported-collision']
    else:
        assert 'wxid_friend' not in inputs._source_chats
        assert 'heldout@chatroom' not in inputs._source_chats
        assert 'collision' not in inputs._source_chats
    aliases = {key: sorted(value) for key, value in inputs._source_chats.items() if key not in original}
    assert runtime.binding['raw_chat_ids'] == dict(policy='bound_account_raw_chat_id_v1',
        account=bound_account, count=len(aliases),
        sha256=hashlib.sha256(json.dumps(aliases, sort_keys=True).encode()).hexdigest())


@pytest.mark.parametrize('failed', [False, True])
@pytest.mark.parametrize('kind', ['draft', 'review'])
def test_worker_request_trace_is_optional_uncached_and_finishes(tmp_path, monkeypatch, failed, kind):
    worker_path = Path(__file__).parents[1] / 'reply/dh_worker.py'
    monkeypatch.syspath_prepend(str(worker_path.parent))
    spec = importlib.util.spec_from_file_location('test_dh_worker', worker_path)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    trace = Mock(ref='trace-id')
    trace.operation.return_value = nullcontext()
    factory = Mock(return_value=trace)
    monkeypatch.setitem(sys.modules, 'src.infrastructure.tracing', SimpleNamespace(CaseTrace=factory))
    runtime = SimpleNamespace(binding=dict(data='d-test', generator='g-test'))
    request = dict(request_id='case-1', input=dict(text='hello'))
    with worker.request_trace(None, runtime, request, kind=kind) as ref:
        assert ref is None
    factory.assert_not_called()
    try:
        with worker.request_trace(tmp_path, runtime, request, kind=kind) as ref:
            assert ref == 'trace-id'
            if failed:
                raise RuntimeError('draft failed')
    except RuntimeError as exc:
        assert failed and str(exc) == 'draft failed'
    factory.assert_called_once_with(tmp_path, dict(case_id='case-1'),
        dict(kind=kind, data_ref='d-test', candidate_ref='g-test', cache=dict(enabled=False)))
    trace.operation.assert_called_once_with('generation' if kind == 'draft' else kind, kind, 0, request)
    trace.finish.assert_called_once_with('failed' if failed else 'complete')


@pytest.mark.parametrize('config_key', ['review_model_config', 'context_model_config'])
def test_review_model_override_uses_an_isolated_client_and_requires_tracing(monkeypatch, config_key):
    worker_path = Path(__file__).parents[1] / 'reply/dh_worker.py'
    monkeypatch.syspath_prepend(str(worker_path.parent))
    spec = importlib.util.spec_from_file_location('test_dh_worker', worker_path)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    shared = Mock()
    runtime = SimpleNamespace(generator=SimpleNamespace(_llm={'group': shared}))
    factory = Mock()
    settings = dict(llm=dict(max_retries=2))
    monkeypatch.setitem(sys.modules, 'src.llm', SimpleNamespace(ChatClient=factory))
    monkeypatch.setitem(sys.modules, 'src.infrastructure.config',
                        SimpleNamespace(load_settings=lambda: settings))
    request = dict(client='group', review=dict(parallel=False))
    assert worker.review_client(runtime, request, None) is shared
    factory.assert_not_called()
    config = dict(model='test', thinking=dict(type='disabled'))
    request.update({config_key: config, 'trace_dir': 'offline'})
    assert worker.review_client(runtime, request, None, config_key) is factory.return_value
    factory.assert_called_once_with(settings, config)
    assert runtime.generator._llm['group'] is shared
    shared.assert_not_called()
    for invalid, prefetch in [({**request, 'trace_dir': None}, None),
                              ({**request, 'review': dict(parallel=True)}, None),
                              (request, object())]:
        with pytest.raises(ValueError, match='串行审查追踪'):
            worker.review_client(runtime, invalid, prefetch, config_key)
    if config_key == 'context_model_config':
        for invalid in [{**request, 'review_model_config': config},
                        {**request, 'review': dict(parallel=False, direct_context=True)}]:
            with pytest.raises(ValueError, match='不能.*混用'):
                worker.review_client(runtime, invalid, None, config_key)
    assert factory.call_count == 1
    assert worker.review_client(runtime, dict(client='group'), None) is shared


class FakeRuntime:
    def __init__(self, instance, **config):
        self.binding = dict(instance=instance, generator=config.get("generator_ref", "g-test"), data="d-test",
                            config_sha256="a" * 64, sources_sha256="b" * 64)
        self.config, self.closed = config, False
        model = Mock(model_name='review-test')
        model.chat.side_effect = lambda messages, **kwargs: (
            '{"events":[],"targets":[]}' if '独立梳理上下文' in messages[0]['content']
            else '{"decision":"allow","issues":[]}'
        )
        self.generator = SimpleNamespace(_llm={'private': model, 'group': model})
        if instance == "bad_ready":
            self.binding["instance"] = "wrong"

    def draft(self, request, *, review=None):
        assert not self.closed
        value = request['input']
        fault = value.get('fault')
        if fault == 'exception':
            raise RuntimeError('unavailable')
        replies = [] if fault == 'silence' else ['synthetic draft']
        generation_messages = []
        if replies:
            generation_messages = [
                dict(role='system', content='Test persona and verified evidence'),
                dict(role='user', content=json.dumps(value))]
            self.generator._llm[value.get('chat_type', 'private')].chat(generation_messages, json_mode=True)
        response = dict(request_id=request['request_id'], binding=dict(self.binding), draft_only=True, sent=False,
            status='draft' if replies else 'silence', replies=replies, input_sha256='c'*64,
            input_payload_sha256=input_digest(value), pid=os.getpid(), generation_messages=generation_messages)
        changes = {'binding': ('binding', dict(self.binding, generator='wrong')),
            'request_id': ('request_id', 'wrong'), 'sent': ('sent', True), 'draft_only': ('draft_only', False),
            'empty_reply': ('replies', ['']), 'status': ('status', 'silence'), 'failure': ('status', 'error')}
        if fault in changes:
            key, changed = changes[fault]
            response[key] = changed
        return [] if fault == 'array' else response

    def review(self, client, **review):
        return review_replies(self.generator._llm[client], **review)

    def close(self):
        self.closed = True


@pytest.fixture
def endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr('src.reply.digital_human._load_runtime', lambda repository: FakeRuntime)
    return tmp_path


def message(**kwargs):
    return replace(ChatMessage('hello', 'friend', SenderType.OTHER, 'example',
                               chatroom_id='source-test', create_time=100, local_id=17, server_id='19'), **kwargs)


def test_messages_preserve_original_time_and_explicit_roles():
    value = messages_input([message(), message(sender='self', sender_type=SenderType.SELF, create_time=101)],
                           source_chat_id='source-test', is_group=True)
    assert value['chat_type'] == 'group'
    assert value['context'] == [dict(text='hello', sender='friend', is_self=False, timestamp=100),
                                dict(text='hello', sender='self', is_self=True, timestamp=101)]
    assert all('message_id' not in row for row in value['context'])


@pytest.mark.parametrize('observed_at', [None, 150])
def test_explicit_source_binding_uses_id_instead_of_same_chat_name(endpoint, observed_at):
    mapping = {'_chats_first': 'source-first', '_chats_second': 'source-second'}
    generator = DigitalHumanReplyGenerator(endpoint, 'test', source_chat_ids=mapping)
    try:
        for alias, source in mapping.items():
            target = message(chatroom_id=alias, observed_at=observed_at)
            assert generator.generate([target], [target], is_group=True) == ['synthetic draft']
            assert json.loads(generator.last_user_prompt)['source_chat_id'] == source
        first, second = (message(chatroom_id=alias, observed_at=observed_at) for alias in mapping)
        assert generator.generate([second], [first, second], is_group=True) == []
        assert generator.last_generation_failed
    finally:
        generator.close()


@pytest.mark.parametrize('mapped', [None, '', 12, [], '_chats_unknown'])
def test_recorded_alias_requires_valid_explicit_source_id(mapped):
    with pytest.raises(DigitalHumanError):
        messages_input([message(chatroom_id='_chats_first')], source_chat_id='_chats_first',
                       source_chat_ids={'_chats_first': mapped}, is_group=True)


@pytest.mark.parametrize('is_group', [False, True])
def test_screenshot_adapter_uses_observation_time_without_source_ids(endpoint, is_group):
    own = message(sender='自己', sender_type=SenderType.SELF, chatroom_id=None,
                  create_time=None, observed_at=150)
    target = message(chatroom_id=None, create_time=None, observed_at=150)
    later = message(text='我下来了，马上到楼下', sender_type=SenderType.SELF, chatroom_id=None,
                    create_time=None, observed_at=160)
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        assert generator.generate([target], [own, target, later], is_group=is_group) == ['synthetic draft']
        value = json.loads(generator.last_user_prompt)
        assert value['kind'] == 'observed'
        assert 'source_chat_id' not in value
        assert value['context'] == [
            dict(text='hello', sender='自己', is_self=True, timestamp=150, time_basis='first_observed'),
            dict(text='hello', sender='friend', is_self=False, timestamp=150, time_basis='first_observed'),
            dict(text='我下来了，马上到楼下', sender='friend', is_self=True, timestamp=160,
                 time_basis='first_observed')]
    finally:
        generator.close()


@pytest.mark.parametrize('kwargs', [dict(sender_type=SenderType.UNKNOWN), dict(sender_type=SenderType.SYSTEM),
    dict(create_time=None), dict(create_time=True), dict(create_time=0), dict(create_time=float('nan')),
    dict(message_type='unknown'), dict(chatroom_id='other'), dict(text=' '), dict(sender='')])
def test_unsupported_message_boundaries_are_rejected(kwargs):
    with pytest.raises(DigitalHumanError):
        messages_input([message(**kwargs)], source_chat_id='source-test', is_group=False)


@pytest.mark.parametrize('message_type,label', [('sticker', '表情包'),
    ('link_card', '链接卡片'), ('video', '视频')])
def test_media_adapter_preserves_recognized_content_and_quotes(message_type, label):
    target = message(message_type=message_type, text='正文', image_description='画面描述',
                     image_text='画面文字', quoted_text='被引用的原话', observed_at=150)
    value = messages_input([target], is_group=False)
    assert value['context'] == [dict(
        text=f'「引用：被引用的原话」\n[{label}]\n描述：画面描述\n正文\n识别文字：画面文字',
        sender='friend', is_self=False, timestamp=150, time_basis='first_observed')]
    assert target.text == '正文' and target.quoted_text == '被引用的原话'
    target.text = target.image_text = '相同文字'
    assert messages_input([target], is_group=False)['context'][0]['text'].count('相同文字') == 1


@pytest.mark.parametrize('message_type', ['image', 'mixed'])
def test_image_context_preserves_uncertain_recognition_and_quotes(message_type):
    target = message(message_type=message_type, text='晚点聊', image_description='灰色的加载失败图标',
                     image_text='图片中的错误文字', quoted_text='被引用的原话')
    text = messages_input([target], source_chat_id='source-test', is_group=False)['context'][0]['text']
    assert text.startswith('「引用：被引用的原话」\n[')
    assert '描述：灰色的加载失败图标' in text
    assert '识别文字：图片中的错误文字' in text
    assert '晚点聊' in text and '机器推测，可能有误' in text
    assert target.text == '晚点聊' and target.image_description == '灰色的加载失败图标'
    target.text = target.image_text = '相同文字'
    assert messages_input([target], source_chat_id='source-test', is_group=False)['context'][0]['text'].count('相同文字') == 1


@pytest.mark.parametrize('is_group', [False, True])
@pytest.mark.parametrize('kind,label,content', [
    ('file', '文件', 'notes.txt'), ('voice', '语音', '5秒'), ('emoji', '表情', '[微笑]')])
def test_recorded_media_before_new_text_reaches_draft(endpoint, is_group, kind, label, content):
    earlier = message(message_type=kind, text=content, quoted_text='上一句')
    target = message(text='收到了吗', observed_at=150)
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        assert generator.generate([target], [earlier, target], is_group=is_group) == ['synthetic draft']
        context = json.loads(generator.last_user_prompt)['context']
        assert [row['text'] for row in context] == [f'「引用：上一句」\n[{label}]\n{content}', target.text]
        assert [row['time_basis'] for row in context] == ['recorded', 'first_observed']
        assert not generator.last_generation_failed
    finally:
        generator.close()


@pytest.mark.parametrize('is_group', [False, True])
def test_bot_adapter_generates_with_media_and_quoted_reply(endpoint, is_group):
    media = message(text='', message_type='image', observed_at=150)
    target = message(text='明天带给你', quoted_text='这个给我留着', observed_at=151)
    later = message(text='已经发送的回复', sender_type=SenderType.SELF, observed_at=152)
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        assert generator.generate([target], [media, target, later], is_group=is_group) == ['synthetic draft']
        value = json.loads(generator.last_user_prompt)
        assert value['context'][0]['text'].startswith('[图片]\n')
        assert '机器推测，可能有误' in value['context'][0]['text']
        assert [row['text'] for row in value['context'][1:]] == [
            '「引用：这个给我留着」\n明天带给你', '已经发送的回复']
        assert [row['timestamp'] for row in value['context']] == [150, 151, 152]
        assert not generator.last_generation_failed
        assert json.loads(generator.last_raw_response)['sent'] is False
    finally:
        generator.close()


def test_recorded_replay_excludes_future_reply(endpoint):
    target = message(text='到了吗', create_time=100)
    later = message(text='我下来了，马上到楼下', sender_type=SenderType.SELF, create_time=101)
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        assert generator.generate([target], [target, later]) == ['synthetic draft']
        value = json.loads(generator.last_user_prompt)
        assert value['kind'] == 'messages'
        assert [row['text'] for row in value['context']] == ['到了吗']
    finally:
        generator.close()


def test_reply_generator_rebinds_production_pointer_each_round_and_on_rollback(endpoint):
    pointers = endpoint / 'instances/test/pointers.json'
    pointers.parent.mkdir(parents=True)
    pointers.write_text(json.dumps({'production_gen': 'g-one'}))
    target = message()
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        first = generator._client
        pointers.write_text(json.dumps({'production_gen': 'g-one', 'iteration_gen': 'g-next'}))
        assert generator.generate([target], [target]) == ['synthetic draft']
        assert generator._client is first
        for ref in ('g-two', 'g-one'):
            previous = generator._client
            pointers.write_text(json.dumps({'production_gen': ref}))
            assert generator.generate([target], [target]) == ['synthetic draft']
            assert previous.closed and generator._client.binding['generator'] == ref
        pointers.write_text('{')
        assert generator.generate([target], [target]) == []
        assert generator.last_generation_failed and generator._client is None
        assert '读取 DH production_gen 指针失败' in generator.last_raw_response
    finally:
        generator.close()


def test_explicit_generator_ref_ignores_production_pointer_changes(endpoint):
    pointers = endpoint / 'custom/test/pointers.json'
    pointers.parent.mkdir(parents=True)
    pointers.write_text(json.dumps({'production_gen': 'g-one'}))
    generator = DigitalHumanReplyGenerator(endpoint, 'test', instances_root=endpoint / 'custom',
                                           generator_ref='g-experiment')
    client = generator._client
    pointers.write_text(json.dumps({'production_gen': 'g-two'}))
    target = message()
    try:
        assert generator.generate([target], [target]) == ['synthetic draft']
        assert generator._client is client and client.binding['generator'] == 'g-experiment'
    finally:
        generator.close()


@pytest.mark.parametrize('observed', [False, True])
def test_old_context_is_excluded_relative_to_target_time(endpoint, observed):
    def timed(text, timestamp, **kwargs):
        return message(text=text, **({'observed_at': timestamp} if observed else {'create_time': timestamp}), **kwargs)
    target = timed('突然忙起来了', 10_000_000)
    history = [timed('几个月前的玩笑', 1_000_000), timed('昨天太早的消息', 9_913_599),
               timed('24小时边界', 9_913_600), timed('近期话题', 9_999_900), target,
               timed('已回复', 10_000_001, sender_type=SenderType.SELF)]
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        assert generator.generate([target], history) == ['synthetic draft']
        value = json.loads(generator.last_user_prompt)
        assert [row['text'] for row in value['context']] == (
            ['24小时边界', '近期话题', '突然忙起来了'] + (['已回复'] if observed else []))
        review = generator._client._runtime.generator._llm['private'].chat.call_args.args[0]
        assert json.loads(review[1]['content'])['target_indices'] == [2]
        assert value['context'][-1].get('time_basis') == ('first_observed' if observed else None)
        assert len(history) == 6
    finally:
        generator.close()


def test_time_window_preserves_all_targets_and_later_observed_self(endpoint):
    old = message(text='无关旧消息', create_time=1_000_000)
    first = message(text='第一条待回复', observed_at=10_000_000)
    second = message(text='第二条待回复', observed_at=10_100_000)
    later = message(text='已经回复', sender_type=SenderType.SELF, observed_at=10_100_001)
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        assert generator.generate([first, second], [old, first, second, later]) == ['synthetic draft']
        value = json.loads(generator.last_user_prompt)
        assert [row['text'] for row in value['context']] == ['第一条待回复', '第二条待回复', '已经回复']
        review = generator._client._runtime.generator._llm['private'].chat.call_args.args[0]
        assert json.loads(review[1]['content'])['target_indices'] == [0, 1]
        assert value['context'][-1]['is_self'] is True
    finally:
        generator.close()


def test_observed_target_outside_latest_context_window_is_handled_without_drafting(endpoint):
    target = message(observed_at=150)
    history = [target] + [message(sender_type=SenderType.SELF, observed_at=151 + i) for i in range(200)]
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    client = Mock()
    generator._client = client
    try:
        assert generator.generate([target], history) == []
        assert generator.last_generation_failed is False
        client.draft.assert_not_called()
        client.review.assert_not_called()
        client.close.assert_not_called()
        assert len(history) == 201 and history[0] is target
        assert not target.replied
    finally:
        generator.close()


@pytest.mark.parametrize('observed', [False, True])
@pytest.mark.parametrize('history_size', [201, 1000])
def test_old_backlog_does_not_block_targets_in_latest_window(endpoint, observed, history_size):
    history = [message(text=f'message {i}', **(
        {'observed_at': 100 + i} if observed else {'create_time': 100 + i}))
        for i in range(history_size)]
    window_start = history_size - 200
    targets = [history[0], history[window_start - 1], history[window_start], history[-1]]
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    try:
        assert generator.generate(targets, history) == ['synthetic draft']
        assert generator.last_generation_failed is False
        online_input = json.loads(generator.last_user_prompt)
        assert [row['text'] for row in online_input['context']] == [row.text for row in history[-200:]]
        review = generator._client._runtime.generator._llm['private'].chat.call_args.args[0]
        assert json.loads(review[1]['content'])['target_indices'] == [0, 199]
        assert len(history) == history_size and len(targets) == 4
        assert all(not row.replied for row in targets)
    finally:
        generator.close()


def test_mixed_chats_and_empty_inputs_are_rejected():
    with pytest.raises(DigitalHumanError):
        messages_input([message(), message(chat_name='different')], source_chat_id='source-test', is_group=False)
    with pytest.raises(DigitalHumanError):
        messages_input([], source_chat_id='source-test', is_group=False)


@pytest.mark.parametrize('decision', ['allow', 'block', None])
def test_versioned_review_is_bound_to_exact_draft(endpoint, monkeypatch, decision):
    class Bound(FakeRuntime):
        def __init__(self, instance, **options):
            super().__init__(instance, **options)
            self.binding['reply_pipeline'] = dict(schema=1, sha256='d' * 64)

        def draft(self, request, *, review=None):
            assert review is None
            result = super().draft(request)
            if decision:
                result['pipeline'] = dict(decision=decision, stage='pointwise')
            return result

        def review(self, *args, **kwargs):
            pytest.fail('second external review')

    monkeypatch.setattr('src.reply.digital_human._load_runtime', lambda repository: Bound)
    value = dict(chat_type='group', kind='observed', text='test')
    with DigitalHumanDraftClient(endpoint, 'test') as client:
        if decision != 'allow':
            with pytest.raises(DigitalHumanError, match='审核'):
                client.draft(value, target_indices=[0])
            return
        draft = client.draft(value, target_indices=[0])
        assert client.review(draft['replies'], value, [0])['decision'] == 'allow'
        with pytest.raises(DigitalHumanError):
            client.review(draft['replies'], value, [0])
        client.draft(value)
        with pytest.raises(DigitalHumanError):
            client.review(['changed'], value, [0])
        client.draft(value)
        with pytest.raises(DigitalHumanError):
            client.review(draft['replies'], dict(value, text='changed'), [0])


def test_client_environment_and_multiple_drafts(endpoint, monkeypatch):
    monkeypatch.setenv('DH_INSTANCE', 'must-not-inherit')
    environment = dict(os.environ)
    with DigitalHumanDraftClient(endpoint, 'test') as client:
        runtime = client._runtime
        first = client.draft({'text': 'first'})
        second = client.draft({'text': 'second', 'fault': 'silence'})
        assert first['replies'] == ['synthetic draft'] and first['sent'] is False
        assert second['status'] == 'silence' and second['replies'] == []
        assert runtime is client._runtime and not runtime.closed
        assert first['pid'] == os.getpid()
        assert runtime.config['instances_root'] == endpoint / 'instances'
        assert first['rpa_timing_ms']['startup'] == second['rpa_timing_ms']['startup'] == client.startup_ms
        assert all(result['rpa_timing_ms']['draft'] > 0 for result in (first, second))
    assert runtime.closed and os.environ == environment


def test_stream_cli_reuses_runtime_and_stops_on_invalid_input(endpoint, monkeypatch, capsys):
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location('draft_cli', root / 'scripts/digital_human_draft.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    values = [{'text': 'first'}, {'text': 'second', 'fault': 'silence'}]
    monkeypatch.setattr(sys, 'argv', ['digital_human_draft.py', '--repository', str(endpoint),
                                    '--instance', 'test', '--stream'])
    monkeypatch.setattr(sys, 'stdin', io.StringIO('\n'.join(
        [*(json.dumps(value) for value in values), 'invalid', json.dumps(values[0])]) + '\n'))
    assert module.main() == 1
    captured = capsys.readouterr()
    responses = [json.loads(line) for line in captured.out.splitlines()]
    assert len(responses) == 2
    assert responses[0]['pid'] == responses[1]['pid'] == os.getpid()
    assert [response['status'] for response in responses] == ['draft', 'silence']
    assert all(response['sent'] is False for response in responses)
    assert '初始化' in captured.err and '未发送' in captured.err


@pytest.mark.parametrize('is_group', [False, True])
def test_screenshot_cli_saves_observed_input_and_outputs_only_draft_json(endpoint, monkeypatch, capsys, is_group):
    from scripts import digital_human_draft as cli

    target = message(chatroom_id=None, create_time=None, observed_at=150,
                     message_type='image', text='', image_description='一只猫', quoted_text='给我看看')
    def perceive():
        print('perception diagnostics')
        return PerceptionResult('example', [target], [], '', is_group=is_group)
    pipeline = Mock()
    pipeline.perceive.side_effect = perceive
    monkeypatch.setattr('src.perception.smart_pipeline.SmartPerceptionPipeline', Mock(return_value=pipeline))
    saved = endpoint / 'observed.json'
    monkeypatch.setattr(sys, 'argv', ['digital_human_draft.py', '--repository', str(endpoint),
        '--instance', 'test', '--screenshot', '--save-input', str(saved)])

    assert cli.main() == 0
    captured = capsys.readouterr()
    response = json.loads(captured.out)
    value = json.loads(saved.read_text())
    assert response['replies'] == ['synthetic draft'] and response['sent'] is False
    assert response['input_payload_sha256'] == input_digest(value)
    assert value == dict(kind='observed', chat_type='group' if is_group else 'private',
        chat_name='example', context=[dict(text='「引用：给我看看」\n[图片]\n'
            '图片描述和识别文字为机器推测，可能有误；结合聊天文字谨慎回应。'
            '无可靠依据时可不回复，勿仅凭识别断言图片加载失败或要求重发。\n描述：一只猫', sender='friend', is_self=False,
                                         timestamp=150, time_basis='first_observed')])
    assert 'perception diagnostics' in captured.err
    pipeline.perceive.assert_called_once_with()


@pytest.mark.parametrize('error_name', ['CaptureValidationError', 'WeChatNotReadyError', 'WindowNotFoundError'])
def test_screenshot_cli_capture_failure_does_not_start_dh(endpoint, monkeypatch, capsys, error_name):
    from scripts import digital_human_draft as cli
    from src.capture import window_capture

    pipeline = Mock()
    pipeline.perceive.side_effect = getattr(window_capture, error_name)('微信窗口未就绪')
    monkeypatch.setattr('src.perception.smart_pipeline.SmartPerceptionPipeline', Mock(return_value=pipeline))
    client = Mock()
    monkeypatch.setattr(cli, 'DigitalHumanDraftClient', client)
    saved = endpoint / 'observed.json'
    monkeypatch.setattr(sys, 'argv', ['digital_human_draft.py', '--repository', str(endpoint),
        '--instance', 'test', '--screenshot', '--save-input', str(saved)])

    assert cli.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ''
    assert '草稿失败（未发送）：微信窗口未就绪' in captured.err
    assert not saved.exists()
    client.assert_not_called()


@pytest.mark.parametrize('fault', ['binding', 'request_id', 'sent', 'draft_only',
                                 'empty_reply', 'status', 'failure', 'array', 'exception'])
def test_invalid_results_close_runtime_without_fallback(endpoint, fault):
    client = DigitalHumanDraftClient(endpoint, 'test')
    runtime = client._runtime
    with pytest.raises(DigitalHumanError):
        client.draft({'text': 'hello', 'fault': fault})
    assert client._runtime is None and runtime.closed
    with pytest.raises(DigitalHumanError, match='关闭'):
        client.draft({'text': 'hello'})


def test_invalid_binding_and_timeout(endpoint):
    with pytest.raises(DigitalHumanError, match='初始化失败'):
        DigitalHumanDraftClient(endpoint, 'bad_ready')
    with pytest.raises(DigitalHumanError):
        DigitalHumanDraftClient(endpoint, 'test', timeout=float('inf'))


def test_interrupted_binding_validation_closes_runtime(monkeypatch, worker_repository):
    from src.reply.digital_human import _load_runtime

    class InterruptedBinding:
        def __iter__(self):
            raise KeyboardInterrupt('test stop')

    runtime = _load_runtime(worker_repository)(
        'test', timeout=10, instances_root=worker_repository / 'instances',
        env_file=worker_repository / '.env')
    process = runtime._process
    try:
        runtime.binding = InterruptedBinding()
        monkeypatch.setattr('src.reply.digital_human._load_runtime',
                            lambda repository: lambda *args, **kwargs: runtime)
        with pytest.raises(KeyboardInterrupt, match='test stop'):
            DigitalHumanDraftClient(worker_repository, 'test')
        assert runtime._process is None
        assert process.poll() is not None
    finally:
        runtime.close()


def test_bot_adapter_initialization_failure_is_reported_at_construction(endpoint):
    with pytest.raises(DigitalHumanError, match='初始化失败'):
        DigitalHumanReplyGenerator(endpoint, 'bad_ready')


@pytest.fixture
def worker_repository(tmp_path):
    package = tmp_path / 'src/generator'
    package.mkdir(parents=True)
    (tmp_path / 'src/__init__.py').write_text('')
    (tmp_path / 'src/review').symlink_to(default_repository() / 'src/review', target_is_directory=True)
    (package / '__init__.py').write_text('')
    (tmp_path / 'src/llm.py').write_text('class LLMError(RuntimeError): pass\n')
    (tmp_path / '.env').write_text('DH_SETTINGS_FILE=worker-settings\n')
    (tmp_path / 'messages.jsonl').write_text('')
    (package / 'draft.py').write_text('''
import hashlib
import json
import os
import time
from threading import Barrier, Event

class Client:
    model_name = 'worker-review'
    _timeout, _max_tokens, _max_retries = 360, 20000, 2

    def __init__(self):
        self.mode, self.calls = '', []
        self.barrier = Barrier(2)
        self.context_started, self.release = Event(), Event()
        self.contexts = []

    def chat(self, messages, **kwargs):
        prompt = messages[0]['content']
        if prompt == 'inspect':
            assert (self._timeout, self._max_tokens, self._max_retries) == (360, 20000, 2)
            return json.dumps(dict(calls=self.calls, pid=os.getpid(),
                contexts=self.contexts, options=self.options,
                instance=os.environ.get('DH_INSTANCE'), settings=os.environ.get('DH_SETTINGS_FILE')))
        self.calls.append(prompt)
        if prompt == 'actual generation evidence':
            if self.mode == 'concurrent':
                self.barrier.wait(timeout=2)
            if self.mode in ('silence_wait', 'tool_changes'):
                assert self.context_started.wait(timeout=2)
            return 'synthetic draft'
        payload = json.loads(messages[1]['content'])
        assert payload['generation_material'][0]['content'] == 'actual generation evidence'
        assert 'decision' not in payload
        if '独立梳理上下文' in prompt:
            assert 'replies' not in payload
            self.contexts.append(payload)
            if self.mode == 'context_error':
                raise TimeoutError('context failed')
            if self.mode in ('silence_wait', 'tool_changes'):
                self.context_started.set()
            if self.mode == 'silence_wait':
                assert self.release.wait(timeout=2)
            if self.mode == 'concurrent':
                self.barrier.wait(timeout=2)
            return '{"events":[],"targets":[]}'
        if self.direct_context:
            assert 'context_analysis' not in payload
        else:
            assert payload['context_analysis'] == dict(events=[], targets=[])
        if self.mode.startswith('truncate_'):
            from src.llm import LLMError
            _, stage, outcome = self.mode.split('_')
            current = 'verify' if '独立质检员' in prompt else 'primary'
            if current == stage or outcome == 'both':
                if self._max_retries:
                    self.original = messages
                    if outcome == 'other':
                        raise LLMError('worker-review 调用失败 HTTP 429')
                    if outcome == 'empty':
                        raise LLMError('worker-review 思考已用满 max_tokens=20000，未生成回复')
                    raise LLMError('worker-review 输出被 max_tokens=20000 截断')
                assert messages[1] == self.original[1] and prompt.startswith(self.original[0]['content'])
                assert 0 < self._timeout < 10 and self._max_tokens == 20000
                if outcome == 'repeat':
                    raise LLMError('worker-review 输出被 max_tokens=20000 截断')
                if outcome == 'invalid':
                    return '{"decision":"allow"'
                if outcome != 'block':
                    return '{"decision":"allow","issues":[]}'
            elif outcome != 'veto':
                return '{"decision":"allow","issues":[]}'
            return json.dumps(dict(decision='block', issues=[dict(category='hallucination',
                reply_index=0, reason='test evidence', quote='synthetic')]))
        if self.mode == 'review_timeout':
            time.sleep(0.4)
        if self.mode == 'review_exit':
            os._exit(1)
        if self.mode == 'model_timeout':
            raise TimeoutError('synthetic remote timeout')
        if self.mode == 'review_error' or (self.mode == 'verify_error' and '独立质检员' in prompt):
            raise RuntimeError('review failed')
        if self.mode == 'first_block' or (self.mode == 'verify_block' and '独立质检员' in prompt):
            return json.dumps(dict(decision='block', issues=[dict(category='hallucination',
                reply_index=0, reason='test evidence', quote='synthetic')]))
        return '{"decision":"allow","issues":[]}'

class DraftRuntime:
    def __init__(self, instance, **options):
        from types import SimpleNamespace
        from pathlib import Path
        self.inputs = SimpleNamespace(sources=SimpleNamespace(
            files=[Path(__file__).parents[2] / 'messages.jsonl'], check=lambda: None))
        self.binding = dict(instance=instance, generator='g-test', data='d-test',
            config_sha256='a'*64, sources_sha256='b'*64)
        client = Client()
        client.options = options
        self.client = client
        self.generator = SimpleNamespace(_llm=dict(private=client, group=client))

    def update_sent_replies(self, evidence):
        self.client.options['sent_replies'].extend(evidence)
        self.binding = {**self.binding, 'sent_replies': dict(
            sent_count=len(self.client.options['sent_replies']))}

    def draft(self, request):
        value = request['input']
        mode = value.get('text', value.get('context', [{}])[-1].get('text', ''))
        if mode == 'exit':
            os._exit(1)
        if mode == 'timeout':
            time.sleep(10)
        if mode == 'request-error':
            raise ValueError('synthetic request failure')
        if mode in ('prepare-rejected', 'correction-rejected'):
            class DraftRejected(RuntimeError): pass
            raise DraftRejected('synthetic draft rejection')
        if mode == 'llm-error':
            from src.llm import LLMError
            raise LLMError('synthetic model failure')
        if mode == 'stale-input':
            raise RuntimeError('本机资料已变，须重新加载')
        client = self.generator._llm['private']
        self.client.direct_context = mode.startswith('direct_')
        if self.client.direct_context:
            mode = mode[len('direct_'):]
        self.client.mode = mode
        if mode == 'next_after_silence':
            self.client.release.set()
        client.chat([dict(role='system', content='actual generation evidence'),
                     dict(role='user', content=json.dumps(value))])
        if mode == 'tool_changes':
            client.chat([dict(role='system', content='actual generation evidence'),
                         dict(role='user', content='final Wiki result')])
        replies = [] if mode == 'silence_wait' else ['synthetic draft']
        return dict(request_id=request['request_id'], binding=self.binding, draft_only=True,
            sent=False, status='draft' if replies else 'silence', replies=replies, input_sha256='c'*64,
            input_payload_sha256=hashlib.sha256(json.dumps(value, sort_keys=True,
                ensure_ascii=False).encode()).hexdigest(), pid=os.getpid())

    def close(self):
        pass
''')
    return tmp_path


@pytest.mark.parametrize("pinned", [False, True])
def test_live_threshold_refreshes_in_same_worker_only_for_production(worker_repository, pinned, caplog):
    instance = worker_repository / "instances/test"
    profile = instance / "live-review/g-test.json"
    profile.parent.mkdir(parents=True)
    (instance / "pointers.json").write_text(json.dumps(dict(production_gen="g-test")))
    original = dict(threshold=0.1, instructions="synthetic")
    profile.write_text(json.dumps(original))
    with (worker_repository / "src/generator/draft.py").open("a") as source:
        source.write('''
class DraftRuntime(DraftRuntime):
    def __init__(self, instance, **options):
        super().__init__(instance, **options)
        from types import SimpleNamespace
        from pathlib import Path
        profile = json.loads((Path("instances/test/live-review/g-test.json")).read_text())
        self.binding.update(reply_pipeline=dict(schema=1), live_review=dict(threshold=profile["threshold"],
            sha256=hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()))
        self.inputs._sent_reply_index = None
        self.model = object()
        self.generator.pipeline = SimpleNamespace(bind_sources=lambda **kw: None,
            guard=SimpleNamespace(threshold=profile["threshold"], worker=self.model, warm=lambda: None))

    def draft(self, request):
        guard = self.generator.pipeline.guard
        assert guard.worker is self.model
        allow = .4 >= guard.threshold
        return dict(request_id=request["request_id"], binding=self.binding, draft_only=True, sent=False,
            replies=["ok"] if allow else [], status="draft" if allow else "silence",
            pipeline=dict(decision="allow" if allow else "block", stage="pointwise", score=.4))
''')
    gen = DigitalHumanReplyGenerator(worker_repository, "test", timeout=10,
                                     generator_ref="g-test" if pinned else None)
    process = gen._client._runtime._process
    try:
        def check(expected, group):
            msg = message(observed_at=time.time())
            assert gen.generate([msg], [msg], is_group=group) == (["ok"] if expected <= .4 else [])
            assert not gen.last_generation_failed
            actual = json.loads(gen.last_raw_response)["binding"]["live_review"]
            assert actual == dict(threshold=expected, sha256=input_digest(dict(original, threshold=expected)))
            assert gen._client._runtime._process is process and process.poll() is None

        check(.1, True)
        profile.write_text(json.dumps(dict(original, threshold=.7)))
        check(.1 if pinned else .7, True)
        profile.write_text("{")
        check(.1 if pinned else .7, False)
        profile.write_text(json.dumps(dict(original, threshold=True)))
        check(.1 if pinned else .7, False)
        profile.write_text(json.dumps(dict(threshold=.2, instructions="edited")))
        check(.1 if pinned else .7, False)
        assert ("保留原阈值" in caplog.text) is not pinned
        profile.write_text(json.dumps(dict(original, threshold=.4)))
        check(.1 if pinned else .4, False)
    finally:
        gen.close()


def test_bound_worker_merges_legacy_wiki_for_observed_chats(worker_repository, tmp_path):
    instance = worker_repository / "instances/test"
    instance.mkdir(parents=True)
    (instance / "pointers.json").write_text(json.dumps(dict(production_gen="g-test")))
    wiki = tmp_path / "groups.json"
    wiki.write_text(json.dumps({"_chats_local": dict(name="example", known_at=150, peers={
        "p1": dict(names=["南南", "小南", "小白"], cards=[dict(text="同事", source="profile")],
                   profile=dict(addresses=[dict(term="阿南", name="小南")], pairs=[])),
        "p2": dict(names=["小白", "南南的朋友"], cards=[dict(text="校友", source="school")])}, records=[
        dict(terms=["小南", "南南"], text="小南也叫南南", source="old.md:3"),
        dict(terms=["别的事"], text="无关记录", source="old.md:8"),
        dict(terms=["长记录"], text="甲" * 16000, source="old.md:9")]),
        "friend": dict(name="小北", chat_type="private", known_at=180,
                       peers={"friend": dict(names=["小北"], cards=[dict(text="熟人", source="pair")])}, records=[
            dict(terms=["小北", "北北", "B"], text="以前接过这个梗", source="people.md:6",
                 match="name", origin="合并人物页")])}))
    root = tmp_path / "wiki"
    for folder in ("users", "groups", "topics", "prompts"):
        (root / folder).mkdir(parents=True)
    (root / "users/person.md").write_text("# 小北\n## 别名\n- 别名：北北\n")
    (root / "groups/room.md").write_text("# example\n- 阿圆旧称甲\n- 纠正：阿圆现称乙\n")
    (root / "groups/other.md").write_text("# 另一群\n- 阿圆也叫丙\n")
    (root / "groups/empty.md").write_text("# 空白群\n## 群基本信息\n（暂无）\n")
    (root / "topics/food.md").write_text("# 餐饮\n- [去年] 小北 @ 另一群: \n推荐竹筒饭\n")
    (root / "topics/food.md.bak").write_text("备份记录")
    (root / "prompts/ignored.md").write_text("生成记录")
    with (worker_repository / "src/generator/draft.py").open("a") as source:
        source.write('''
class Library:
    def search(self, case, query, top_k, *, project_result, recover_prior_people):
        return dict(results=[project_result(dict(card=dict(text="base")))], matched_facts=1, omitted=0)

class DraftRuntime(DraftRuntime):
    def __init__(self, instance, **options):
        super().__init__(instance, **options)
        from types import SimpleNamespace
        self.inputs._sent_reply_index = None
        self.binding.update(reply_pipeline=dict(schema=1))
        self.generator.pipeline = SimpleNamespace(bind_sources=lambda **kw: setattr(self, 'lookup', kw.get('peer_lookup')),
            guard=SimpleNamespace(warm=lambda:None), background=SimpleNamespace(library=Library()))

    def draft(self, request):
        value = request["input"]
        last = value["context"][-1]
        case = dict(value, input_kind=value["kind"], input_cutoff=dict(timestamp=last["timestamp"]))
        def lookup(k):
            return self.generator.pipeline.background.library.search(case, last["text"], k,
                project_result=lambda item: item["card"], recover_prior_people=True)
        return dict(request_id=request["request_id"], binding=self.binding, draft_only=True, sent=False,
            replies=["ok"], status="draft", pipeline=dict(decision="allow", stage="pointwise"),
            materials=lookup(3), first=lookup(1), peer=self.lookup(case, last["text"]) if self.lookup else None,
            scene=self.lookup(case, last["text"], scene=True) if self.lookup and case["chat_type"] == "group"
            and last["text"] in ("南南", "小白", "阿南", "南南的朋友") else None)
''')
    lookup = dict(legacy_wiki=dict(directory=str(root), known_at=160, room_notes=str(wiki)))
    gen = DigitalHumanReplyGenerator(worker_repository, "test", timeout=10, online_lookup=lookup)
    try:
        def query(text="南南是谁", room="_chats_local", name="example", group=True, at=200):
            msg = message(text=text, chatroom_id=room, chat_name=name, observed_at=at)
            assert gen.generate([msg], [msg], is_group=group) == ["ok"]
            return json.loads(gen.last_raw_response)

        result = query()
        binding = result["binding"]["legacy_wiki"]
        assert binding["pages"] == {"groups": 3, "users": 1, "topics": 1} and binding["empty"] == 1
        assert binding["room_notes"] == 4 and len(binding["sha256"]) == 64
        card, base = result["materials"]["results"]
        assert card["text"] == "小南也叫南南" and card["source"] == "old.md:3"
        assert base == {"text": "base"} and result["materials"]["matched_facts"] == 2
        assert result["first"] == dict(results=[card], matched_facts=2, omitted=1)
        assert query(text="长记录")["materials"] == dict(results=[base], matched_facts=2, omitted=1)
        for other in (query(group=False), query(room="_chats_other"), query(name="example2"),
                      query(at=149), query(text="吃饭吗"), query(room=None)):
            assert other["materials"]["results"] == [base]
        assert query(text="小南")["materials"]["results"][0] == card
        def first(text, **kwargs):
            return query(text=text, **kwargs)["first"]["results"][0]

        assert "阿圆现称乙" in first("阿圆")["text"]
        assert "阿圆也叫丙" in first("阿圆", name="另一群", room="elsewhere")["text"]
        person = first("小北 别名", name="小北", room="other", group=False)
        assert "北北" in person["text"] and person["source"] == "users/person.md:3"
        assert first("小北是谁") == person
        assert first("空白群") == base
        topic = first("竹筒饭", name="小北", room="friend", group=False)
        assert "小北 @ 另一群" in topic["text"] and "竹筒饭" in topic["text"]
        assert first("竹筒饭") == topic
        assert first("竹筒饭", at=159) == first("生成记录") == first("备份记录") == base
        private = dict(name="小北", room="friend", group=False)
        merged = first("北北 接话", **private)
        assert merged == dict(origin="合并人物页", text="以前接过这个梗", source="people.md:6")
        assert first("小北", **private) == first("B 以前的称呼", **private) == merged
        for change in (dict(group=True), dict(name="另一个人"), dict(room="other"), dict(at=179)):
            assert first("北北 接话", **{**private, **change}) != merged
        assert first("b", **private) != merged
        assert first("北北方", **private) != merged
        assert query("南南")["peer"] == query("小南")["peer"] == dict(
            status="hit", account="p1", cards=[dict(text="同事", source="profile")])
        assert query("小白")["peer"]["status"] == "ambiguous"
        assert query("南南")["scene"]["profile"]["addresses"] == [dict(term="阿南", name="小南")]
        assert query("小白")["scene"] == dict(status="ambiguous")
        assert query("阿南")["scene"] == dict(status="unknown_speaker")
        assert query("南南", at=130)["scene"] == dict(status="outside_scope")
        assert query("南南的朋友")["peer"]["account"] == "p2"
        assert query("南南的朋友")["scene"]["status"] == "missing_profile"
        assert query("南南是谁")["peer"]["status"] == "unknown_speaker"
        assert query("新昵称", **private)["peer"]["account"] == "friend"
        for other in (query("南南", name="other"), query("南南", room="other"),
                      query("南南", at=159), query("小北", **private, at=179), query("南南", group=False)):
            assert not other["peer"].get("cards")
    finally:
        gen.close()


def test_shared_worker_isolates_imports_environment_and_reuses_runtime(worker_repository, monkeypatch):
    from src import models
    original_src = sys.modules['src']
    monkeypatch.setenv('DH_INSTANCE', 'host-instance')
    monkeypatch.setenv('DH_SETTINGS_FILE', 'host-settings')
    environment = dict(os.environ)
    with DigitalHumanDraftClient(worker_repository, 'test', timeout=10) as client:
        runtime = client._runtime
        process = runtime._process
        assert Path(runtime.source) == worker_repository / 'src/generator/draft.py'
        first = client.draft(dict(text='first', chat_type='private'))
        second = client.draft(dict(text='second', chat_type='private'))
        assert first['pid'] == second['pid'] == process.pid != os.getpid()
        assert client.review(second['replies'], dict(chat_type='private'), [0])['decision'] == 'allow'
        state = json.loads(runtime.clients['private'].chat([dict(content='inspect')]))
        assert state['instance'] == 'test' and state['settings'] == 'worker-settings'
        assert state['calls'].count('actual generation evidence') == 2
        assert len(state['calls']) == 5
        assert sys.modules['src'] is original_src and sys.modules['src.models'] is models
        assert os.environ == environment
    assert runtime._process is None and process.poll() is not None
    from src.reply.digital_human import _load_runtime
    with pytest.raises(DigitalHumanError, match='缺失'):
        _load_runtime(worker_repository / 'absent')


def test_worker_score_follows_production_unless_pinned(worker_repository):
    package = worker_repository / 'src'
    for name in ('infrastructure', 'iteration', 'judge'):
        (package / name).mkdir()
        (package / name / '__init__.py').write_text('')
    (package / 'infrastructure/config.py').write_text('''
def load_settings(): return {}
def sha256_file(path): return 'synthetic'
def valid_name(name): return name
''')
    (package / 'iteration/versions.py').write_text('''
from pathlib import Path
def judge_dir(ref): return dict(id=ref, dir=Path(__file__).parent)
def current_judge(role):
    assert role == 'production'
    return judge_dir(Path('production').read_text())
''')
    (package / 'judge/judge.py').write_text('''
def build_judge(settings, info):
    class Judge:
        def is_ai(self, case, replies): return info['id'] == 'j-two'
    return Judge()
''')
    with DigitalHumanDraftClient(worker_repository, 'test', timeout=10) as client:
        for ref in ('j-one', 'j-two', 'j-one'):
            (worker_repository / 'production').write_text(ref)
            score = client._runtime.call('score', case={}, replies=['draft'])
            assert score['judge_ref'] == ref and score['identified_ai'] == (ref == 'j-two')
            fixed = client._runtime.call('score', case={}, replies=['draft'], judge_ref='j-experiment')
            assert fixed['judge_ref'] == 'j-experiment'


@pytest.mark.parametrize('with_case_trace', [False, True])
@pytest.mark.parametrize('failed', [False, True])
def test_worker_pipeline_database_records_wire_requests_and_original_errors(worker_repository, with_case_trace, failed):
    import sqlite3
    from src.reply import pipeline_log

    package = worker_repository / 'src/infrastructure'
    package.mkdir()
    (package / '__init__.py').write_text('')
    (package / 'tracing.py').write_text('''
from contextlib import contextmanager
from contextvars import ContextVar

_sink = ContextVar('sink', default=None)

@contextmanager
def step(kind, request):
    event = dict(kind=kind, request=request, status='running')
    sink = _sink.get()
    if sink: sink(event)
    try:
        yield event
    except BaseException as error:
        event.update(status='failed', error=dict(type=type(error).__name__, message=str(error)))
        raise
    else:
        event['status'] = 'ok'
    finally:
        if sink: sink(None)

def note(kind, data):
    sink = _sink.get()
    if sink: sink(dict(kind=kind, data=data, status='ok'))

class CaseTrace:
    ref = 'synthetic-case-trace'
    def __init__(self, *args): pass
    def finish(self, status): pass
    @contextmanager
    def operation(self, *args):
        token = _sink.set(lambda event: None)
        try: yield
        finally: _sink.reset(token)
''')
    (package / 'config.py').write_text('''
from hashlib import sha256

def load_settings(): return {}
def sha256_file(path): return sha256(path.read_bytes()).hexdigest()
def valid_name(name): return name
''')
    for name in ('iteration', 'judge'):
        module = worker_repository / 'src' / name
        module.mkdir()
        (module / '__init__.py').write_text('')
    (worker_repository / 'src/iteration/versions.py').write_text('''
from pathlib import Path

def judge_dir(ref):
    assert ref == 'j-0045'
    return dict(id=ref, dir=Path(__file__).parent)
''')
    judge_config = worker_repository / 'src/iteration/config.json'
    judge_config.write_text('{}')
    (worker_repository / 'src/judge/judge.py').write_text('''
from src.infrastructure import tracing

class Judge:
    def is_ai(self, case, replies):
        assert case['human_reply'] == ['synthetic human']
        assert replies == ['synthetic draft']
        tracing.note('blind_mapping', dict(candidate_option='A', human_option='B'))
        tracing.note('features', dict(valid=True, parsed={'test': 1}))
        self.last_verdict = dict(identified_ai=True, small_model_probability_a=0.25)
        return True

def build_judge(settings, info): return Judge()
''')
    source = worker_repository / 'src/generator/draft.py'
    original = source.read_text()
    original = 'from src.infrastructure import tracing\n' + original
    original = original.replace('    def chat(self, messages, **kwargs):', '''    def chat(self, messages, **kwargs):
        with tracing.step('llm', dict(protocol='synthetic', body=dict(model='test',
                messages=messages, temperature=0, **kwargs))) as event:
            if messages[0]['content'] == 'actual generation evidence':
                tracing.note('fewshot', dict(selected_ids=['human-1', 'human-2', 'human-3']))
                if 'trace-fail' in messages[1]['content']:
                    raise ValueError('original worker failure: invalid generation format')
            value = self._chat(messages, **kwargs)
            event['response'] = dict(text=value)
            return value

    def _chat(self, messages, **kwargs):''')
    source.write_text(original)
    with DigitalHumanDraftClient(worker_repository, 'test', timeout=10) as client:
        with pipeline_log.step('reply', {}, session_id='session-wire', tick_id=17):
            if with_case_trace:
                with pytest.raises(RuntimeError) if failed else nullcontext():
                    client._runtime.call('draft', request=dict(request_id='trace-case', input=dict(
                        text='trace-fail' if failed else 'test', chat_type='private')),
                        trace_dir=str(worker_repository / 'case-traces'))
            elif failed:
                with pytest.raises(DigitalHumanError):
                    client.draft(dict(text='trace-fail', chat_type='private'))
            else:
                online_input = dict(text='concurrent', chat_type='private')
                response = client.draft(online_input, target_indices=[0])
                assert client.review(response['replies'], online_input, [0])['decision'] == 'allow'
                score = client._runtime.call('score', judge_ref='j-0045',
                    case=dict(case_id='frozen-case', human_reply=['synthetic human']), replies=response['replies'])
                assert score == dict(judge_ref='j-0045', config_sha256=hashlib.sha256(b'{}').hexdigest(),
                    identified_ai=True, last_verdict=dict(identified_ai=True, small_model_probability_a=0.25))
    with sqlite3.connect(os.environ['WECHAT_REPLY_TRACE_DB']) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute('SELECT * FROM reply_steps ORDER BY started_at')]
    assert len({row['trace_id'] for row in rows}) == 1
    assert all(row['session_id'] == 'session-wire' and row['tick_id'] == 17 for row in rows)
    root = next(row for row in rows if row['kind'] == 'reply')
    bridge = next(row for row in rows if row['kind'] == 'bridge.draft')
    worker = next(row for row in rows if row['kind'] == 'worker.draft')
    assert bridge['parent_step_id'] == root['step_id']
    assert worker['parent_step_id'] == bridge['step_id']
    assert json.loads(worker['request_json'])['binding']['generator'] == 'g-test'
    llm = next(row for row in rows if row['kind'] == 'llm'
               and json.loads(row['request_json'])['body']['messages'][0]['content'] == 'actual generation evidence')
    body = json.loads(llm['request_json'])['body']
    assert body['messages'][0]['content'] == 'actual generation evidence'
    assert body['temperature'] == 0 and body['model'] == 'test'
    fewshot = next(row for row in rows if row['kind'] == 'fewshot')
    assert json.loads(fewshot['result_json'])['selected_ids'] == ['human-1', 'human-2', 'human-3']
    assert llm['status'] == worker['status'] == ('failed' if failed else 'ok')
    if failed:
        assert json.loads(worker['error_json'])['message'] == 'original worker failure: invalid generation format'
        assert json.loads(llm['error_json'])['type'] == 'ValueError'
    else:
        assert json.loads(worker['result_json'])['replies'] == ['synthetic draft']
        if not with_case_trace:
            assert len([row for row in rows if row['kind'] == 'llm']) == 4
            review = next(row for row in rows if row['kind'] == 'worker.review')
            for stage in ('primary', 'verify'):
                check = next(row for row in rows if row['kind'] == 'review.' + stage)
                assert check['parent_step_id'] == review['step_id']
                assert json.loads(check['result_json'])['decision'] == 'allow'
            bridge_score = next(row for row in rows if row['kind'] == 'bridge.score')
            worker_score = next(row for row in rows if row['kind'] == 'worker.score')
            assert bridge_score['parent_step_id'] == root['step_id']
            assert worker_score['parent_step_id'] == bridge_score['step_id']
            assert worker_score['process_id'] == worker['process_id'] != root['process_id']
            assert json.loads(worker_score['request_json'])['request']['case']['case_id'] == 'frozen-case'
            assert json.loads(worker_score['result_json']) == score
            for kind in ('blind_mapping', 'features'):
                assert next(row for row in rows if row['kind'] == kind)['parent_step_id'] == worker_score['step_id']


def test_shared_worker_keeps_private_configuration_out_of_process_arguments(worker_repository, monkeypatch):
    from src.reply import dh_runtime
    commands = []
    popen = dh_runtime.subprocess.Popen

    def record(command, **kwargs):
        commands.append(command)
        return popen(command, **kwargs)

    monkeypatch.setattr(dh_runtime.subprocess, 'Popen', record)
    with DigitalHumanDraftClient(worker_repository, 'private-instance-marker', timeout=10,
            instances_root=worker_repository / 'private-instance-materials',
            settings_file=worker_repository / 'private-settings-marker',
            source_chat_ids={'private-alias-marker': 'private-source-marker'}) as client:
        assert client.draft(dict(text='first', chat_type='private'))['replies'] == ['synthetic draft']
        arguments = ' '.join(commands[0])
        assert 'private-' not in arguments
        assert '--env-file' not in arguments
        assert '--source-chat-ids' not in arguments
        assert not hasattr(client._runtime, 'generator')
        state = json.loads(client._runtime.clients['private'].chat([dict(content='inspect')]))
        assert state['instance'] == 'private-instance-marker'
        assert state['settings'] == str(worker_repository / 'private-settings-marker')


@pytest.mark.parametrize('self_name', ['配置中的本人', None])
@pytest.mark.parametrize('review_client', [None, 'group'])
@pytest.mark.parametrize('with_source,with_ledger', [(False, False), (True, False), (True, True)])
def test_online_lookup_config_reaches_generator_worker_and_review(worker_repository, tmp_path, self_name, review_client, with_source, with_ledger):
    import sqlite3
    data = worker_repository / 'src/data'
    data.mkdir()
    (data / '__init__.py').write_text('')
    (data / 'online.py').write_text('class OnlineCase(dict): pass\n')
    context = worker_repository / 'src/generator/context'
    context.mkdir()
    (context / '__init__.py').write_text('')
    (context / 'web_tools.py').write_text('''
class WebTools:
    binding = {'provider': 'test'}
    def search(self, query):
        raise AssertionError('replay must not use web')
''')
    (worker_repository / 'src/generator/draft.py').write_text('''
import json
from pathlib import Path
from types import SimpleNamespace
from src.data.online import OnlineCase

class ReplyIndex:
    def __init__(self): self.ready = not WITH_LEDGER
    def annotate(self, source, messages):
        assert self.ready
        assert source == 'raw-fat'
        assert messages[0]['is_self'] is True
        messages[0]['reply_source'] = 'confirmed_bot'

def check_lookup_sources(calls):
    rows = [row for call in calls for match in call['result'].get('matches', [])
            for row in match['messages']]
    old_replies = [row for row in rows if row['text'] == 'old bot reply']
    assert old_replies
    assert all(row.get('reply_source') == ('confirmed_bot' if WITH_SOURCE else None)
               for row in old_replies)
    assert all('reply_source' not in row for row in rows if row['text'] != 'old bot reply')

def check_self_profile(payload, material):
    case = payload['conversation']
    expected = bool(SELF_NAME and case.get('chat_type') == 'private'
        and case.get('source_chat_id') == 'source-test' and case['context'][-1]['timestamp'] >= 950)
    assert ('test self profile marker' in material) == expected
    return expected

class Background:
    tool_mode = True
    def check(self): pass
    def message(self, case, client): return dict(role='system', content='test identity')
    def cache_binding(self, case): return {}
    def parse(self, raw, forced, allow_tool): return json.loads(raw)

class Client:
    model_name = 'test'
    def __init__(self, name): self.name = name
    def cache_identity(self): return dict(model='test', client=self.name)
    def chat(self, messages, **kwargs):
        if messages[0]['content'].startswith('你为微信接话准备必要信息'):
            assert self.name == 'private'
            payload = json.loads(messages[-1]['content'])
            assert payload.get('speaker_identity') == (dict(self_name=SELF_NAME) if SELF_NAME else None)
            assert 'test identity' in payload['background_material']
            Client.expected_self_profile = check_self_profile(payload, payload['background_material'])
            if payload['tool_results']:
                assert '多伦多' in messages[-1]['content']
                check_lookup_sources(payload['tool_results'])
                return json.dumps(dict(information='检索原话已回答多伦多。'))
            return '{"tool_call":{"name":"search_chat_history","arguments":{"query":"小胖","top_k":1}}}'
        if (messages[1]['content'].startswith('{')
                and 'previous_checks' in json.loads(messages[1]['content'])):
            assert self.name == (REVIEW_CLIENT or 'private')
            payload = json.loads(messages[1]['content'])
            assert payload.get('speaker_identity') == (dict(self_name=SELF_NAME) if SELF_NAME else None)
            assert ('test self profile marker' in json.dumps(payload.get('self_profile', []))) == Client.expected_self_profile
            check_lookup_sources(payload['tool_results'])
            return json.dumps(dict(checks=[dict(reply='多伦多啊', evidence=[dict(source='tool:0', quote='多伦多')],
                analysis='本人询问地点，检索原话回答多伦多。', decision='accept', reason='')]))
        if '独立质检员' in messages[0]['content'] or '独立审查员' in messages[0]['content']:
            assert self.name == (REVIEW_CLIENT or 'private')
            payload = json.loads(messages[1]['content'])
            material = json.dumps(payload['generation_material'], ensure_ascii=False)
            assert '多伦多' in material and 'test identity' in material and 'tool_result' in material
            lookup_payloads = [json.loads(turn['content']) for turn in payload['generation_material']
                               if turn['content'].startswith('{') and 'tool_results' in json.loads(turn['content'])]
            assert lookup_payloads
            for lookup_payload in lookup_payloads:
                check_lookup_sources(lookup_payload['tool_results'])
            check_self_profile(payload, material)
            return '{"decision":"allow","issues":[]}'
        if 'tool_result' in messages[-1]['content']:
            assert self.name == 'private'
            assert '多伦多' in messages[-1]['content']
            check_lookup_sources(json.loads(messages[-1]['content'])['tool_results'])
            return json.dumps(dict(analysis='检索原话已说明地点，回答对方。', replies=['多伦多啊']))
        return '{"tool_call":{"name":"search_chat_history","arguments":{"query":"小胖","top_k":1}}}'

class DraftRuntime:
    def __init__(self, instance, **options):
        if WITH_SOURCE:
            self.inputs = SimpleNamespace(_sent_reply_index=ReplyIndex(), sources=SimpleNamespace(
                files=[Path(__file__).parents[2] / 'messages.jsonl'], check=lambda: None))
        self.binding = dict(instance=instance, generator='g-test', data='d-test',
            config_sha256='a'*64, sources_sha256='b'*64)
        self.generator = SimpleNamespace(_background=Background(),
            _llm={name: Client(name) for name in ('private', 'group')})
        self.generator._builder = SimpleNamespace(
            identity=SimpleNamespace(name=SELF_NAME) if SELF_NAME else None)
        self.original_builder = self.generator._builder
    def update_sent_replies(self, evidence):
        assert evidence == []
        self.inputs._sent_reply_index.ready = True
    def draft(self, request):
        assert self.generator._builder is self.original_builder
        case = OnlineCase(request['input'])
        background = self.generator._background
        client = self.generator._llm['private']
        messages = [background.message(case, client), dict(role='user', content='他去哪了')]
        replies = background.generate(case, messages, client, False, lambda: None)['replies']
        return dict(request_id=request['request_id'], binding=self.binding, draft_only=True,
            sent=False, status='draft', replies=replies)
    def close(self): pass
''')
    draft_path = worker_repository / 'src/generator/draft.py'
    draft_path.write_text('SELF_NAME = ' + repr(self_name) + '\nREVIEW_CLIENT = ' + repr(review_client)
                         + '\nWITH_SOURCE = ' + repr(with_source)
                         + '\nWITH_LEDGER = ' + repr(with_ledger) + '\n' + draft_path.read_text())
    history = tmp_path / 'lookup.db'
    with sqlite3.connect(history) as db:
        db.execute('CREATE TABLE chatrooms (id INTEGER PRIMARY KEY, chatroom_id TEXT, display_name TEXT, chat_type TEXT)')
        db.execute("INSERT INTO chatrooms VALUES (1,'private-fat','小胖','private')")
        db.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, chatroom_id INTEGER, wxid TEXT, '
                   'sender_display_name TEXT, is_self INTEGER, content TEXT, create_time REAL, '
                   'observed_at REAL, created_at REAL, is_revoked INTEGER, message_type TEXT)')
        db.execute("INSERT INTO messages VALUES (1,1,'fat','小胖',0,'多伦多',900,900,900,0,'text')")
        db.execute("INSERT INTO messages VALUES (2,1,'self','自己',1,'old bot reply',890,890,890,0,'text')")
    profile = tmp_path / 'self-profile.json'
    profile.write_text(json.dumps(dict(self_name='配置中的本人', facts=[dict(
        value='test self profile marker', source='user update', known_at=950,
        chat_type='private', source_chat_ids=['source-test'])])))
    config = tmp_path / 'lookup.json'
    ledger = tmp_path / 'ledger.db'
    if with_ledger:
        with sqlite3.connect(ledger) as db:
            db.execute('CREATE TABLE tick_log (id INTEGER PRIMARY KEY, created_at TEXT, '
                       'session_input_messages_json TEXT, replies_sent_json TEXT, send_success INTEGER)')
    config.write_text(json.dumps(dict(repository=str(worker_repository), instance='test',
        direct_context=True, review_client=review_client, timeout_seconds=10, sent_replies_history_db=str(history),
        sent_replies_db=str(ledger) if with_ledger else None,
        source_chat_ids={'private-fat': 'raw-fat'},
        online_lookup=dict(history_days=7, max_calls=3, web_enabled=False, self_profile_file=str(profile)))))
    generator = DigitalHumanReplyGenerator(**load_digital_human_config(config))
    try:
        result = generator.generate([message(text='他去哪了', create_time=1000)], [])
        assert result == ['多伦多啊']
        response = json.loads(generator.last_raw_response)
        assert response['lookup_calls'][0]['result']['matches'][0]['source_chat_id'] == 'private-fat'
        assert response['binding']['online_lookup']['parameters']['web_enabled'] is False
        assert response['binding']['online_lookup']['history_reply_source']['enabled'] is with_source
        assert len(response['binding']['online_lookup']['preparation_sha256']) == 64
        assert len(response['binding']['online_lookup']['self_profile_sha256']) == 64
        assert 'prompt_rules' not in response['binding']['online_lookup']
        assert response['binding']['online_lookup'].get('review_client') == (
            dict(model='test', client=review_client) if review_client else None)
        assert response['information_reviews'][0]['decision'] == 'accept'
        assert generator.last_generation_trace[-1]['decision'] == 'allow'
        result = generator.generate([message(text='他去哪了', create_time=1000),
            message(text='还是说那个地方', create_time=1010)], [])
        assert result == ['多伦多啊']
        response = json.loads(generator.last_raw_response)
        assert response['lookup_calls'] == []
        assert response['recalled_lookup_calls'][0]['input_cutoff'] == 1000
        assert response['recalled_lookup_calls'][0]['result']['matches'][0]['source_chat_id'] == 'private-fat'
        assert response['information_reviews'][0]['checks'][0]['evidence'][0]['source'] == 'tool:0'
        assert generator.last_generation_trace[-1]['decision'] == 'allow'
        response = generator._client.draft(dict(chat_type='private', source_chat_id='group',
            context=[dict(text='他去哪了', timestamp=1000)]))
        assert response['replies'] == ['多伦多啊']
        assert response['information_reviews'][0]['decision'] == 'accept'
    finally:
        generator.close()


@pytest.fixture
def early_worker(worker_repository):
    for name, module, content in [
            ('data', 'online', 'class OnlineCase(dict): pass'),
            ('generator/context', 'web_tools', 'class WebTools: binding = {}')]:
        package = worker_repository / 'src' / name
        package.mkdir()
        (package / '__init__.py').write_text('')
        (package / (module + '.py')).write_text(content)
    (worker_repository / 'src/generator/draft.py').write_text('''
import json
from threading import Barrier
from types import SimpleNamespace
from src.data.online import OnlineCase
from src.llm import LLMError

class Client:
    model_name = 'synthetic'
    _max_tokens, _timeout, _max_retries = 20000, 30, 2
    def cache_identity(self): return dict(model=self.model_name)

    def chat(self, messages, **kwargs):
        prompt = messages[0]['content']
        if prompt == 'inspect':
            return json.dumps(self.calls)
        if prompt.startswith('你为微信接话准备必要信息'):
            if self.mode in ('cut_prepare', 'cut_both'):
                self.calls.append(('prepare', self._max_retries))
                if self._max_retries:
                    raise LLMError('synthetic 输出被 max_tokens=20000 截断')
                assert '简明输出完整 JSON' in prompt and self._timeout <= 8
            return '{"information":"synthetic"}'
        if prompt == 'draft':
            return json.dumps(dict(analysis='synthetic', replies=['final' if self.corrected else 'first']))
        body = json.loads(messages[1]['content'])
        text = body['replies'][0]
        info = 'previous_checks' in body
        stage = 'info' if info else 'verify' if '独立质检员' in prompt else 'primary'
        self.calls.append((stage, text))
        if self.barrier and text == 'first' and self._max_retries and not (info and len(messages) > 2):
            self.barrier.wait(timeout=3)
        if info:
            if self.mode == 'empty_history':
                assert body['tool_results'][0]['status'] == 'no_matches'
                return json.dumps(dict(checks=[dict(reply=text, analysis='test', decision='accept',
                    reason='', evidence=[dict(source='tool:0', quote='"matches": []')])]))
            if self.mode == 'network':
                raise LLMError('synthetic transport error')
            if self.mode in ('cut_info', 'cut_twice', 'cut_both', 'cut_block'):
                if self._max_retries or self.mode == 'cut_twice':
                    raise LLMError('synthetic 思考已用满 max_tokens=20000，未生成回复')
                assert '简明输出完整 JSON' in prompt and self._timeout <= 8
            revise = self.mode == 'reject' or (text == 'first' and self.mode.startswith('revise'))
            self.corrected = revise
            return json.dumps(dict(checks=[dict(reply=text, evidence=[dict(source='context:0', quote=self.mode)],
                analysis='test', decision='revise' if revise else 'accept', reason='correct' if revise else '')]))
        assert body['target_indices'] == [0] and body['conversation']['context'][0]['text'] == self.mode
        assert body['generation_material'][0]['content'] == 'draft'
        if self.mode == 'truncate' and stage == 'primary' and self._max_retries:
            raise LLMError('synthetic 输出被 max_tokens=20000 截断')
        if self.mode == 'error' and stage == 'verify':
            raise RuntimeError('synthetic failure')
        if self.mode == stage or (self.mode == 'revise_block' and text == 'final' and stage == 'verify') or (
                self.mode == 'cut_block' and stage == 'verify'):
            return json.dumps(dict(decision='block',issues=[dict(category='repetition', reply_index=0,
                quote=text,reason='test')]))
        return '{"decision":"allow","issues":[]}'

class DraftRuntime:
    def __init__(self, instance):
        self.binding = dict(instance=instance, generator='g-test', data='d-test',
            config_sha256='a'*64, sources_sha256='b'*64)
        self.client = Client()
        base = SimpleNamespace(tool_mode=True, check=lambda:None, parse=lambda raw,*_:json.loads(raw),
            message=lambda *args:dict(role='system',content='background'))
        self.generator = SimpleNamespace(_background=base, _llm=dict(group=self.client,private=self.client))

    def draft(self, request):
        case = OnlineCase(request['input'])
        client = self.client
        # Previous checks may still be finishing, so retry can run its checks sequentially.
        retry = getattr(client, 'mode', None) == 'empty_history'
        client.mode,client.calls = case['context'][0]['text'], []
        client.corrected = False
        client.barrier = None if retry or client.mode == 'disabled' else Barrier(3)
        lookup = self.generator._background
        messages = [dict(role='system',content='draft'),lookup.message(case,client)]
        if client.mode == 'empty_history':
            lookup.calls.append(dict(name='search_chat_history', arguments=dict(query='station'),
                                     result=dict(matches=[])))
        result = lookup.generate(case,messages,self.generator._llm['private'],False,lambda:None)
        return dict(request_id=request['request_id'],binding=self.binding,draft_only=True,
                    sent=False,status='draft',replies=result['replies'])
    def close(self): pass
''')
    return dict(repository=worker_repository, instance='test', timeout=10, direct_context=True,
                parallel_review=True, review_client='group', sent_replies_history_db=worker_repository / 'test.db',
                online_lookup=dict(history_days=7, max_calls=1, web_enabled=False))


@pytest.mark.parametrize('mode', ['allow', 'primary', 'verify', 'revise', 'revise_block',
                                  'reject', 'error', 'truncate', 'disabled'])
def test_early_review_requires_all_checks_for_the_final_version(early_worker, monkeypatch, mode):
    monkeypatch.setenv('WECHAT_OVERLAP_REVIEW', '0' if mode == 'disabled' else '1')
    generator = DigitalHumanReplyGenerator(**early_worker)
    try:
        target = message(text=mode, observed_at=150)
        client = generator._client
        replies = generator.generate([target], [target], tick_id=1)
        assert replies == {'allow':['first'], 'revise':['final'], 'truncate':['first'],
                           'disabled':['first']}.get(mode, [])
        assert generator.last_generation_failed == (mode in ('reject', 'error'))
        assert bool(generator.last_exposure_block) == (mode in ('primary', 'verify', 'revise_block'))
        assert generator._client is client
        calls = json.loads(client._runtime.clients['group'].chat([dict(content='inspect')]))
        expected = [[stage, 'first'] for stage in ('info', 'primary', 'verify')]
        if mode.startswith('revise'):
            expected.extend([[stage, 'final'] for stage in ('info', 'primary', 'verify')])
        if mode == 'reject':
            expected.append(['info', 'final'])
        if mode == 'truncate':
            expected.append(['primary', 'first'])
        assert sorted(calls) == sorted(expected)
        if replies:
            result = generator.last_generation_trace[-1]
            assert result.get('started_early', False) == (mode in ('allow', 'truncate'))
            assert [r['decision'] for r in result['reviews']] == ['allow', 'allow']
    finally:
        generator.close()


@pytest.mark.parametrize('mode,expected', [
    ('revise', ['final']), ('revise_block', []), ('fallback', ['first']), ('reject', []),
])
def test_production_review_routes_only_the_final_checked_draft(early_worker, monkeypatch, mode, expected):
    monkeypatch.setenv('WECHAT_OVERLAP_REVIEW', '1')
    root = early_worker['repository']
    instance = root / 'instances/test'
    instance.mkdir(parents=True, exist_ok=True)
    (instance / 'pointers.json').write_text(json.dumps({'production_gen': 'g-test'}))
    with (root / 'src/generator/draft.py').open('a') as f:
        f.write('''
import sys
class LocalReview:
    def review(self, online_input, replies, *, trace):
        mode = online_input['context'][0]['text']
        if mode == 'fallback':
            return None
        assert replies == ['final']
        blocked = mode == 'revise_block'
        return dict(policy='pointwise', decision='block' if blocked else 'allow',
                    issues=[dict(category='other_ai_trait')] if blocked else [])

sys.modules['src.review.pointwise'] = SimpleNamespace(select=lambda trace: LocalReview())
class DraftRuntime(DraftRuntime):
    def __init__(self, instance, generator_ref):
        assert generator_ref == 'g-test'
        super().__init__(instance)
        self.client.mode = 'empty_history'
''')
    generator = DigitalHumanReplyGenerator(**early_worker)
    try:
        target = message(text=mode, observed_at=150)
        assert generator.generate([target], [target], tick_id=1) == expected
        assert generator.last_generation_failed == (mode == 'reject')
        assert bool(generator.last_exposure_block) == (mode == 'revise_block')
        calls = json.loads(generator._client._runtime.clients['group'].chat([dict(content='inspect')]))
        if mode == 'fallback':
            assert sorted(calls) == [['info', 'first'], ['primary', 'first'], ['verify', 'first']]
        else:
            assert calls == [['info', 'first'], ['info', 'final']]
            if mode != 'reject':
                assert generator.last_generation_trace[-1]['policy'] == 'pointwise'
    finally:
        generator.close()


@pytest.mark.parametrize('next_mode', ['allow', 'verify'])
def test_empty_history_rejection_keeps_worker_and_rechecks_next_draft(early_worker, monkeypatch, next_mode):
    monkeypatch.setenv('WECHAT_OVERLAP_REVIEW', '1')
    generator = DigitalHumanReplyGenerator(**early_worker)
    try:
        client = generator._client
        process = client._runtime._process
        target = message(text='empty_history', observed_at=150)
        assert generator.generate([target], [target], tick_id=1) == []
        assert generator.last_generation_failed and generator._client is client
        calls = json.loads(client._runtime.clients['group'].chat([dict(content='inspect')]))
        assert calls.count(['info', 'first']) == 2
        latest = message(text=next_mode, observed_at=151)
        replies = generator.generate([latest], [latest], tick_id=2)
        assert replies == (['first'] if next_mode == 'allow' else [])
        assert not generator.last_generation_failed
        assert bool(generator.last_exposure_block) == (next_mode == 'verify')
        assert generator._client._runtime._process is process and process.poll() is None
        calls = json.loads(client._runtime.clients['group'].chat([dict(content='inspect')]))
        assert sorted(calls) == [['info', 'first'], ['primary', 'first'], ['verify', 'first']]
    finally:
        generator.close()


@pytest.mark.parametrize('mode,prepares,checks,expected', [
    ('cut_prepare', 2, 1, 'allow'), ('cut_info', 0, 2, 'allow'),
    ('cut_block', 0, 2, 'block'), ('cut_both', 2, 1, 'error'),
    ('cut_twice', 0, 2, 'error'), ('network', 0, 1, 'error'),
])
def test_information_truncation_shares_one_retry_and_preserves_reviews(
        early_worker, monkeypatch, mode, prepares, checks, expected):
    monkeypatch.setenv('WECHAT_OVERLAP_REVIEW', '1')
    generator = DigitalHumanReplyGenerator(**early_worker)
    try:
        client = generator._client
        target = message(text=mode, observed_at=150)
        assert generator.generate([target], [target]) == (['first'] if expected == 'allow' else [])
        assert generator.last_generation_failed == (expected == 'error')
        assert bool(generator.last_exposure_block) == (expected == 'block')
        assert generator._client is client
        calls = json.loads(client._runtime.clients['group'].chat([dict(content='inspect')]))
        assert sum(stage == 'prepare' for stage, _ in calls) == prepares
        assert sum(stage == 'info' for stage, _ in calls) == checks
        if expected != 'error':
            assert [r['decision'] for r in generator.last_generation_trace[-1]['reviews']] == ['allow', expected]
    finally:
        generator.close()


@pytest.mark.parametrize('change', ['client', 'prompt', 'target', 'material', 'conversation', 'draft'])
def test_early_review_discards_both_verdicts_when_input_changes(change):
    from concurrent.futures import ThreadPoolExecutor

    from src.reply.exposure_guard import ReviewPrefetch

    client = Mock(model_name='test')
    client.chat.return_value = '{"decision":"allow","issues":[]}'
    args = dict(replies=['first'], online_input={'context': ['original']},
                target_indices=[0], generation_messages=[dict(content='original')])
    with ThreadPoolExecutor(max_workers=2) as pool:
        early = ReviewPrefetch(pool, client, args['online_input'], args['target_indices'])
        early.start(args['replies'], args['generation_messages'])
    assert all(f.result()['decision'] == 'allow' for f in early.futures)
    if change == 'client':
        client = Mock(model_name='test')
    elif change == 'prompt':
        args['prompt_overrides'] = {'verify': 'changed'}
    elif change == 'target':
        args['target_indices'][0] = 1
    elif change == 'material':
        args['generation_messages'][0]['content'] = 'changed'
    elif change == 'conversation':
        args['online_input']['context'][0] = 'changed'
    else:
        args['replies'][0] = 'changed'
    client.chat.reset_mock()
    client.chat.return_value = json.dumps(dict(decision='block', issues=[dict(
        category='repetition', reply_index=0, quote=args['replies'][0], reason='test')]))
    result = review_replies(client, **args, direct_context=True, parallel=True, early_review=early)
    assert result['decision'] == 'block' and client.chat.call_count == 2
    assert 'started_early' not in result


@pytest.mark.parametrize('source', ['recent', 'archive'])
def test_shared_worker_binds_send_evidence_and_generator_once(worker_repository, tmp_path, monkeypatch, source):
    import sqlite3
    database = tmp_path / 'cases.db'
    with sqlite3.connect(database) as connection:
        connection.execute('CREATE TABLE tick_log (id INTEGER PRIMARY KEY, created_at TEXT, '
                           'session_input_messages_json TEXT, replies_sent_json TEXT, send_success INTEGER)')
        connection.execute('INSERT INTO tick_log VALUES (1,?,?,?,1)',
                           ('2026-07-06 12:00:00', json.dumps([dict(observed_at=1783310300.25,
                               text='observed', sender='Alice', sender_type='other')]),
                            '["known bot reply"]'))
    history = tmp_path / 'history.db'
    with sqlite3.connect(history) as connection:
        connection.execute('CREATE TABLE chatrooms (id INTEGER PRIMARY KEY, chatroom_id TEXT)')
        connection.execute('CREATE TABLE messages (chatroom_id INTEGER, observed_at REAL, create_time REAL, '
                           'content TEXT, sender_display_name TEXT, is_self INTEGER)')
        connection.execute("INSERT INTO chatrooms VALUES (1,'_chats_same_name_a')")
        if source == 'recent':
            connection.execute("INSERT INTO messages VALUES (1,1783310300.25,NULL,'observed','Alice',0)")
    if source == 'archive':
        (worker_repository / 'messages.jsonl').write_text(json.dumps(dict(source_chat_id='group-1',
            timestamp=1783310300.25, text='observed', sender='Alice', is_self=False, time_basis='first_observed')))
    monkeypatch.setattr('src.reply.digital_human._ROOT', tmp_path)
    config_path = tmp_path / 'digital_human.json'
    config_path.write_text(json.dumps(dict(repository=str(worker_repository), instance='test',
        timeout_seconds=10, generator_ref='g-candidate', data_ref='d-online', sent_replies_db='cases.db', direct_context=True,
        sent_replies_history_db='history.db', source_chat_ids={'_chats_same_name_a': 'group-1'})), encoding='utf-8')
    with DigitalHumanDraftClient(**load_digital_human_config(config_path)) as client:
        assert client.direct_context is True
        first = client.draft(dict(text='first', chat_type='private'))
        history.unlink()
        with sqlite3.connect(database) as connection:
            connection.execute('INSERT INTO tick_log VALUES (2,?,?,?,0)',
                ('2026-07-06 12:01:00', json.dumps([dict(chatroom_id='group-1')]),
                 '["new bot reply"]'))
        second = client.draft(dict(text='second', chat_type='private'))
        third = client.draft(dict(text='third', chat_type='private'))
        assert first['binding']['sent_replies'] == dict(sent_count=1)
        assert second['binding']['sent_replies'] == dict(sent_count=2)
        assert client.binding == second['binding'] == third['binding']
        state = json.loads(client._runtime.clients['private'].chat([dict(content='inspect')]))
        assert state['options'] == dict(generator_ref='g-candidate', data_ref='d-online', sent_replies=[
            dict(source_chat_id='group-1', timestamp=1783310400, text='known bot reply'),
            dict(source_chat_id='group-1', timestamp=1783310460, text='new bot reply')])


@pytest.mark.parametrize('mode,blocked,failed,review_calls', [
    ('allow', False, False, 3), ('first_block', True, False, 2),
    ('verify_block', True, False, 3), ('review_error', False, True, 2), ('verify_error', False, True, 3)])
@pytest.mark.parametrize('direct_context,parallel', [(False, False), (True, False), (True, True)])
def test_shared_worker_preserves_review_decisions(worker_repository, monkeypatch, mode, blocked, failed,
                                                review_calls, direct_context, parallel):
    generator = DigitalHumanReplyGenerator(worker_repository, 'test', timeout=10, direct_context=direct_context,
                                           parallel_review=parallel)
    if direct_context:
        draft = generator._client.draft
        monkeypatch.setattr(generator._client, 'draft', lambda online_input: draft(online_input, target_indices=[0]))
    try:
        target = message(text=('direct_' if direct_context else '') + mode)
        replies = generator.generate([target], [target])
        assert replies == ([] if blocked or failed else ['synthetic draft'])
        assert bool(generator.last_exposure_block) is blocked
        assert generator.last_generation_failed is failed
        if not failed:
            assert generator.last_generation_trace[-1]['parallel'] is parallel
            assert generator.last_generation_trace[-1]['context_review']['prefetched'] is False
            assert generator.last_generation_trace[-1]['context_review'].get('skipped', False) is direct_context
        state = json.loads(generator._client._runtime.clients['private'].chat([dict(content='inspect')]))
        assert len(state['calls']) == (3 if parallel else 1 + review_calls - int(direct_context))
        assert len(state['contexts']) == (0 if direct_context else 1)
    finally:
        generator.close()


@pytest.mark.parametrize('stage', ['primary', 'verify'])
@pytest.mark.parametrize('outcome', ['allow', 'block', 'repeat', 'invalid', 'veto', 'both'])
def test_truncated_review_retries_only_one_missing_verdict(worker_repository, stage, outcome):
    generator = DigitalHumanReplyGenerator(worker_repository, 'test', timeout=10, direct_context=True,
                                           parallel_review=True, review_client='group')
    try:
        target = message(text=f'direct_truncate_{stage}_{outcome}', observed_at=150)
        replies = generator.generate([target], [target], is_group=True)
        assert replies == (['synthetic draft'] if outcome == 'allow' else [])
        assert generator.last_generation_failed == (outcome in ('repeat', 'invalid', 'both'))
        assert bool(generator.last_exposure_block) == (outcome in ('block', 'veto'))
        state = json.loads(generator._client._runtime.clients['group'].chat([dict(content='inspect')]))
        assert state['calls'].count('actual generation evidence') == 1
        for name in ('primary', 'verify'):
            calls = [p for p in state['calls'][1:] if ('独立质检员' in p) == (name == 'verify')]
            assert len(calls) == 1 + (name == stage and outcome not in ('veto', 'both'))
        if outcome == 'allow':
            assert [r['decision'] for r in generator.last_generation_trace[-1]['reviews']] == ['allow', 'allow']
    finally:
        generator.close()


@pytest.mark.parametrize('stage,outcome,allowed,calls', [
    ('primary', 'empty', True, 4), ('verify', 'allow', True, 4),
    ('primary', 'both', False, 4), ('primary', 'other', False, 2),
])
def test_truncated_review_serial_shares_one_retry(worker_repository, stage, outcome, allowed, calls):
    generator = DigitalHumanReplyGenerator(worker_repository, 'test', timeout=10, direct_context=True)
    try:
        target = message(text=f'direct_truncate_{stage}_{outcome}', observed_at=150)
        assert generator.generate([target], [target]) == (['synthetic draft'] if allowed else [])
        assert generator.last_generation_failed == (not allowed)
        runtime = generator._client._runtime
        assert len(json.loads(runtime.clients['private'].chat([dict(content='inspect')]))['calls']) == calls
    finally:
        generator.close()


@pytest.mark.parametrize('observed,timeout', [(False, 10), (True, 1)])
def test_truncated_review_keeps_offline_and_short_deadline_unchanged(worker_repository, observed, timeout):
    generator = DigitalHumanReplyGenerator(worker_repository, 'test', timeout=10, direct_context=True,
                                           parallel_review=True)
    try:
        runtime = generator._client._runtime
        runtime.timeout = timeout
        target = message(text='direct_truncate_primary_allow', observed_at=150 if observed else None)
        assert generator.generate([target], [target]) == []
        assert generator.last_generation_failed
        assert len(json.loads(runtime.clients['private'].chat([dict(content='inspect')]))['calls']) == 3
    finally:
        generator.close()


@pytest.mark.parametrize('fault', ['review_timeout', 'review_exit', 'model_timeout'])
@pytest.mark.parametrize('next_mode', ['allow', 'verify_block'])
def test_review_recovery_on_first_followup(worker_repository, monkeypatch, fault, next_mode):
    generator = DigitalHumanReplyGenerator(worker_repository, 'test', timeout=10, direct_context=True,
                                           parallel_review=True, review_client='group')
    try:
        original = generator._client
        process = original._runtime._process
        failed = message(text='direct_' + fault)
        with monkeypatch.context() as patch:
            if fault == 'review_timeout':
                patch.setattr('src.reply.dh_runtime.REVIEW_TIMEOUT_SECONDS', 0.05)
            assert generator.generate([failed], [failed], is_group=True, tick_id=1) == []
        assert generator.last_generation_failed and generator.last_exposure_block is None
        assert generator.last_generation_trace[-1]['type'] == 'reply_review_error'
        if fault == 'model_timeout':
            assert generator._client is original and process.poll() is None
        else:
            assert process.poll() is not None and generator._client is None

        latest = message(text='direct_' + next_mode, create_time=101)
        replies = generator.generate([failed, latest], [failed, latest], is_group=True, tick_id=2)
        assert replies == (['synthetic draft'] if next_mode == 'allow' else [])
        assert not generator.last_generation_failed
        assert (generator._client is original) == (fault == 'model_timeout')
        assert json.loads(generator.last_user_prompt)['context'][-1]['text'] == latest.text
        review = generator.last_generation_trace[-1]
        assert review['type'] == 'reply_review' and review['tick_id'] == 2
        assert review['parallel'] and review['context_review']['skipped']
        assert [r['decision'] for r in review['reviews']] == ['allow', 'allow' if replies else 'block']
    finally:
        generator.close()


@pytest.fixture
def prefetch_generator(worker_repository, monkeypatch):
    generator = DigitalHumanReplyGenerator(worker_repository, 'test', timeout=10)
    draft = generator._client.draft
    monkeypatch.setattr(generator._client, 'draft', lambda online_input: draft(online_input, target_indices=[0]))
    yield generator
    generator.close()


def test_shared_worker_reanalyzes_final_wiki_material(prefetch_generator):
    generator = prefetch_generator
    try:
        target = message(text='tool_changes')
        assert generator.generate([target], [target]) == ['synthetic draft']
        review = generator.last_generation_trace[-1]
        assert review['context_review']['prefetched'] is False
        state = json.loads(generator._client._runtime.clients['private'].chat([dict(content='inspect')]))
        assert len(state['contexts']) == 2
        assert state['contexts'][-1]['generation_material'][-1]['content'] == 'final Wiki result'
    finally:
        generator.close()


def test_shared_worker_prefetch_error_keeps_draft_unsent(prefetch_generator):
    generator = prefetch_generator
    try:
        target = message(text='context_error')
        assert generator.generate([target], [target]) == []
        assert generator.last_generation_failed
        assert generator.last_generation_trace[-1]['type'] == 'reply_review_error'
        target = message(text='allow')
        assert generator.generate([target], [target]) == ['synthetic draft']
        assert generator.last_generation_trace[-1]['context_review']['prefetched'] is True
    finally:
        generator.close()


def test_shared_worker_does_not_wait_for_silent_draft_or_reuse_it_next_turn(prefetch_generator):
    generator = prefetch_generator
    try:
        target = message(text='silence_wait')
        assert generator.generate([target], [target]) == []
        assert not generator.last_generation_failed
        target = message(text='next_after_silence')
        assert generator.generate([target], [target]) == ['synthetic draft']
        assert generator.last_generation_trace[-1]['context_review']['prefetched'] is False
        # 预取由 worker 在 draft 后异步完成；背靠背生成时下一轮的预取可能尚未就绪，
        # 等一个消息间隔让预取落地，避免竞态导致 prefetched 误报。
        time.sleep(0.3)
        target = message(text='allow')
        assert generator.generate([target], [target]) == ['synthetic draft']
        assert generator.last_generation_trace[-1]['context_review']['prefetched'] is True
    finally:
        generator.close()


@pytest.mark.parametrize('fault', [
    'prepare-rejected', 'correction-rejected', 'llm-error', 'request-error', 'stale-input',
    'exit', 'timeout', 'wrong-request',
])
@pytest.mark.parametrize('observed', [False, True])
@pytest.mark.parametrize('next_mode', ['allow', 'verify_block'])
def test_bot_draft_failure_recovery_requires_current_input_and_review(
        worker_repository, monkeypatch, fault, observed, next_mode):
    generator = DigitalHumanReplyGenerator(worker_repository, 'test', timeout=10)
    original = generator._client
    runtime = original._runtime
    process = runtime._process
    reusable = observed and fault in ('prepare-rejected', 'correction-rejected', 'llm-error')
    failed = message(text=fault, observed_at=150 if observed else None)
    try:
        with monkeypatch.context() as patch:
            if fault == 'timeout':
                patch.setattr(runtime, 'timeout', 0.05)
            if fault == 'wrong-request':
                patch.setattr(runtime, '_receive',
                              lambda _: dict(type='error', id='wrong', error='LLMError'))
            assert generator.generate([failed], [failed], tick_id=1) == []
        assert generator.last_generation_failed
        assert generator.last_exposure_block is None
        assert generator.last_generation_trace[-1]['type'] == 'digital_human_error'
        if reusable:
            assert generator._client is original and process.poll() is None
        else:
            assert generator._client is None and process.poll() is not None

        latest = message(text=next_mode, create_time=101, observed_at=151 if observed else None)
        replies = generator.generate([failed, latest], [failed, latest], tick_id=2)
        assert replies == (['synthetic draft'] if next_mode == 'allow' else [])
        assert not generator.last_generation_failed
        assert (generator._client is original) == reusable
        response = json.loads(generator.last_raw_response)
        assert (response['pid'] == process.pid) == reusable
        current = json.loads(generator.last_user_prompt)
        assert [row['text'] for row in current['context']] == [fault, next_mode]
        assert response['input_payload_sha256'] == input_digest(current)
        review = generator.last_generation_trace[-1]
        assert review['type'] == 'reply_review' and review['tick_id'] == 2
        assert [item['decision'] for item in review['reviews']] == [
            'allow', 'allow' if next_mode == 'allow' else 'block']
        assert bool(generator.last_exposure_block) == (next_mode == 'verify_block')
    finally:
        generator.close()


@pytest.mark.parametrize('keep_worker', [False, True])
def test_worker_request_error_reuses_process_only_when_requested(worker_repository, keep_worker):
    from src.reply.dh_runtime import WorkerRequestError

    with DigitalHumanDraftClient(worker_repository, 'test', timeout=10) as client:
        process = client._runtime._process
        failure = WorkerRequestError if keep_worker else DigitalHumanError
        with pytest.raises(failure, match='DH worker 失败：ValueError'):
            client.draft(dict(text='request-error', chat_type='private'),
                         keep_worker_on_request_error=keep_worker)
        if keep_worker:
            assert client.draft(dict(text='next', chat_type='private'))['pid'] == process.pid
        else:
            assert client._runtime is None and process.poll() is not None


@pytest.mark.parametrize('fault', ['exit', 'timeout', 'wrong-request'])
@pytest.mark.parametrize('keep_worker', [False, True])
def test_shared_worker_failure_closes_process_without_fallback(worker_repository, monkeypatch, fault, keep_worker):
    client = DigitalHumanDraftClient(worker_repository, 'test', timeout=10)
    runtime = client._runtime
    process = runtime._process
    runtime.timeout = 0.05
    if fault == 'wrong-request':
        monkeypatch.setattr(runtime, '_receive', lambda _: dict(type='error', id='wrong', error='ValueError'))
    with pytest.raises(DigitalHumanError):
        client.draft(dict(text=fault, chat_type='private'), keep_worker_on_request_error=keep_worker)
    assert client._runtime is None and runtime._process is None and process.poll() is not None
    with pytest.raises(DigitalHumanError, match='关闭'):
        client.draft(dict(text='after', chat_type='private'))


def test_worker_close_reaps_process_that_exits_before_sigkill(monkeypatch):
    import subprocess
    from src.reply import dh_runtime

    process = Mock(pid=12345)
    process.wait.side_effect = [subprocess.TimeoutExpired('worker', 2),
                               subprocess.TimeoutExpired('worker', 2), 0]
    killpg = Mock(side_effect=[None, ProcessLookupError()])
    monkeypatch.setattr(dh_runtime.os, 'killpg', killpg)
    runtime = dh_runtime.WorkerRuntime.__new__(dh_runtime.WorkerRuntime)
    runtime._process = process

    runtime.close()
    runtime.close()

    assert runtime._process is None
    process.stdin.close.assert_called_once()
    assert process.wait.call_count == 3
    assert killpg.call_args_list == [
        ((process.pid, dh_runtime.signal.SIGTERM),),
        ((process.pid, dh_runtime.signal.SIGKILL),),
    ]


@pytest.mark.parametrize('is_group', [False, True])
def test_bot_adapter_reuses_runtime_and_cuts_off_later_reply(endpoint, is_group):
    generator = DigitalHumanReplyGenerator(endpoint, 'test', timeout=2)
    client = generator._client
    assert client is not None
    runtime = client._runtime
    prior = message(sender='self', sender_type=SenderType.SELF, create_time=99)
    target = message()
    later = message(text='真人后续回复', sender_type=SenderType.SELF, create_time=101)
    try:
        assert generator.generate([target], [prior, target, later], is_group=is_group, tick_id=7) == ['synthetic draft']
        assert generator._client is client and client._runtime is runtime
        first = json.loads(generator.last_raw_response)
        assert generator.generate([target], [prior, target], is_group=is_group) == ['synthetic draft']
        assert generator._client is client and client._runtime is runtime
        assert first['pid'] == json.loads(generator.last_raw_response)['pid']
        online_input = json.loads(generator.last_user_prompt)
        assert online_input == messages_input([prior, target], source_chat_id='source-test', is_group=is_group)
        assert generator.last_generation_failed is False
        assert generator.last_active_llm == 'digital-human:test/g-test/d-test'
        assert generator.last_generation_trace[0]['capture_scope'] == 'draft_protocol'
    finally:
        generator.close()
    assert generator._client is None and runtime.closed


@pytest.mark.parametrize('boundary', ['missing_id', 'synthetic_id', 'mixed_ids', 'missing_target',
                                     'missing_time', 'unknown_role', 'unknown_type'])
def test_bot_adapter_rejects_unsupported_input_without_drafting(endpoint, monkeypatch, boundary):
    target = message()
    context = [target]
    if boundary == 'missing_id':
        target.chatroom_id = None
    elif boundary == 'synthetic_id':
        target.chatroom_id = '_chats_example'
    elif boundary == 'mixed_ids':
        context.insert(0, message(chatroom_id='another-chat'))
    elif boundary == 'missing_target':
        context = [message()]
    elif boundary == 'missing_time':
        target.create_time = None
    elif boundary == 'unknown_role':
        target.sender_type = SenderType.UNKNOWN
    else:
        target.message_type = 'unknown'
    factory = Mock()
    monkeypatch.setattr('src.reply.digital_human.DigitalHumanDraftClient', factory)
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    assert generator.generate([target], context) == []
    assert generator.last_generation_failed is True
    factory.assert_called_once()
    factory.return_value.draft.assert_not_called()


def test_bot_adapter_closes_failed_client_and_only_retries_dh(endpoint, monkeypatch):
    failed = Mock()
    failed.draft.side_effect = DigitalHumanError('unavailable')
    factory = Mock(side_effect=[failed, DigitalHumanDraftClient(endpoint, 'test')])
    monkeypatch.setattr('src.reply.digital_human.DigitalHumanDraftClient', factory)
    generator = DigitalHumanReplyGenerator(endpoint, 'test')
    target = message()
    assert generator.generate([target], [target]) == []
    assert generator.last_generation_failed is True and generator._client is None
    failed.close.assert_called_once()
    try:
        assert generator.generate([target], [target]) == ['synthetic draft']
        assert factory.call_count == 2
        assert generator.last_generation_failed is False
    finally:
        generator.close()


@pytest.mark.parametrize('timeout', [0, -1, True, float('inf')])
def test_invalid_bot_config_is_rejected(tmp_path, timeout):
    path = tmp_path / 'digital_human.json'
    path.write_text(json.dumps(dict(repository='../digital-human', instance='test', timeout_seconds=timeout)))
    with pytest.raises(DigitalHumanError):
        DigitalHumanDraftClient(**load_digital_human_config(path))


def test_missing_bot_config_explains_local_setup(tmp_path):
    with pytest.raises(DigitalHumanError, match='digital_human.json.example'):
        load_digital_human_config(tmp_path / 'missing.json')


def test_draft_cli_help_needs_no_local_config(tmp_path, monkeypatch, capsys):
    from scripts import digital_human_draft as cli
    monkeypatch.setattr(cli, 'ROOT', tmp_path)
    monkeypatch.setattr(cli, 'load_digital_human_config', Mock(side_effect=AssertionError('must not load')))
    monkeypatch.setattr(sys, 'argv', ['digital_human_draft.py', '--help'])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    assert '--instance' in capsys.readouterr().out


def test_draft_cli_without_config_requires_instance(tmp_path, monkeypatch, capsys):
    from scripts import digital_human_draft as cli
    monkeypatch.setattr(cli, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['digital_human_draft.py', '--stream'])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert '需要 --instance' in capsys.readouterr().err


def test_draft_cli_explicit_options_work_without_local_config(endpoint, monkeypatch, capsys):
    from scripts import digital_human_draft as cli
    monkeypatch.setattr(cli, 'ROOT', endpoint)
    monkeypatch.setattr(sys, 'argv', ['digital_human_draft.py', '--repository', str(endpoint),
        '--instance', 'test', '--text', 'hello', '--chat-type', 'private',
        '--chat-name', 'example', '--source-chat-id', 'source-test'])
    assert cli.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result['replies'] == ['synthetic draft'] and result['sent'] is False


def test_shared_worker_starts_without_optional_profiling_modules(worker_repository):
    package = worker_repository / 'src/generator'
    (package / 'generator.py').write_text('')
    with (package / 'draft.py').open('a') as output:
        output.write('\nimport src.generator.generator\n')
    with DigitalHumanDraftClient(worker_repository, 'test', timeout=10) as client:
        assert client.draft(dict(text='hello', chat_type='private'))['replies'] == ['synthetic draft']


@pytest.mark.parametrize('timestamp', ['', 'invalid', '2026-10-22 10:20:30'])
def test_ocr_preserves_missing_or_original_time(timestamp):
    from datetime import datetime
    from src.perception.smart_pipeline import SmartPerceptionPipeline

    pipeline = object.__new__(SmartPerceptionPipeline)
    converted = pipeline._convert_api_messages([dict(sender='对方', text='hello', timestamp=timestamp)], 'example')
    expected = int(datetime.strptime(timestamp, '%Y-%m-%d %H:%M:%S').timestamp()) if timestamp.startswith('2026') else None
    assert converted[0].create_time == expected


@pytest.mark.parametrize('decision,expected_block', [('block', True), ('silence', False)])
def test_pipeline_blocked_silence_is_recorded_as_review_block(tmp_path, monkeypatch, decision, expected_block):
    class FakePipelineClient:
        def draft(self, online_input, **kwargs):
            return {
                'draft_only': True, 'sent': False, 'status': 'silence', 'replies': [],
                'binding': {'instance': 'test', 'generator': 'g', 'data': 'd',
                            'reply_pipeline': {'schema': 1, 'sha256': 'd' * 64}},
                'pipeline': {'decision': decision, 'stage': 'information' if decision == 'block' else 'base'},
            }

        def review(self, *args, **kwargs):
            pytest.fail('pipeline draft already has its final review decision')

    monkeypatch.setattr(DigitalHumanReplyGenerator, '_ensure_client',
                        lambda self: FakePipelineClient())
    generator = DigitalHumanReplyGenerator(tmp_path, 'test')
    try:
        m = message()
        assert generator.generate([m], [m], is_group=False) == []
        assert generator.last_generation_failed is False
        assert bool(generator.last_exposure_block) is expected_block
        if expected_block:
            assert generator.last_exposure_block['rule'] == 'reply_pipeline:information'
    finally:
        generator.close()
