import json

import pytest

from scripts.experiments.initiative_pilot import add_usage, replace_third

SOURCE = {"本人在本群的较早记录": {"本人当时原话": "上次那本书借出去了"}}
BASE = "<background>" + json.dumps(SOURCE, ensure_ascii=False) + "</background>"
FIRST_TWO = '<example id="1"><context/></example>\n<example id="2">  乙  </example>'
THIRD = '<example id="3">丙</example>'
OTHER = '<example id="3">丁</example>'


def test_usage_keeps_source_and_examples():
    marked = add_usage(BASE + FIRST_TWO, {"action": "限制", "quote": "上次那本书借出去了"})
    assert marked.startswith(BASE + "\n<usage>")
    assert marked.endswith("</usage>" + FIRST_TWO)
    assert "不能推定现在没变" in marked
    with pytest.raises(ValueError):
        add_usage(marked, {"action": "略", "quote": ""})


@pytest.mark.parametrize(("action", "quote"), [("答", "今天借了书"), ("对比", " "), ("略", "书"), ("无", "")])
def test_unverified_usage(action, quote):
    with pytest.raises(ValueError):
        add_usage(BASE, {"action": action, "quote": quote})


def test_skip_has_no_fact_to_repeat():
    marked = add_usage(BASE, {"action": "略", "quote": ""})
    assert "焦点原文" not in marked
    assert marked.count("上次那本书借出去了") == 1


def test_replacing_third_preserves_first_two_byte_for_byte():
    prefix = add_usage(BASE, {"action": "打趣", "quote": "借出去"}) + FIRST_TWO
    original = prefix + THIRD + "\n尾部"
    assert replace_third(original, [OTHER], 1) == prefix + OTHER + "\n尾部"
    assert replace_third(original, [OTHER], 0) == original
    assert replace_third(FIRST_TWO, [], 0) == FIRST_TWO


@pytest.mark.parametrize("pick", [True, -1, 2, 1.5])
def test_invalid_index(pick):
    with pytest.raises(ValueError):
        replace_third(FIRST_TWO + THIRD, [OTHER], pick)


@pytest.mark.parametrize(
    ("text", "new"),
    [
        (FIRST_TWO, THIRD),
        (FIRST_TWO + THIRD, OTHER + THIRD),
        (FIRST_TWO + THIRD, FIRST_TWO),
        (THIRD + FIRST_TWO, OTHER),
    ],
)
def test_wrong_slot(text, new):
    with pytest.raises(ValueError):
        replace_third(text, [new], 1)
