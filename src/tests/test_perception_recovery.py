from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw
from wechat_reader.capture.window_capture import CaptureValidationError

from src.layout.layout_parser import UILayout
from src.layout.profile import PROFILE_WECHAT_MAC_1760X1280
from src.models.base import ChatListItem, Rect
from src.perception.bot_pipeline import BotPerceptionPipeline
from src.perception.smart_pipeline import SmartPerceptionPipeline


def row(name="项目群", unread="", y=100):
    return ChatListItem(name, "preview", unread, "", Rect(100, y, 300, 60))


def layout(rows):
    return {"layout": UILayout("项目群", rows, [], [], [], [], [])}


def response(name="项目群", unread="", text="hello"):
    return dict(chat_name=name, chat_list=[dict(nickname="项目群", unread_count=unread)],
                messages=[dict(sender="朋友", text=text)] if text else [])


@pytest.fixture
def scene(tmp_path, monkeypatch):
    path = tmp_path / "first.png"
    Image.new("RGB", (1000, 800), "white").save(path)
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr("src.perception.smart_pipeline.time.monotonic", lambda: clock.now)
    pipeline = BotPerceptionPipeline(PROFILE_WECHAT_MAC_1760X1280)
    capture = SimpleNamespace(image_path=str(path), window_rect=Rect(0, 0, 1000, 800),
                              scale_factor=1.0)
    pipeline.capture = Mock()
    pipeline.capture.capture.return_value = capture
    pipeline._run_local_pipeline = Mock(return_value=layout([row()]))
    monkeypatch.setattr(SmartPerceptionPipeline, "_run_api_pipeline", Mock(return_value=response()))
    return pipeline, capture, clock


def test_invalid_capture_skips_cloud_and_forces_fresh_read_after_recovery(scene):
    pipeline, capture, _ = scene
    pipeline.capture.capture.side_effect = [capture, CaptureValidationError("blank"), capture]
    assert pipeline.perceive() is not None
    assert pipeline.perceive() is None
    assert SmartPerceptionPipeline._run_api_pipeline.call_count == 1
    assert pipeline.perceive() is not None
    assert SmartPerceptionPipeline._run_api_pipeline.call_count == 2


@pytest.mark.parametrize("local_unread,api_unread,expected", [
    ("1", "", "1"), ("7", "", "7"), ("", "", ""), ("", "3", "3"),
    ("1", "7", "7"),
])
def test_current_local_unread_survives_api_omission(scene, local_unread, api_unread, expected):
    pipeline, _, _ = scene
    pipeline._run_local_pipeline.return_value = layout([row(unread=local_unread)])
    SmartPerceptionPipeline._run_api_pipeline.return_value = response(unread=api_unread)

    result = pipeline.perceive()

    assert result.chat_list_items[0].unread_count == expected


@pytest.mark.parametrize("incomplete", ["blank", "local_failure", "local_empty", "valid"])
def test_unchanged_screenshot_eventually_refreshes(scene, incomplete):
    pipeline, _, clock = scene
    if incomplete == "blank":
        SmartPerceptionPipeline._run_api_pipeline.return_value = response(name="", text="")
    elif incomplete == "local_failure":
        pipeline._run_local_pipeline.side_effect = RuntimeError("OCR failed")
    elif incomplete == "local_empty":
        pipeline._run_local_pipeline.return_value = layout([])
    first = pipeline.perceive()
    assert first is not None
    pipeline._run_local_pipeline.side_effect = None
    pipeline._run_local_pipeline.return_value = layout([row(unread="1")])
    SmartPerceptionPipeline._run_api_pipeline.return_value = response(text="new message")

    refresh = 130 if incomplete == "blank" else 700
    clock.now = refresh - 1
    assert pipeline.perceive().messages == []
    assert SmartPerceptionPipeline._run_api_pipeline.call_count == 1
    clock.now = refresh
    recovered = pipeline.perceive()

    assert SmartPerceptionPipeline._run_api_pipeline.call_count == 2
    assert recovered.chat_name == "项目群"
    assert [message.text for message in recovered.messages] == ["new message"]
    assert recovered.chat_list_items[0].unread_count == "1"
    clock.now = refresh + 1
    assert pipeline.perceive().messages == []
    assert SmartPerceptionPipeline._run_api_pipeline.call_count == 2


def test_new_snapshot_clears_a_consumed_unread(scene):
    pipeline, _, clock = scene
    pipeline._run_local_pipeline.return_value = layout([row(unread="1")])
    assert pipeline.perceive().chat_list_items[0].unread_count == "1"
    pipeline._run_local_pipeline.return_value = layout([row()])
    clock.now = 700

    assert pipeline.perceive().chat_list_items[0].unread_count == ""


def test_small_changes_accumulate_from_last_recognized_snapshot(scene, tmp_path):
    pipeline, capture, _ = scene
    first = pipeline.perceive()
    assert first is not None
    for index in (1, 2, 3):
        image = Image.new("RGB", (1000, 800), "white")
        ImageDraw.Draw(image).rectangle((100, 100, 119, 99 + 10 * index), fill="red")
        path = tmp_path / f"update-{index}.png"
        image.save(path)
        capture.image_path = str(path)
        result = pipeline.perceive()
        if index < 2:
            assert result.messages == []

    assert SmartPerceptionPipeline._run_api_pipeline.call_count == 2
    assert pipeline._last_screenshot == tmp_path / "update-2.png"


@pytest.mark.parametrize("expired", [False, True])
def test_api_failure_does_not_reuse_click_coordinates_and_retries(scene, tmp_path, expired):
    pipeline, capture, clock = scene
    pipeline._run_local_pipeline.return_value = layout([row(unread="2")])
    previous = pipeline.perceive()
    baseline = pipeline._last_screenshot
    if expired:
        clock.now = 700
    else:
        path = tmp_path / "reordered.png"
        Image.new("RGB", (1000, 800), "black").save(path)
        capture.image_path = str(path)
    SmartPerceptionPipeline._run_api_pipeline.return_value = None

    assert pipeline.perceive() is None
    assert pipeline._last_screenshot == baseline
    assert pipeline._last_perception is previous
    SmartPerceptionPipeline._run_api_pipeline.return_value = response()
    pipeline._run_local_pipeline.return_value = layout([row(unread="2", y=300)])
    result = pipeline.perceive()

    assert SmartPerceptionPipeline._run_api_pipeline.call_count == 3
    assert result.chat_list_items[0].rect.y == 300
    assert pipeline._last_screenshot == Path(capture.image_path)
