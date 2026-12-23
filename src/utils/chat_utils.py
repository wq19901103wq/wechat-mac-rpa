"""Compatibility alias for the shared WeChat reader."""
import re
import sys
import unicodedata
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.utils.chat_utils import _is_group_chat_name as _is_group_chat_name
    from wechat_reader.utils.chat_utils import _normalize_chat_name as _normalize_chat_name
    from wechat_reader.utils.chat_utils import _safe_filename as _safe_filename


_chat_utils = import_module("wechat_reader.utils.chat_utils")

# wechat-reader pin (a3389af) 不含 _chat_names_match/_chat_name_key（仅存在于本地工作树，
# 未推送）；消费方（bot/测试）依赖它们，库缺失时用与本地版本一致的等价实现补齐。
try:
    getattr(_chat_utils, "_chat_names_match")
except AttributeError:

    def _chat_name_key(name: str) -> str:
        """比较可见聊天名，保留名字本身的数字前缀。"""
        name = unicodedata.normalize("NFKC", name or "").replace("–", "—")
        name = re.sub(r"\s+", "", name)
        return re.sub(r"\(\d+\)$", "", name)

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

    setattr(_chat_utils, "_chat_name_key", _chat_name_key)
    setattr(_chat_utils, "_chat_names_match", _chat_names_match)

sys.modules[__name__] = _chat_utils
