"""Persist DH decisions and per-message delivery evidence in tick_log."""

import json
from contextlib import contextmanager
from dataclasses import asdict

from src.models.base import ChatMessage, PerceptionResult
from src.reply.digital_human import DigitalHumanReplyGenerator
from src.reply.send_confirmation import confirmed_batches
from src.reply.sent_ledger import confirmed_send


@contextmanager
def _connection(logger):
    from src.badcase.case_db import get_db

    conn = get_db()._get_conn()
    try:
        yield conn
        conn.commit()
    finally:
        try:
            conn.close()
        except Exception as exc:
            logger.warning("close tick_log connection failed: %s", exc)


def _messages_json(messages: list[ChatMessage]) -> str:
    rows = []
    for message in messages:
        row = asdict(message)
        row["sender_type"] = message.sender_type.value
        row.pop("source_elements", None)
        rows.append(row)
    return json.dumps(rows, ensure_ascii=False, default=str)


def record_generation(logger, *, session_id: str, tick_id: int, chat_name: str,
                      frame: PerceptionResult, history: list[ChatMessage], unread: list[ChatMessage],
                      generator: DigitalHumanReplyGenerator, results: list[dict]) -> int | None:
    try:
        with _connection(logger) as conn:
            cursor = conn.execute(
                """INSERT INTO tick_log (
                    session_id, tick_id, chat_name, is_group, messages_count, new_messages_count,
                    system_prompt, user_prompt, raw_response, tool_calls_json,
                    session_input_messages_json, session_output_unreplied_json,
                    should_reply, replies_sent_json, send_results_json, send_success, screenshot_path
                ) VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, '[]', ?, ?, ?, '[]', ?, NULL, ?)""",
                (session_id, tick_id, chat_name, int(frame.is_group), len(history), len(unread),
                 generator.last_user_prompt, generator.last_raw_response,
                 _messages_json(history[-50:]), _messages_json(unread),
                 int(bool(results)), json.dumps(results, ensure_ascii=False), frame.screenshot_path or ""),
            )
            return cursor.lastrowid
    except Exception as exc:
        logger.warning("tick_log 写入失败: %s", exc)
        return None


def update_send_result(logger, row_id: int | None, results: list[dict]) -> bool:
    if row_id is None:
        return False
    try:
        sent = [item["text"] for item in results if confirmed_send(item)]
        success = None
        if len(sent) == len(results):
            success = 1
        elif (not any(item["status"] == "unconfirmed" for item in results)
              and any(item["status"] in ("failed", "skipped") for item in results)):
            success = 0
        with _connection(logger) as conn:
            cursor = conn.execute(
                """UPDATE tick_log SET send_results_json=?, replies_sent_json=?, send_success=? WHERE id=?""",
                (json.dumps(results, ensure_ascii=False), json.dumps(sent, ensure_ascii=False), success, row_id),
            )
            return cursor.rowcount == 1
    except Exception as exc:
        logger.warning("tick_log 发送结果更新失败: %s", exc)
        return False


def confirm_pending(logger, chat_name: str, frame: PerceptionResult, new_self: list[ChatMessage]) -> None:
    try:
        from src.badcase.case_db import get_db

        for row_id, tick_id, items, indices in confirmed_batches(get_db(), chat_name, frame, new_self):
            if update_send_result(logger, row_id, items):
                for index in indices:
                    logger.log_send_confirmation(tick_id, row_id, index, items[index]["confirmed_at"])
    except Exception as exc:
        logger.warning("确认微信回复失败，保留待确认状态: %s", exc)
