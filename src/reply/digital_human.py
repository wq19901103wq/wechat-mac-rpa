"""Shared-checkout digital-human drafts; this module has no sending capability."""

import hashlib
import json
import logging
from functools import partial
import math
import os
import time
import uuid
from pathlib import Path

from src.models.base import ChatMessage, SenderType, is_system_message
from src.reply.dh_runtime import WorkerRequestError, WorkerRuntime


_logger = logging.getLogger(__name__)
_ROOT = Path(__file__).resolve().parents[2]


def _load_runtime(repository):
    entry = repository / "src/generator/draft.py"
    if not entry.is_file():
        raise DigitalHumanError("digital-human 主仓库草稿入口缺失；检查 repository 配置")
    return partial(WorkerRuntime, repository)


class DigitalHumanError(RuntimeError):
    pass


def load_digital_human_config(path: Path | None = None) -> dict:
    path = path or _ROOT / "config/digital_human.json"
    if not path.is_file():
        raise DigitalHumanError("缺少 DH 本机配置；请复制 config/digital_human.json.example 为 config/digital_human.json 并填写实例")
    config = json.loads(path.read_text(encoding="utf-8"))
    repository = Path(config["repository"])
    if not repository.is_absolute():
        repository = _ROOT / repository
    result = {"repository": repository.resolve(), "instance": config["instance"],
              "timeout": config["timeout_seconds"]}
    if config.get("review_client") is not None:
        result["review_client"] = config["review_client"]
    for key in ("instances_root", "settings_file", "env_file", "sent_replies_db", "sent_replies_history_db"):
        if config.get(key):
            value = Path(config[key]).expanduser()
            result[key] = (value if value.is_absolute() else _ROOT / value).resolve()
    for key in ("generator_ref", "data_ref", "source_chat_ids", "direct_context", "online_lookup"):
        if config.get(key) is not None:
            result[key] = config[key]
    return result


def _message_text(message: ChatMessage) -> str:
    text = message.text
    if message.message_type != "text":
        label = {"image": "图片", "sticker": "表情包", "mixed": "图文",
                 "link_card": "链接卡片", "video": "视频", "file": "文件",
                 "voice": "语音", "emoji": "表情"}.get(message.message_type)
        if label is None:
            raise DigitalHumanError(f"未知消息类型：{message.message_type}")
        parts = [f"[{label}]"]
        if message.message_type in ("image", "mixed"):
            parts.append("图片描述和识别文字为机器推测，可能有误；结合聊天文字谨慎回应。"
                         "无可靠依据时可不回复，勿仅凭识别断言图片加载失败或要求重发。")
        if message.image_description.strip():
            parts.append(f"描述：{message.image_description}")
        if text.strip():
            parts.append(text)
        if message.image_text.strip() and message.image_text != text:
            parts.append(f"识别文字：{message.image_text}")
        text = "\n".join(parts)
    if message.quoted_text.strip():
        text = f"「引用：{message.quoted_text}」\n{text}"
    return text


def messages_input(messages: list[ChatMessage], *, source_chat_id: str | None = None,
                   source_chat_ids: dict | None = None, is_group: bool) -> dict:
    observed = any(message.observed_at is not None for message in messages)
    if not messages or type(is_group) is not bool or (not observed and not source_chat_id):
        raise DigitalHumanError("需要非空文本上下文、明确聊天类型和原始聊天 ID")
    chat_name = messages[0].chat_name
    context = []
    for message in messages:
        if message.chat_name != chat_name or (source_chat_id and message.chatroom_id and message.chatroom_id != source_chat_id):
            raise DigitalHumanError("上下文不能混合不同聊天")
        if message.sender_type not in (SenderType.SELF, SenderType.OTHER):
            raise DigitalHumanError("发言人角色必须明确，不能把 UNKNOWN 当作 OTHER")
        text = _message_text(message)
        timestamp = message.observed_at if message.observed_at is not None else message.create_time
        if (type(timestamp) not in (int, float) or not math.isfinite(timestamp) or timestamp <= 0
                or not text.strip() or not message.sender.strip()):
            raise DigitalHumanError("消息需要有效时间、文本和发言人")
        context.append({"text": text, "sender": message.sender,
                        "is_self": message.sender_type == SenderType.SELF, "timestamp": timestamp})
        if observed:
            context[-1]["time_basis"] = "first_observed" if message.observed_at is not None else "recorded"
    value = {"kind": "observed" if observed else "messages", "chat_type": "group" if is_group else "private",
             "chat_name": chat_name, "context": context}
    mapped_source = (source_chat_ids or {}).get(source_chat_id, source_chat_id)
    if mapped_source is not None and (not isinstance(mapped_source, str) or not mapped_source.strip()):
        raise DigitalHumanError("原始聊天 ID 映射必须是非空字符串")
    if not observed and (not mapped_source or mapped_source.startswith("_chats_")):
        raise DigitalHumanError("需要唯一的原始聊天 ID；不能使用未映射的 OCR 合成 ID")
    if mapped_source and not mapped_source.startswith("_chats_"):
        value["source_chat_id"] = mapped_source
    return value


class DigitalHumanDraftClient:
    def __init__(self, repository: Path, instance: str, *, timeout: float = 600,
                 instances_root=None, settings_file=None, env_file=None, review_client=None,
                 generator_ref=None, data_ref=None, sent_replies_db=None, source_chat_ids=None,
                 sent_replies_history_db=None, direct_context=False, online_lookup=None, parallel_review=False):
        started = time.perf_counter()
        if (not isinstance(instance, str) or not instance.strip() or type(timeout) not in (int, float)
                or timeout <= 0 or not math.isfinite(timeout)):
            raise DigitalHumanError("需要明确实例和有限正数超时")
        if review_client is not None and review_client not in ("private", "group"):
            raise DigitalHumanError("回复审查客户端必须为 private 或 group")
        if type(direct_context) is not bool:
            raise DigitalHumanError("直接原文审查选项必须为布尔值")
        repository = repository.resolve()
        self._profiles = Path(instances_root or repository / "instances") / instance / "live-review"
        self.instance, self.timeout = instance, timeout
        self.review_client = review_client
        self.direct_context = direct_context
        self.parallel_review = parallel_review
        self.overlap_review = (direct_context and parallel_review and online_lookup is not None
                               and os.environ.get("WECHAT_OVERLAP_REVIEW", "1") == "1")
        self._review_started = None
        self._runtime = None
        try:
            runtime = _load_runtime(repository)
            options = {key: value for key, value in dict(generator_ref=generator_ref, data_ref=data_ref,
                sent_replies_db=sent_replies_db, source_chat_ids=source_chat_ids,
                sent_replies_history_db=sent_replies_history_db, online_lookup=online_lookup).items() if value is not None}
            if online_lookup is not None and review_client is not None:
                options['review_client'] = review_client
            self._runtime = runtime(instance, timeout=timeout,
                instances_root=instances_root or repository / "instances",
                settings_file=settings_file, env_file=env_file or repository / ".env", **options)
            self.binding = dict(self._runtime.binding)
            if (self.binding.get("instance") != instance
                    or not all(isinstance(self.binding.get(key), str) and self.binding[key]
                               for key in ("generator", "data", "config_sha256", "sources_sha256"))):
                raise DigitalHumanError("DH 初始化失败或实例绑定不符")
            self.startup_ms = (time.perf_counter() - started) * 1000
        except Exception as exc:
            self.close()
            raise DigitalHumanError(f"DH 初始化失败：{exc}") from exc
        except BaseException:
            self.close()
            raise

    def _live_review(self) -> dict:
        current = self.binding["live_review"]
        path = self._profiles / (self.binding["generator"] + ".json")

        def digest(profile):
            return hashlib.sha256(json.dumps(profile, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

        try:
            profile = json.loads(path.read_text(encoding="utf-8"))
            threshold = profile["threshold"]
            if type(threshold) not in (int, float) or not 0 < threshold < 1:
                raise ValueError("JEV 审核阈值须大于 0 且小于 1")
            if digest(dict(profile, threshold=current["threshold"])) != current["sha256"]:
                raise ValueError("仅支持热更新 threshold，其他审核配置也有变化")
            return dict(threshold=threshold, sha256=digest(profile))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            _logger.error("无法热更新 %s，保留原阈值 %s：%s", path, current["threshold"], exc)
            return current

    def draft(self, online_input: dict, *, target_indices=None, keep_worker_on_request_error=False,
              production_review=False, group_wiki_id=None) -> dict:
        started = time.perf_counter()
        self._review_messages = []
        self._approved = None
        self._review_started = None
        if self._runtime is None:
            raise DigitalHumanError("DH 草稿客户端已关闭")
        request_id = uuid.uuid4().hex
        try:
            request = {"request_id": request_id, "input": online_input}
            expected = self.binding
            if "reply_pipeline" in self.binding:
                review = {}
                if production_review and "live_review" in self.binding and online_input.get("kind") == "observed":
                    expected = dict(self.binding, live_review=self._live_review())
                    review["live_review"] = expected["live_review"]
                if group_wiki_id and "group_wiki" in self.binding:
                    review["group_wiki_id"] = group_wiki_id
                response = self._runtime.draft(request, review=review) if review else self._runtime.draft(request)
            elif self.overlap_review and target_indices is not None and online_input.get("kind") == "observed":
                response = self._runtime.draft(request, review=dict(client=self.review_client or online_input["chat_type"],
                    target_indices=target_indices, overlap=True, production_review=production_review))
                self._review_started = response.pop("review_started", None)
            elif target_indices is not None and not self.direct_context:
                response = self._runtime.draft(request, review=dict(
                    client=self.review_client or online_input["chat_type"], target_indices=target_indices))
            else:
                response = self._runtime.draft(request)
            if not isinstance(response, dict):
                raise DigitalHumanError("DH 返回无效结果对象")
            self._review_messages = response.pop("generation_messages", [])
            binding = response.get("binding")
            if (response.get("request_id") != request_id or not isinstance(binding, dict)
                    or {key: value for key, value in binding.items() if key != "sent_replies"}
                    != {key: value for key, value in expected.items() if key != "sent_replies"}):
                raise DigitalHumanError("DH 响应身份或版本绑定不符")
            if response.get("status") == "error":
                raise DigitalHumanError("DH 生成失败：" + str(response.get("error", "unknown")))
            replies = response.get("replies")
            if (response.get("draft_only") is not True or response.get("sent") is not False
                    or not isinstance(replies, list) or len(replies) > 3
                    or any(not isinstance(reply, str) or not reply.strip() for reply in replies)
                    or response.get("status") != ("draft" if replies else "silence")):
                raise DigitalHumanError("DH 草稿结果未通过协议核验")
            if "reply_pipeline" in binding:
                outcome = response.get("pipeline") or {}
                decisions = ("allow",) if replies else ("block", "silence")
                if (binding["reply_pipeline"].get("schema") != 1
                        or outcome.get("decision") not in decisions
                        or (replies and outcome.get("stage") != "pointwise")):
                    raise DigitalHumanError("DH 流水线缺少对应的最终审核结果")
                if replies:
                    self._approved = (tuple(replies), json.dumps(online_input, sort_keys=True), dict(outcome))
            if self.binding.get("live_review") != binding.get("live_review"):
                _logger.info("线上 JEV 审核阈值已热更新 %s → %s", self.binding["live_review"]["threshold"],
                             binding["live_review"]["threshold"])
            self.binding = dict(binding)
            response["rpa_timing_ms"] = {"startup": self.startup_ms,
                                         "draft": (time.perf_counter() - started) * 1000}
            return response
        except Exception as exc:
            if keep_worker_on_request_error and isinstance(exc, WorkerRequestError) and not self.closed:
                raise
            self.close()
            if isinstance(exc, DigitalHumanError):
                raise
            raise DigitalHumanError(f"DH 生成失败：{exc}") from exc

    def review(self, replies, online_input, target_indices):
        if self._runtime is None:
            raise DigitalHumanError("DH 草稿客户端已关闭")
        if "reply_pipeline" in self.binding:
            approved, self._approved = getattr(self, "_approved", None), None
            if not approved or approved[:2] != (tuple(replies), json.dumps(online_input, sort_keys=True)):
                raise DigitalHumanError("草稿或输入与本次已审核结果不符")
            return {**approved[2], "issues": [], "policy": "reply_pipeline"}
        name = self.review_client or online_input["chat_type"]
        started, self._review_started = self._review_started, None
        options = {"review_started": started} if started is not None else {}
        return self._runtime.review(name, replies=replies, online_input=online_input,
            target_indices=target_indices, generation_messages=self._review_messages,
            parallel=self.parallel_review, direct_context=self.direct_context, **options)

    @property
    def closed(self) -> bool:
        return self._runtime is None or self._runtime.closed

    def close(self):
        runtime, self._runtime = self._runtime, None
        if runtime is not None:
            runtime.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class DigitalHumanReplyGenerator:
    def __init__(self, repository: Path, instance: str, *, timeout: float = 900,
                 instances_root=None, settings_file=None, env_file=None, review_client=None,
                 generator_ref=None, data_ref=None, sent_replies_db=None, source_chat_ids=None,
                 sent_replies_history_db=None, direct_context=False, online_lookup=None, parallel_review=False):
        self.repository, self.instance, self.timeout = repository, instance, timeout
        self.runtime_config = {key: value for key, value in dict(instances_root=instances_root,
            settings_file=settings_file, env_file=env_file, review_client=review_client,
            generator_ref=generator_ref, data_ref=data_ref, sent_replies_db=sent_replies_db,
            source_chat_ids=source_chat_ids, sent_replies_history_db=sent_replies_history_db,
            direct_context=direct_context, online_lookup=online_lookup,
            parallel_review=parallel_review).items() if value is not None}
        pointers = Path(instances_root or repository / "instances") / instance / "pointers.json"
        self._production_pointers = pointers if generator_ref is None and pointers.is_file() else None
        self.last_generation_failed = False
        self.last_exposure_block: dict | None = None
        # 同一消息被审查连续拦截的计数，用于识别无限误拦并给出告警出口
        self._exposure_block_streaks: dict = {}
        self.last_user_prompt = ""
        self.last_raw_response = ""
        self.last_generation_trace: list[dict] = []
        self.last_active_llm = "digital-human"
        self._client: DigitalHumanDraftClient | None = None
        self._ensure_client()

    def _ensure_client(self) -> DigitalHumanDraftClient:
        options = self.runtime_config
        if self._production_pointers is not None:
            try:
                ref = json.loads(self._production_pointers.read_text(encoding="utf-8"))["production_gen"]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise DigitalHumanError("读取 DH production_gen 指针失败") from exc
            if not isinstance(ref, str) or not ref.strip():
                raise DigitalHumanError("DH production_gen 指针无效")
            if self._client is not None and self._client.binding["generator"] != ref:
                self.close()
            options = dict(options, generator_ref=ref)
        if self._client is None:
            self._client = DigitalHumanDraftClient(self.repository, self.instance, timeout=self.timeout, **options)
            if "generator_ref" in options and self._client.binding["generator"] != options["generator_ref"]:
                self.close()
                raise DigitalHumanError("DH 生成器与指定版本不符")
        return self._client

    def generate(self, messages: list[ChatMessage], context: list[ChatMessage], *, is_group: bool = False,
                 tick_id: int = 0) -> list[str]:
        self.last_generation_failed = True
        self.last_exposure_block = None
        self.last_user_prompt = ""
        self.last_raw_response = ""
        self.last_generation_trace = []
        self.last_active_llm = "digital-human"
        observed = False
        try:
            if not messages:
                raise DigitalHumanError("缺少待回复消息")
            history = context or messages
            target_positions = [next((i for i, row in enumerate(history) if row is target), -1)
                                for target in messages]
            if -1 in target_positions:
                raise DigitalHumanError("待回复消息不在当前上下文中")
            observed = any(row.observed_at is not None for row in history[-200:])
            if not observed:
                history = history[:max(target_positions) + 1]
            source_ids = {row.chatroom_id for row in history if row.chatroom_id}
            if len(source_ids) > 1:
                raise DigitalHumanError("需要唯一的原始聊天 ID；不能使用 OCR 合成 ID")
            window_start = max(0, len(history) - 200)
            visible = [i for i in range(window_start, len(history)) if not is_system_message(history[i])]
            indices = {pos: i for i, pos in enumerate(visible)}
            target_indices = [indices[pos] for pos in target_positions if pos in indices]
            skipped = len(messages) - len(target_indices)
            if skipped:
                _logger.info("跳过 %d 条超出 DH 上下文窗口的旧待回复消息，保留历史；继续处理 %d 条",
                             skipped, len(target_indices))
                self.last_generation_trace.append({"type": "expired_reply_targets", "tick_id": tick_id,
                                                   "skipped": skipped, "retained": len(target_indices)})
            if not target_indices:
                self.last_raw_response = json.dumps({"status": "silence", "reason": "targets_outside_context_window",
                                                     "skipped": skipped})
                self.last_generation_failed = False
                return []
            source_id = next(iter(source_ids), None)
            online_input = messages_input([history[i] for i in visible], source_chat_id=source_id,
                source_chat_ids=self.runtime_config.get("source_chat_ids"), is_group=is_group)
            cutoff = min(online_input["context"][index]["timestamp"] for index in target_indices) - 24 * 60 * 60
            retained = [index for index, row in enumerate(online_input["context"])
                        if index >= min(target_indices) or row["timestamp"] >= cutoff]
            online_input["context"] = [online_input["context"][index] for index in retained]
            target_indices = [retained.index(index) for index in target_indices]
            self.last_user_prompt = json.dumps(online_input, ensure_ascii=False)
            client = self._ensure_client()
            if observed:
                options: dict[str, list[int] | bool | str] = (
                    {"target_indices": target_indices} if getattr(client, "overlap_review", False) is True else {})
                if self._production_pointers is not None and (options or "live_review" in client.binding):
                    options["production_review"] = True
                if self._production_pointers is not None and is_group and source_id and "group_wiki" in client.binding:
                    options["group_wiki_id"] = source_id
                response = client.draft(online_input, keep_worker_on_request_error=True, **options)
            else:
                response = client.draft(online_input)
            self.last_raw_response = json.dumps(response, ensure_ascii=False)
            binding = response["binding"]
            self.last_active_llm = f"digital-human:{binding['instance']}/{binding['generator']}/{binding['data']}"
            self.last_generation_trace.append({"type": "digital_human_draft", "tick_id": tick_id,
                                              "response": response, "capture_scope": "draft_protocol"})
            pipeline_outcome = response.get("pipeline") or {}
            if not response["replies"] and pipeline_outcome.get("decision") == "block":
                self.last_exposure_block = {
                    "rule": f"reply_pipeline:{pipeline_outcome.get('stage', 'review')}",
                    "issues": [], "replies": []}
                self.last_generation_trace.append({"type": "reply_review", "tick_id": tick_id,
                    **pipeline_outcome, "issues": [], "policy": "reply_pipeline"})
            if response["replies"]:
                started = time.perf_counter()
                try:
                    review = client.review(response["replies"], online_input, target_indices)
                    self.last_generation_trace.append({"type": "reply_review", "tick_id": tick_id, **review,
                        "latency_ms": (time.perf_counter() - started) * 1000})
                    if review["decision"] == "block":
                        self.last_exposure_block = {"rule": ",".join(dict.fromkeys(
                            issue["category"] for issue in review["issues"])),
                            "issues": review["issues"], "replies": list(response["replies"])}
                        block_key = messages[-1].text if messages else ""
                        streak = self._exposure_block_streaks.get(block_key, 0) + 1
                        self._exposure_block_streaks[block_key] = streak
                        if streak >= 3:
                            # 同一消息被连续拦截：大概率是审查/生成僵局，需要人工出口
                            _logger.error("大模型回复审查连续 %d 次拦截同一消息，可能存在无限误拦，请人工检查: %.60s",
                                          streak, block_key)
                        else:
                            _logger.warning("大模型回复审查拦截，整轮不发送: %s", self.last_exposure_block)
                        self.last_generation_failed = False
                        return []
                except Exception as exc:
                    self.last_generation_trace.append({"type": "reply_review_error", "tick_id": tick_id,
                        "error": str(exc), "latency_ms": (time.perf_counter() - started) * 1000})
                    if client.closed:
                        self.close()
                    _logger.exception("大模型回复审查失败，本轮不发送，保留未读等待重试")
                    return []
            self.last_generation_failed = False
            self._exposure_block_streaks.clear()
            return response["replies"]
        except Exception as exc:
            if not (observed and isinstance(exc, WorkerRequestError)
                    and exc.remote_type in ("DraftRejected", "LLMError")
                    and self._client is not None and not self._client.closed):
                self.close()
            self.last_raw_response = json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)
            self.last_generation_trace = [{"type": "digital_human_error", "tick_id": tick_id, "error": str(exc)}]
            _logger.exception("digital-human 生成失败，保留未回复消息；不回退旧生成器")
            return []

    def close(self):
        if self._client is not None:
            self._client.close()
            self._client = None
