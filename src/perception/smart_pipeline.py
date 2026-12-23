"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.perception.smart_pipeline import SmartPerceptionPipeline as SmartPerceptionPipeline
    from wechat_reader.perception.smart_pipeline import _QwenAPIClient as _QwenAPIClient

sys.modules[__name__] = import_module("wechat_reader.perception.smart_pipeline")
