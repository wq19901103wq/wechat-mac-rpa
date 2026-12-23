"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.layout.layout_parser import LayoutParser, TIMESTAMP_PATTERNS, UILayout

sys.modules[__name__] = import_module("wechat_reader.layout.layout_parser")
