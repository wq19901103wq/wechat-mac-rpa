import json
import os
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.reply.chat_history import ChatHistorySearch, history_digest
from src.reply import pipeline_log
from src.reply.online_lookup import OnlineLookupBackground
from src.reply.scene_fewshots import SceneFewshots


@pytest.fixture
def history(tmp_path):
    path = tmp_path / 'history.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE chatrooms (id INTEGER PRIMARY KEY, chatroom_id TEXT, display_name TEXT, chat_type TEXT)')
        db.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, chatroom_id INTEGER, wxid TEXT, '
                   'sender_display_name TEXT, is_self INTEGER, content TEXT, create_time REAL, '
                   'observed_at REAL, created_at REAL, is_revoked INTEGER, message_type TEXT)')
        db.executemany('INSERT INTO chatrooms VALUES (?,?,?,?)',
                       [(1, 'private-fat', '小胖', 'private'), (2, 'group', '群', 'group')])

    def add(text, stamp=900, *, room=1, sender='fat', known=None, revoked=0, is_self=0):
        with sqlite3.connect(path) as db:
            return db.execute('INSERT INTO messages (chatroom_id,wxid,sender_display_name,is_self,'
                              'content,create_time,observed_at,created_at,is_revoked,message_type) '
                              'VALUES (?,?,?,?,?,?,?,?,?,?)',
                              (room, sender, '小胖', is_self, text, stamp, stamp,
                               stamp if known is None else known, revoked, 'text')).lastrowid
    return path, add


def test_history_search_binds_terms_as_literal_text(history):
    path, add = history
    add("unrelated", 850)
    add("O'Brien 100%_ready", 901, room=2)
    reader = ChatHistorySearch(path, history_days=7)
    result = reader.search("O'Brien 100%_ready", cutoff=1000)
    assert [match['source_chat_id'] for match in result['matches']] == ['group']
    assert reader.search("100%_absent", cutoff=1000)['matches'] == []


def test_search_finds_answer_via_chat_name_and_surrounding_turns(history):
    path, add = history
    add('你要去哪里', 890, is_self=1)
    answer = add('多伦多，有好坑我可以不去', 900)
    add('小胖是说去哪来着', 950, room=2, sender='another')
    before = path.read_bytes()
    result = ChatHistorySearch(path, history_days=7).search('小胖', cutoff=1000, top_k=1)
    assert result['matches'][0]['source_chat_id'] == 'private-fat'
    assert any(row['message_id'] == answer and row['text'].startswith('多伦多')
               for row in result['matches'][0]['messages'])
    assert result['matches'][0]['messages'][0]['sender_id'] == 'fat'
    assert path.read_bytes() == before


@pytest.mark.parametrize('mapping', [{}, {'private-fat': 'raw-fat'}])
def test_search_marks_unique_ordered_full_messages_across_overlapping_snippets(history, mapping):
    path, add = history
    ids = [add('before', 900), add('hit', 901), add('long' * 200, 902, is_self=1),
           add('hit', 903), add('after', 904)]
    index = Mock()

    def annotate(source, messages):
        assert source == mapping.get('private-fat', 'private-fat')
        assert [message['message_id'] for message in messages] == ids
        assert messages[2]['text'] == 'long' * 200
        assert messages[2]['is_self'] is True
        messages[2]['reply_source'] = 'confirmed_bot'

    index.annotate.side_effect = annotate
    result = ChatHistorySearch(path, history_days=7, sent_reply_index=index,
        source_chat_ids=mapping).search('hit', cutoff=1000, top_k=2)
    index.annotate.assert_called_once()
    repeated = [message for match in result['matches'] for message in match['messages']
                if message['message_id'] == ids[2]]
    assert len(repeated) == 2
    assert all(message['reply_source'] == 'confirmed_bot' and message['truncated']
               and message['text'] == 'long' * 150 for message in repeated)
    for message in repeated:
        message.pop('reply_source', None)
    assert result == ChatHistorySearch(path, history_days=7).search('hit', cutoff=1000, top_k=2)


def test_search_excludes_future_late_import_revocation_and_old_records(history):
    path, add = history
    add('多伦多', 99900)
    add('多伦多 未来', 100100)
    add('多伦多 后来才知道', 99950, known=100100)
    add('多伦多 已撤回', 99950, revoked=1)
    add('多伦多 太旧', 1)
    result = ChatHistorySearch(path, history_days=1).search('多伦多', cutoff=188000)
    assert result['matches'] == []
    result = ChatHistorySearch(path, history_days=1).search('多伦多', cutoff=100000)
    assert [m['text'] for match in result['matches'] for m in match['messages']] == ['多伦多']


def test_empty_multiword_search_falls_back_to_name_without_requiring_topic_vocabulary(history):
    path, add = history
    add('你是relo了吗', 890, is_self=1)
    answer = add('多伦多，有好坑我可以不去', 900)
    result = ChatHistorySearch(path, history_days=7).search('小胖 出国', cutoff=1000, top_k=1)
    assert result['fallback'] == dict(query='小胖', scope='chat_or_sender_name',
                                      dropped_terms=['出国'], reason='no_all_terms_match')
    assert len(result['matches']) == 1
    assert result['matches'][0]['source_chat_id'] == 'private-fat'
    assert any(row['message_id'] == answer for row in result['matches'][0]['messages'])


def test_exact_multiword_match_is_not_broadened(history):
    path, add = history
    answer = add('出国工作', 100)
    add('今晚吃饭', 900)
    result = ChatHistorySearch(path, history_days=7).search('小胖 出国', cutoff=1000)
    assert 'fallback' not in result
    assert [match['matched_message_id'] for match in result['matches']] == [answer]


def test_name_fallback_preserves_time_visibility_and_separates_same_named_senders(history):
    path, add = history
    add('多伦多', 99900)
    add('去温哥华', 99900, room=2, sender='other-fat')
    add('未来', 100100)
    add('后来才知道', 99950, known=100100)
    add('已撤回', 99950, revoked=1)
    add('太旧', 1)
    reader = ChatHistorySearch(path, history_days=1)
    result = reader.search('小胖 出国', cutoff=100000)
    assert {match['source_chat_id'] for match in result['matches']} == {'private-fat', 'group'}
    assert {m['text'] for match in result['matches'] for m in match['messages']} == {'多伦多', '去温哥华'}
    assert {m['sender_id'] for match in result['matches'] for m in match['messages']} == {'fat', 'other-fat'}
    expired = reader.search('小胖 出国', cutoff=188000)
    assert expired['matches'] == []
    assert 'fallback' not in expired


def test_name_fallback_does_not_choose_between_multiple_name_terms(history):
    path, add = history
    add('多伦多')
    with sqlite3.connect(path) as db:
        db.execute("UPDATE chatrooms SET display_name='大明' WHERE id=2")
    add('工作', room=2)
    result = ChatHistorySearch(path, history_days=7).search('小胖 大明 出国', cutoff=1000)
    assert result['matches'] == []
    assert 'fallback' not in result


def test_search_keywords_are_literal_and_do_not_merge_same_named_senders(history):
    path, add = history
    add('印度 买了')
    add('印度 没买', room=2, sender='other-fat')
    reader = ChatHistorySearch(path, history_days=7)
    assert reader.search('% _', cutoff=1000)['matches'] == []
    assert reader.search('印度 不存在', cutoff=1000)['matches'] == []
    result = reader.search('印度', cutoff=1000)
    assert {m['sender_id'] for hit in result['matches'] for m in hit['messages']} == {'fat', 'other-fat'}


def test_missing_history_returns_error_without_creating_database(tmp_path):
    path = tmp_path / 'missing.db'
    assert ChatHistorySearch(path, history_days=7).search('多伦多', cutoff=1000)['error']
    assert not path.exists()


@pytest.fixture
def lookup(history):
    path, add = history
    add('多伦多，有好坑我可以不去')
    base = Mock()
    base.message.return_value = dict(role='system', content='identity and wiki instructions')
    base.cache_binding.return_value = {'wiki': 'bound'}
    base.parse.side_effect = lambda raw, forced, allow_tool: (
        json.loads(raw) if set(json.loads(raw)) == {'replies'} else None)
    web = SimpleNamespace(binding={'provider': 'fake'}, search=Mock(return_value={'results': []}),
                          browse=Mock(return_value={'text': 'public fact'}))
    background = OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3), web=web)
    background.is_online = lambda case: True
    return background, base, web


def test_scoped_history_limits_hits_neighbors_fallback_and_recall(history, lookup, tmp_path):
    path, add = history
    _, base, web = lookup
    now = 40 * 86400
    old = now - 10 * 86400
    add('过期', 1, room=2)
    add('前文', old - 10, room=2)
    add('账号发言', old - 1, room=2, is_self=1)
    hit = add('约看展览', old, room=2)
    omitted = add('未审核', old + 1, room=2)
    add('回复', old + 2, room=2)
    add('延迟入库', old + 3, room=2, known=now + 1)
    add('撤回', old + 4, room=2, revoked=1)
    add('其他聊天', now - 1)
    add('将来', now + 1, room=2)
    add('只在群内', now - 2, room=2)
    changed = add('原文', now - 3, room=2)
    with sqlite3.connect(path) as db:
        messages = {str(row[0]): history_digest(*row[1:]) for row in db.execute(
            'SELECT id,wxid,sender_display_name,content,create_time,observed_at,created_at FROM messages')
            if row[0] != omitted}
        db.execute('UPDATE messages SET content=? WHERE id=?', ('改写', changed))
    manifest = tmp_path / 'approved.json'
    manifest.write_text(json.dumps(dict(local_chat_id='group', source_chat_id='room-a',
                                        history_days=30, messages=messages)))
    policy = dict(history_days=7, max_calls=3, group_history_file=str(manifest))
    bg = OnlineLookupBackground(base, path, policy, web=web, source_chat_ids={'group': 'room-a'})
    bg.is_online = lambda case: True
    case = dict(chat_type='group', source_chat_id='room-a', context=[dict(timestamp=now, text='在哪里')])

    def search(query, request=case):
        return bg.lookup(request, dict(name='search_chat_history', arguments=dict(query=query, top_k=5)))['result']

    assert '30 天' in bg.message(case, None)['content']
    match, = search('展览')['matches']
    assert match['matched_message_id'] == hit
    assert [item['text'] for item in match['messages']] == ['前文', '约看展览', '回复']
    for term in ('过期', '账号发言', '未审核', '延迟入库', '撤回', '将来', '其他聊天', '改写'):
        assert search(term)['matches'] == []
    assert search('小胖 不存在')['fallback']['query'] == '小胖'
    assert not bg._recent[bg._active_chat]['calls']
    for fields in (dict(source_chat_id='room-b'), dict(chat_type='private'),
                   dict(source_chat_id=None, chat_name='room-a')):
        other = {**case, **fields}
        assert '7 天' in bg.message(other, None)['content']
        assert search('只在群内', other)['matches'] == []
        assert search('其他聊天', other)['matches']
    for mapping in ({}, {'group': 'room-b'}, {'group': 'room-a', 'other': 'room-a'}):
        with pytest.raises(ValueError, match='来源映射'):
            OnlineLookupBackground(base, path, policy, web=web, source_chat_ids=mapping)
    manifest.write_text('{}')
    with pytest.raises(RuntimeError, match='群聊背景'):
        bg.check()


def information_check(decision, reason=''):
    return dict(analysis='对方原话：他去哪了；核对草稿是否回答地点。', decision=decision, reason=reason)


def information_response(replies, review):
    return dict(checks=[dict(reply=reply, evidence=[dict(source='context:0', quote='他去哪了')],
                            **review) for reply in replies])


def run_lookup(background, outputs, *, auto_accept=True, preparation=None, case=None):
    if case is None:
        case = dict(source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了')])
    client = Mock()
    responses = [json.dumps(value, ensure_ascii=False) for value in (
        preparation if preparation is not None else [dict(information='当前在询问地点，按已知材料接话。')])]
    replies = []
    for value in outputs:
        if isinstance(value, dict) and set(value) == {'replies'}:
            value = dict(analysis='对方原话：他去哪了；根据已有信息回答或查询。', **value)
        if isinstance(value, dict) and 'replies' in value:
            replies = value['replies']
        if isinstance(value, dict) and set(value) == {'analysis', 'decision', 'reason'}:
            value = information_response(replies, value)
        responses.append(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
        if auto_accept and isinstance(value, dict) and value.get('replies'):
            responses.append(json.dumps(information_response(replies, information_check('accept'))))
    client.chat.side_effect = responses
    messages = [background.message(case, client), dict(role='user', content='他去哪了')]
    result = background.generate(case, messages, client, False, lambda: None)
    return result, client


def test_known_context_returns_without_lookup(lookup):
    background, base, web = lookup
    result, client = run_lookup(background, [dict(replies=['行'])])
    assert result == dict(replies=['行'])
    web.search.assert_not_called()
    base.search.assert_not_called()
    assert client.chat.call_count == 3
    assert background.information_reviews == [dict(replies=['行'], **information_check('accept'),
        **information_response(['行'], information_check('accept')))]


@pytest.fixture
def scene_lookup(tmp_path, history, lookup, monkeypatch):
    skill = tmp_path / 'sample-skill.md'
    skill.write_text('按测试场景选择合成示例。', encoding='utf-8')
    monkeypatch.setattr('src.reply.scene_fewshots._SKILL', skill)
    path, _ = history
    _, base, web = lookup

    def example(identifier, reply, *, stamp=900, demo=False):
        return dict(id=identifier, source_kind='user_demo' if demo else 'historical_self',
            **({} if demo else dict(source_chat_ids=['group'])), available_at=stamp,
            context=[dict(sender='朋友', is_self=False, text=f'{identifier}示例来话')], replies=[reply])

    scenes = tmp_path / 'scenes.json'
    scenes.write_text(json.dumps(dict(version=1, scenes=[
        dict(id='profit', when='朋友报喜', examples=[example('past', '旧场景里的接话'),
            example('demo', '用户给的示范', stamp=950, demo=True),
            example('future', '后来才有的示例', stamp=1100)]),
        dict(id='loss', when='朋友诉苦', examples=[example('loss', '另一个场景的接话')])]), ensure_ascii=False))
    background = OnlineLookupBackground(base, path,
        dict(history_days=7, max_calls=3, reply_scenes_file=str(scenes)), web=web)
    background.is_online = lambda case: True
    return background, base, scenes


@pytest.mark.parametrize('chat_type,chat,stamp,identifiers', [
    ('group', 'group', 1000, ['past', 'demo']),
    ('group', 'other', 1000, ['demo']),
    ('group', 'group', 940, ['past']),
    ('group', 'group', 899, []),
    ('private', 'group', 1000, []),
])
def test_scene_examples_respect_chat_scope_and_available_time(scene_lookup, chat_type, chat, stamp, identifiers):
    background, _, _ = scene_lookup
    case = dict(chat_type=chat_type, source_chat_id=chat, context=[dict(timestamp=stamp)])
    assert [row['id'] for row in background.reply_scenes.examples('profit', case)] == identifiers
    catalog = background.reply_scenes.catalog(case)
    assert [row['id'] for row in catalog if row['scene_id'] == 'profit'] == [f'profit/{key}' for key in identifiers]
    assert [row['context'][0]['text'] for row in catalog if row['scene_id'] == 'profit'] == [
        f'{key}示例来话' for key in identifiers]
    assert all('replies' not in row for row in catalog)


def test_scene_selection_reaches_actual_generation_without_extra_model_call(scene_lookup):
    background, _, _ = scene_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了')])
    result, client = run_lookup(background, [dict(replies=['行'])], case=case,
        preparation=[dict(information='这次是报喜。', reply_scene='profit/past')])
    preparation, generation, review = [call.args[0] for call in client.chat.call_args_list]
    references = [json.loads(turn['content'])['reply_scene_reference'] for turn in generation
        if turn['content'].startswith('{') and 'reply_scene_reference' in json.loads(turn['content'])]
    assert result['replies'] == ['行']
    assert client.chat.call_count == 3
    assert background.selected_reply_scene == 'profit/past'
    assert references[0]['scene_id'] == 'profit'
    assert [row['id'] for row in references[0]['examples']] == ['past']
    assert references[0]['skill'] == background.reply_scenes.skill
    assert generation == background.generation_messages
    assert '另一个场景的接话' not in json.dumps(client.chat.call_args_list, ensure_ascii=False, default=str)
    assert '后来才有的示例' not in json.dumps(client.chat.call_args_list, ensure_ascii=False, default=str)
    assert '旧场景里的接话' not in json.dumps(preparation + review, ensure_ascii=False)
    assert 'past示例来话' in json.dumps(preparation, ensure_ascii=False)
    assert 'demo示例来话' in json.dumps(preparation, ensure_ascii=False)
    assert 'future示例来话' not in json.dumps(preparation, ensure_ascii=False)
    assert '用户给的示范' not in json.dumps(generation, ensure_ascii=False)
    assert background.binding['reply_scenes'] == background.reply_scenes.binding


def test_scene_selection_can_follow_existing_lookup(scene_lookup):
    background, _, _ = scene_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了')])
    result, client = run_lookup(background, [dict(replies=['行'])], case=case, preparation=[
        dict(tool_call=dict(name='search_chat_history', arguments=dict(query='小胖', top_k=1))),
        dict(information='查询后确定话意。', reply_scene='profit/demo')])
    assert result['replies'] == ['行']
    assert len(background.calls) == 1
    assert background.selected_reply_scene == 'profit/demo'
    assert '用户给的示范' in json.dumps(background.generation_messages, ensure_ascii=False)
    assert '旧场景里的接话' not in json.dumps(background.generation_messages, ensure_ascii=False)
    assert client.chat.call_count == 4  # One preparation tool call, not a separate scene selector.


def test_scene_is_reset_and_null_keeps_new_turn_free_of_old_examples(scene_lookup):
    background, _, _ = scene_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了')])
    run_lookup(background, [dict(replies=['行'])], case=case,
        preparation=[dict(information='报喜。', reply_scene='profit/past')])
    other = dict(case, source_chat_id='other')
    background.message(other, Mock())
    assert background.selected_reply_scene is None
    _, client = run_lookup(background, [dict(replies=['行'])], case=other,
        preparation=[dict(information='这次不匹配。', reply_scene=None)])
    assert client.chat.call_count == 3
    assert 'reply_scene_reference' not in json.dumps(background.generation_messages, ensure_ascii=False)
    assert '旧场景里的接话' not in json.dumps(client.chat.call_args_list, ensure_ascii=False, default=str)


@pytest.mark.parametrize('chat_type,stamp', [('private', 1000), ('group', 899)])
def test_scene_unavailable_keeps_model_inputs_unchanged(scene_lookup, lookup, chat_type, stamp):
    enabled, _, _ = scene_lookup
    disabled, _, _ = lookup
    case = dict(chat_type=chat_type, source_chat_id='group', context=[dict(timestamp=stamp, text='他去哪了')])
    _, enabled_client = run_lookup(enabled, [dict(replies=['行'])], case=case)
    _, disabled_client = run_lookup(disabled, [dict(replies=['行'])], case=case)
    assert enabled_client.chat.call_args_list == disabled_client.chat.call_args_list


@pytest.mark.parametrize('selection', ['unknown', 'profit', 'profit/future', 'loss/past'])
def test_scene_unknown_id_retries_then_stops_before_generation(scene_lookup, selection):
    background, _, _ = scene_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了')])
    client = Mock()
    client.chat.return_value = json.dumps(dict(information='场景', reply_scene=selection))
    background.message(case, client)
    with pytest.raises(RuntimeError, match='信息准备连续两次无效'):
        background.generate(case, [], client, False, lambda: None)
    assert client.chat.call_count == 2
    assert background.generation_messages == []


@pytest.mark.parametrize('chat,stamp,selection', [
    ('other', 1000, 'profit/past'), ('group', 940, 'profit/demo'), ('group', 1000, 'profit/future')])
def test_scene_reference_cannot_bypass_scope_or_time(scene_lookup, chat, stamp, selection):
    background, _, _ = scene_lookup
    case = dict(chat_type='group', source_chat_id=chat, context=[dict(timestamp=stamp)])
    with pytest.raises(ValueError, match='示例不可用'):
        background.reply_scenes.reference(selection, case)


@pytest.mark.parametrize('identifier', [None, '', 'past', 'profit/past'])
def test_scene_example_identifiers_must_be_unique_and_unambiguous(scene_lookup, identifier):
    _, _, path = scene_lookup
    value = json.loads(path.read_text())
    value['scenes'][0]['examples'][1]['id'] = identifier
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match='本人示例无效'):
        SceneFewshots(path)


def test_scene_disabled_for_non_online_requests(scene_lookup):
    background, base, _ = scene_lookup
    background.is_online = lambda case: False
    case = dict(chat_type='group', source_chat_id='group', context=[dict(timestamp=1000)])
    client = Mock()
    message = background.message(case, client)
    messages, check = [message], Mock()
    assert background.generate(case, messages, client, False, check) == base.generate.return_value
    assert message == base.message.return_value
    base.generate.assert_called_once_with(case, messages, client, False, check)
    client.chat.assert_not_called()


def test_scene_historical_examples_require_explicit_chat_scope(scene_lookup):
    _, _, path = scene_lookup
    value = json.loads(path.read_text())
    del value['scenes'][0]['examples'][0]['source_chat_ids']
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match='本人示例无效'):
        SceneFewshots(path)


@pytest.mark.parametrize('asset', ['examples', 'skill'])
def test_scene_file_changes_require_reload(scene_lookup, tmp_path, monkeypatch, asset):
    import src.reply.scene_fewshots as module

    _, _, path = scene_lookup
    skill = tmp_path / 'SKILL.md'
    skill.write_text(module._SKILL.read_text())
    monkeypatch.setattr(module, '_SKILL', skill)
    references = SceneFewshots(path)
    changed = path if asset == 'examples' else skill
    changed.write_text(changed.read_text() + '\n')
    with pytest.raises(RuntimeError, match='重新加载 worker'):
        references.check()


@pytest.fixture
def people_lookup(tmp_path, history, lookup):
    path, _ = history
    _, base, web = lookup
    facts = tmp_path / 'facts.json'
    facts.write_text(json.dumps(dict(users={'阿友': dict(facts=[
        dict(value='未标注的私人资料不加载'),
        dict(relation='聊天背景', value='阿友也叫房哥，有八套房。', note='用户补充',
             chat_context=dict(source_chat_ids=['group'], names=['阿友', '房哥'], known_at=950))])})))
    background = OnlineLookupBackground(base, path,
        dict(history_days=7, max_calls=3, people_background_file=str(facts)), web=web)
    background.is_online = lambda case: True
    return background, base, facts


def test_person_background_reaches_preparation_generation_and_both_reviews(people_lookup):
    background, _, _ = people_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[
        dict(timestamp=1000, sender='阿友', text='他去哪了')])
    check = dict(checks=[dict(reply='房哥厉害', evidence=[dict(source='background:0', quote='有八套房')],
        **information_check('accept'))])
    result, client = run_lookup(background, [dict(replies=['房哥厉害']), check],
                              auto_accept=False, case=case)
    assert result['replies'] == ['房哥厉害']
    preparation, generation, review = [call.args[0] for call in client.chat.call_args_list]
    assert '有八套房' in json.loads(preparation[-1]['content'])['background_material']
    assert '有八套房' in generation[0]['content']
    assert '有八套房' in background.generation_messages[0]['content']  # Sent to sending review.
    assert json.loads(review[-1]['content'])['people_background'][0]['source_id'] == 'background:0'
    assert '未标注的私人资料' not in json.dumps(client.chat.call_args_list, default=str)
    assert 'people_background_sha256' in background.binding


@pytest.mark.parametrize('chat_type,chat,stamp,text,sender,expected', [
    ('group', 'group', 950, '房哥厉害', '路人', True),
    ('group', 'group', 1000, '在吗', '阿友', True),
    ('group', 'group', 949, '房哥厉害', '路人', False),
    ('group', 'another', 1000, '房哥厉害', '阿友', False),
    ('private', 'group', 1000, '房哥厉害', '阿友', False),
    ('group', 'group', 1000, '今天下雨了', '路人', False),
])
def test_person_background_respects_scope_time_and_relevance(people_lookup, chat_type, chat, stamp,
                                                            text, sender, expected):
    background, _, _ = people_lookup
    case = dict(chat_type=chat_type, source_chat_id=chat,
                context=[dict(timestamp=stamp, text=text, sender=sender)])
    message = background.message(case, None)
    assert ('有八套房' in message['content']) is expected


def test_person_background_wiki_lookup_and_file_change_check(people_lookup):
    background, base, facts = people_lookup
    base.search.return_value = dict(results=[])
    case = dict(chat_type='group', source_chat_id='group',
                context=[dict(timestamp=1000, text='他去哪了')])
    background.message(case, None)
    assert not background.people_material
    result = background.lookup(case, dict(name='search_wiki', arguments=dict(query='房哥', top_k=3)))
    assert result['result']['people_background'][0]['person'] == '阿友'
    assert background.tool_results()[0] == result
    facts.write_text('{}')
    with pytest.raises(RuntimeError, match='人物背景文件已变化'):
        background.check()


def test_person_background_reset_and_historical_inputs_unchanged(people_lookup):
    background, base, _ = people_lookup
    case = dict(chat_type='group', source_chat_id='group',
                context=[dict(timestamp=1000, sender='阿友', text='他去哪了')])
    assert '有八套房' in background.message(case, None)['content']
    background.is_online = lambda case: False
    assert background.message(case, None) == base.message.return_value
    assert background.people_material == []


@pytest.mark.parametrize('chat_type,chat,sender', [
    ('group', 'group', '路人'), ('group', 'other-group', '阿友'), ('private', 'group', '阿友')])
def test_unrelated_person_background_leaves_all_model_inputs_unchanged(people_lookup, history, lookup,
                                                                     chat_type, chat, sender):
    enabled, _, _ = people_lookup
    disabled, _, _ = lookup
    case = dict(chat_type=chat_type, source_chat_id=chat,
                context=[dict(timestamp=1000, sender=sender, text='他去哪了')])
    _, enabled_client = run_lookup(enabled, [dict(replies=['行'])], case=case)
    _, disabled_client = run_lookup(disabled, [dict(replies=['行'])], case=case)
    assert enabled_client.chat.call_args_list == disabled_client.chat.call_args_list


@pytest.fixture
def self_profile_lookup(tmp_path, history, lookup):
    path, _ = history
    _, base, web = lookup
    profile = tmp_path / 'self-profile.json'
    profile.write_text(json.dumps(dict(self_name='配置中的本人', facts=[dict(
        value='本人在示例公司工作。', source='用户明确补充当前工作单位',
        chat_type='group', source_chat_ids=['group'], known_at=950)])))
    background = OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3,
        self_profile_file=str(profile)), web=web, self_name='配置中的本人')
    background.is_online = lambda case: True
    return background, base, profile


def test_self_profile_reaches_preparation_generation_and_both_reviews(self_profile_lookup):
    background, _, _ = self_profile_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[
        dict(timestamp=1000, text='他去哪了')])
    check = dict(checks=[dict(reply='在示例公司', evidence=[dict(
        source='self_profile:0', quote='本人在示例公司工作。')], **information_check('accept'))])
    result, client = run_lookup(background, [dict(replies=['在示例公司']), check],
                              auto_accept=False, case=case)
    preparation, generation, review = [call.args[0] for call in client.chat.call_args_list]
    assert result['replies'] == ['在示例公司']
    assert '本人在示例公司工作。' in json.loads(preparation[-1]['content'])['background_material']
    assert '本人在示例公司工作。' in generation[0]['content']
    assert generation == background.generation_messages
    assert json.loads(review[-1]['content'])['self_profile'] == [dict(
        text='本人在示例公司工作。', source='用户明确补充当前工作单位', known_at=950,
        source_id='self_profile:0')]


@pytest.mark.parametrize('name,chat_type,chat,stamp,expected', [
    ('配置中的本人', 'group', 'group', 950, True),
    ('配置中的本人', 'group', 'group', 949, False),
    ('配置中的本人', 'group', 'other', 1000, False),
    ('配置中的本人', 'private', 'group', 1000, False),
    ('另一位本人', 'group', 'group', 1000, False),
    (None, 'group', 'group', 1000, False),
])
def test_self_profile_scope_time_identity_and_unchanged_unmatched_inputs(self_profile_lookup, lookup,
        history, name, chat_type, chat, stamp, expected):
    enabled, base, _ = self_profile_lookup
    path, _ = history
    _, _, web = lookup
    enabled.speaker_identity = dict(self_name=name) if name else {}
    disabled = OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3),
                                     web=web, self_name=name)
    disabled.is_online = lambda case: True
    case = dict(chat_type=chat_type, source_chat_id=chat, context=[dict(timestamp=stamp, text='他去哪了')])
    _, client = run_lookup(enabled, [dict(replies=['行'])], case=case)
    assert ('本人在示例公司工作。' in enabled.background_material) is expected
    if not expected:
        _, unchanged = run_lookup(disabled, [dict(replies=['行'])], case=case)
        assert client.chat.call_args_list == unchanged.chat.call_args_list


def test_self_profile_reset_binding_and_file_changes(self_profile_lookup):
    import hashlib
    background, base, profile = self_profile_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[dict(timestamp=1000)])
    assert '本人在示例公司工作。' in background.message(case, None)['content']
    assert background.binding['self_profile_sha256'] == hashlib.sha256(profile.read_bytes()).hexdigest()
    background.is_online = lambda case: False
    assert background.message(case, None) == base.message.return_value
    assert background.self_profile_material == []
    profile.write_text(profile.read_text() + '\n')
    with pytest.raises(RuntimeError, match='本人资料文件已变化'):
        background.check()


@pytest.mark.parametrize('quote', ['在另一家公司工作', ''])
def test_self_profile_review_requires_verbatim_quote(self_profile_lookup, quote):
    background, _, _ = self_profile_lookup
    case = dict(chat_type='group', source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了')])
    invalid = dict(checks=[dict(reply='行', evidence=[dict(source='self_profile:0', quote=quote)],
        **information_check('accept'))])
    with pytest.raises(RuntimeError, match='已有信息核对连续两次无效'):
        run_lookup(background, [dict(replies=['行']), invalid, invalid], auto_accept=False, case=case)


@pytest.mark.parametrize('field,value', [
    ('value', ''), ('source', None), ('chat_type', 'any'), ('source_chat_ids', []),
    ('source_chat_ids', ['']), ('known_at', True), ('known_at', float('inf')),
])
def test_invalid_self_profile_scope_is_rejected(self_profile_lookup, lookup, history, field, value):
    _, base, profile = self_profile_lookup
    data = json.loads(profile.read_text())
    data['facts'][0][field] = value
    profile.write_text(json.dumps(data))
    path, _ = history
    _, _, web = lookup
    with pytest.raises(ValueError, match='本人资料范围无效'):
        OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3,
            self_profile_file=str(profile)), web=web, self_name='配置中的本人')


@pytest.mark.parametrize('separate_review', [False, True])
@pytest.mark.parametrize('revise', [False, True])
def test_review_client_routes_only_information_checks(history, lookup, separate_review, revise):
    path, _ = history
    _, base, web = lookup
    client, reviewer = Mock(), Mock()
    reviewer.cache_identity.return_value = dict(model='review-test', max_tokens=20000)
    background = OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3), web=web,
        review_client=reviewer if separate_review else None)
    background.is_online = lambda case: True
    case = dict(context=[dict(timestamp=1000, text='他去哪了')])
    preparation = dict(information='已有材料说明去多伦多。')
    draft = dict(analysis='回答地点。', replies=['多伦多'])
    rejected = information_response(draft['replies'], information_check('revise', '需要保留原话条件。'))
    corrected = dict(analysis='保留原话条件。', replies=['多伦多，有好坑可以不去'])
    accepted = information_response((corrected if revise else draft)['replies'], information_check('accept'))
    generation = [preparation, draft] + ([corrected] if revise else [])
    reviews = ([rejected] if revise else []) + [accepted]
    sequence = generation if separate_review else [preparation, draft] + (
        [rejected, corrected, accepted] if revise else [accepted])
    client.chat.side_effect = [json.dumps(value) for value in sequence]
    reviewer.chat.side_effect = [json.dumps(value) for value in reviews]
    result = background.generate(case, [background.message(case, client)], client, False, lambda: None)
    assert result['replies'] == (corrected if revise else draft)['replies']
    assert client.chat.call_count == (len(generation) if separate_review else len(sequence))
    assert reviewer.chat.call_count == (len(reviews) if separate_review else 0)
    if separate_review:
        assert background.binding['review_client'] == reviewer.cache_identity.return_value
        for call in reviewer.chat.call_args_list:
            assert 'previous_checks' in json.loads(call.args[0][1]['content'])
        assert all('previous_checks' not in call.args[0][-1]['content'] for call in client.chat.call_args_list)
    else:
        assert 'review_client' not in background.binding


@pytest.mark.parametrize('name', [None, '配置中的本人', '另一位本人'])
def test_canonical_identity_reaches_preparation_and_review_as_data(history, lookup, name):
    path, _ = history
    _, base, web = lookup
    background = OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3),
                                       web=web, self_name=name)
    background.is_online = lambda case: True
    result, client = run_lookup(background, [dict(replies=['行'])])
    preparation, generation, review = [call.args[0] for call in client.chat.call_args_list]
    for messages in [preparation, review]:
        payload = json.loads(messages[-1]['content'])
        assert payload.get('speaker_identity') == (None if name is None else dict(self_name=name))
        assert name is None or name not in messages[0]['content']
    assert json.loads(generation[-1]['content']).get('speaker_identity') is None
    assert result == dict(replies=['行'])
    assert len(background.binding['speaker_identity_sha256']) == 64


@pytest.mark.parametrize('query', ['小胖', '小胖 出国'])
def test_history_tool_result_reaches_final_generation_and_review_capture(lookup, query):
    from src.reply.exposure_guard import capture_generation
    background, base, web = lookup
    case = dict(source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了')])
    client = Mock()
    client.chat.side_effect = [json.dumps(dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query=query, top_k=3)))), json.dumps(dict(information='原话为多伦多，有好坑可以不去；尚未证明已搬迁。')),
        json.dumps(dict(analysis='聊天已说明去多伦多。', replies=['多伦多啊'])),
        json.dumps(information_response(['多伦多啊'], information_check('accept')))]
    clients = dict(private=client)
    with capture_generation(clients) as captured:
        result = background.generate(case, [dict(role='user', content='他去哪了')],
                                     clients['private'], False, lambda: None)
    assert result == dict(replies=['多伦多啊'])
    assert '多伦多，有好坑我可以不去' in background.generation_messages[-1]['content']
    assert 'private-fat' in background.generation_messages[-1]['content']
    assert json.loads(background.generation_messages[-1]['content'])['information_preparation'] == background.information_preparation
    assert json.loads(captured[-1]['content'])['tool_results'] == [dict(background.calls[0], source_id='tool:0')]
    assert json.loads(captured[-1]['content'])['information_preparation'] == background.information_preparation
    assert background.information_preparation == '原话为多伦多，有好坑可以不去；尚未证明已搬迁。'
    assert background.information_reviews[0]['decision'] == 'accept'
    assert 'analysis' not in result
    assert 'information_preparation' not in result
    assert all('analysis' not in json.loads(call.args[0]) for call in base.parse.call_args_list)
    web.search.assert_not_called()


@pytest.mark.parametrize('origin', ['context', 'lookup', 'recalled_lookup'])
def test_raw_bot_sources_survive_alongside_preparation_summary(lookup, origin):
    background, base, web = lookup
    bot = dict(timestamp=990, sender='自己', is_self=True, text='咖啡我包了',
               reply_source='confirmed_bot')
    friend = dict(timestamp=1000, sender='朋友甲', is_self=False, text='咖啡管够！')
    context = ([bot] if origin == 'context' else []) + [friend,
        dict(timestamp=1010, sender='朋友乙', is_self=False, text=friend['text'])]
    case = dict(source_chat_id='group', context=context)
    search = dict(tool_call=dict(name='search_chat_history', arguments=dict(query='咖啡', top_k=3)))
    background.history.search = Mock(return_value=dict(matches=[dict(messages=[bot])]))
    if origin == 'recalled_lookup':
        run_lookup(background, [dict(replies=[])], preparation=[search, dict(information='查询完成')],
                   case=dict(source_chat_id='group', context=[friend]))
    wrong_summary = '本人刚说咖啡我包了，这是本人的口头禅。'
    review = dict(checks=[dict(reply=friend['text'], evidence=[dict(
        source=f'context:{len(context) - 1}', quote=friend['text'])],
        analysis='群友已经原样复读，草稿参与队形。', decision='accept', reason='')])
    preparation = ([search] if origin == 'lookup' else []) + [dict(information=wrong_summary)]
    client = Mock()
    client.chat.side_effect = [json.dumps(value, ensure_ascii=False) for value in preparation + [
        dict(analysis='群友已经原样复读，参与队形。', replies=[friend['text']]), review]]
    messages = [background.message(case, client),
        dict(role='user', content=json.dumps(dict(context=context), ensure_ascii=False))]

    result = background.generate(case, messages, client, False, lambda: None)

    assert background.information_preparation == wrong_summary
    for stage in [background.generation_messages, client.chat.call_args_list[-1].args[0]]:
        payload = json.loads(stage[-1]['content'])
        assert payload['information_preparation'] == wrong_summary
        serialized = json.dumps(stage, ensure_ascii=False)
        assert bot['text'] in serialized and 'confirmed_bot' in serialized
        if origin != 'context':
            assert payload['tool_results'][0]['result']['matches'][0]['messages'] == [bot]
    assert json.loads(background.generation_messages[1]['content'])['context'] == context
    assert '信息准备仅供理解，事实以原话和工具结果为准' in json.loads(
        background.generation_messages[-1]['content'])['instruction']
    assert result == dict(replies=[friend['text']])
    assert len(background.recalled_calls) == (1 if origin == 'recalled_lookup' else 0)
    assert client.chat.call_count == len(preparation) + 2
    web.search.assert_not_called()


def test_public_lookup_uses_existing_web_backend(lookup):
    background, base, web = lookup
    result, client = run_lookup(background, [dict(tool_call=dict(name='web_search',
        arguments=dict(query='public topic'))), dict(replies=['查到了'])])
    web.search.assert_called_once_with('public topic')
    assert result['replies'] == ['查到了']


def test_replay_disables_web_even_if_model_requests_it(lookup):
    background, base, web = lookup
    background.policy['web_enabled'] = False
    result, client = run_lookup(background, [dict(tool_call=dict(name='web_search',
        arguments=dict(query='public topic'))), dict(replies=[])])
    assert result == dict(replies=[])
    assert 'web_disabled_for_replay' in client.chat.call_args.args[0][-1]['content']
    web.search.assert_not_called()
    web.browse.assert_not_called()


def test_unavailable_history_remains_error_in_generation(lookup, tmp_path):
    background, base, web = lookup
    background.history = ChatHistorySearch(tmp_path / 'missing.db', history_days=7)
    result, client = run_lookup(background, [dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query='小胖', top_k=3))), dict(replies=[])])
    assert 'error' in client.chat.call_args.args[0][-1]['content']
    assert result == dict(replies=[])


def test_tool_budget_and_invalid_arguments_do_not_execute(lookup):
    background, base, web = lookup
    background.policy['max_calls'] = 1
    with pytest.raises(RuntimeError):
        run_lookup(background, [dict(tool_call=dict(name='web_search', arguments=dict(query='public topic')))] * 3)
    web.search.assert_called_once()
    assert background.parse('{"tool_call":{"name":"search_chat_history","arguments":{"query":"x","top_k":100}}}', False, True) is None


def test_historical_case_delegates_without_live_tools(lookup):
    background, base, web = lookup
    run_lookup(background, [dict(replies=['行'])])
    background.is_online = lambda case: False
    assert background.message({}, None) == base.message.return_value
    assert background.calls == background.information_reviews == background.generation_messages == []
    assert background.information_preparation == ''
    background.generate({}, [], Mock(), False, lambda: None)
    base.generate.assert_called_once()
    web.search.assert_not_called()


def test_information_review_corrects_repeated_question(lookup):
    background, base, web = lookup
    with pipeline_log.step('reply', {}) as trace:
        result, client = run_lookup(background, ['{}', dict(replies=['每天只能买100？']),
            information_check(decision='revise', reason='上文已经说每天买100，不能重复确认'),
            dict(analysis='对方已说明每天100，回应额度较少的感受。', replies=['这额度也太少了']),
            information_check(decision='accept', reason='')], auto_accept=False)
    assert result == dict(replies=['这额度也太少了'])
    assert len(background.information_reviews) == 2
    assert json.loads(background.generation_messages[-1]['content'])['information_check']['decision'] == 'revise'
    first_check = json.loads(client.chat.call_args_list[3].args[0][-1]['content'])
    corrected_check = json.loads(client.chat.call_args_list[5].args[0][-1]['content'])
    assert first_check['previous_checks'] == []
    assert corrected_check['previous_checks'] == [background.information_reviews[0]]
    assert client.chat.call_count == 6
    assert 'analysis' not in result
    assert all('analysis' not in json.loads(call.args[0]) for call in base.parse.call_args_list)
    with sqlite3.connect(os.environ['WECHAT_REPLY_TRACE_DB']) as db:
        rows = db.execute('SELECT kind, status, request_json, result_json FROM reply_steps '
                          'WHERE trace_id=? AND parent_step_id=? ORDER BY started_at',
                          (trace.identity['trace_id'], trace.identity['step_id'])).fetchall()
    assert [(kind, status) for kind, status, _, _ in rows] == [
        ('information_preparation', 'ok'), ('draft_attempt', 'invalid'), ('draft_attempt', 'ok'),
        ('information_review', 'ok'), ('draft_attempt', 'ok'), ('information_review', 'ok')]
    assert json.loads(rows[1][3]) == dict(raw='{}', parsed=None)
    assert json.loads(rows[2][2])['attempt'] == 2
    assert json.loads(rows[2][3])['parsed']['replies'] == ['每天只能买100？']
    assert json.loads(rows[3][3])['parsed']['decision'] == 'revise'
    assert json.loads(rows[4][2])['revision'] == 1
    assert json.loads(rows[4][3])['parsed']['replies'] == result['replies']
    assert json.loads(rows[5][3])['parsed']['decision'] == 'accept'


def test_information_review_can_request_missing_history_lookup(lookup):
    background, base, web = lookup
    result, client = run_lookup(background, [dict(replies=['不清楚，没细问']),
        information_check(decision='revise', reason='先检索小胖的近期聊天'),
        dict(tool_call=dict(name='search_chat_history', arguments=dict(query='小胖', top_k=3))),
        dict(analysis='相关聊天说去多伦多，回答地点但保留计划的不确定性。', replies=['说是去多伦多']),
        information_check(decision='accept', reason='')], auto_accept=False)
    assert result['replies'] == ['说是去多伦多']
    assert background.calls[0]['name'] == 'search_chat_history'
    assert '多伦多' in background.generation_messages[-1]['content']
    assert 'analysis 与 replies JSON' in background.generation_messages[-1]['content']


def test_information_review_allows_a_new_personal_question(lookup):
    background, base, web = lookup
    result, client = run_lookup(background, [dict(replies=['明天几点出发'])])
    assert result['replies'] == ['明天几点出发']
    assert background.calls == []


@pytest.mark.parametrize('information,replies', [
    ('对方还未表达对这个安排的偏好，询问本人看法即可。', ['你更喜欢哪个']),
    ('对方说晚安，已经收尾，无需查其他事实。', ['晚安～'])])
def test_preparation_can_finish_without_lookup_for_subjective_unknown_or_closing(lookup, information, replies):
    background, base, web = lookup
    result, client = run_lookup(background, [dict(replies=replies)],
        preparation=[dict(information=information)])
    assert result == dict(replies=replies)
    assert background.calls == []
    base.search.assert_not_called()
    web.search.assert_not_called()


def test_preparation_wiki_result_reaches_generation_and_information_review(lookup):
    background, base, web = lookup
    base.search.return_value = dict(text='某人的旧称呼；不代表当前安排')
    result, client = run_lookup(background, [dict(replies=['行'])], preparation=[
        dict(tool_call=dict(name='search_wiki', arguments=dict(query='某人', top_k=1))),
        dict(information='查到旧称呼，当前安排未知。')])
    base.search.assert_called_once()
    assert 'identity and wiki instructions' in json.loads(client.chat.call_args_list[0].args[0][-1]['content'])['background_material']
    assert '某人的旧称呼；不代表当前安排' in background.generation_messages[-1]['content']
    assert json.loads(client.chat.call_args.args[0][-1]['content'])['tool_results'][0]['result'] == base.search.return_value
    assert result == dict(replies=['行'])


def test_preparation_and_generation_share_tool_budget(lookup):
    background, base, web = lookup
    background.policy['max_calls'] = 2
    result, client = run_lookup(background, [
        dict(tool_call=dict(name='web_search', arguments=dict(query='public topic'))), dict(replies=['行'])],
        preparation=[dict(tool_call=dict(name='search_chat_history', arguments=dict(query='小胖', top_k=1))),
            dict(information='已查到地点，仍有一个额度。')])
    assert len(background.calls) == 2
    assert [call['name'] for call in background.calls] == ['search_chat_history', 'web_search']
    assert json.loads(client.chat.call_args.args[0][-1]['content'])['remaining_calls'] == 0
    assert result == dict(replies=['行'])


def test_preparation_cannot_exceed_budget_or_use_disabled_web(lookup):
    background, base, web = lookup
    background.policy.update(max_calls=1, web_enabled=False)
    client = Mock()
    calls = [dict(tool_call=dict(name='web_search', arguments=dict(query='public topic'))),
        dict(tool_call=dict(name='search_chat_history', arguments=dict(query='小胖', top_k=1))),
        dict(tool_call=dict(name='search_wiki', arguments=dict(query='小胖', top_k=1)))]
    client.chat.side_effect = [json.dumps(call) for call in [*calls, calls[-1]]]
    with pytest.raises(RuntimeError, match='信息准备连续两次无效'):
        background.prepare_information(dict(context=[dict(timestamp=1000, text='他去哪了')]), client, lambda: None)
    assert len(background.calls) == 1
    payloads = [json.loads(turn['content']) for turn in client.chat.call_args.args[0]
                if turn['role'] == 'user' and turn['content'].startswith('{')]
    assert payloads[-1]['available_tools'] == []
    base.search.assert_not_called()
    web.search.assert_not_called()


def test_preparation_recovers_format_without_exposing_internal_material(lookup):
    background, base, web = lookup
    client = Mock()
    client.chat.side_effect = ['<information>未知</information>', json.dumps(dict(information='真正未知'))]
    assert background.prepare_information(dict(context=[]), client, lambda: None) == '真正未知'
    assert '不要写 replies' in client.chat.call_args.args[0][-1]['content']
    assert background.generation_messages == []


@pytest.mark.parametrize('information', ['', ' ', None, 'x' * 1801])
def test_preparation_invalid_twice_stops_before_generation(lookup, information):
    background, base, web = lookup
    client = Mock()
    client.chat.return_value = json.dumps(dict(information=information))
    with pytest.raises(RuntimeError, match='信息准备连续两次无效'):
        background.generate(dict(context=[]), [], client, False, lambda: None)
    assert client.chat.call_count == 2
    assert background.generation_messages == []


def test_preparation_cancellation_after_response_prevents_tool_execution(lookup):
    background, base, web = lookup
    client = Mock()
    client.chat.return_value = json.dumps(dict(tool_call=dict(name='search_wiki', arguments=dict(query='小胖', top_k=1))))
    check = Mock(side_effect=[None, RuntimeError('cancelled')])
    with pytest.raises(RuntimeError, match='cancelled'):
        background.prepare_information(dict(context=[]), client, check)
    base.search.assert_not_called()
    assert background.calls == []


def test_information_review_still_rejecting_after_correction_fails_closed(lookup):
    background, base, web = lookup
    with pytest.raises(RuntimeError, match='纠正后仍未通过'):
        run_lookup(background, [dict(replies=['去哪了']), information_check(decision='revise', reason='本人刚问过'),
            dict(analysis='仍要确认地点。', replies=['到底去哪了']),
            information_check(decision='revise', reason='仍重复')], auto_accept=False)
    assert len(background.information_reviews) == 2
    assert background.calls == []


def test_required_correction_cannot_be_bypassed_with_empty_replies(lookup):
    background, base, web = lookup
    with pytest.raises(RuntimeError, match='必要纠正不能以空回复绕过'):
        run_lookup(background, [dict(replies=['去哪了']),
            information_check('revise', '原话已给地点，须承接仍待回答的问题'),
            dict(replies=[])], auto_accept=False)
    assert len(background.information_reviews) == 1
    assert background.calls == []


@pytest.mark.parametrize('analysis', [None, '', ' ', 'x' * 1801])
def test_correction_requires_bounded_context_reading(lookup, analysis):
    background, base, web = lookup
    invalid = dict(analysis=analysis, replies=['行'])
    with pytest.raises(RuntimeError, match='线上查询回复连续两次无效'):
        run_lookup(background, [dict(replies=['去哪了']), information_check('revise', '本人刚问过'),
            invalid, invalid], auto_accept=False)
    assert len(background.information_reviews) == 1


@pytest.mark.parametrize('analysis', [None, '', ' ', 'x' * 1801])
def test_initial_draft_requires_bounded_context_reading(lookup, analysis):
    background, base, web = lookup
    invalid = dict(analysis=analysis, replies=['行'])
    with pytest.raises(RuntimeError, match='线上查询回复连续两次无效'):
        run_lookup(background, [invalid, invalid], auto_accept=False)
    assert background.information_reviews == []
    base.parse.assert_not_called()


def test_correction_retries_missing_analysis_in_matching_format(lookup):
    background, base, web = lookup
    result, client = run_lookup(background, [dict(replies=['每天100？']),
        information_check('revise', '上文已给金额'), '{"replies":["这额度也太少了"]}',
        dict(analysis='金额已知，回应额度小的感受。', replies=['这额度也太少了']),
        information_check('accept')], auto_accept=False)
    assert result == dict(replies=['这额度也太少了'])
    assert 'analysis 必须非空' in background.generation_messages[-1]['content']


def test_invalid_information_review_fails_closed(lookup):
    background, base, web = lookup
    with pytest.raises(RuntimeError, match='已有信息核对连续两次无效'):
        run_lookup(background, [dict(replies=['行']), information_check(decision='accept', reason='不应有理由'),
            information_check(decision='allow', reason='')], auto_accept=False)


@pytest.mark.parametrize('analysis', [None, '', ' ', 'x' * 1801])
def test_information_review_requires_bounded_context_reading(lookup, analysis):
    background, base, web = lookup
    invalid = dict(analysis=analysis, decision='accept', reason='')
    with pytest.raises(RuntimeError, match='已有信息核对连续两次无效'):
        run_lookup(background, [dict(replies=['行']), invalid, invalid], auto_accept=False)


@pytest.mark.parametrize('change', ['missing_reply', 'different_reply', 'invented_quote', 'wrong_source'])
def test_information_review_requires_every_reply_and_real_sources(lookup, change):
    background, base, web = lookup
    response = information_response(['行', '我知道了'], information_check('accept'))
    if change == 'missing_reply':
        response['checks'].pop()
    elif change == 'different_reply':
        response['checks'][1]['reply'] = '另一个输入的草稿'
    elif change == 'invented_quote':
        response['checks'][1]['evidence'][0]['quote'] = '输入中没有这句话'
    else:
        response['checks'][1]['evidence'][0]['source'] = 'previous_checks:0'
    with pytest.raises(RuntimeError, match='已有信息核对连续两次无效'):
        run_lookup(background, [dict(replies=['行', '我知道了']), response, response], auto_accept=False)


def test_information_review_validates_tool_quote_and_aggregates_each_reply(lookup):
    background, base, web = lookup
    response = information_response(['多伦多', '已经搬过去了'], information_check('accept'))
    for row in response['checks']:
        row['evidence'] = [dict(source='tool:0', quote='多伦多，有好坑我可以不去')]
    response['checks'][1].update(decision='revise', reason='计划不证明已经搬家')
    background.calls = [dict(name='search_chat_history', arguments=dict(query='小胖'),
                             result=dict(matches=[dict(text='多伦多，有好坑我可以不去')]))]
    client = Mock()
    client.chat.return_value = json.dumps(response)
    result = background.review_information(dict(context=[dict(text='他去哪了')]),
        ['多伦多', '已经搬过去了'], client, lambda: None, 2)
    assert result['decision'] == 'revise'
    assert result['reason'] == '计划不证明已经搬家'
    assert result['checks'] == response['checks']


@pytest.mark.parametrize('web_enabled,remaining,expected', [
    (False, 2, ['search_chat_history', 'search_wiki']),
    (True, 2, ['search_chat_history', 'search_wiki', 'web_search', 'browse_url']),
    (True, 0, [])])
def test_information_review_receives_actual_tool_availability(lookup, web_enabled, remaining, expected):
    background, base, web = lookup
    background.policy['web_enabled'] = web_enabled
    client = Mock()
    client.chat.return_value = json.dumps(information_response(['行'], information_check('accept')))
    background.review_information(dict(context=[dict(text='他去哪了')]), ['行'], client, lambda: None, remaining)
    assert json.loads(client.chat.call_args.args[0][-1]['content'])['available_tools'] == expected


def test_xml_tool_output_retried_as_json_without_execution(lookup):
    background, base, web = lookup
    raw = '<tool_call>{"name":"web_search","arguments":{"query":"public topic"}}</tool_call>'
    result, client = run_lookup(background, [raw, dict(replies=['行'])])
    assert result['replies'] == ['行']
    assert background.generation_messages[-2]['content'] == raw
    assert '严格 JSON' in background.generation_messages[-1]['content']
    assert background.calls == []
    web.search.assert_not_called()


def test_format_recovery_preserves_pending_lookup(lookup):
    background, base, web = lookup
    raw = '<tool_call>{"name":"search_chat_history","arguments":{"query":"小胖","top_k":3}}</tool_call>'
    result, client = run_lookup(background, [raw,
        dict(tool_call=dict(name='search_chat_history', arguments=dict(query='小胖', top_k=3))),
        dict(replies=['多伦多'])])
    recovery = next(turn['content'] for turn in background.generation_messages
                    if turn['role'] == 'user' and turn['content'].startswith('格式无效。'))
    assert '工具调用只含 tool_call，不含 analysis 或 replies' in recovery
    assert background.calls[0]['name'] == 'search_chat_history'
    assert '多伦多，有好坑我可以不去' in background.generation_messages[-1]['content']
    assert result == dict(replies=['多伦多'])


def test_message_resets_lookup_and_review_metadata(lookup):
    background, base, web = lookup
    run_lookup(background, [dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query='小胖', top_k=3))), dict(replies=['多伦多'])])
    assert background.calls and background.information_reviews and background.generation_messages
    background.message({}, None)
    assert background.calls == background.information_reviews == background.generation_messages == []


@pytest.mark.parametrize('with_source', [False, True])
def test_next_turn_uses_original_lookup_in_preparation_generation_and_review(lookup, history, with_source):
    background, base, web = lookup
    if with_source:
        path, add = history
        old_reply = add('old bot reply', 890, is_self=1)
        index = Mock()

        def annotate(source, messages):
            assert source == 'raw-fat'
            next(message for message in messages if message['message_id'] == old_reply)['reply_source'] = 'confirmed_bot'

        index.annotate.side_effect = annotate
        background = OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3), web=web,
            sent_reply_index=index, source_chat_ids={'private-fat': 'raw-fat'})
        background.is_online = lambda case: True
    run_lookup(background, [dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query='小胖', top_k=3))), dict(replies=['说去多伦多'])])
    original = json.loads(json.dumps(background.calls[0]))
    if with_source:
        assert original['result']['matches'][0]['messages'][0]['reply_source'] == 'confirmed_bot'
    case = dict(source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了'),
        dict(timestamp=1010, text='那是已经搬过去了吗')])
    response = information_response(['有好坑可以不去，不能当成已搬家'], information_check('accept'))
    response['checks'][0]['evidence'] = [dict(source='tool:0', quote='多伦多，有好坑我可以不去')]
    result, client = run_lookup(background, [dict(replies=['有好坑可以不去，不能当成已搬家']), response],
        case=case, auto_accept=False)
    assert result['replies'] == ['有好坑可以不去，不能当成已搬家']
    assert background.calls == []
    assert background.recalled_calls == [original]
    for index in [0, 1, 2]:
        payload = json.loads(client.chat.call_args_list[index].args[0][-1]['content'])
        call = payload['tool_results'][0]
        assert call['result'] == original['result']
        assert call['input_cutoff'] == 1000
        assert call['retrieved_at'] == original['retrieved_at']
        assert payload['remaining_calls'] == 3
    assert '说去多伦多' not in client.chat.call_args_list[0].args[0][-1]['content']


@pytest.mark.parametrize('change', ['other_chat', 'lost_anchor', 'earlier', 'expired', 'same_input', 'other_sender'])
def test_lookup_recall_requires_same_continuing_context_and_recent_time(lookup, change):
    background, base, web = lookup
    run_lookup(background, [dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query='小胖', top_k=3))), dict(replies=[])])
    anchor = dict(timestamp=1000, text='他去哪了')
    case = dict(source_chat_id='group', context=[anchor, dict(timestamp=1010, text='然后呢')])
    if change == 'other_chat':
        case['source_chat_id'] = 'other'
    elif change == 'lost_anchor':
        case['context'] = case['context'][1:]
    elif change == 'earlier':
        case['context'][-1]['timestamp'] = 999
    elif change == 'expired':
        case['context'][-1]['timestamp'] = 1000 + 86401
    elif change == 'same_input':
        case['context'] = [anchor]
    else:
        anchor['sender'] = 'another person'
    background.message(case, None)
    assert background.recalled_calls == []


@pytest.mark.parametrize('result', [dict(error='failed'), dict(matches=[]), dict(results=[])])
def test_failed_or_empty_results_are_not_recalled(lookup, result):
    background, base, web = lookup
    background.history.search = Mock(return_value=result)
    run_lookup(background, [dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query='小胖', top_k=3))), dict(replies=[])])
    background.message(dict(source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了'),
        dict(timestamp=1010, text='然后呢')]), None)
    assert background.recalled_calls == []


def test_recalled_results_survive_an_intervening_chat_and_turn_without_lookup(lookup):
    background, base, web = lookup
    run_lookup(background, [dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query='小胖', top_k=3))), dict(replies=[])])
    original = background.calls[0]
    background.message(dict(source_chat_id='other', context=[dict(timestamp=1005, text='他去哪了')]), None)
    second = dict(source_chat_id='group', context=[dict(timestamp=1000, text='他去哪了'),
        dict(timestamp=1010, text='然后呢')])
    run_lookup(background, [dict(replies=[])], case=second)
    background.message(dict(source_chat_id='group', context=[*second['context'],
        dict(timestamp=1020, text='听说他改主意不去了')]), None)
    assert background.recalled_calls == [original]
    assert background.calls == []
    assert background.recalled_calls[0]['result']['cutoff'] == 1000


def test_recall_limits_results_and_expires_from_original_lookup_time(lookup):
    background, base, web = lookup
    base.search.return_value = dict(results=[dict(text='条件成立才去')])
    context = [dict(timestamp=1000, text='他去哪了')]
    background.message(dict(source_chat_id='group', context=context), None)
    for index in range(6):
        background.lookup(dict(context=context), dict(name='search_wiki', arguments=dict(query=str(index), top_k=1)))
    context.append(dict(timestamp=2000, text='然后呢'))
    background.message(dict(source_chat_id='group', context=context), None)
    assert [row['arguments']['query'] for row in background.recalled_calls] == ['2', '3', '4', '5']
    context.append(dict(timestamp=87401, text='又一天了'))
    background.message(dict(source_chat_id='group', context=context), None)
    assert background.recalled_calls == []


def test_recall_evicts_old_chats_and_never_uses_same_name_as_identity(lookup):
    background, base, web = lookup
    run_lookup(background, [dict(tool_call=dict(name='search_chat_history',
        arguments=dict(query='小胖', top_k=3))), dict(replies=[])])
    for index in range(32):
        background.message(dict(source_chat_id=f'chat-{index}', chat_name='群',
            context=[dict(timestamp=1001, text='他去哪了')]), None)
    background.message(dict(source_chat_id='group', chat_name='群', context=[
        dict(timestamp=1000, text='他去哪了'), dict(timestamp=1010, text='然后呢')]), None)
    assert background.recalled_calls == []
    assert len(background._recent) == 32


def test_history_days_zero_unlimited_and_compatible_with_explicit_scope(history, lookup):
    path, add = history
    _, base, web = lookup
    now = 100 * 86400
    add('联合检索词 old-room1', now - 40 * 86400, room=1)
    add('联合检索词 old-room2', now - 40 * 86400, room=2)
    add('联合检索词 self-room2', now - 2 * 86400, room=2, is_self=1)
    add('联合检索词 recent-room1', now - 100, room=1)
    add('联合检索词 after-cutoff', now + 10, room=1)
    add('联合检索词 zero-time', 0, room=1)

    unlimited = ChatHistorySearch(path, history_days=0).search('联合检索词', cutoff=now, top_k=5)
    assert unlimited['history_days'] == 0 and 'error' not in unlimited
    stamps = [m['timestamp'] for match in unlimited['matches'] for m in match['messages']]
    texts = [m['text'] for match in unlimited['matches'] for m in match['messages']]
    assert stamps and all(1 <= ts < now for ts in stamps)
    assert '联合检索词 after-cutoff' not in texts and '联合检索词 zero-time' not in texts
    assert '联合检索词 self-room2' in texts and '联合检索词 recent-room1' in texts
    assert any('old-room2' in x for x in texts)

    legacy = ChatHistorySearch(path, history_days=7).search('联合检索词', cutoff=now, top_k=5)
    legacy_texts = [m['text'] for match in legacy['matches'] for m in match['messages']]
    assert '联合检索词 recent-room1' in legacy_texts
    assert not any('old-room1' in x or 'old-room2' in x for x in legacy_texts)

    bg = OnlineLookupBackground(base, path, dict(history_days=0, max_calls=3), web=web)
    bg.is_online = lambda case: True
    msg = bg.message(dict(chat_type='group', source_chat_id='group',
                         context=[dict(timestamp=now, text='在吗')]), None)
    assert '聊天检索范围为全部已入库历史。' in msg['content']
    bg7 = OnlineLookupBackground(base, path, dict(history_days=7, max_calls=3), web=web)
    bg7.is_online = lambda case: True
    msg7 = bg7.message(dict(chat_type='group', source_chat_id='group',
                            context=[dict(timestamp=now, text='在吗')]), None)
    assert '聊天检索范围为此前 7 天。' in msg7['content']
    for bad in (-1, 31):
        with pytest.raises(ValueError):
            OnlineLookupBackground(base, path, dict(history_days=bad, max_calls=3), web=web)
