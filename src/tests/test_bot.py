#!/usr/bin/env python3
"""L5 Bot Orchestrator 单元测试"""

import json
import os
import sqlite3
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.action.login_recovery import LoginRecoveryResult, LoginRecoveryStatus
from src.action.message_sender import TARGET_MISMATCH
from src.badcase.case_db import CaseDB
from src.benchmarks.production_replay_archive import (
    DecisionPointCutoff,
    ProductionReplayArchive,
    ReplaySender,
    ReplaySideEffectSink,
)
from src.bot.wechat_bot import WeChatBot
from src.capture.window_capture import WeChatNotReadyError
from src.layout.profile import PROFILE_WECHAT_MAC_1760X1280
from src.models.base import ActionResult, ChatMessage, PerceptionResult, SenderType
from src.reply.digital_human import DigitalHumanError, DigitalHumanReplyGenerator
from src.reply.sent_ledger import load_sent_replies
from src.session.global_store import ChatState, GlobalStore


class TestWeChatBot:
    @pytest.fixture(autouse=True)
    def digital_human_client(self, monkeypatch):
        monkeypatch.setattr('src.bot.wechat_bot.load_digital_human_config',
                            lambda: dict(repository=Path('/example/dh'), instance='test', timeout=10))
        factory = Mock()
        factory.return_value.review.return_value = dict(decision='allow', issues=[])
        monkeypatch.setattr('src.reply.digital_human.DigitalHumanDraftClient', factory)
        return factory

    @pytest.fixture
    def bot(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("WECHAT_GROUP_REPLY_ENABLED", raising=False)
        monkeypatch.setattr("scripts.sync_knowledge.sync", lambda: False)
        monkeypatch.setattr("src.bot.wechat_bot.GlobalStore", Mock)
        monkeypatch.setattr("src.bot.wechat_bot.MemoryEngine", Mock)
        db = Mock()
        db._get_conn.return_value = Mock()
        monkeypatch.setattr("src.badcase.case_db.get_db", lambda: db)
        bot = WeChatBot(PROFILE_WECHAT_MAC_1760X1280, llm_client=Mock(), perception=Mock())
        bot.global_store.chats = {}
        bot.memory_engine.get_user_memory.return_value = ""
        bot.debug_logger = Mock(current=None)
        return bot

    def test_tick_no_new_messages(self, bot, tmp_path):
        """没有新消息时不发送回复"""
        mock_result = PerceptionResult(
            chat_name="测试群",
            messages=[ChatMessage(text="旧消息", sender="A", sender_type=SenderType.OTHER, chat_name="测试群")],
            chat_list_items=[],
            screenshot_path=str(tmp_path / "1.png")
        )
        bot.perception = Mock()
        bot.perception.perceive.return_value = mock_result
        bot.policy = Mock()
        bot.policy.should_reply.return_value = False

        # mock global_store 返回空未回复列表
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (Mock(), [])

        bot.tick()

        bot.perception.perceive.assert_called_once()
        bot.global_store.merge_tick.assert_called_once()
        bot.global_store.mark_replied.assert_not_called()

    def test_generator_uses_digital_human_even_with_injected_llm(self, bot, digital_human_client):
        assert isinstance(bot.generator, DigitalHumanReplyGenerator)
        assert bot.memory_engine is not None
        assert bot.generator._client is digital_human_client.return_value
        digital_human_client.assert_called_once()

    def test_default_bot_uses_digital_human(self, bot):
        default_bot = WeChatBot(PROFILE_WECHAT_MAC_1760X1280, perception=Mock())
        assert isinstance(default_bot.generator, DigitalHumanReplyGenerator)
        assert default_bot.memory_engine is None

    @pytest.mark.parametrize('direct,flag,enabled', [(True, None, False), (True, '0', False),
                                                   (False, '1', False), (True, '1', True)])
    def test_parallel_review_switch(self, bot, monkeypatch, digital_human_client, direct, flag, enabled):
        if flag is None:
            monkeypatch.delenv('WECHAT_PARALLEL_REVIEW', raising=False)
        else:
            monkeypatch.setenv('WECHAT_PARALLEL_REVIEW', flag)
        monkeypatch.setattr('src.bot.wechat_bot.load_digital_human_config',
                            lambda: dict(repository=Path('/example/dh'), instance='test', direct_context=direct))
        WeChatBot(PROFILE_WECHAT_MAC_1760X1280, llm_client=Mock(), perception=Mock())
        assert digital_human_client.call_args.kwargs['parallel_review'] is enabled

    @pytest.mark.parametrize('is_group', [False, True])
    @pytest.mark.parametrize('with_text', [False, True])
    @pytest.mark.parametrize('outcome', ['silence', 'block', 'allow'])
    def test_tick_passes_images_to_model_and_respects_decision(self, bot, tmp_path, is_group, with_text, outcome):
        bot.group_reply_enabled = True
        image = ChatMessage('', 'friend', SenderType.OTHER, 'example', observed_at=150,
                            message_type='image', image_description=(
                                '一只猫' if outcome == 'allow' else '灰色的加载失败图标（圆圈内有旋转箭头）'))
        messages = [image]
        if with_text:
            messages.append(ChatMessage('晚点聊', 'friend', SenderType.OTHER, 'example', observed_at=151))
        bot.global_store = GlobalStore(state_file=str(tmp_path / 'global_state.json'))
        bot.perception.perceive.return_value = PerceptionResult('example', messages, [], '', is_group=is_group)
        bot._try_switch_to_unread_chat = Mock(return_value='')
        bot.sender = Mock(silent_mode=False)
        reply = '图挂了' if outcome == 'block' else ('一会儿说' if with_text else '哈哈')
        bot.sender.send.return_value = ActionResult(success=True, sent_text=reply)
        client = Mock()
        client.draft.return_value = dict(replies=[] if outcome == 'silence' else [reply],
                                        binding=dict(instance='test', generator='g-test', data='d-test'))
        client.review.return_value = dict(decision='block' if outcome == 'block' else 'allow',
            issues=[dict(category='hallucination', quote=reply, reply_index=0,
                         reason='仅凭可能有误的图片识别不能确认加载失败')] if outcome == 'block' else [])
        bot.generator._client = client

        bot.tick()
        bot.tick()

        assert bot.global_store.get_unreplied('example') == []
        client.draft.assert_called_once()
        online_input = client.draft.call_args.args[0]
        assert image.image_description in online_input['context'][0]['text']
        assert '机器推测，可能有误' in online_input['context'][0]['text']
        if with_text:
            assert online_input['context'][-1]['text'] == '晚点聊'
        if outcome == 'silence':
            client.review.assert_not_called()
        else:
            client.review.assert_called_once_with([reply], online_input, list(range(len(messages))))
        if outcome == 'allow':
            bot.sender.send.assert_called_once_with(reply, chat_name='example')
        else:
            bot.sender.send.assert_not_called()

    @pytest.mark.parametrize('role,kind', [(SenderType.OTHER, 'system'), (SenderType.SYSTEM, 'text')])
    def test_system_notice_stays_in_history_without_blocking_next_reply(self, bot, tmp_path, role, kind):
        bot.group_reply_enabled = True
        bot.global_store = GlobalStore(state_file=tmp_path / 'state.json')
        bot._try_switch_to_unread_chat = Mock(return_value='')
        bot.sender = Mock(silent_mode=False)
        client = bot.generator._client
        client.draft.return_value = dict(replies=['收到'], binding=dict(instance='test', generator='g', data='d'))
        client.review.return_value = dict(decision='block', issues=[
            dict(category='repetition', reply_index=0, quote='收到', reason='重复')])
        prior = ChatMessage('出发了', 'me', SenderType.SELF, 'example', observed_at=100)
        notice = ChatMessage('系统通知', 'notice', role, 'example', message_type=kind, observed_at=101)
        target = ChatMessage('到了', 'friend', SenderType.OTHER, 'example', observed_at=102)
        frame = PerceptionResult('example', [prior, notice], [], '', is_group=True)
        bot.perception.perceive.return_value = frame

        bot.tick()
        client.draft.assert_not_called()
        assert bot.global_store.get_unreplied('example') == []
        bot._try_switch_to_unread_chat.assert_called_once()
        frame.messages = [prior, notice, target]
        bot.tick()
        bot.tick()

        client.draft.assert_called_once()
        request = client.draft.call_args.args[0]
        assert [m['text'] for m in request['context']] == ['出发了', '到了']
        client.review.assert_called_once_with(['收到'], request, [1])
        bot.sender.send.assert_not_called()
        assert [m.text for m in bot.global_store.chats['example'].messages] == ['出发了', '系统通知', '到了']

    @pytest.mark.parametrize('score,silent,listed', [
        (0.02, True, False), (0.8, True, False), (1.0, True, True), (0.9, False, False),
    ])
    def test_draft_only_group_keeps_review_without_sending(self, bot, monkeypatch, tmp_path, score, silent, listed):
        monkeypatch.setenv('WECHAT_SILENT_MODE', str(int(silent)))
        monkeypatch.setenv('WECHAT_GROUP_REPLY_ENABLED', '1')
        monkeypatch.setenv('WECHAT_DRAFT_ONLY_GROUPS', '预览群')
        monkeypatch.setenv('SILENT_WHITELIST', '正常群,预览群' if listed else '正常群')
        cases = CaseDB(tmp_path / 'cases.db')
        monkeypatch.setattr('src.badcase.case_db.get_db', lambda: cases)
        bot = WeChatBot(PROFILE_WECHAT_MAC_1760X1280, perception=Mock())
        bot.global_store = GlobalStore(state_file=tmp_path / 'global_state.json')
        bot.debug_logger = Mock(current=None)
        bot.sender.send = Mock(return_value=ActionResult(success=True, sent_text='收到'))
        bot._try_switch_to_unread_chat = Mock(return_value='')
        client = bot.generator._client
        outcome = dict(decision='allow' if score >= 0.1 else 'block', stage='pointwise', score=score)
        client.draft.return_value = dict(replies=['收到'] if score >= 0.1 else [], pipeline=outcome,
            binding=dict(instance='test', generator='g-test', data='d-test', live_review=dict(threshold=0.1)))
        client.review.return_value = dict(outcome, issues=[])

        def tick(name, group=True):
            msg = ChatMessage('在吗', 'A', SenderType.OTHER, name, observed_at=time.time())
            title = name + '（69）' if group else name
            bot.perception.perceive.return_value = PerceptionResult(title, [msg], [], '', is_group=group)
            bot.tick()

        tick('预览群')
        bot.tick()
        client.draft.assert_called_once()
        bot.sender.send.assert_not_called()
        assert not bot.global_store.get_unreplied('预览群')
        with sqlite3.connect(os.environ['WECHAT_REPLY_TRACE_DB']) as db:
            rows = db.execute('select kind, result_json from reply_steps').fetchall()
        assert [kind for kind, _ in rows] == ['reply']
        result = json.loads(rows[0][1])
        assert result['send_policy'] == dict(draft_only=True, threshold=1.0, score=score, below_threshold=score < 1)
        assert json.loads(result['raw_response'])['pipeline'] == outcome
        with cases._get_conn() as db:
            rows = db.execute('select should_reply, replies_sent_json, send_success from tick_log')
            assert list(map(tuple, rows)) == [(0, '[]', None)]
        if silent and not listed:
            tick('预览群2')
            tick('预览群', group=False)
            client.draft.assert_called_once()
            tick('正常群')
            assert client.draft.call_count == 2
            assert bot.sender.send.call_count == int(score >= 0.1)

    def test_live_lists_change_between_ticks_and_during_draft(self, bot, monkeypatch, tmp_path):
        import bot_bundle

        monkeypatch.delenv("SILENT_WHITELIST", raising=False)
        monkeypatch.delenv("WECHAT_DRAFT_ONLY_GROUPS", raising=False)
        path = tmp_path / ".env"
        bot.live_lists = bot_bundle.live_lists(tmp_path, tmp_path)
        bot.group_reply_enabled = True
        bot.global_store = GlobalStore(state_file=tmp_path / "global_state.json")
        bot.sender.silent_mode = True
        bot.sender.send = Mock(return_value=ActionResult(success=True, sent_text="ok"))
        bot._try_switch_to_unread_chat = Mock(return_value="")
        client = bot.generator._client

        def draft(*args, **kwargs):
            if during_draft is not None:
                path.write_text(during_draft)
            return dict(replies=["ok"], binding=dict(instance="test", generator="g-test", data="d-test"))

        client.draft.side_effect = draft

        def tick(n, config):
            path.write_text(config)
            msg = ChatMessage(str(n), "A", SenderType.OTHER, "example", observed_at=time.time())
            bot.perception.perceive.return_value = PerceptionResult("example (4)", [msg], [], "", is_group=True)
            bot.tick()
            return client.draft.call_count, bot.sender.send.call_count

        allow = "SILENT_WHITELIST=example\n"
        preview = "WECHAT_DRAFT_ONLY_GROUPS=example\n"
        during_draft = None
        assert tick(1, "") == (0, 0)
        assert tick(2, allow) == (1, 1)
        assert tick(3, allow + preview) == (2, 1)
        assert tick(4, preview) == (3, 1)
        assert tick(5, "") == (3, 1)
        during_draft = preview
        assert tick(6, allow) == (4, 1)
        during_draft = ""
        assert tick(7, allow) == (5, 1)
        during_draft = allow
        assert tick(8, preview) == (6, 1)
        assert tick(9, allow) == (7, 2)
        assert not bot.global_store.get_unreplied("example")
        with sqlite3.connect(os.environ["WECHAT_REPLY_TRACE_DB"]) as db:
            rows = db.execute("select kind, result_json from reply_steps order by rowid").fetchall()
        policies = [json.loads(r).get("send_policy", {}) for kind, r in rows if kind == "reply"]
        assert [p.get("draft_only", False) for p in policies] == [False, True, True, True, False, True, False]
        assert policies[4] == {"revoked": True}
        assert sum(kind == "send" for kind, _ in rows) == 2

    @pytest.mark.parametrize('setting,is_group,should_generate', [
        (None, True, False), ('0', True, False), ('1', True, True), ('0', False, True),
    ])
    def test_group_reply_switch(self, bot, monkeypatch, setting, is_group, should_generate):
        if setting is not None:
            monkeypatch.setenv('WECHAT_GROUP_REPLY_ENABLED', setting)
        bot = WeChatBot(PROFILE_WECHAT_MAC_1760X1280, perception=Mock())
        target = ChatMessage('在吗', 'A', SenderType.OTHER, 'example', is_at_me=True)
        state = ChatState('source-test', 'example', is_group, [target])
        bot.perception.perceive.return_value = PerceptionResult('example', [target], [], '', is_group=is_group)
        bot.global_store.merge_tick.return_value = (state, [target])
        bot.global_store.chats = {'example': state}
        bot.policy.should_reply = Mock(return_value=True)
        bot.generator = Mock()
        bot.generator.generate.return_value = ['回复']
        bot.sender = Mock(silent_mode=False)
        bot.sender.send.return_value = ActionResult(success=True, sent_text='回复')
        bot.on_message = Mock()
        bot.debug_logger = Mock(current=None)
        bot._try_switch_to_unread_chat = Mock(return_value='')

        bot.tick()

        bot.global_store.merge_tick.assert_called_once_with('example', [target], is_group=is_group)
        if should_generate:
            bot.generator.generate.assert_called_once_with([target], [target], is_group=is_group,
                                                          tick_id=bot._tick_id)
            bot.sender.send.assert_called_once_with('回复', chat_name='example')
        else:
            bot.generator.generate.assert_not_called()
            bot.sender.send.assert_not_called()
            bot.policy.should_reply.assert_not_called()
            bot.on_message.assert_not_called()
            bot.global_store.mark_replied.assert_not_called()
            bot._try_switch_to_unread_chat.assert_called_once()

    @pytest.mark.parametrize('is_group', [False, True])
    @pytest.mark.parametrize('outcome', ['draft', 'silence', 'failure', 'missing_time', 'blocked',
                                         'review_failure', 'review_closed'])
    def test_tick_routes_through_digital_human(self, bot, is_group, outcome):
        bot.group_reply_enabled = True
        target = ChatMessage('在吗', 'A', SenderType.OTHER, 'example',
                             chatroom_id='source-test', create_time=None if outcome == 'missing_time' else 100)
        state = ChatState('source-test', 'example', is_group, [target])
        bot.perception.perceive.return_value = PerceptionResult('example', [target], [], '', is_group=is_group)
        bot.global_store.merge_tick.return_value = (state, [target])
        bot.global_store.chats = {'example': state}
        bot.policy.should_reply = Mock(return_value=True)
        bot.sender = Mock(silent_mode=False)
        bot.sender.send.return_value = ActionResult(success=True, sent_text='DH 回复')
        client = Mock(closed=outcome == 'review_closed')
        client.draft.return_value = dict(replies=[] if outcome == 'silence' else ['DH 回复'],
                                        binding=dict(instance='test', generator='g-test', data='d-test'))
        client.review.return_value = dict(decision='block' if outcome == 'blocked' else 'allow',
            issues=[dict(category='hallucination', reason='无事实依据', quote='DH 回复', reply_index=0)]
                   if outcome == 'blocked' else [])
        if outcome == 'failure':
            client.draft.side_effect = DigitalHumanError('DH unavailable')
        if outcome in ('review_failure', 'review_closed'):
            client.review.side_effect = TimeoutError('review unavailable')
        bot.generator._client = client

        bot.tick()

        if outcome == 'missing_time':
            client.draft.assert_not_called()
        else:
            assert client.draft.call_args.args[0]['chat_type'] == ('group' if is_group else 'private')
        if outcome == 'draft':
            bot.sender.send.assert_called_once_with('DH 回复', chat_name='example')
            bot.global_store.mark_replied.assert_called_once_with('example', target, 'DH 回复')
        else:
            bot.sender.send.assert_not_called()
            if outcome in ('silence', 'blocked'):
                bot.global_store.mark_replied.assert_called_once_with('example', target, '(未回复)')
            else:
                bot.global_store.mark_replied.assert_not_called()
                assert bot.generator.last_generation_failed is True
                if outcome == 'review_failure':
                    client.close.assert_not_called()
                else:
                    client.close.assert_called_once()
                if outcome in ('review_failure', 'review_closed'):
                    assert bot.generator.last_generation_trace[-1]['type'] == 'reply_review_error'
                    assert (bot.generator._client is None) == (outcome == 'review_closed')
        if outcome in ('silence', 'failure', 'missing_time'):
            client.review.assert_not_called()
        else:
            client.review.assert_called_once()

    @pytest.mark.parametrize('outcome', ['old_only', 'draft', 'failure'])
    def test_tick_advances_past_old_backlog_without_losing_history(self, bot, tmp_path, monkeypatch, outcome):
        cases = CaseDB(tmp_path / "cases.db")
        monkeypatch.setattr("src.badcase.case_db.get_db", lambda: cases)
        history = [ChatMessage(f'message {i}', 'A', SenderType.OTHER if i in (0, 199) else SenderType.SELF,
                               'example', observed_at=100 + i) for i in range(1000)]
        if outcome != 'old_only':
            history[-1].sender_type = SenderType.OTHER
        state = ChatState('_chats_example', 'example', False, history)
        bot.global_store = GlobalStore(state_file=str(tmp_path / 'global_state.json'))
        bot.global_store.chats['example'] = state
        bot.perception.perceive.return_value = PerceptionResult('example', history[-1:], [], '')
        bot.policy.should_reply = Mock(return_value=True)
        bot._try_switch_to_unread_chat = Mock(return_value='')
        bot.sender = Mock(silent_mode=False)
        bot.sender.send.return_value = ActionResult(success=True, sent_text='DH reply')
        client = Mock()
        client.draft.return_value = dict(replies=['DH reply'],
                                        binding=dict(instance='test', generator='g-test', data='d-test'))
        client.review.return_value = dict(decision='allow', issues=[])
        if outcome == 'failure':
            client.draft.side_effect = DigitalHumanError('DH unavailable')
        bot.generator._client = client

        bot.tick()
        with sqlite3.connect(cases.db_path) as db:
            row = db.execute(
                """SELECT messages_count, session_input_messages_json, session_output_unreplied_json,
                          user_prompt, raw_response, feedback_decision, llm_messages_json,
                          replies_sent_json, send_success FROM tick_log WHERE tick_id=?""", (bot._tick_id,),
            ).fetchone()
        assert row[0] == len(history)
        stored = json.loads(row[1])
        assert [m["text"] for m in stored] == [m.text for m in history[-50:]]
        assert all("source_elements" not in m for m in stored)
        assert [m["text"] for m in json.loads(row[2])] == [m.text for m in history if m.sender_type == SenderType.OTHER]
        assert row[3:5] == (bot.generator.last_user_prompt, bot.generator.last_raw_response)
        assert row[5:] == ("", "[]", "[]", None)
        if outcome == 'failure':
            assert len(bot.global_store.get_unreplied('example')) == 3
            assert bot.generator.last_generation_failed is True
            bot.sender.send.assert_not_called()
        else:
            bot.tick()
            assert bot.global_store.get_unreplied('example') == []
            assert bot.generator.last_generation_failed is False
            if outcome == 'old_only':
                client.draft.assert_not_called()
                bot.sender.send.assert_not_called()
            else:
                client.draft.assert_called_once()
                client.review.assert_called_once_with(['DH reply'], client.draft.call_args.args[0], [199])
                bot.sender.send.assert_called_once_with('DH reply', chat_name='example')
        assert state.messages == history
        assert len(state.messages) == 1000

    def test_tick_replies_to_new_message(self, bot, tmp_path):
        """有新消息且 policy 允许时发送回复"""
        msg = ChatMessage(text="在吗", sender="A", sender_type=SenderType.OTHER, chat_name="测试群")
        mock_result = PerceptionResult(
            chat_name="测试群",
            messages=[msg],
            chat_list_items=[],
            screenshot_path=str(tmp_path / "2.png")
        )
        bot.perception = Mock()
        bot.perception.perceive.return_value = mock_result

        bot.policy = Mock()
        bot.policy.should_reply.return_value = True

        bot.generator = Mock()
        bot.generator.generate.return_value = ["在的"]

        bot.sender = Mock()
        bot.sender.send.return_value = ActionResult(success=True, sent_text="在的")

        mock_state = Mock()
        mock_state.pending_self_messages = []
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (mock_state, [msg])
        bot.global_store.chats = {"测试群": mock_state}

        bot.tick()

        bot.generator.generate.assert_called_once()
        bot.sender.send.assert_called_once_with("在的", chat_name="测试群")
        bot.global_store.mark_replied.assert_called_once()

    def test_tick_perception_none(self, bot):
        """perceive 返回 None 时直接跳过"""
        bot.perception = Mock()
        bot.perception.perceive.return_value = None
        bot.logger = Mock()

        bot.tick()

        bot.perception.perceive.assert_called_once()
        warning = bot.logger.warning.call_args.args[0]
        assert "实际启动 Bot 的应用" in warning
        assert "屏幕录制权限" in warning
        assert "自动化开发环境" in warning

    def test_tick_recovers_when_perception_reports_not_ready(self, bot, tmp_path):
        result = PerceptionResult(
            chat_name="测试群",
            messages=[],
            chat_list_items=[],
            screenshot_path=str(tmp_path / "recovered.png"),
        )
        bot.perception = Mock()
        bot.perception.perceive.side_effect = [WeChatNotReadyError("需要登录"), result]
        bot._login_handler = Mock()
        bot._login_handler.handle.return_value = LoginRecoveryResult(
            LoginRecoveryStatus.SUCCESS, "已恢复"
        )
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (Mock(), [])

        bot.tick()

        assert bot.perception.perceive.call_count == 2
        bot._login_handler.handle.assert_called_once()

    def test_login_recovery_cooldown_skips_repeat_attempts(self, bot, tmp_path):
        """掉线时登录恢复必须有冷却，不能每个 tick 重复点击登录按钮。"""
        bot.perception = Mock()
        bot.perception.perceive.side_effect = WeChatNotReadyError("需要登录")
        bot._login_handler = Mock()
        bot._login_handler.handle.return_value = LoginRecoveryResult(
            LoginRecoveryStatus.NEEDS_PHONE_CONFIRM, "等待手机确认"
        )

        bot.tick()
        assert bot._login_handler.handle.call_count == 1

        bot.tick()  # 冷却期内不再尝试恢复
        assert bot._login_handler.handle.call_count == 1

    def test_login_recovery_once_per_tick_when_still_not_ready(self, bot, tmp_path):
        """恢复后仍不就绪时本 tick 必须结束，不能单 tick 内无限往复。"""
        bot.perception = Mock()
        bot.perception.perceive.side_effect = [
            WeChatNotReadyError("需要登录"),
            WeChatNotReadyError("仍然未就绪"),
        ]
        bot._login_handler = Mock()
        bot._login_handler.handle.return_value = LoginRecoveryResult(
            LoginRecoveryStatus.SUCCESS, "已恢复"
        )

        bot.tick()

        assert bot._login_handler.handle.call_count == 1
        assert bot.perception.perceive.call_count == 2

    def test_chat_switch_can_be_disabled(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("scripts.sync_knowledge.sync", lambda: False)
        monkeypatch.setattr("src.bot.wechat_bot.GlobalStore", Mock)
        monkeypatch.setattr("src.bot.wechat_bot.MemoryEngine", Mock)
        disabled_bot = WeChatBot(
            PROFILE_WECHAT_MAC_1760X1280,
            llm_client=Mock(),
            perception=Mock(),
            enable_chat_switch=False,
        )

        assert disabled_bot.enable_chat_switch is False
        assert disabled_bot._try_switch_to_unread_chat(Mock()) == ""

    def test_tick_policy_declines(self, bot, tmp_path):
        """policy 返回 False 时不生成回复"""
        msg = ChatMessage(text="在吗", sender="A", sender_type=SenderType.OTHER, chat_name="测试群")
        mock_result = PerceptionResult(
            chat_name="测试群",
            messages=[msg],
            chat_list_items=[],
            screenshot_path=str(tmp_path / "3.png")
        )
        bot.perception = Mock()
        bot.perception.perceive.return_value = mock_result

        bot.policy = Mock()
        bot.policy.should_reply.return_value = False

        bot.generator = Mock()
        bot.sender = Mock()

        mock_state = Mock()
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (mock_state, [msg])

        bot.tick()

        bot.generator.generate.assert_not_called()
        bot.sender.send.assert_not_called()

    def test_on_message_callback(self, bot, tmp_path):
        """on_message 回调被正确触发"""
        callback = Mock()
        bot.on_message = callback

        msg = ChatMessage(text="hi", sender="A", sender_type=SenderType.OTHER, chat_name="测试群")
        mock_result = PerceptionResult(
            chat_name="测试群",
            messages=[msg],
            chat_list_items=[],
            screenshot_path=str(tmp_path / "4.png")
        )
        bot.perception = Mock()
        bot.perception.perceive.return_value = mock_result

        bot.policy = Mock()
        bot.policy.should_reply.return_value = False
        mock_state = Mock()
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (mock_state, [msg])

        bot.tick()

        callback.assert_called_once_with(msg, mock_state)

    def test_send_to_chat(self, bot):
        """send_to_chat 主动发送接口"""
        bot.sender = Mock()
        bot.sender.send.return_value = ActionResult(success=True, sent_text="hello")

        result = bot.send_to_chat("测试群", "hello")

        assert result.success is True
        bot.sender.send.assert_called_once_with("hello", chat_name="测试群")

    def test_run_auto_keeps_fixed_interval(self, monkeypatch):
        """tick 耗时应从轮询间隔中扣除，避免周期持续漂移。"""
        bot = WeChatBot.__new__(WeChatBot)
        bot._tick_id = 1
        bot.logger = Mock()
        bot.tick = Mock(side_effect=lambda: setattr(bot, "running", False))
        monotonic = Mock(side_effect=[10.0, 12.0])
        sleep = Mock()
        monkeypatch.setattr("src.bot.wechat_bot.time.monotonic", monotonic)
        monkeypatch.setattr("src.bot.wechat_bot.time.sleep", sleep)

        bot.run_auto(interval=5.0)

        sleep.assert_called_once_with(3.0)

    def test_replay_tick_archives_then_stops_before_post_decision_side_effects(
        self, bot, tmp_path, monkeypatch
    ):
        bot.group_reply_enabled = True
        msg = ChatMessage("在吗", "A", SenderType.OTHER, "测试群")
        state = ChatState("group-1", "测试群", True, [msg])
        pending_before = list(state.pending_self_messages)
        bot.perception.perceive.return_value = PerceptionResult(
            chat_name="测试群",
            messages=[msg],
            chat_list_items=[],
            screenshot_path="",
            is_group=True,
        )
        bot.policy = Mock()
        bot.policy.should_reply.return_value = True
        bot.generator.generate = Mock(return_value=["在的"])
        original_sender = Mock()
        bot.sender = ReplaySender(
            ReplaySideEffectSink(tmp_path / "blocked.jsonl"),
            original_sender,
        )
        bot.global_store = Mock(max_messages=1000)
        bot.global_store.chats = {"测试群": state}
        bot.global_store.merge_tick.return_value = (state, [msg])
        bot.replay_archive = ProductionReplayArchive(
            tmp_path / "archive", bot.session_id, {"mode": "test"}
        )
        bot.debug_logger = Mock(current=SimpleNamespace(reply_generation_trace=[]))
        record, update = Mock(), Mock()
        monkeypatch.setattr("src.bot.reply_log.record_generation", record)
        monkeypatch.setattr("src.bot.reply_log.update_send_result", update)
        bot.memory_engine = Mock()
        bot.on_message = Mock()

        with pytest.raises(DecisionPointCutoff):
            bot.tick()

        original_sender.send.assert_not_called()
        bot.global_store.mark_replied.assert_not_called()
        bot.global_store.save.assert_not_called()
        bot.global_store.save_screenshot.assert_not_called()
        record.assert_not_called()
        update.assert_not_called()
        bot.memory_engine.update_group_wiki.assert_not_called()
        bot.memory_engine.update_user_wiki.assert_not_called()
        bot.on_message.assert_not_called()
        assert state.pending_self_messages == pending_before
        tick_dir = tmp_path / "archive" / bot.session_id / "ticks" / str(bot._tick_id)
        meta = json.loads((tick_dir / "tick.json").read_text(encoding="utf-8"))
        assert meta["decision_point_captured"] is True

    def test_replay_run_auto_stops_after_first_cutoff(self, monkeypatch):
        bot = WeChatBot.__new__(WeChatBot)
        bot._tick_id = 1
        bot.logger = Mock()
        bot.tick = Mock(side_effect=DecisionPointCutoff("stop"))
        monkeypatch.setattr("src.bot.wechat_bot.time.sleep", Mock())

        bot.run_auto(interval=0)

        bot.tick.assert_called_once()
        assert bot.running is False

    def test_replay_save_sessions_is_always_suppressed(self, bot, tmp_path):
        bot.replay_archive = ProductionReplayArchive(
            tmp_path / "archive", bot.session_id, {"mode": "test"}
        )

        bot.save_sessions()

        bot.global_store.save.assert_not_called()

    def test_replay_not_ready_stops_without_login_recovery(self, bot, tmp_path):
        bot.perception.perceive.side_effect = WeChatNotReadyError("需要登录")
        bot._login_handler = Mock()
        bot.replay_archive = ProductionReplayArchive(
            tmp_path / "archive", bot.session_id, {"mode": "test"}
        )

        with pytest.raises(DecisionPointCutoff):
            bot.tick()

        bot._login_handler.handle.assert_not_called()
        bot.global_store.save.assert_not_called()

    def test_replay_archive_failure_stops_before_send(self, bot, tmp_path):
        msg = ChatMessage("在吗", "A", SenderType.OTHER, "测试群")
        state = ChatState("group-1", "测试群", True, [msg])
        bot.perception.perceive.return_value = PerceptionResult(
            chat_name="测试群",
            messages=[msg],
            chat_list_items=[],
            screenshot_path="",
            is_group=True,
        )
        bot.global_store = Mock(max_messages=1000, chats={"测试群": state})
        bot.global_store.merge_tick.return_value = (state, [msg])
        bot.policy = Mock()
        bot.policy.should_reply.return_value = True
        bot.generator = Mock()
        bot.sender = Mock()
        bot.replay_archive = Mock()
        bot.replay_archive.capture_perception.side_effect = OSError("disk full")

        with pytest.raises(DecisionPointCutoff):
            bot.tick()

        bot.generator.generate.assert_not_called()
        bot.sender.send.assert_not_called()
        bot.global_store.save.assert_not_called()

    def test_no_reply_chat_skips_llm_and_marks_processed(self, bot, tmp_path):
        msg = ChatMessage(text="推送", sender="公众号", sender_type=SenderType.OTHER, chat_name="公众号")
        bot.perception = Mock()
        bot.perception.perceive.return_value = PerceptionResult(
            chat_name="公众号", messages=[msg], chat_list_items=[], screenshot_path=str(tmp_path / "skip.png")
        )
        bot.policy = Mock()
        bot.policy.should_reply.return_value = True
        bot.generator = Mock()
        bot.sender = Mock(silent_mode=False)
        state = Mock(messages=[msg])
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (state, [msg])

        bot.tick()

        bot.generator.generate.assert_not_called()
        bot.global_store.mark_replied.assert_called_once_with("公众号", msg, "")

    @pytest.fixture
    def send_batch(self, bot, tmp_path, monkeypatch):
        cases = CaseDB(tmp_path / "cases.db")
        monkeypatch.setattr("src.badcase.case_db.get_db", lambda: cases)
        monkeypatch.setattr("src.bot.wechat_bot.time.sleep", Mock())
        bot._tick_id = 1
        msg = ChatMessage("分条回", "A", SenderType.OTHER, "测试群", chatroom_id="group-test")
        bot.perception.perceive.return_value = PerceptionResult("测试群", [msg], [], "")
        bot.policy.should_reply = Mock(return_value=True)
        bot.generator.generate = Mock(return_value=["第一条", "第二条", "第三条"])
        bot.sender = Mock(silent_mode=False)
        state = ChatState("group-test", "测试群", False, [msg])
        bot.global_store.merge_tick.return_value = (state, [msg])
        bot.global_store.chats = {"测试群": state}
        return cases.db_path, msg

    @staticmethod
    def _batch_record(path):
        with sqlite3.connect(path) as db:
            results, sent, success = db.execute(
                "SELECT send_results_json, replies_sent_json, send_success FROM tick_log WHERE id=1"
            ).fetchone()
        return json.loads(results), json.loads(sent), success

    @staticmethod
    def _observe(bot, msg, bubbles):
        state = bot.global_store.chats["测试群"]
        state.new_self_messages = [m for m in bubbles if m.sender_type == SenderType.SELF]
        bot.global_store.merge_tick.return_value = (state, [])
        bot.perception.perceive.return_value = PerceptionResult(msg.chat_name, [msg, *bubbles], [], "")
        bot._try_switch_to_unread_chat = Mock(return_value="")
        bot.tick()

    @pytest.mark.parametrize("allow", [True, False])
    def test_target_retry_waits_then_reviews_fresh_draft(self, bot, tmp_path, allow):
        bot.global_store = GlobalStore(state_file=tmp_path / "global_state.json")
        msg = ChatMessage("问题", "A", SenderType.OTHER, "测试群", observed_at=time.time())
        bot.perception.perceive.return_value = PerceptionResult("测试群", [msg], [], "")
        bot.policy.should_reply = Mock(return_value=True)
        client = bot.generator._client
        binding = dict(instance="test", generator="g-test", data="d-test")
        client.draft.side_effect = [dict(replies=[text], binding=binding) for text in ("旧稿", "新稿")]
        approved = dict(decision="allow", issues=[])
        denied = dict(decision="block", issues=[dict(category="hallucination", quote="新稿", reply_index=0)])
        client.review.side_effect = [approved, approved if allow else denied]
        bot.sender = Mock(silent_mode=False)
        bot.sender.send.side_effect = [ActionResult(False, error=TARGET_MISMATCH), ActionResult(True)]
        bot.sender.target_matches.side_effect = [False, False, True]
        bot._try_switch_to_unread_chat = Mock(return_value="")
        bot.tick()
        bot.sender.target_matches.assert_not_called()
        bot.perception.perceive.return_value.messages = [replace(msg, observed_at=time.time())]
        bot.tick()
        bot.perception.perceive.return_value = PerceptionResult("测试群", [], [], "")
        bot.tick()
        assert client.draft.call_count == client.review.call_count == bot.sender.send.call_count == 1
        assert len(bot.global_store.get_unreplied("测试群")) == 1
        bot._try_switch_to_unread_chat.assert_called_once()
        bot.tick()
        bot.sender.target_matches.assert_called_with("测试群")
        assert client.draft.call_count == client.review.call_count == 2
        assert client.review.call_args.args[0] == ["新稿"]
        assert bot.sender.send.call_count == (2 if allow else 1)
        if allow:
            bot.sender.send.assert_called_with("新稿", chat_name="测试群")

    def test_cached_frame_cannot_clear_ambiguous_title(self, bot, send_batch):
        bot.sender.send.return_value = ActionResult(False, error=TARGET_MISMATCH)
        result = bot.perception.perceive.return_value
        result.debug_info = {"api_chat_list": [{"nickname": result.chat_name}] * 2}
        bot.tick()
        assert bot.sender.send.call_args.kwargs["reference"].ambiguous
        bot.perception.perceive.return_value = PerceptionResult(result.chat_name, [], [], "")
        bot.tick()
        bot.sender.target_matches.assert_not_called()
        assert bot.generator.generate.call_count == bot.sender.send.call_count == 1
        bot.global_store.mark_replied.assert_not_called()

    @pytest.mark.parametrize("change", ["new", "identical", "self", "other_chat"])
    def test_target_retry_never_holds_new_context(self, bot, send_batch, change):
        _, msg = send_batch
        bot.generator.generate.side_effect = [["旧稿"], ["新稿"]]
        bot.sender.send.side_effect = [ActionResult(False, error=TARGET_MISMATCH), ActionResult(True)]
        bot.sender.target_matches.return_value = False
        bot.tick()
        new = replace(msg, text="新问题")
        if change == "identical":
            new = replace(msg)
        if change == "self":
            new = replace(new, sender_type=SenderType.SELF, sender="自己")
        if change == "other_chat":
            new = replace(new, chat_name="另一个群", chatroom_id="group-2")
        context = [new] if change == "other_chat" else [msg, new]
        targets = [msg] if change == "self" else context
        state = ChatState("group", new.chat_name, False, context)
        state.new_self_messages = [new] if change == "self" else []
        bot.global_store.merge_tick.return_value = (state, targets)
        bot.perception.perceive.return_value = PerceptionResult(new.chat_name, context, [], "")
        bot.tick()
        bot.sender.target_matches.assert_not_called()
        assert bot.generator.generate.call_args.args == (targets, context)
        bot.sender.send.assert_called_with("新稿", chat_name=new.chat_name)

    @pytest.mark.parametrize("error,uncertain", [("网络故障", False), (TARGET_MISMATCH, True)])
    def test_target_retry_excludes_other_failures(self, bot, send_batch, error, uncertain):
        bot.sender.send.return_value = ActionResult(False, error=error, unconfirmed=uncertain)
        bot.sender.target_matches.return_value = False
        bot.tick()
        bot.tick()
        bot.sender.target_matches.assert_not_called()

    def test_partial_send_failure_does_not_retry_delivered_reply(self, bot, send_batch):
        path, msg = send_batch
        bot.sender.send.side_effect = [
            ActionResult(success=True, sent_text="第一条"),
            ActionResult(success=False, error="发送失败"),
        ]

        bot.tick()

        bot.global_store.mark_replied.assert_called_once_with("测试群", msg, "第一条")
        assert bot.sender.send.call_count == 2
        items, sent, success = self._batch_record(path)
        assert [item["status"] for item in items] == ["unconfirmed", "failed", "not_attempted"]
        assert sent == [] and success is None and load_sent_replies(path) == []
        with sqlite3.connect(os.environ['WECHAT_REPLY_TRACE_DB']) as db:
            rows = db.execute('SELECT trace_id, kind, request_json, result_json FROM reply_steps ORDER BY started_at').fetchall()
        assert [row[1] for row in rows] == ['reply', 'send', 'send']
        assert len({row[0] for row in rows}) == 1
        assert [json.loads(row[2])['text'] for row in rows[1:]] == ['第一条', '第二条']
        assert [json.loads(row[3])['success'] for row in rows[1:]] == [True, False]
        assert json.loads(rows[2][3])['error'] == '发送失败'
        self._observe(bot, msg, [replace(msg, text=t, sender="自己", sender_type=SenderType.SELF,
                                         observed_at=time.time() + 1) for t in ("第一条", "第二条", "第三条")])
        items, sent, success = self._batch_record(path)
        assert [item["status"] for item in items] == ["sent", "failed", "not_attempted"]
        assert sent == ["第一条"] and success == 0
        assert [item["text"] for item in load_sent_replies(path)] == ["第一条"]
        assert bot.sender.send.call_count == 2

    def test_interrupted_batch_commits_progress_before_each_send(self, bot, send_batch):
        path, _ = send_batch

        def send(text, chat_name):
            items, sent, success = self._batch_record(path)
            assert success is None
            if text == "第一条":
                assert sent == []
                assert [item["status"] for item in items] == ["unconfirmed", "not_attempted", "not_attempted"]
                with sqlite3.connect(path) as db:
                    db.execute("INSERT INTO tick_log (session_id, tick_id) VALUES (?, ?)", (bot.session_id, 2))
                return ActionResult(success=True)
            assert sent == []
            assert [item["status"] for item in items] == ["unconfirmed", "unconfirmed", "not_attempted"]
            raise RuntimeError("模拟中断")

        bot.sender.send.side_effect = send
        with pytest.raises(RuntimeError, match="模拟中断"):
            bot.tick()
        items, sent, success = self._batch_record(path)
        assert [item["status"] for item in items] == ["unconfirmed", "unconfirmed", "not_attempted"]
        assert sent == [] and success is None
        assert load_sent_replies(path) == []
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT send_results_json FROM tick_log WHERE id=2").fetchone() == (None,)

    def test_interrupt_between_sends_keeps_remaining_items_unattempted(self, bot, send_batch, monkeypatch):
        path, _ = send_batch
        bot.sender.send.return_value = ActionResult(True)
        monkeypatch.setattr("src.bot.wechat_bot.time.sleep", Mock(side_effect=InterruptedError))
        with pytest.raises(InterruptedError):
            bot.tick()
        items, sent, success = self._batch_record(path)
        assert [item["status"] for item in items] == ["unconfirmed", "not_attempted", "not_attempted"]
        assert sent == [] and success is None
        bot.sender.send.assert_called_once_with("第一条", chat_name="测试群")

    @pytest.mark.parametrize("result, status, success", [
        (ActionResult(False, error="失败"), "failed", 0),
        (ActionResult(False, skipped=True), "skipped", 0),
        (ActionResult(False, unconfirmed=True), "unconfirmed", None),
        (ActionResult(True), "unconfirmed", None),
    ])
    def test_batch_outcomes(self, bot, send_batch, result, status, success):
        path, _ = send_batch
        bot.sender.send.return_value = result
        bot.tick()
        items, sent, actual = self._batch_record(path)
        assert actual == success
        assert [item["status"] for item in items] == (
            [status] * 3 if result.success else [status, "not_attempted", "not_attempted"])
        assert sent == []
        assert bot.sender.send.call_count == (3 if result.success else 1)
        assert bot.global_store.mark_replied.called == (result.success or result.skipped)

    def test_only_new_bubbles_confirm_submitted_replies(self, bot, send_batch, tmp_path):
        path, msg = send_batch
        msg = replace(msg, chatroom_id=None, observed_at=time.time() - 10)
        old = replace(msg, sender="自己", sender_type=SenderType.SELF, text="旧回复")
        bot.global_store = GlobalStore(state_file=tmp_path / "global_state.json")
        bot._try_switch_to_unread_chat = Mock(return_value="")
        bot.sender.send.return_value = ActionResult(True)
        bot.generator.generate.return_value = ["第一条", "第二条"]
        bot.perception.perceive.return_value = PerceptionResult("测试群", [old, msg], [], "")
        bot.tick()
        assert self._batch_record(path)[1:] == ([], None)
        assert load_sent_replies(path) == []
        first = replace(old, text="第一条", observed_at=time.time() + 1)
        bot.perception.perceive.return_value = PerceptionResult("测试群", [old, msg, first], [], "")
        bot.tick()
        assert self._batch_record(path)[1:] == (["第一条"], None)
        second = replace(first, text="第二条", observed_at=time.time() + 2)
        bot.perception.perceive.return_value = PerceptionResult("测试群", [msg, first, second], [], "")
        bot.tick()
        bot.tick()
        items, sent, success = self._batch_record(path)
        assert [item["confirmed_at"] for item in items] == [first.observed_at, second.observed_at]
        assert sent == ["第一条", "第二条"] and success == 1
        assert bot.sender.send.call_count == 2

    @pytest.mark.parametrize("case", ["other", "account", "room", "old", "expired", "title",
                                      "duplicate", "ambiguous", "already_visible", "similar", "timeout"])
    def test_confirmation_requires_unambiguous_evidence(self, bot, send_batch, case):
        path, msg = send_batch
        bot.sender.send.return_value = ActionResult(case != "timeout", unconfirmed=case == "timeout")
        bot.generator.generate.return_value = ["第一条"] * (2 if case == "duplicate" else 1)
        if case == "already_visible":
            bot.perception.perceive.return_value.messages.insert(
                0, replace(msg, text="第一条", sender="自己", sender_type=SenderType.SELF))
        bot.tick()
        bubble = replace(msg, sender="自己", sender_type=SenderType.SELF, text="第一条",
                         observed_at=time.time() + 1)
        changes = {
            "other": dict(sender="A", sender_type=SenderType.OTHER),
            "account": dict(account="work"), "room": dict(chatroom_id="different"),
            "old": dict(observed_at=time.time() - 1), "expired": dict(observed_at=time.time() + 180),
            "title": dict(chat_name="1测试群"), "similar": dict(text="第一条！"),
        }
        bubble = replace(bubble, **changes.get(case, {}))
        self._observe(bot, msg, [bubble, replace(bubble)] if case == "ambiguous" else [bubble])
        items, sent, success = self._batch_record(path)
        if case == "timeout":
            assert sent == ["第一条"] and success == 1
        else:
            assert all(item["status"] == "unconfirmed" for item in items)
            assert sent == [] and success is None

    def test_confirmation_allows_inserted_han_latin_spaces_without_changing_sent_text(self, bot, send_batch):
        path, msg = send_batch
        replies = ["前面一句", "参考AI 和课本PDF"]
        bot.generator.generate.return_value = replies
        bot.sender.send.return_value = ActionResult(True)
        bot.tick()
        bubble = replace(msg, sender="自己", sender_type=SenderType.SELF, observed_at=time.time() + 1)
        self._observe(bot, msg, [replace(bubble, text=replies[0]), replace(bubble, text="参考 AI 和课本 PDF")])
        items, sent, success = self._batch_record(path)
        assert [item["status"] for item in items] == ["sent", "sent"]
        assert sent == replies and success == 1
        assert [r["text"] for r in load_sent_replies(path)] == replies
        assert bot.sender.send.call_count == 2

    @pytest.mark.parametrize("case", ["prior", "ambiguous", "duplicate", "room", "expired", "removed",
                                      "digits", "punctuation", "word", "double", "newline", "han"])
    def test_spacing_never_relaxes_other_confirmation_checks(self, bot, send_batch, case):
        path, msg = send_batch
        text, seen = {
            "removed": ("看 PDF", "看PDF"), "digits": ("第2页", "第 2页"),
            "punctuation": ("看PDF", "看 PDF。"), "word": ("看PDF", "看P DF"),
            "double": ("看PDF", "看  PDF"), "newline": ("看PDF", "看\nPDF"),
            "han": ("看文本", "看 文本"),
        }.get(case, ("看PDF", "看 PDF"))
        own = replace(msg, sender="自己", sender_type=SenderType.SELF, text=seen)
        if case == "prior":
            bot.perception.perceive.return_value.messages.insert(0, own)
        bot.generator.generate.return_value = [text, seen] if case == "duplicate" else [text]
        bot.sender.send.return_value = ActionResult(True)
        bot.tick()
        bubble = replace(own, observed_at=time.time() + (180 if case == "expired" else 1),
                         chatroom_id="another" if case == "room" else own.chatroom_id)
        bubbles = [bubble, replace(bubble, text=text)] if case == "ambiguous" else [bubble]
        self._observe(bot, msg, bubbles)
        items, sent, success = self._batch_record(path)
        assert all(item["status"] == "unconfirmed" for item in items)
        assert not sent and success is None

    def test_confirms_new_bubbles_after_earlier_messages_scroll_offscreen(self, bot, send_batch, tmp_path):
        path, msg = send_batch
        bot.global_store = GlobalStore(state_file=tmp_path / "global_state.json")
        bot._try_switch_to_unread_chat = Mock(return_value="")
        bot.sender.send.return_value = ActionResult(True)
        bot.generator.generate.return_value = ["第一条", "第二条"]
        card = replace(msg, text="", message_type="link_card", chatroom_id=None, observed_at=time.time() - 5)
        bot.perception.perceive.return_value = PerceptionResult("测试群", [card], [], "")
        bot.tick()
        bot.policy.should_reply.return_value = False
        later = [replace(msg, chatroom_id=None, text="新消息")]
        later.extend(replace(msg, sender="自己", sender_type=SenderType.SELF, chatroom_id=None,
                             text=text, observed_at=time.time() + 1) for text in ("第一条", "第二条"))
        bot.perception.perceive.return_value = PerceptionResult("测试群", later, [], "")
        bot.tick()
        assert self._batch_record(path)[1:] == (["第一条", "第二条"], 1)
        assert bot.sender.send.call_count == 2

    def test_generation_failure_keeps_message_unreplied(self, bot, tmp_path):
        msg = ChatMessage(
            text="在吗",
            sender="A",
            sender_type=SenderType.OTHER,
            chat_name="测试群",
        )
        bot.perception = Mock()
        bot.perception.perceive.return_value = PerceptionResult(
            chat_name="测试群",
            messages=[msg],
            chat_list_items=[],
            screenshot_path=str(tmp_path / "failed.png"),
        )
        bot.policy = Mock()
        bot.policy.should_reply.return_value = True
        bot.generator.last_generation_failed = True
        bot.generator.generate = Mock(return_value=[])
        bot.sender = Mock(silent_mode=False)
        state = Mock(messages=[msg])
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (state, [msg])
        bot.global_store.chats = {"测试群": state}

        bot.tick()

        bot.global_store.mark_replied.assert_not_called()

    def test_explicit_no_reply_marks_message_replied(self, bot, tmp_path):
        msg = ChatMessage(
            text="不用回",
            sender="A",
            sender_type=SenderType.OTHER,
            chat_name="测试群",
        )
        bot.perception = Mock()
        bot.perception.perceive.return_value = PerceptionResult(
            chat_name="测试群",
            messages=[msg],
            chat_list_items=[],
            screenshot_path=str(tmp_path / "no_reply.png"),
        )
        bot.policy = Mock()
        bot.policy.should_reply.return_value = True
        bot.generator.generate = Mock(return_value=[])
        bot.sender = Mock(silent_mode=False)
        state = Mock(messages=[msg])
        bot.global_store = Mock()
        bot.global_store.merge_tick.return_value = (state, [msg])
        bot.global_store.chats = {"测试群": state}

        bot.tick()

        bot.global_store.mark_replied.assert_called_once_with(
            "测试群", msg, "(未回复)"
        )

    @pytest.fixture
    def reply_round(self, bot, tmp_path, monkeypatch):
        monkeypatch.setattr("src.bot.wechat_bot.time.sleep", Mock())
        bot.global_store = GlobalStore(state_file=tmp_path / "global_state.json")
        msg = ChatMessage("在吗", "A", SenderType.OTHER, "测试群", observed_at=time.time())
        bot.perception.perceive.return_value = PerceptionResult("测试群", [msg], [], "")
        bot.policy.should_reply = Mock(return_value=True)
        bot.sender = Mock(silent_mode=False)
        bot._try_switch_to_unread_chat = Mock(return_value="")
        client = bot.generator._client
        client.draft.return_value = dict(replies=["好的"],
                                         binding=dict(instance="test", generator="g-test", data="d-test"))
        return client

    @pytest.mark.parametrize("outcome", ["blocked", "failed"])
    def test_review_block_is_terminal_but_generation_failure_retries(self, bot, reply_round, outcome):
        client = reply_round
        bot.sender.send.return_value = ActionResult(success=True, sent_text="好的")
        if outcome == "blocked":
            client.review.return_value = dict(decision="block", issues=[
                dict(category="hallucination", quote="好的", reply_index=0, reason="无事实依据")])
        else:
            client.draft.side_effect = [DigitalHumanError("DH unavailable"), client.draft.return_value]

        bot.tick()

        bot.sender.send.assert_not_called()
        assert client.draft.call_count == 1
        assert bot.generator.last_generation_failed is (outcome == "failed")
        if outcome == "blocked":
            assert bot.global_store.chats["测试群"].messages[-1].reply_text == "(未回复)"
            assert bot.global_store.get_unreplied("测试群") == []
        else:
            client.review.assert_not_called()
            assert [m.text for m in bot.global_store.get_unreplied("测试群")] == ["在吗"]

        bot.tick()

        if outcome == "blocked":
            assert client.draft.call_count == client.review.call_count == 1
            bot.sender.send.assert_not_called()
        else:
            assert client.draft.call_count == 2
            assert client.review.call_count == 1
            assert client.review.call_args.args[0] == ["好的"]
            bot.sender.send.assert_called_once_with("好的", chat_name="测试群")
            assert bot.global_store.get_unreplied("测试群") == []
            assert bot.global_store.chats["测试群"].messages[-1].reply_text == "好的"
            assert bot.generator.last_generation_failed is False

    def test_plain_send_failure_regenerates_and_resends_next_tick(self, bot, reply_round):
        bot.sender.send.side_effect = [ActionResult(False, error="发送失败"),
                                       ActionResult(True, sent_text="好的")]
        bot.sender.target_matches.return_value = False

        bot.tick()

        bot.sender.send.assert_called_once_with("好的", chat_name="测试群")
        assert [m.text for m in bot.global_store.get_unreplied("测试群")] == ["在吗"]

        bot.tick()

        assert reply_round.draft.call_count == reply_round.review.call_count == 2
        bot.sender.target_matches.assert_not_called()
        assert bot.sender.send.call_count == 2
        bot.sender.send.assert_called_with("好的", chat_name="测试群")
        assert bot.global_store.get_unreplied("测试群") == []
        assert bot.global_store.chats["测试群"].messages[-1].reply_text == "好的"

    def test_partial_send_marks_batch_done_without_resending(self, bot, reply_round):
        reply_round.draft.return_value["replies"] = ["第一条", "第二条"]
        bot.sender.send.side_effect = [ActionResult(True, sent_text="第一条"),
                                       ActionResult(False, error="发送失败")]

        bot.tick()

        assert bot.sender.send.call_count == 2
        assert bot.global_store.get_unreplied("测试群") == []
        assert bot.global_store.chats["测试群"].messages[-1].reply_text == "第一条"

        bot.tick()

        assert reply_round.draft.call_count == reply_round.review.call_count == 1
        assert bot.sender.send.call_count == 2
