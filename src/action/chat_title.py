"""Read the title of the focused WeChat window without reading other windows."""

import logging
from dataclasses import dataclass
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image

from src.utils.chat_utils import _chat_name_key


@dataclass(frozen=True)
class TitleReference:
    name: str
    ambiguous: bool = False
    area: Image.Image | None = None


def _window_id(windows, pid, rect):
    matches = []
    for window in windows:
        bounds = window.get("kCGWindowBounds", {})
        if (window.get("kCGWindowOwnerPID") == pid and window.get("kCGWindowLayer") == 0
                and tuple(bounds.get(k) for k in ("X", "Y", "Width", "Height"))
                == (rect.x, rect.y, rect.width, rect.height)):
            matches.append(window.get("kCGWindowNumber"))
    return matches[0] if len(matches) == 1 else None


def window_header(rect, path):
    import Quartz as q
    from AppKit import NSWorkspace
    from Foundation import NSURL

    session = q.CGSessionCopyCurrentDictionary()
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if (not session or session.get("CGSSessionScreenIsLocked") or app is None
            or app.bundleIdentifier() != "com.tencent.xinWeChat" or rect.height < 52):
        return False
    windows = q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly, q.kCGNullWindowID)
    window_id = _window_id(windows or [], app.processIdentifier(), rect)
    if not window_id:
        return False
    frame = q.CGWindowListCreateImage(((rect.x, rect.y), (rect.width, 52)),
        q.kCGWindowListOptionIncludingWindow, window_id, q.kCGWindowImageBoundsIgnoreFraming)
    if frame is None:
        return False
    dest = q.CGImageDestinationCreateWithURL(NSURL.fileURLWithPath_(str(path)), "public.png", 1, None)
    if not dest:
        return False
    q.CGImageDestinationAddImage(dest, frame, None)
    return q.CGImageDestinationFinalize(dest)


def _title_area(header):
    gray = np.asarray(header.convert("L"), dtype=np.int16)
    edges = np.abs(np.diff(gray, axis=1)) >= 5
    left, right = int(header.width * .18), int(header.width * .50)
    dividers = np.flatnonzero(edges[:, left:right].mean(axis=0) >= .90) + left + 1
    if len(dividers) != 1:
        return None
    return header.crop((int(dividers[0]) + 2, 0, int(header.width * .80), header.height))


def _dot_key(name):
    return _chat_name_key(name).replace("・", "·").replace("•", "·")


def title_reference(result):
    name = result.chat_name
    if not name or not result.messages or not result.debug_info:
        return None
    info = result.debug_info
    cloud = [item.get("nickname") for item in info.get("api_chat_list", [])
             if _dot_key(item.get("nickname")) == _dot_key(name)]
    local = [s for s in info.get("layout_chat_list_nicknames", []) if _dot_key(s) == _dot_key(name)]
    if len(cloud) > 1 or len(local) > 1:
        return TitleReference(name, ambiguous=True)
    if ("·" not in name or not result.window_rect or cloud != [name]
            or local != [name.replace("·", "・")]):
        return None
    try:
        with Image.open(result.screenshot_path) as image:
            scale = image.width / result.window_rect.width
            area = _title_area(image.crop((0, 0, image.width, round(52 * scale))).convert("RGB"))
        if area is not None:
            return TitleReference(name, area=area)
    except (OSError, ValueError, ZeroDivisionError):
        logging.getLogger(__name__).warning("未能读取本轮微信标题原图")
    return None


def recognize_title(header, path, reference=None):
    from wechat_reader.ocr.vision_ocr import VisionOCREngine

    area = _title_area(header)
    if area is None:
        return ""
    if reference is not None:
        original = reference.area
        if (reference.ambiguous or original is None or original.size != area.size
                or original.tobytes() != area.tobytes()):
            return ""
    area.save(path)
    items = VisionOCREngine().recognize(str(path))
    if len(items) != 1 or not items[0].text.strip():
        return ""
    box = items[0].bbox
    if (box.width <= 0 or box.height <= 0 or box.x < 2 or box.x > header.height
            or box.x + box.width >= area.width - 2
            or box.y < 2 or box.y + box.height >= area.height - 2):
        return ""
    text = items[0].text
    if reference is not None and text == reference.name.replace("·", "・"):
        return reference.name
    return text


def read_title(rect, reference=None):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "title.png"
        if not window_header(rect, path):
            return ""
        with Image.open(path) as image:
            header = image.convert("RGB")
        return recognize_title(header, path, reference)
