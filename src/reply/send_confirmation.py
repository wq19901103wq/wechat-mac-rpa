"""Match pending replies to new self bubbles from the normal WeChat read."""

from collections import defaultdict
from contextlib import closing
import json
import re

from src.models.base import SenderType
from src.reply.sent_ledger import in_confirmation_window
from src.utils.chat_utils import _chat_name_key


def _bubble_key(text):
    return re.sub(r"(?<=[\u3400-\u9fff]) (?=[A-Za-z])", "", text)


def send_context(result, text):
    key = _bubble_key(text)
    if not result.messages or any(
        m.sender_type == SenderType.SELF and _bubble_key(m.text) == key for m in result.messages
    ):
        return {}
    last = result.messages[-1]
    return dict(target=_chat_name_key(result.chat_name),
                account=last.account, room=last.chatroom_id)


def confirmed_batches(db, chat_name, result, new_self):
    title = _chat_name_key(result.chat_name)
    if not title or "..." in title:
        return
    with closing(db._get_conn()) as conn:
        rows = conn.execute(
            """SELECT id, tick_id, send_results_json FROM tick_log
               WHERE chat_name=? AND is_group=? AND should_reply=1 AND send_success IS NULL
                 AND send_results_json IS NOT NULL AND created_at >= datetime('now','localtime','-5 minutes')""",
            (chat_name, int(result.is_group)),
        ).fetchall()
    candidates = defaultdict(list)
    for row_id, tick_id, raw in rows:
        items = json.loads(raw)
        for index, item in enumerate(items):
            if item.get("status") == "unconfirmed" and item.get("target") == title:
                candidates[_bubble_key(item["text"])].append((row_id, tick_id, items, index))

    changed = {}
    for bubble in new_self:
        key = _bubble_key(bubble.text)
        matches = candidates.get(key, [])
        if (len(matches) != 1 or not bubble.text.strip() or bubble.message_type != "text"
                or bubble.sender_type != SenderType.SELF or _chat_name_key(bubble.chat_name) != title):
            continue
        row_id, tick_id, items, index = matches[0]
        item = items[index]
        if (item["text"] not in (bubble.text, key)
                or item.get("account") != bubble.account or item.get("room") != bubble.chatroom_id
                or not in_confirmation_window(item.get("submitted_at"), bubble.observed_at)):
            continue
        visible = [msg for msg in result.messages
                   if msg.sender_type == SenderType.SELF and _bubble_key(msg.text) == key]
        if len(visible) != 1 or visible[0] is not bubble:
            continue
        item.update(status="sent", confirmed_at=bubble.observed_at)
        changed.setdefault(row_id, (tick_id, items, []))[2].append(index)
    for row_id, (tick_id, items, indices) in changed.items():
        yield row_id, tick_id, items, indices
