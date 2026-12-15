from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from src.action.chat_title import _window_id, recognize_title, title_reference
from src.action.message_sender import WeChatMessageSender
from src.models.base import PerceptionResult, Rect


@pytest.fixture
def header(tmp_path, monkeypatch):
    pic = Image.new("RGB", (1000, 52), "white")
    pic.paste("whitesmoke", (0, 0, 330, 52))
    pic.paste("black", (350, 18, 425, 34))
    path = tmp_path / "screen.png"
    pic.save(path)
    result = PerceptionResult("甲·乙", [object()], [], str(path), window_rect=Rect(10, 20, 1000, 600),
        debug_info={"api_chat_list": [{"nickname": "甲·乙"}], "layout_chat_list_nicknames": ["甲・乙"]})
    box = SimpleNamespace(text="甲・乙", bbox=Rect(18, 18, 75, 16))
    ocr = Mock(return_value=[box])
    monkeypatch.setattr("wechat_reader.ocr.vision_ocr.VisionOCREngine.recognize", ocr)
    return pic, result, box, ocr


def test_title_window_must_be_unique_and_belong_to_front_process():
    rect = Rect(2, 4, 900, 750)
    window = dict(kCGWindowOwnerPID=5, kCGWindowLayer=0, kCGWindowNumber=42,
                  kCGWindowBounds=dict(X=2, Y=4, Width=900, Height=750))
    assert _window_id([window], 5, rect) == 42
    assert not _window_id([window], 6, rect)
    assert not _window_id([window], 5, Rect(3, 4, 900, 750))
    assert not _window_id([window, dict(window, kCGWindowNumber=43)], 5, rect)
    assert not _window_id([dict(window, kCGWindowLayer=1)], 5, rect)


def test_dot_requires_both_lists_and_identical_current_pixels(header, tmp_path):
    pic, result, box, _ = header
    path = tmp_path / "read.png"
    proof = title_reference(result)
    assert recognize_title(pic, path) == "甲・乙"
    pic.info["different_metadata"] = "ignored"
    assert recognize_title(pic, path, proof) == result.chat_name
    box.text = "甲・丙"
    assert recognize_title(pic, path, proof) != result.chat_name
    box.text = "甲・乙"
    pic.putpixel((400, 20), (1, 1, 1))
    assert recognize_title(pic, path, proof) == ""


@pytest.mark.parametrize("case", ["missing", "duplicate", "similar", "wrong_local", "local_duplicate",
                                  "cached", "no_frame", "no_divider", "multiple", "clipped"])
def test_title_cannot_be_rescued_by_a_similar_name(header, tmp_path, case):
    pic, result, box, ocr = header
    info = result.debug_info
    if case == "missing":
        info["api_chat_list"] = []
    if case in ("duplicate", "similar"):
        info["api_chat_list"].append({"nickname": "甲·乙" if case == "duplicate" else "甲・乙"})
        box.text = result.chat_name
    if case == "wrong_local":
        info["layout_chat_list_nicknames"] = ["甲・丙"]
    if case == "local_duplicate":
        info["layout_chat_list_nicknames"].append("甲·乙")
    if case == "cached":
        result.messages = []
    if case == "no_frame":
        result.screenshot_path = ""
    if case == "no_divider":
        pic.paste("white", (0, 0, 330, 52))
    if case == "multiple":
        ocr.return_value = [box, box]
    if case == "clipped":
        box.bbox = Rect(0, 12, 120, 20)
    assert recognize_title(pic, tmp_path / "read.png", title_reference(result)) != result.chat_name


def test_retry_reference_cannot_leak_to_another_call(header, monkeypatch):
    _, result, _, _ = header
    sender = WeChatMessageSender()
    proof = title_reference(result)
    monkeypatch.setattr(sender, "_read_chat_title",
                        lambda: "甲·乙" if sender._title_reference is proof else "甲・乙")
    assert sender.target_matches("甲·乙", reference=proof)
    assert not sender.target_matches("甲·乙")
    assert not sender.target_matches("甲·丙", reference=proof)
