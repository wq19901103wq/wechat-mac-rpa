"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module

_chat_utils = import_module("wechat_reader.utils.chat_utils")

# wechat-reader pin (a3389af) 尚未包含 _chat_names_match（本地工作树已加，
# 未推送）；消费方（bot/测试）依赖它，库缺失时用与本地版本一致的等价实现补齐。
try:
    getattr(_chat_utils, "_chat_names_match")
except AttributeError:
    from wechat_reader.utils.chat_utils import _chat_name_key

    def _chat_names_match(left: str, right: str) -> bool:
        """完整名须相等；仅显式省略号允许按可见前缀比较。"""
        left, right = _chat_name_key(left), _chat_name_key(right)
        if not left or not right:
            return False
        if left == right:
            return True
        for shortened, other in ((left, right), (right, left)):
            if shortened.endswith("..."):
                prefix = shortened.rstrip(".")
                if prefix and other.startswith(prefix):
                    return True
        return False

    _chat_utils._chat_names_match = _chat_names_match

sys.modules[__name__] = _chat_utils