"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.ocr.vision_ocr import OCRElement as OCRElement
    from wechat_reader.ocr.vision_ocr import VisionOCR as VisionOCR
    from wechat_reader.ocr.vision_ocr import VisionOCREngine as VisionOCREngine

sys.modules[__name__] = import_module("wechat_reader.ocr.vision_ocr")
