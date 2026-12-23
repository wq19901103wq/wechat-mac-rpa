"""Compatibility alias for the shared WeChat reader."""
import sys
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_reader.db.models import ChatMember as ChatMember
    from wechat_reader.db.models import Chatroom as Chatroom
    from wechat_reader.db.models import Message as Message

sys.modules[__name__] = import_module("wechat_reader.db.models")
