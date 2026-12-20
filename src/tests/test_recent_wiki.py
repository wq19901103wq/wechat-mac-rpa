import json

import pytest

from scripts.experiments import recent_wiki as wiki


def excerpt(**changes):
    return dict({
        "group": "one", "author": "u", "is_self": True, "approved": True,
        "message_id": "earlier", "timestamp": 1000, "text": "我新买了个平底锅",
    }, **changes)


def label(i, mode="自述"):
    return {"行号": i, "类型": mode, "主题": "饮食"}


def scope():
    return dict(group="one", owner="u", cutoff=2000, start=1500,
                context="晚饭吃啥", excluded={"overlap"})


def test_extract_only_source_lines_and_bind_classification_by_id():
    rows = [excerpt(), excerpt(message_id="b", author="friend", is_self=False, text="我做了面包")]
    prompt = wiki.extraction_request(rows)
    assert json.loads(prompt[1]["content"]) == [[0, rows[0]["text"]], [1, rows[1]["text"]]]
    records = wiki.index_batch(rows, [label(1), dict(label(0), author="friend", text="篡改")])
    assert records[0]["text"] == rows[0]["text"]
    assert records[1]["author"] == "friend"
    assert wiki.eligible(records, **scope()) == records[:1]
    assert wiki.recall(records, **scope()) == records[0]
    prompt = wiki.selection_request(records[:1], "晚饭吃啥", 2000, str)
    assert json.loads(prompt[1]["content"])["原话"] == [[1, "1000", rows[0]["text"]]]


@pytest.mark.parametrize("changes", [
    {"group": "two"}, {"author": "other"}, {"is_self": False}, {"approved": False},
    {"timestamp": 1200}, {"timestamp": 3000}, {"timestamp": -604000},
    {"message_id": "overlap"}, {"withdrawn_at": 2000}, {"text": "晚饭"},
])
def test_excludes_unavailable_evidence(changes):
    records = wiki.index_batch([excerpt(**changes)], [label(0)])
    assert wiki.eligible(records, **scope()) == []


def test_later_batch_and_non_facts_cannot_enter_an_earlier_turn():
    inputs = [excerpt(), excerpt(timestamp=2100, message_id="later")]
    records = wiki.index_batch(inputs, [label(0), label(1, "跳过")])
    assert wiki.eligible(records, **scope()) == []
    for mode in ("计划", "瞬时", "转述", "跳过"):
        assert wiki.index_batch(inputs[:1], [label(0, mode)]) == []
    records = wiki.index_batch([excerpt(withdrawn_at=2100)], [label(0)])
    assert wiki.eligible(records, **scope()) == records


def test_reject_invented_or_repeated_source_and_invalid_selection():
    for items in ([], [label(-1)], [label(True)], [label(0), label(0)]):
        with pytest.raises(ValueError):
            wiki.index_batch([excerpt(message_id=str(i)) for i in range(max(1, len(items)))], items)
    for i in (-1, True, 2, "1"):
        with pytest.raises(ValueError):
            wiki.choice_index({"choice": i}, 1)
    assert wiki.choice_index({"choice": 0}, 1) == 0
    assert wiki.choice_index({"choice": 1}, 1) == 1


def test_batch_does_not_mix_audiences_or_repeat_a_message():
    for second in (excerpt(group="two", message_id="b"), excerpt()):
        with pytest.raises(ValueError):
            wiki.extraction_request([excerpt(), second])
        with pytest.raises(ValueError):
            wiki.index_batch([excerpt(), second], [label(0), label(1)])


def test_prior_messages_scopes_before_limiting_and_preserves_implicit_subjects():
    earlier = excerpt(timestamp=2000 - 604800, text="前天打了两场球")
    later = excerpt(timestamp=1199, message_id="later", text="今天下雨没去")
    rows = [later, earlier]
    for i, changes in enumerate([
        {"group": "two"}, {"author": "friend"}, {"is_self": False}, {"approved": False},
        {"withdrawn_at": 2000}, {"timestamp": 1200}, {"timestamp": 2001},
        {"timestamp": 2000 - 604801}, {"text": "晚饭"}, {"text": " "},
    ]):
        rows.append(excerpt(message_id=str(i), **changes))
    rows.append(excerpt(message_id="overlap"))
    assert wiki.prior_messages(rows, **scope()) == [earlier, later]
    assert wiki.prior_messages(rows, **scope(), limit=1) == [later]
    assert wiki.prior_messages(rows, **scope(), limit=0) == []
    with pytest.raises(ValueError):
        wiki.prior_messages([earlier, earlier], **scope())


def test_prior_messages_only_use_withdrawals_known_at_the_time():
    row = excerpt(withdrawn_at=2001)
    assert wiki.prior_messages([row], **scope()) == [row]
    assert wiki.prior_messages([row], **dict(scope(), owner="")) == []
