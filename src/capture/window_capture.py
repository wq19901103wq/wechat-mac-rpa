"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.capture.window_capture import CaptureResult as CaptureResult
    from wechat_reader.capture.window_capture import WeChatNotReadyError as WeChatNotReadyError
    from wechat_reader.capture.window_capture import WindowCapture as WindowCapture
    from wechat_reader.capture.window_capture import WindowNotFoundError as WindowNotFoundError

sys.modules[__name__] = import_module("wechat_reader.capture.window_capture")
