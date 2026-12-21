import pytest

from scripts.experiments.feature_stack import combined
from scripts.experiments.personal_hints import correction, inject, question, recipient, rhythm


@pytest.mark.parametrize(
    "text, source",
    [("你也太厉害了", "U04"), ("又涨停了", "U11"), ("票在哪买？", "U08"), ("到了", "U06")],
)
def test_select_one_owner_preference(text, source):
    assert correction([("友1", text)])[0] == source


def test_repeat_requires_an_actual_repeat_from_others():
    assert correction([("我", "到啦"), ("友1", "到啦")])[0] == "U06"
    assert correction([("友2", "到啦"), ("友1", "到啦")])[0] == "U03"
    assert correction([("友2", "[图片]"), ("友1", "[图片]")])[0] != "U03"


def test_recipient_stays_with_current_speaker():
    assert not recipient([("友1", "@友2"), ("友3", "你来吗")])
    assert not recipient([("友1", "@所有人")])
    assert not recipient([("我", "@友1")])
    assert "其他群友" in recipient([("友1", "@友2"), ("友1", "你来吗")])
    assert "叫到了我" in recipient([("友1", "@我@朋友 一起？")])
    assert "致谢" in recipient([("友1", "谢谢甲"), ("友1", "[表情包]")])


def test_rhythm_uses_per_turn_lengths_and_support():
    samples = [([3], "")] * 4 + [([2, 4], "？")] * 4
    assert not rhythm(samples[:-1], True)
    text = rhythm(samples, False)
    assert "其他群" in text and "4.5" in text and "4次连发" in text and "4次末尾" in text
    assert question("是吗") and not question("是的")


def test_one_delta_and_exact_reuse():
    base = combined([{"content": "系统"}, {"content": "固定示例\n<force_reply>"}])
    assert inject(base, "") is base
    hint = correction([("友1", "刚回来")])[1]
    updated = inject(base, hint)
    assert updated[1]["content"].replace(f"<skill>{hint}</skill>\n", "") == base[1]["content"]
    with pytest.raises(ValueError):
        inject(updated, hint)
    with pytest.raises(ValueError):
        inject(base, "<force_reply>")
