import pytest

from scripts.experiments.scenario_replay import incoming_turn
from scripts.experiments.scenario_revision import revised_draft, revision_messages


def test_incoming_turn_keeps_both_questions_after_self():
    context = [
        {"sender": "甲", "text": "@我方 过去的问题", "is_self": False},
        {"sender": "我方", "text": "知道了", "is_self": True},
        {"sender": "乙", "text": "@我方\u2005你们从哪里走", "is_self": False},
        {"sender": "丙", "text": "几点", "is_self": False},
    ]
    assert incoming_turn(context) == (2, {2})
    with pytest.raises(ValueError):
        incoming_turn(context[:2])


def test_mentions_do_not_merge_similar_names_or_quotes():
    context = [
        {"sender": "甲", "text": "@乙丙 你呢", "is_self": False},
        {"sender": "丙", "text": "好的[引用 甲：@乙 你呢]", "is_self": False},
        {"sender": "甲", "text": "@乙？", "is_self": False},
    ]
    assert incoming_turn(context, ["乙"]) == (0, {2})


def test_editor_uses_only_earlier_messages_and_keeps_original_exactly():
    original = ["是啊", "啥时候"]
    context = [
        {"sender": "小甲", "text": "对", "is_self": True, "timestamp": 1},
        {"sender": "乙", "text": "来吗", "is_self": False, "timestamp": 2, "human_reply": "未公开原话"},
    ]
    request = revision_messages(context, original, group=True)
    assert "未公开原话" not in str(request)
    assert "小甲" in request[1]["content"]
    assert revised_draft('{"action":"keep","replies":[]}', original) == original
    assert revised_draft('{"action":"edit","replies":["好"]}', original) == ["好"]
    assert revised_draft('{"action":"defer","replies":[]}', original) == []
    assert revised_draft('{"action":"skip","replies":[]}', original) == []
    with pytest.raises(ValueError):
        revision_messages(context[:1], original, group=True)
    for raw in ['{"action":"edit","replies":[]}', '{"action":"keep","replies":["篡改"]}',
                '{"action":"edit","replies":[1]}', '{"action":"unknown","replies":[]}']:
        with pytest.raises(ValueError):
            revised_draft(raw, original)


def test_scoped_alias_is_not_assumed_for_other_chats():
    import json

    messages = [{"sender": "甲", "text": "@别名 走了吗", "timestamp": 1, "is_self": False}]
    with_alias = json.loads(revision_messages(messages, [], group=True, self_names={"别名", "无关"})[1]["content"])
    without = json.loads(revision_messages(messages, [], group=True)[1]["content"])
    assert with_alias["本聊天确认指我本人的称呼"] == ["别名"]
    assert with_alias["本轮来话"][0]["点名我"] is True
    assert without["本轮来话"][0]["点名我"] is False
