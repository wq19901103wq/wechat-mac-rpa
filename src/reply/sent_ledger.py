"""Read confirmed sends for DH history eligibility, without display-name matching."""

from datetime import datetime
import json
import logging
import math
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo


def in_confirmation_window(submitted, observed):
    return (type(submitted) in (int, float) and type(observed) in (int, float)
            and 0 < submitted < observed and observed - submitted <= 120)


def confirmed_send(item):
    return item.get("status") == "sent" and in_confirmation_window(
        item.get("submitted_at"), item.get("confirmed_at"))


def _observation(message):
    basis = "observed_at" if message.get("observed_at") is not None else "create_time"
    observed = message.get(basis)
    role = message.get("sender_type")
    if (type(observed) not in (int, float) or not math.isfinite(observed) or observed <= 0
            or not isinstance(message.get("text"), str) or not message["text"]
            or not isinstance(message.get("sender"), str) or not message["sender"]
            or role not in ("self", "other")):
        return None
    if "is_self" in message and message["is_self"] is not (role == "self"):
        return None
    return basis, observed, message["text"], message["sender"], role == "self"


def _history_index(database):
    if database is None:
        return {}
    connection = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        index = {}
        rows = connection.execute("SELECT m.observed_at, m.create_time, m.content, m.sender_display_name, "
            "m.is_self, c.chatroom_id FROM messages m JOIN chatrooms c ON m.chatroom_id = c.id")
        for observed, created, content, sender, is_self, identity in rows:
            if is_self in (0, 1):
                key = _observation(dict(observed_at=observed, create_time=created, text=content,
                    sender=sender, sender_type="self" if is_self else "other"))
                if key is not None:
                    index.setdefault(key, set()).add(identity)
        return index
    finally:
        connection.close()


def _no_send_sql(columns):
    # Only the explicit modern no-reply state is terminal. Legacy rows may still
    # receive a send UPDATE, even when their current replies are empty.
    if not {"should_reply", "send_results_json"} <= columns:
        return "0"
    return ("(should_reply = 0 AND send_success IS NULL "
            "AND replies_sent_json = '[]' AND send_results_json IS NULL)")


def _extend_history(index, database, sources):
    connection = sqlite3.connect(database, uri=True)
    try:
        wanted = set()
        columns = {row[1] for row in connection.execute("PRAGMA table_info(tick_log)")}
        # _no_send_sql selects one of two constant predicates for the local schema.
        for (raw,) in connection.execute(
                "SELECT session_input_messages_json FROM tick_log "  # nosec B608
                f"WHERE NOT COALESCE({_no_send_sql(columns)}, 0) "
                "AND (send_success IS NULL OR replies_sent_json != '[]' "
                "OR id = (SELECT MAX(id) FROM tick_log))"):
            try:
                messages = json.loads(raw)
            except (ValueError, TypeError):
                continue
            if isinstance(messages, list):
                wanted.update(key for message in messages if isinstance(message, dict)
                              if (key := _observation(message)) is not None)
    finally:
        connection.close()
    sources.check()
    with sources.files[0].open() as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            basis = {None: 'create_time', 'recorded': 'create_time',
                     'first_observed': 'observed_at'}.get(row.get('time_basis'))
            identity = row.get('source_chat_id')
            if basis is None or type(row.get('is_self')) is not bool or not isinstance(identity, str) or not identity:
                continue
            key = _observation(dict(text=row.get('text'), sender=row.get('sender'),
                sender_type='self' if row['is_self'] else 'other', **{basis: row.get('timestamp')}))
            if key in wanted:
                index.setdefault(key, set()).add(identity)
    sources.check()


def _row_evidence(created, inputs, replies, mapping, history):
    inputs, replies = json.loads(inputs), json.loads(replies)
    if not isinstance(inputs, list) or not isinstance(replies, list):
        raise ValueError("发送记录格式无效")
    if any(not isinstance(reply, str) or not reply.strip() for reply in replies):
        raise ValueError("已发送回复必须是非空文本")
    identities = [m.get("chatroom_id") for m in inputs if isinstance(m, dict) and m.get("chatroom_id")]
    if any(not isinstance(identity, str) for identity in identities):
        raise ValueError("发送记录的聊天 ID 无效")
    identities = set(identities)
    for message in inputs:
        if isinstance(message, dict):
            identities.update(history.get(_observation(message), ()))
    sources = {mapping.get(identity, identity if not identity.startswith("_chats_") else None)
               for identity in identities}
    if len(sources) != 1 or None in sources:
        return []
    timestamp = datetime.fromisoformat(created)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    sent_at = timestamp.timestamp()
    if not math.isfinite(sent_at) or sent_at <= 0:
        raise ValueError("发送记录时间无效")
    source = sources.pop()
    return [dict(source_chat_id=source, timestamp=sent_at, text=reply) for reply in replies]


class SentReplyLedger:
    """Follow the bot's serial insert/send/update cycle, overlapping its latest tick."""

    def __init__(self, database, source_chat_ids=None, *, history_database=None, history_sources=None):
        mapping = {} if source_chat_ids is None else source_chat_ids
        if not isinstance(mapping, dict) or any(
            not isinstance(k, str) or not k or not isinstance(v, str) or not v
            for k, v in mapping.items()):
            raise ValueError("发送记录的聊天 ID 映射无效")
        self.mapping = dict(mapping)
        self.history = _history_index(history_database)
        self.database = Path(database).resolve().as_uri() + "?mode=ro"
        if history_sources is not None:
            _extend_history(self.history, self.database, history_sources)
        self.cursor = 0
        self._frontier = set()
        # 预写未终结行（排除明确无需回复的现代行）：游标已越过但结果可能稍后 UPDATE 进来，
        # 需要按 id 复认，避免已送达的回复丢失于 DH 历史
        self._pending: dict[int, set] = {}

    def _emit_row(self, identity, created, inputs, replies, *, success, results):
        try:
            positions = None
            if results:
                items = json.loads(results)
                if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
                    return []
                positions = [i for i, item in enumerate(items) if confirmed_send(item)]
                if [items[i].get("text") for i in positions] != json.loads(replies):
                    return []
            elif success is None:
                return []
            evidence = _row_evidence(created, inputs, replies, self.mapping, self.history)
            return enumerate(evidence) if positions is None else zip(positions, evidence)
        except (ValueError, TypeError, OverflowError, OSError):
            logging.getLogger(__name__).warning("跳过无效发送记录 id=%s", identity)
            return []

    def read(self):
        evidence = []
        connection = sqlite3.connect(self.database, uri=True)
        try:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(tick_log)")}
            detail = "send_results_json" if "send_results_json" in columns else "NULL"
            no_send_sql = _no_send_sql(columns)
            pending = sorted(self._pending)
            marks = ",".join("?" * len(pending))
            include_pending = f" OR id IN ({marks})" if pending else ""
            # Schema fragments are fixed above. Pending IDs use placeholders.
            rows = connection.execute(
                "SELECT id, created_at, "  # nosec B608
                "CASE WHEN replies_sent_json != '[]' THEN session_input_messages_json END, "
                "replies_sent_json, send_success, "
                f"{detail}, {no_send_sql} FROM tick_log "
                f"WHERE id >= ?{include_pending} ORDER BY id", (self.cursor, *pending))
            for identity, created, inputs, replies, success, results, no_send in rows:
                emitted = self._pending.pop(identity, set())
                if identity == self.cursor:
                    emitted.update(self._frontier)
                if replies is not None and replies != '[]':
                    batch = self._emit_row(identity, created, inputs, replies, success=success, results=results)
                    for position, item in batch:
                        key = (position, item['source_chat_id'], item['timestamp'], item['text'])
                        if key not in emitted:
                            evidence.append(item)
                            emitted.add(key)
                if not no_send and success is None and results != '[]':
                    self._pending[identity] = emitted
                if identity >= self.cursor:
                    self.cursor, self._frontier = identity, emitted
            return sorted(evidence, key=lambda item: item['timestamp'])
        finally:
            connection.close()


def load_sent_replies(database, source_chat_ids=None, *, history_database=None):
    return SentReplyLedger(database, source_chat_ids, history_database=history_database).read()
