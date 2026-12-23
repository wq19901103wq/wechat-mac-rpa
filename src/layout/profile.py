"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.layout.profile import LayoutProfile, PROFILE_WECHAT_MAC_1760X1280

sys.modules[__name__] = import_module("wechat_reader.layout.profile")
