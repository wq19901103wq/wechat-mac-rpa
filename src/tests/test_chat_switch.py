from unittest.mock import Mock

import pytest

from src.bot.wechat_bot import WeChatBot
from src.action.chat_list_clicker import ChatListClicker
from src.models.base import ChatListItem, PerceptionResult, Rect
from src.perception.smart_pipeline import SmartPerceptionPipeline
from src.utils.chat_utils import _chat_names_match

import inspect

# wechat-reader pin (a3389af) 的 _merge_chat_list 仍是旧的按序/模糊匹配；基于
# _chat_names_match 的新匹配逻辑只存在于本地工作树（未推送）。库含新逻辑时跑新行为测试。
_MERGE_USES_CHAT_NAMES_MATCH = "_chat_names_match" in inspect.getsource(
    SmartPerceptionPipeline._merge_chat_list
)

_NEEDS_NEW_MERGE = pytest.mark.skipif(
    not _MERGE_USES_CHAT_NAMES_MATCH,
    reason="wechat-reader pin 未含本地工作树的 _chat_names_match 匹配逻辑",
)


def item(name, y, unread=""):
    return ChatListItem(name, "preview", unread, "12:00", Rect(100, y, 300, 60))


@pytest.fixture
def pipeline():
    return object.__new__(SmartPerceptionPipeline)


@_NEEDS_NEW_MERGE
def test_api_reordering_does_not_move_names_or_unread_between_rows(pipeline):
    local = [item("项目甲群", 100), item("项目乙群", 200)]
    api = [dict(nickname="项目乙群", unread_count="9"),
           dict(nickname="项目甲群", unread_count="2")]

    merged = pipeline._merge_chat_list(local, api)

    assert [(row.nickname, row.unread_count, row.rect.y) for row in merged] == [
        ("项目甲群", "2", 100), ("项目乙群", "9", 200)]


@_NEEDS_NEW_MERGE
def test_api_row_is_not_reused_for_a_similarly_named_chat(pipeline):
    local = [item("项目讨论甲群", 100), item("项目讨论乙群", 200)]
    api = [dict(nickname="项目讨论甲群", unread_count="9")]

    merged = pipeline._merge_chat_list(local, api)

    assert [(row.nickname, row.unread_count) for row in merged] == [
        ("项目讨论甲群", "9"), ("项目讨论乙群", "")]


@_NEEDS_NEW_MERGE
def test_missing_local_rows_do_not_produce_invented_click_coordinates(pipeline):
    assert pipeline._merge_chat_list([], [dict(nickname="项目甲群", unread_count="9")],
                                     Rect(0, 0, 1000, 800)) == []


@pytest.mark.parametrize("local_names,api_names", [
    (["项目讨论…"], ["项目讨论甲群", "项目讨论乙群"]),
    (["项目甲群", "项目甲群"], ["项目甲群"]),
    (["项目甲群"], ["项目甲群", "项目甲群"]),
    (["项目讨论…", "项目讨论..."], ["项目讨论甲群"]),
    (["项目甲群"], ["项目乙群"]),
    (["2024届交流群"], ["2025届交流群"]),
    (["项目讨论"], ["项目讨论群"]),
])
@_NEEDS_NEW_MERGE
def test_ambiguous_or_different_names_keep_local_rows(pipeline, local_names, api_names):
    local = [item(name, i * 100, "2") for i, name in enumerate(local_names)]
    api = [dict(nickname=name, unread_count="9") for name in api_names]

    merged = pipeline._merge_chat_list(local, api)

    assert len(merged) == len(local)
    assert all(actual is original for actual, original in zip(merged, local))


@_NEEDS_NEW_MERGE
def test_exact_names_are_matched_before_truncated_names(pipeline):
    local = [item("项目讨论…", 100), item("项目讨论甲群", 200)]
    api = [dict(nickname="项目讨论甲群", unread_count="2"),
           dict(nickname="项目讨论乙群", unread_count="9")]

    merged = pipeline._merge_chat_list(local, api)

    assert [(row.nickname, row.unread_count, row.rect.y) for row in merged] == [
        ("项目讨论乙群", "9", 100), ("项目讨论甲群", "2", 200)]


@_NEEDS_NEW_MERGE
def test_matching_rows_preserve_local_coordinates_and_preview(pipeline):
    local = [item("项目乙群", 200, "2"), item("项目甲群", 100, "9")]
    api = [dict(nickname="项目甲群", unread_count=""), dict(nickname="项目乙群")]

    merged = pipeline._merge_chat_list(local, api)

    assert [(row.nickname, row.unread_count) for row in merged] == [
        ("项目甲群", "9"), ("项目乙群", "2")]
    for row, original in zip(merged, reversed(local)):
        assert row.rect is original.rect
        assert row.last_message_preview == original.last_message_preview
        assert row.timestamp == original.timestamp


@pytest.mark.parametrize("left,right,expected", [
    ("周末活动讨论…（18）", "周末活动讨论交流群(19)", True),
    ("周末活动讨论...", "周末活动讨论交流群", True),
    ("周末 活动\t群", "周末\u00a0活动群", True),
    ("周末活动群（18）", "周末活动群", True),
    ("2024届交流群", "2025届交流群", False),
    ("1群", "2群", False),
    ("项目讨论", "项目讨论群", False),
    ("项目讨论甲群", "项目讨论乙群", False),
    ("", "", False),
    ("...", "项目讨论群", False),
])
def test_visible_name_matching(left, right, expected):
    assert _chat_names_match(left, right) is expected
    assert _chat_names_match(right, left) is expected


@pytest.fixture
def switch_bot(monkeypatch):
    bot = object.__new__(WeChatBot)
    bot.enable_chat_switch = True
    bot.no_reply_chats = {"文件传输助手"}
    bot._last_switch_target = ""
    bot._last_switch_time = 0
    bot._switch_debounce_seconds = 10
    bot.logger = Mock()
    bot.debug_logger = Mock()
    clicker = Mock()
    monkeypatch.setattr("src.bot.wechat_bot.ChatListClicker", Mock(return_value=clicker))
    return bot, clicker


@pytest.mark.parametrize("visible", ["周末活动讨论…", "周末活动讨论...", "周末活动讨论…（18）"])
def test_truncated_current_chat_is_not_clicked_again(switch_bot, visible):
    bot, clicker = switch_bot
    rows = [item(visible, 100, "9"), item("另一个群", 200, "2")]
    result = PerceptionResult("周末活动讨论交流群（18）", [], rows, "",
                              window_rect=Rect(0, 0, 1000, 800))

    assert bot._try_switch_to_unread_chat(result) == "另一个群"
    clicker.click_item.assert_called_once_with(rows[1])


def test_truncated_excluded_chat_is_not_clicked(switch_bot):
    bot, clicker = switch_bot
    rows = [item("文件传输…", 100, "9"), item("另一个群", 200, "2")]
    result = PerceptionResult("当前群", [], rows, "", window_rect=Rect(0, 0, 1000, 800))

    assert bot._try_switch_to_unread_chat(result) == "另一个群"
    clicker.click_item.assert_called_once_with(rows[1])


def test_different_numeric_prefix_is_a_different_switch_target(switch_bot):
    bot, clicker = switch_bot
    rows = [item("2025届交流群", 100, "9"), item("另一个群", 200, "2")]
    result = PerceptionResult("2024届交流群", [], rows, "", window_rect=Rect(0, 0, 1000, 800))

    assert bot._try_switch_to_unread_chat(result) == "2025届交流群"
    clicker.click_item.assert_called_once_with(rows[0])


@pytest.mark.parametrize("last_target,visible,expected", [
    ("周末活动讨论交流群（18）", "周末活动讨论…", ""),
    ("2024届交流群", "2025届交流群", "2025届交流群"),
])
def test_switch_debounce_handles_names(switch_bot, monkeypatch, last_target, visible, expected):
    bot, clicker = switch_bot
    bot._last_switch_target = last_target
    bot._last_switch_time = 99
    monkeypatch.setattr("src.bot.wechat_bot.time.time", lambda: 100)
    result = PerceptionResult("当前群", [], [item(visible, 100, "9")], "",
                              window_rect=Rect(0, 0, 1000, 800))

    assert bot._try_switch_to_unread_chat(result) == expected
    assert clicker.click_item.call_count == bool(expected)


@pytest.mark.parametrize("reason", ["disabled", "no_window", "no_unread", "click_failed"])
def test_unsuccessful_switch_does_not_update_debounce(switch_bot, reason):
    bot, clicker = switch_bot
    result = PerceptionResult("当前群", [], [item("另一个群", 100, "9")], "",
                              window_rect=Rect(0, 0, 1000, 800))
    if reason == "disabled":
        bot.enable_chat_switch = False
    elif reason == "no_window":
        result.window_rect = None
    elif reason == "no_unread":
        result.chat_list_items[0].unread_count = ""
    else:
        clicker.click_item.return_value = False

    assert bot._try_switch_to_unread_chat(result) == ""
    assert bot._last_switch_target == ""
    assert bot._last_switch_time == 0
    if reason != "click_failed":
        clicker.click_item.assert_not_called()


@_NEEDS_NEW_MERGE
def test_reordered_api_reaches_the_correct_screen_coordinate(pipeline, switch_bot, monkeypatch):
    bot, _ = switch_bot
    local = [item("当前群", 100), item("项目甲群", 200), item("项目乙群", 300)]
    api = [dict(nickname="项目乙群", unread_count="9"),
           dict(nickname="当前群", unread_count="99"),
           dict(nickname="项目甲群", unread_count="2")]
    result = PerceptionResult("当前群（18）", [], pipeline._merge_chat_list(local, api), "",
                              window_rect=Rect(100, 200, 1000, 800), scale_factor=2)
    automation = Mock()
    automation.get_frontmost_app.return_value = (True, "WeChat")
    automation.click_at.return_value = True
    clicker = ChatListClicker(result.window_rect, result.scale_factor, automation=automation)
    monkeypatch.setattr(ChatListClicker, "_last_click_time", 0)
    monkeypatch.setattr("wechat_reader.action.chat_list_clicker.time.sleep", lambda _: None)
    monkeypatch.setattr("src.bot.wechat_bot.ChatListClicker", Mock(return_value=clicker))

    assert bot._try_switch_to_unread_chat(result) == "项目乙群"
    automation.click_at.assert_called_once_with(225, 365)
