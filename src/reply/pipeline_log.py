"""Private, durable reply-step records shared with the DH stdio worker."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from enum import Enum
import importlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock
import time
import uuid


_current = ContextVar("reply_pipeline_context", default=None)
_default_db = Path(__file__).resolve().parents[2] / "data/reply_traces/trace.db"
_excluded = {"headers", "authorization", "api_key", "apikey", "api-key", "x-api-key", "password", "access_token",
             "refresh_token", "reasoning_content", "last_thinking", "source_elements"}


def _safe(value):
    if is_dataclass(value) and not isinstance(value, type):
        return _safe({field.name: getattr(value, field.name) for field in fields(value)
                      if field.name not in _excluded})
    if isinstance(value, dict):
        return {str(key): _safe(item) for key, item in value.items()
                if str(key).lower() not in _excluded}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value if not isinstance(item, dict)
                or item.get("type") not in ("thinking", "redacted_thinking")]
    if isinstance(value, Enum):
        return _safe(value.value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, str):
        value = re.sub(r"(?i)(bearer\s+)[\w.\-]+", r"\1[redacted]", value)
        value = re.sub(r"(?i)((?:api[_-]?key|access_token|refresh_token|password)[\"']?\s*[:=]\s*[\"']?)[^\s,\"'}]+",
                       r"\1[redacted]", value)
        return re.sub(r"\bsk-[A-Za-z0-9_-]{8,}", "[redacted]", value)
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return f"<{type(value).__name__}>"


def _json(value):
    try:
        return json.dumps(_safe(value), ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"logging_error": type(exc).__name__})


def _write(sql, parameters):
    connection = None
    try:
        path = Path(os.environ.get("WECHAT_REPLY_TRACE_DB", str(_default_db))).resolve()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        path.chmod(0o600)
        connection = sqlite3.connect(path, timeout=0.25)
        connection.execute("""CREATE TABLE IF NOT EXISTS reply_steps (
            step_id TEXT PRIMARY KEY, trace_id TEXT NOT NULL, parent_step_id TEXT,
            session_id TEXT, tick_id INTEGER, kind TEXT NOT NULL,
            started_at REAL NOT NULL, ended_at REAL, status TEXT NOT NULL,
            request_json TEXT, result_json TEXT, error_json TEXT, process_id INTEGER)""")
        connection.execute("CREATE INDEX IF NOT EXISTS reply_steps_trace ON reply_steps(trace_id, started_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS reply_steps_tick ON reply_steps(session_id, tick_id)")
        connection.execute(sql, parameters)
        connection.commit()
    except Exception as exc:
        logging.getLogger(__name__).warning("回复步骤数据库写入失败：%s", type(exc).__name__)
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception as exc:
                logging.getLogger(__name__).warning("回复步骤数据库关闭失败：%s", type(exc).__name__)


def context():
    return dict(_current.get() or {})


@contextmanager
def bind(value):
    token = _current.set(value or None)
    try:
        yield
    finally:
        _current.reset(token)


class _Step:
    def __init__(self, kind, request, *, session_id=None, tick_id=None):
        parent = context()
        self.identity = dict(trace_id=parent.get("trace_id") or uuid.uuid4().hex,
            step_id=uuid.uuid4().hex,
            session_id=session_id if session_id is not None else parent.get("session_id"),
            tick_id=tick_id if tick_id is not None else parent.get("tick_id"))
        self.result = None
        self.status = "ok"
        _write("INSERT INTO reply_steps VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            self.identity["step_id"], self.identity["trace_id"], parent.get("step_id"),
            self.identity["session_id"], self.identity["tick_id"], kind, time.time(), None,
            "running", _json(request), None, None, os.getpid()))

    def finish(self, *, result=None, error=None, status="ok"):
        _write("UPDATE reply_steps SET ended_at=?, status=?, result_json=?, error_json=? WHERE step_id=?",
               (time.time(), status, _json(result), _json(error), self.identity["step_id"]))


@contextmanager
def step(kind, request, *, session_id=None, tick_id=None):
    record = _Step(kind, request, session_id=session_id, tick_id=tick_id)
    with bind(record.identity):
        try:
            yield record
        except BaseException as exc:
            record.finish(result=record.result, error=dict(type=type(exc).__name__, message=str(exc)),
                          status="failed")
            raise
        else:
            record.finish(result=record.result, status=record.status)


def note(kind, result, *, status="ok"):
    _Step(kind, None).finish(result=result, status=status)


@contextmanager
def capture_native(tracing=None):
    if tracing is None:
        try:
            tracing = importlib.import_module("src.infrastructure.tracing")
        except ModuleNotFoundError:
            yield
            return
    variable = getattr(tracing, "_sink", None)
    if variable is None or getattr(variable.get(), "_reply_pipeline_sink", False):
        yield
        return
    previous, pending, lock = variable.get(), [], Lock()

    def capture(event):
        if previous is not None:
            previous(event)
        try:
            with lock:
                if event is not None:
                    record = _Step(event["kind"], event.get("request"))
                    if event.get("status") == "running":
                        pending.append((event, record))
                    else:
                        record.finish(result=event.get("data", event.get("response")),
                                      error=event.get("error"), status=event.get("status", "ok"))
                for item in pending[:]:
                    event, record = item
                    if event.get("status") != "running":
                        record.finish(result=event.get("response"), error=event.get("error"),
                                      status=event["status"])
                        pending.remove(item)
        except Exception as exc:
            logging.getLogger(__name__).warning("回复原生追踪记录失败：%s", type(exc).__name__)

    capture._reply_pipeline_sink = True
    token = variable.set(capture)
    try:
        yield
    finally:
        variable.reset(token)
