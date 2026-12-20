import numpy as np
import pytest

from scripts.experiments.clean_sft import answer_weights, outside_window, reply_body, shared_prefix


def test_only_remove_verified_quote_suffix():
    event = dict(kind="quote", reply_eligible=True, quote=dict(quotedSender="甲", quotedContent="几点"))
    message = dict(is_self=True, event=event, text=" 明天  三点 [引用 甲：几点]")
    assert reply_body(message) == "明天 三点"
    assert reply_body(dict(message, text="三点[引用 乙：几点]")) is None
    assert reply_body(dict(message, text="[引用 甲：几点]")) is None
    assert reply_body(dict(message, is_self=False)) is None
    assert reply_body(dict(message, event=dict(event, reply_eligible=False))) is None


@pytest.mark.parametrize("text", ["[图片]", "[引用 甲：几点]", "https://example.org", "<|im_end|>", " "])
def test_exclude_unusable_text(text):
    assert reply_body(dict(is_self=True, text=text, event=dict(kind="text", reply_eligible=True))) is None


@pytest.mark.parametrize("history,gap,burst,reject", [
    (7200, 600, 120, False), (7201, 1, 1, True), (10, 601, 1, True),
    (10, 0, 1, True), (10, 1, 121, True), (10, 1, -1, True),
])
def test_response_window(history, gap, burst, reject):
    policy = dict(context_gap_seconds=7200, response_gap_seconds=600, reply_gap_seconds=120)
    context = [dict(timestamp=0), dict(timestamp=history, is_self=False)]
    replies = [dict(timestamp=history + gap + delta) for delta in (0, burst)]
    assert outside_window(context, replies, policy) is reject
    context[-1]["is_self"] = True
    assert outside_window(context, replies, policy)


def test_analysis_mask_includes_tokens_straddling_boundaries():
    parts = ['{"analysis', '":"群', '聊。', '","replies":', '["好"]}', '<|im_end|>']
    edges = np.cumsum([0] + list(map(len, parts)))
    weights = answer_weights("".join(parts), list(zip(edges, edges[1:])))
    np.testing.assert_allclose(weights, [0.1, 0, 0, 0.1, 0.4, 0.4])
    with pytest.raises(ValueError):
        answer_weights('{"replies":[]}', [])


def test_prefix_stops_before_first_prediction_even_for_duplicate_text():
    ids = np.array([1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 1, 8, 3, 4, 5])
    bounds = np.array([0, 5, 10, 15])
    targets = np.array([2, 2, 2])
    np.testing.assert_array_equal(shared_prefix(ids, bounds, np.array([0, 1]), targets), [1, 2])
    np.testing.assert_array_equal(shared_prefix(ids, bounds, np.arange(3), targets), [1])
    with pytest.raises(ValueError):
        shared_prefix(ids, bounds, np.array([0]), np.array([4]))
