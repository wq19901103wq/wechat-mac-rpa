import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image
from wechat_reader.collector import CaptureError, WeChatCollector
from wechat_reader.layout.layout_parser import UILayout
from wechat_reader.models.base import ChatListItem, Rect
from wechat_reader.perception import smart_pipeline


def frame(tmp_path, name, *, pixel=(10, 10), width=1000):
    image = Image.new("RGBA", (width, 800), "white")
    image.putpixel(pixel, (0, 0, 0, 255))
    path = tmp_path / f"{name}.png"
    image.save(path)
    return SimpleNamespace(image_path=str(path), window_rect=Rect(0, 0, width, 800), scale_factor=1)


def answer(**fields):
    return ({"chat_name": "", "messages": [], "chat_list": [], **fields}, "", "", "")


@pytest.fixture
def collector(tmp_path, monkeypatch):
    clock = SimpleNamespace(now=100.0, time=time.time)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(smart_pipeline, "time", clock)
    c = WeChatCollector.from_default(tmp_path / "test.db", clicker_factory=Mock())
    p = c.perception
    p.capture = Mock()
    p.capture.capture.return_value = frame(tmp_path, "first")
    row = ChatListItem("example", "", "2", "", Rect(80, 20, 120, 50))
    layout = UILayout("", [row], [], [], [], [], [])
    p._run_local_pipeline = Mock(return_value={
        "layout": layout, "elements": [SimpleNamespace(bbox=row.rect)],
    })
    api = Mock(model="test")
    api.recognize_with_debug.return_value = answer()
    p._get_api_client = Mock(return_value=api)
    return c, api.recognize_with_debug, clock


def test_sidebar_only_changes_skip_until_refresh(collector, tmp_path):
    c, cloud, clock = collector
    cb = Mock()
    for age in (0, 5, 35, 599, 600, 605):
        clock.now = 100 + age
        c.perception.capture.capture.return_value = frame(tmp_path, age, pixel=(90, age))
        c.run(max_ticks=1, on_result=cb)
        assert cloud.call_count == (1 if age < 600 else 2)
    assert c.perception._run_local_pipeline.call_count == 2
    assert not c.store.chats
    c.clicker_factory.assert_not_called()
    cb.assert_not_called()


@pytest.mark.parametrize("pixel", [(351, 2), (550, 321), (999, 799)])
def test_first_changed_chat_frame_is_saved_immediately(collector, tmp_path, pixel):
    c, cloud, clock = collector
    c.run(max_ticks=1)
    clock.now += 5
    c.perception.capture.capture.return_value = frame(tmp_path, "open", pixel=pixel)
    cloud.return_value = answer(chat_name="example", messages=[{"sender": "对方", "text": "hello"}])
    saved = []
    c.run(max_ticks=1, on_result=saved.append)
    assert cloud.call_count == 2
    assert len(saved) == 1 and saved[0].saved and saved[0].new_messages == 1
    assert c.store.chats["example"].messages[-1].text == "hello"
    c.clicker_factory.assert_not_called()


def test_missing_baseline_and_resizing_both_force_cloud(collector, tmp_path):
    c, cloud, _ = collector
    c.run(max_ticks=1)
    (tmp_path / "first.png").unlink()
    c.perception.capture.capture.return_value = frame(tmp_path, "replacement")
    c.run(max_ticks=1)
    c.perception.capture.capture.return_value = frame(tmp_path, "resized", width=1024)
    c.run(max_ticks=1)
    assert cloud.call_count == 3


@pytest.mark.parametrize("failure", ["message", "local_text", "malformed", "api"])
def test_unconfirmed_empty_chat_keeps_error_handling(collector, failure):
    c, cloud, _ = collector
    if failure == "message":
        cloud.return_value = answer(messages=[{"text": "hello"}])
    elif failure == "local_text":
        c.perception._run_local_pipeline.return_value["elements"][0].bbox = Rect(800, 2, 30, 10)
    elif failure == "malformed":
        cloud.return_value = ({}, "", "", "")
    else:
        cloud.side_effect = RuntimeError("unavailable")
    with pytest.raises(CaptureError):
        c.run(max_ticks=1)
    assert not c.store.chats
    c.clicker_factory.assert_not_called()


def test_single_read_and_regular_perception_do_not_wait(collector, tmp_path):
    c, cloud, _ = collector
    with pytest.raises(CaptureError):
        c.collect_once()
    p = smart_pipeline.SmartPerceptionPipeline(c.perception.profile)
    p.capture = c.perception.capture
    p._run_local_pipeline = c.perception._run_local_pipeline
    p._get_api_client = c.perception._get_api_client
    assert not p.perceive().is_empty_chat_view
    p.capture.capture.return_value = frame(tmp_path, "wider", width=1060)
    assert not p.perceive().is_empty_chat_view
    assert cloud.call_count == 3
