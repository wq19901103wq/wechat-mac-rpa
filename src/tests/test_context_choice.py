import json

import pytest

from scripts.experiments.context_choice import parse, request, retrieve


def test_selector_uses_numbered_whole_drafts():
    context = [["友1", "路过便利店"]]
    drafts = [["帮我带瓶水", "谢谢"], ["好"]]
    payload = json.loads(request(context, drafts)[1]["content"])
    assert payload == {"对话": context, "候选": {"1": drafts[0], "2": drafts[1]}}
    assert json.loads(request(context)[1]["content"]) == {"对话": context}
    assert parse({"pick": 2, "why": "已说清"}, 2)["pick"] == 2
    with pytest.raises(ValueError):
        request(context, [])


@pytest.mark.parametrize("pick", [True, 0, 3, "1", 1.2, None])
def test_invalid_choice_is_not_an_abstention(pick):
    assert parse({"pick": pick, "why": "已说清"}, 2) is None


def test_empty_query_is_a_valid_decision():
    assert parse({"query": " "}) == ""
    assert parse({"query": "x" * 65}) is None
    assert parse({}) is None
    assert parse(None) is None


def test_same_retriever_prefers_overlap_then_time():
    old = {"text": "登机流程", "timestamp": 1}
    new = {"text": "登机口", "timestamp": 2}
    records = [new, old]
    assert retrieve("登机 流程", records) is old
    assert retrieve("登机", records) is new
    assert retrieve("这个 什么", records) is None
    assert retrieve("到站", records) is None
    assert retrieve("", records) is None
    assert retrieve("登机", []) is None
