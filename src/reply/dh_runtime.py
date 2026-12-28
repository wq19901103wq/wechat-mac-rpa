"""Persistent stdio bridge to the configured DH checkout."""

from collections import Counter
import json
import logging
import os
from pathlib import Path
import queue
import signal
import subprocess  # nosec B404
import sys
import time
from threading import Lock, Thread
import uuid

from . import pipeline_log


_logger = logging.getLogger(__name__)
_health = logging.getLogger("src.runtime.retrieval")
_LIMIT = 16 * 1024 * 1024
_RETRIEVAL_SOURCES = ("web", "history", "self", "wiki", "browse")
_LOCAL_SOURCES = ("history", "self", "wiki")
_RETRIEVAL_STAGES = ("focus", "lookup", "investigate", "filter", "brief", "examples", "preserve",
                     "page", "follow", "revision", "local_lookup", "web_search", "browse_url", "score")
_ISSUE_CAUSES = ("timeout", "connection", "http", "access_denied", "invalid_response", "quote_outside_excerpt",
                 "unverified_evidence", "invalid_action", "missing_reason", "unavailable",
                 "budget", "invalid_query", "ineligible", "no_passages", "empty", "model", "score_missing")
_CITED = {"history", "web", "self", "wiki", "chat", "base", "none"}


class WorkerRequestError(RuntimeError):
    def __init__(self, remote_type):
        self.remote_type = remote_type
        super().__init__("DH worker 失败：" + str(remote_type))


class _RemoteClient:
    def __init__(self, runtime, name, model):
        self.runtime, self.name, self.model_name = runtime, name, model

    def chat(self, messages, **kwargs):
        return self.runtime.call("chat", client=self.name, messages=messages, kwargs=kwargs)


# 审查/闲聊类操作比 draft 更快，给更短的超时，避免下游挂起拖住整个主循环 10 分钟
REVIEW_TIMEOUT_SECONDS = 300


class WorkerRuntime:
    def __init__(self, repository, instance, *, timeout, instances_root, settings_file=None, env_file=None,
                 generator_ref=None, data_ref=None, sent_replies_db=None, source_chat_ids=None,
                 sent_replies_history_db=None, online_lookup=None, review_client=None):
        self.timeout = timeout
        self._lock = Lock()
        self._responses = queue.Queue()
        self._process = None
        python = repository / ".venv/bin/python"
        command = [str(python) if python.is_file() else sys.executable,
                   "-u", str(Path(__file__).with_name("dh_worker.py")),
                   "--repository", str(repository)]
        config = dict(instance=instance, instances_root=str(instances_root), env_file=str(env_file),
            settings_file=str(settings_file) if settings_file is not None else None,
            generator=generator_ref, data=data_ref,
            sent_replies_db=str(sent_replies_db) if sent_replies_db is not None else None,
            sent_replies_history_db=str(sent_replies_history_db) if sent_replies_history_db is not None else None,
            source_chat_ids=source_chat_ids, online_lookup=online_lookup, review_client=review_client)
        try:
            # The configured interpreter launches our bundled worker without a shell. Messages use stdin.
            self._process = subprocess.Popen(command, cwd=repository, stdin=subprocess.PIPE,  # nosec B603
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
            Thread(target=self._read, args=(self._process.stdout,), daemon=True).start()
            Thread(target=self._logs, args=(self._process.stderr,), daemon=True).start()
            self._send(dict(operation="initialize", protocol=1, config=config))
            ready = self._receive()
            if ready.get("type") != "ready" or ready.get("protocol") != 1:
                raise RuntimeError("DH worker 初始化协议不符")
            self.binding = ready["binding"]
            self._retrieval_rounds: Counter[tuple[str, str]] = Counter()
            self.source = ready["source"]
            self.client_identity = ready["client_identity"]
            self.clients = {key: _RemoteClient(self, key, model)
                for key, model in ready["models"].items()}
            reply_pipeline = self.binding.get("reply_pipeline")
            provider = reply_pipeline.get("retrieval_provider") if isinstance(reply_pipeline, dict) else None
            provider = provider if provider == "kimi-code-v1" else "undeclared"
            _logger.info("DH worker ready pid=%s source=%s data=%s sent_replies=%s "
                         "bound=%s retrieval_backend=%s legacy_lookup=%s",
                         self._process.pid, self.source, self.binding.get("data"), self.binding.get("sent_replies"),
                         isinstance(reply_pipeline, dict), provider, bool(self.binding.get("online_lookup")))
            if isinstance(reply_pipeline, dict) and provider == "undeclared":
                _health.warning("DH retrieval backend undeclared in bound pipeline, check web configuration")
        except BaseException:
            self.close()
            raise

    def _read(self, stream):
        try:
            with stream:
                while line := stream.readline(_LIMIT + 1):
                    if len(line) > _LIMIT or not line.endswith(b"\n"):
                        raise ValueError("DH worker 输出超过协议限制")
                    self._responses.put(json.loads(line))
            self._responses.put(RuntimeError("DH worker 已退出"))
        except Exception as exc:
            self._responses.put(exc)

    def _logs(self, stream):
        with stream:
            for line in stream:
                _logger.info("DH worker: %s", line.decode("utf-8", errors="replace").rstrip())

    def _receive(self, timeout=None):
        try:
            result = self._responses.get(timeout=self.timeout if timeout is None else timeout)
        except queue.Empty as exc:
            self.close()
            raise TimeoutError("DH worker 请求超时") from exc
        if isinstance(result, Exception):
            self.close()
            raise result
        if not isinstance(result, dict):
            self.close()
            raise ValueError("DH worker 返回无效协议对象")
        return result

    def _send(self, payload):
        line = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode() + b"\n"
        if len(line) > _LIMIT:
            raise ValueError("DH worker 输入超过协议限制")
        self._process.stdin.write(line)
        self._process.stdin.flush()

    @property
    def closed(self) -> bool:
        return self._process is None or self._process.poll() is not None

    def call(self, operation, *, timeout=None, **payload):
        with self._lock, pipeline_log.step("bridge." + operation, payload) as record:
            if self.closed:
                raise RuntimeError("DH worker 已关闭")
            request_id = uuid.uuid4().hex
            self._send(dict(id=request_id, operation=operation,
                            pipeline_context=pipeline_log.context(), **payload))
            wait = self.timeout if timeout is None else timeout
            deadline = time.monotonic() + wait
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.close()
                    raise TimeoutError("DH worker 请求超时")
                response = self._receive(remaining)
                if response.get("id") != request_id:
                    if response.get("type") == "error" and response.get("id") is None:
                        # 协议流层面的外来错误（如上游坏行重同步后的告警）：
                        # 不销毁 worker，继续等待本请求的响应
                        continue
                    self.close()
                    raise ValueError("DH worker 响应请求不符")
                if response.get("type") == "error":
                    raise WorkerRequestError(response.get("error"))
                record.result = response["result"]
                return response["result"]

    def draft(self, request, *, review=None):
        options = {}
        if request["input"].get("kind") == "observed":
            options["draft_deadline"] = time.monotonic() + self.timeout
        try:
            result = self.call("draft", request=request, review=review, **options)
        except (WorkerRequestError, TimeoutError) as exc:
            reason = exc.remote_type if isinstance(exc, WorkerRequestError) else "TimeoutError"
            known = ("TimeoutError", "LLMError", "StageInvalid", "ConfigError", "DraftRejected", "MaterialAccessDenied")
            _health.warning("DH draft failed reason=%s", reason if reason in known else "unknown")
            raise
        self._log_retrieval(result, request["input"].get("chat_type"))
        return result

    def _log_retrieval(self, result, chat_type=None):
        kind = chat_type if chat_type in ("group", "private") else "unknown"
        pipeline = result.get("pipeline") if isinstance(result, dict) else None
        retrieval = pipeline.get("retrieval") if isinstance(pipeline, dict) else None
        if not isinstance(retrieval, dict):
            binding = self.binding.get("reply_pipeline")
            if (isinstance(binding, dict) and binding.get("retrieval_provider") == "kimi-code-v1"
                    and not (isinstance(pipeline, dict) and pipeline.get("stage") == "base")):
                _health.warning("DH retrieval telemetry missing")
            return
        issues = retrieval.get("issues")
        if isinstance(issues, list):
            for issue in issues:
                if not isinstance(issue, dict):
                    continue
                stage, origin = issue.get("stage"), issue.get("origin")
                cause, code = issue.get("cause"), issue.get("http")
                _health.warning("DH retrieval issue origin=%s stage=%s cause=%s http=%s kind=%s",
                                origin if origin in ("internal", "external", "unknown") else "unknown",
                                stage if stage in _RETRIEVAL_STAGES else "unknown",
                                cause if cause in _ISSUE_CAUSES else "unknown",
                                code if type(code) is int and 400 <= code < 600 else "-", kind)
        raw_sources = retrieval.get("sources")
        if not isinstance(raw_sources, dict):
            _health.warning("DH retrieval source counters missing")
            return
        sources = {}
        for name in _RETRIEVAL_SOURCES:
            raw = raw_sources.get(name, {})
            metrics = ("calls", "hits", "errors", "skipped", "to_writer")
            if not isinstance(raw, dict) or any(type(raw.get(k)) is not int or raw[k] < 0 for k in metrics):
                _health.warning("DH retrieval invalid counters source=%s kind=%s", name, kind)
                return
            sources[name] = {key: raw[key] for key in metrics}
        writer_called = retrieval.get("writer_called") is True
        cited_value = retrieval.get("cited")
        cited = cited_value if isinstance(cited_value, str) and cited_value in _CITED else "none"
        _logger.info("DH retrieval kind=%s cited=%s writer_called=%s sources=%s", kind, cited, writer_called, sources)
        stage = pipeline.get("failed_stage") or pipeline.get("budget_stage")
        if pipeline.get("budget_hit") or stage:
            _health.warning("DH retrieval pipeline interrupted stage=%s kind=%s writer_called=%s",
                            stage if stage in _RETRIEVAL_STAGES else "unknown", kind, writer_called)
        elif retrieval.get("filter_error") is True:
            _health.warning("DH retrieval filter failed kind=%s", kind)
        for name, counts in sources.items():
            if counts["errors"]:
                _health.warning("DH retrieval source error source=%s errors=%d kind=%s", name, counts["errors"], kind)

        browse = sources["browse"]
        browse_empty = max(0, browse["calls"] - browse["skipped"] - browse["errors"] - browse["hits"])
        if browse["skipped"] or browse_empty:
            _health.warning("DH retrieval browse incomplete kind=%s calls=%d skipped=%d errors=%d hits=%d empty=%d",
                            kind, browse["calls"], browse["skipped"], browse["errors"],
                            browse["hits"], browse_empty)

        def streak(metric, failed, limit, message):
            key = (kind, metric)
            rounds = self._retrieval_rounds
            rounds[key] = rounds[key] + 1 if failed else 0
            if rounds[key] == limit:
                _health.warning("DH retrieval %s kind=%s", message, kind)

        web = sources["web"]
        if web["calls"] or writer_called:
            streak("not_planned", not web["calls"], 10, "no web queries in 10 drafting rounds")
        if web["calls"] > web["skipped"] and not web["errors"]:
            streak("empty", not web["hits"], 3, "web empty for 3 effective rounds")
        if writer_called and web["hits"]:
            streak("web", not web["to_writer"], 5, "web hits not passed to writer for 5 rounds")
        if writer_called and any(sources[name]["hits"] for name in _LOCAL_SOURCES):
            streak("local", not any(sources[name]["to_writer"] for name in _LOCAL_SOURCES), 5,
                   "local hits not passed to writer for 5 rounds")

    def review(self, client, *, review_started=None, **review):
        timeout = min(self.timeout, REVIEW_TIMEOUT_SECONDS)
        options = {}
        if review.get("direct_context") and review["online_input"].get("kind") == "observed":
            started = review_started if review_started is not None else time.monotonic()
            options["review_deadline"] = started + timeout
            if review_started is not None:
                timeout = max(0.0, min(timeout, options["review_deadline"] - time.monotonic()))
        return self.call("review", timeout=timeout, client=client, review=review, **options)

    def close(self):
        process, self._process = self._process, None
        if process is None:
            return
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=2)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
