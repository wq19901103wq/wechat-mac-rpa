"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.utils.json_extractor import extract_json as extract_json

sys.modules[__name__] = import_module("wechat_reader.utils.json_extractor")
