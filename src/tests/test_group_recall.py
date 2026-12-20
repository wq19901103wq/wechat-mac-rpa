import pytest

from scripts.experiments.group_recall import candidates, rank, target_text


def row(i, **values):
    return dict({"group": "g", "id": i, "ts": i, "known_at": i, "text": "下雨怎么走",
                 "source": "other", "is_self": False, "verified_author": None}, **values)


def prior(*rows):
    return candidates(rows, group="g", cutoff=110, start=100, context=["下雨了"], excluded={7})


@pytest.mark.parametrize("change", [
    {"group": "g2"}, {"ts": 100}, {"ts": -604800}, {"known_at": 111},
    {"withdrawn_at": 110}, {"text": "下 雨了"}, {"id": 7},
    {"source": "confirmed_bot", "is_self": True}, {"source": "unknown", "is_self": True},
    {"source": "verified_self", "is_self": True}, {"source": "verified_self"},
    {"source": "verified_self", "is_self": True, "verified_author": "_sender_me"},
    {"source": "other", "is_self": True},
])
def test_scope_and_provenance(change):
    assert prior(row(1, **change)) == []


def test_duplicate_ids_and_self_evidence():
    mine = row(1, is_self=True, source="verified_self", verified_author="me", withdrawn_at=111)
    assert prior(mine, mine) == [mine]
    with pytest.raises(ValueError, match="conflicting"):
        prior(mine, row(1, source="confirmed_bot", is_self=True))
    with pytest.raises(ValueError, match="mixed"):
        rank([row(1), row(2, group="other")], "下雨", cutoff=110)


def test_only_verified_speaker_gets_priority():
    rows = [row(1, verified_author="account"), row(2, verified_author="_sender_name"), row(3)]
    assert rank(rows, "下雨", cutoff=110, speaker="account") == [1, 3, 2]
    assert rank(rows, "下雨", cutoff=110, speaker="_sender_name") == [3, 2, 1]
    assert rank(rows, "下雨", cutoff=110) == [3, 2, 1]
    assert rank(rows, "无关", cutoff=110) == []
    assert rank(rows, "无关[引用 某人：下雨]", cutoff=110) == []


def test_use_requested_turn_and_abstain_when_unbound():
    ctx = [{"text": "几点见", "is_self": False}, {"text": "下雨了", "is_self": True}]
    assert target_text(ctx, [0]) == "几点见"
    for indices in ([], [-1], [2], [1], [False]):
        assert target_text(ctx, indices) == ""


def test_stricter_topic_filter_and_time_ordering():
    rows = [row(1, text="一个月改昵称"), row(2, text="一个月吃几次火锅")]
    assert rank(rows, "一个月吃几次", cutoff=110, strict=True) == [2]
    assert rank(rows, "「引用：一个月吃几次」好", cutoff=110, strict=True) == []
    assert rank([row(1, text="天气冷，记得带伞")], "带伞吧，天气冷，记得", cutoff=110, strict=True) == []
    assert rank([row(1, text="天气冷，记得带伞")], "记得带，天气冷", cutoff=110, strict=True) == [1]
    assert rank([row(1, text="哈哈哈哈")], "哈哈哈哈", cutoff=110, strict=True) == []
    assert rank([row(i) for i in range(5)], "下雨", cutoff=110, mode="recent") == [4, 3, 2]
