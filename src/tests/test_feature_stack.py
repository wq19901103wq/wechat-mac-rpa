import pytest

from scripts.experiments.feature_stack import ADDRESSEE, CONDITION, TRIM, combined, extend, resolve, retain

BASE = [{"role": "system", "content": "固定"}, {"role": "user", "content": "上文\n<force_reply>"}]


def test_replay_retained_stack_without_mutation():
    first = extend(BASE, CONDITION)
    trial = extend(first, TRIM)
    assert TRIM in trial[1]["content"] and TRIM not in first[1]["content"]
    assert combined(BASE) == extend(first, ADDRESSEE)
    assert (
        combined(BASE)[1]["content"] == f"上文\n<skill>{CONDITION}</skill>\n<skill>{ADDRESSEE}</skill>\n<force_reply>"
    )
    assert BASE[1]["content"] == "上文\n<force_reply>"
    with pytest.raises(ValueError):
        extend(first, CONDITION)


@pytest.mark.parametrize("text", ["", "<force_reply><force_reply>"])
def test_require_unique_marker(text):
    with pytest.raises(ValueError):
        extend([{}, {"content": text}], TRIM)


@pytest.mark.parametrize("luna", ["右", "平", "难"])
def test_all_disagreements_require_review(luna):
    with pytest.raises(ValueError):
        resolve(luna, -1.1, -1.2)
    assert resolve(luna, -1.1, -1.2, "平") == "平"


def test_agreement_and_raw_scores():
    assert resolve("平", 0, 0) == "平"
    assert resolve("右", 0.001, 0.002) == "右"
    with pytest.raises(ValueError):
        resolve("右", 1, 2, "左")
    with pytest.raises(ValueError):
        resolve("左", float("nan"), 1)


def test_single_net_win_enough_only_after_twenty_distinct_cases():
    votes = dict.fromkeys(range(19), "平")
    votes[0] = "胜"
    with pytest.raises(ValueError):
        retain(votes)
    votes[19] = "难"
    assert retain(votes)
    votes[1] = "负"
    assert not retain(votes)
    votes[2] = "无效"
    with pytest.raises(ValueError):
        retain(votes)
