from PIL import Image, ImageDraw
import pytest

from src.layout.layout_parser import LayoutParser
from src.layout.profile import PROFILE_WECHAT_MAC_1760X1280
from src.models.base import OCRTextElement, Point, Rect
from src.perception.smart_pipeline import SmartPerceptionPipeline


@pytest.mark.parametrize("scale", [1.0, 1.25, 2.0])
@pytest.mark.parametrize("avatar,badge,expected", [
    ("red", "", ""),
    ("blue", "dot", "1"),
    ("red", "number", "7"),
    ("blue", "", ""),
])
def test_avatar_color_does_not_create_unread(tmp_path, scale, avatar, badge, expected):
    image = Image.new("RGB", (int(1760 * scale), int(1280 * scale)), "#eeeeee")
    draw = ImageDraw.Draw(image)

    def box(coords):
        return tuple(int(value * scale) for value in coords)

    draw.rectangle(box((95, 190, 162, 257)), fill="#ed4040" if avatar == "red" else "#1688ee")
    if badge:
        draw.ellipse(box((153, 181, 171, 199)), fill="#ff4040")
    path = tmp_path / "chat-list.png"
    image.save(path)
    rect = Rect(*box((180, 200, 160, 24)))
    elements = [OCRTextElement("示例群", rect,
                               Point(rect.x + rect.width // 2, rect.y + rect.height // 2), 1.0)]
    if badge == "number":
        rect = Rect(*box((158, 185, 8, 12)))
        elements.append(OCRTextElement("7", rect,
                                       Point(rect.x + rect.width // 2, rect.y + rect.height // 2), 1.0))

    layout = LayoutParser(PROFILE_WECHAT_MAC_1760X1280).parse(elements, str(path))

    assert [(row.nickname, row.unread_count) for row in layout.chat_list_items] == [("示例群", expected)]
    pipeline = object.__new__(SmartPerceptionPipeline)
    merged = pipeline._merge_chat_list(
        layout.chat_list_items, [{"nickname": "示例群", "unread_count": ""}],
    )
    assert [(row.nickname, row.unread_count) for row in merged] == [("示例群", expected)]
