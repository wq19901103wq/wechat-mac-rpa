#!/usr/bin/env python3
"""L5 Bot Orchestrator - 主循环编排"""

import logging as _logging
import os
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from src.action.chat_list_clicker import ChatListClicker
from src.action.chat_title import title_reference
from src.action.login_recovery import LoginRecoveryStatus, WeChatLoginHandler
from src.action.message_sender import TARGET_MISMATCH, WeChatMessageSender
from src.benchmarks.production_replay_archive import (
    DecisionPointCutoff,
    ProductionReplayArchive,
    ReplaySender,
    ReplaySideEffectSink,
    guarded_tool_registry,
)
from src.capture.window_capture import WeChatNotReadyError
from src.logging.bot_logger import BotLogger, get_logger
from src.memory import MemoryEngine
from src.models.base import ActionResult, ChatMessage, PerceptionResult, SenderType
from src.perception.smart_pipeline import SmartPerceptionPipeline
from src.reply.digital_human import DigitalHumanReplyGenerator, load_digital_human_config
from src.reply.policy import ReplyPolicy
from src.reply import pipeline_log
from src.reply.send_confirmation import confirmed_batches, send_context
from src.reply.sent_ledger import confirmed_send
from src.session.global_store import GlobalStore
from src.tools import get_registry, register_builtin_tools
from wechat_reader.capture_lease import exclusive_capture
from src.utils.chat_utils import _chat_names_match, _is_group_chat_name, _normalize_chat_name
from src.utils.debug_logger import DebugLogger


def _raw_with_thinking(raw_response: str, thinking: str) -> str:
    """将思考过程合并到 raw_response 前，前端可以直接展示。"""
    if not thinking:
        return raw_response
    return f"[思考过程]\n{thinking}\n\n[回复]\n{raw_response}"


def _try_create_openclaw_client():
    """尝试创建 OpenClaw 客户端，失败时返回 None（退化为单模型模式）"""
    try:
        from src.llm.openclaw_client import OpenClawClient
        return OpenClawClient.from_openclaw_config()
    except Exception as e:
        _logging.warning("[bot] OpenClaw 客户端创建失败，退化为单模型模式: %s", e)
        return None


class WeChatBot:
    def __init__(self, profile=None, on_message: Optional[Callable] = None, llm_client=None,
                 debug_mode: bool = False, use_openclaw: bool = True, perception=None,
                 enable_chat_switch: bool = True):
        try:
            self._initialize(profile, on_message, llm_client, debug_mode, use_openclaw,
                             perception, enable_chat_switch)
        except BaseException:
            for name, method in (("generator", "close"), ("memory_engine", "shutdown")):
                resource = getattr(self, name, None)
                if resource is not None:
                    try:
                        getattr(resource, method)()
                    except Exception:
                        _logging.exception("Bot 初始化中止，释放 %s 失败", name)
            raise

    def _initialize(self, profile, on_message, llm_client, debug_mode, use_openclaw, perception,
                    enable_chat_switch: bool = True):
        # 先初始化 logger，后续各步骤都可能需要记录日志
        self.logger: BotLogger = get_logger()
        if perception is not None:
            self.perception = perception
        else:
            self.perception = SmartPerceptionPipeline(profile)
        self.global_store = GlobalStore()
        self.policy = ReplyPolicy(require_at_in_group=False)
        self.group_reply_enabled = os.environ.get("WECHAT_GROUP_REPLY_ENABLED", "0") == "1"

        del use_openclaw

        # 启动时自动同步 knowledge_source.md → JSON / wiki
        try:
            import sys
            sys.path.insert(0, str(Path(__file__).parent.parent.parent))
            from scripts.sync_knowledge import sync
            if sync():
                print("[knowledge] 已自动同步 knowledge_source.md")
        except Exception as e:
            print(f"[knowledge] 同步失败: {e}")

        self.memory_engine: MemoryEngine = MemoryEngine(llm_client=llm_client)
        # 注册工具到全局注册表
        registry = get_registry()
        register_builtin_tools(registry)
        self.logger.info("正在初始化 digital-human，完成后开始聊天轮询...")
        startup_started = time.monotonic()
        config = load_digital_human_config()
        parallel_review = config.get("direct_context") is True and os.environ.get("WECHAT_PARALLEL_REVIEW") == "1"
        self.generator = DigitalHumanReplyGenerator(**config, tool_registry=registry, parallel_review=parallel_review)
        self.logger.info("digital-human 初始化完成，耗时 %.2f 秒；使用 production；群聊回复%s；并行审核%s；禁止回退原 C0",
                         time.monotonic() - startup_started, "已开启" if self.group_reply_enabled else "已关闭",
                         "已开启" if parallel_review else "已关闭")
        self.sender = WeChatMessageSender(silent_mode=os.environ.get("WECHAT_SILENT_MODE") == "1")

        # 动态注册 send_file 工具（需要 sender 实例）
        def _load_shareable_files() -> dict:
            import json
            from pathlib import Path
            path = Path(__file__).parent.parent.parent / "data" / "shareable_files.json"
            if not path.exists():
                return {}
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}

        def _send_file_tool(file_name: str = "", chat_name: str = "") -> str:
            if not file_name:
                return "file_name 不能为空"
            shareable_files = _load_shareable_files()
            file_path = shareable_files.get(file_name)
            if not file_path:
                available = "、".join(shareable_files.keys()) if shareable_files else "（暂无）"
                return f"找不到文件 '{file_name}'。可发送文件：{available}"
            abs_path = os.path.abspath(file_path)
            if not os.path.exists(abs_path):
                return f"文件不存在: {file_path}"
            result = self.sender.send_file(abs_path, chat_name=chat_name)
            if result.success:
                return f"已发送文件: {file_name}"
            return f"发送失败: {result.error}"

        shareable_files = _load_shareable_files()
        file_list = "\n".join(f"- {name}" for name in shareable_files.keys())
        send_file_description = (
            "给用户发送本地文件。仅当用户明确要求发送以下文件时调用：\n"
            f"{file_list}\n\n"
            "参数 file_name 必须是上面列表中的名称（如'简历'），chat_name 为当前聊天名称。\n"
            "注意：当对方要求发送简历时，默认理解为对方（招聘方、朋友、HR 等）需要你的简历资料，"
            "不是你本人要找工作。回复时不要提及'跳槽''找工作'等假设，避免让对方误解。"
        )

        registry.register(
            name="send_file",
            description=send_file_description,
            parameters={
                "type": "object",
                "properties": {
                    "file_name": {
                        "type": "string",
                        "description": "要发送的文件名称，必须是可发送列表中的一项，如：简历",
                    },
                    "chat_name": {
                        "type": "string",
                        "description": "当前聊天名称（从会话信息中获取）",
                    },
                },
                "required": ["file_name", "chat_name"],
            },
            func=_send_file_tool,
        )

        self._login_handler = WeChatLoginHandler()
        self.on_message = on_message
        self.enable_chat_switch = enable_chat_switch
        self.running = False
        self.session_id = __import__('time').strftime("%Y%m%d%H%M%S") + "_" + str(os.getpid())
        self._tick_id = int(time.time())  # 跨重启唯一
        self.debug_mode = debug_mode
        self.debug_logger = DebugLogger()
        # 免回复聊天列表：公众号、系统账号等不需要回复的聊天
        raw_no_reply = os.environ.get("WECHAT_NO_REPLY_CHATS", "腾讯新闻,文件传输助手,公众号,服务号")
        self.no_reply_chats = {c.strip() for c in raw_no_reply.split(",") if c.strip()}

        # 切换聊天防抖：10 秒内不重复切换同一个目标
        self._last_switch_target: str = ""
        self._last_switch_time: float = 0.0
        self._switch_debounce_seconds: float = 10.0
        self._target_retries: dict[tuple[str, bool], tuple[tuple[ChatMessage, ...], bool]] = {}

        # 服务号/公众号列表恢复冷却
        self._last_recovery_time: float = 0.0

        # 登录恢复冷却（微信掉线时避免每个 tick 重复点击登录按钮）
        self._last_login_recovery_at: float = 0.0
        self._login_recovery_cooldown_seconds: float = 60.0

        self._pending_lock = threading.Lock()

        # 全局状态持久化目录
        project_root = Path(__file__).parent.parent.parent
        (project_root / "data").mkdir(parents=True, exist_ok=True)

        # 只在显式开启时归档真实生产 tick；默认路径和行为完全不变。
        self.replay_archive = None
        self._replay_cutoff_reached = False
        replay_root = os.environ.get("WECHAT_PRODUCTION_REPLAY_ARCHIVE_DIR", "").strip()
        if replay_root:
            try:
                replay_archive = ProductionReplayArchive(
                    replay_root,
                    self.session_id,
                    {
                        "perception": "ocr",
                        "enable_chat_switch": self.enable_chat_switch,
                        "group_reply_enabled": self.group_reply_enabled,
                        "silent_mode": self.sender.silent_mode,
                        "no_reply_chats": sorted(self.no_reply_chats),
                    },
                )
                project_root = Path(__file__).parent.parent.parent
                dependency_files = [
                    Path(__file__),
                    project_root / "src" / "reply" / "generator.py",
                    project_root / "src" / "reply" / "digital_human.py",
                    project_root / "config" / "digital_human.json",
                    project_root / "src" / "reply" / "few_shot.py",
                    project_root / "src" / "reply" / "session_memory.py",
                    project_root / "src" / "reply" / "evidence_utils.py",
                    project_root / "src" / "llm" / "openclaw_client.py",
                    project_root / "src" / "utils" / "llm_client.py",
                    project_root / "src" / "utils" / "qwen_client.py",
                    project_root / "src" / "tools" / "tool_registry.py",
                    project_root / "prompts" / "feedback.md",
                    project_root / "prompts" / "fact_check.md",
                    project_root / "prompts" / "fact_verify.md",
                    project_root / "prompts" / "iterate.md",
                ]
                persona_path = Path(os.environ.get("PERSONA_PATH", "data/persona.md"))
                if not persona_path.is_absolute():
                    persona_path = project_root / persona_path
                dependency_files.append(persona_path)
                few_shot_path = Path(os.environ.get(
                    "PERSONA_FEW_SHOT_PATH",
                    str(project_root / "data" / "few_shot" / "persona_examples.jsonl"),
                ))
                if not few_shot_path.is_absolute():
                    few_shot_path = project_root / few_shot_path
                dependency_files.extend([
                    few_shot_path,
                    few_shot_path.with_name("report.json"),
                    few_shot_path.with_name("persona_embeddings.npz"),
                ])
                dependency_files.extend(sorted((project_root / "skills").glob("*/SKILL.md")))
                replay_archive.capture_session_start(
                    self.global_store,
                    source_files=dependency_files,
                )
                replay_archive.install_generator(self.generator)
                side_effect_sink = ReplaySideEffectSink(
                    replay_archive.session_dir / "blocked_side_effects.jsonl"
                )
                replay_sender = ReplaySender(side_effect_sink, self.sender)
                replay_tool_registry = guarded_tool_registry(
                    self.generator.tool_registry,
                    side_effect_sink,
                )
                self.replay_archive = replay_archive
                self.sender = replay_sender
                self.generator.tool_registry = replay_tool_registry
                self.enable_chat_switch = False
            except Exception as e:
                raise RuntimeError("生产回放安全初始化失败；已拒绝退回普通生产模式") from e

    @exclusive_capture
    def tick(self) -> None:
        """执行一轮: 感知 -> 去重 -> 决策 -> 回复."""
        self._tick_id += 1
        tick_id = self._tick_id
        self.logger.log_tick_start(tick_id, interval=getattr(self, '_interval', 5.0))
        result = None

        # 在 tick 一开始就初始化调试日志，即使 perceive() 失败也有记录
        self.debug_logger.start_tick(tick_id, "")
        if self.replay_archive is not None:
            try:
                self.replay_archive.begin_tick(tick_id, self.global_store)
            except Exception as e:
                raise DecisionPointCutoff("生产回放 tick 起点归档失败，已安全停止") from e

        try:
            try:
                result = self.perception.perceive()
            except WeChatNotReadyError:
                if self.replay_archive is not None:
                    raise DecisionPointCutoff("生产回放不执行登录恢复，已安全停止")
                now = time.monotonic()
                if now - self._last_login_recovery_at < self._login_recovery_cooldown_seconds:
                    self.logger.log_capture(tick_id, success=False, error="微信未就绪，登录恢复冷却中，跳过本 tick")
                    self.debug_logger.log_action("none", action_input="", success=False, error="微信未就绪: 登录恢复冷却中")
                    return
                self._last_login_recovery_at = now
                recovery = self._login_handler.handle()
                if recovery.status == LoginRecoveryStatus.SUCCESS:
                    try:
                        result = self.perception.perceive()
                    except WeChatNotReadyError:
                        # 每 tick 最多恢复一次：恢复后仍不就绪则本 tick 直接结束，避免单 tick 内无限往复
                        self.logger.log_capture(tick_id, success=False, error="登录恢复后微信仍未就绪，下个 tick 再试")
                        self.debug_logger.log_action("none", action_input="", success=False, error="恢复后仍微信未就绪")
                        return
                else:
                    self.logger.log_capture(tick_id, success=False, error=f"微信未就绪且恢复失败: {recovery.message}")
                    self.debug_logger.log_action("none", action_input="", success=False, error=f"微信未就绪: {recovery.message}")
                    return

            if result is None:
                capture_error = (
                    "未能获取微信窗口画面。请确认微信已登录且窗口未最小化，并检查实际启动 Bot "
                    "的应用是否已获得屏幕录制权限；如从自动化开发环境启动，请改用已授权的普通终端重试"
                )
                self.logger.log_capture(tick_id, success=False, error=capture_error)
                self.logger.warning(capture_error)
                self.debug_logger.log_action("none", action_input="", success=False, error="perceive 返回 None")
                return

            # 记录 Perception 层输出
            if self.debug_logger.current is not None:
                self.debug_logger.current.screenshot_path = result.screenshot_path or ""
                self.debug_logger.log_perception_output(
                    chat_name=result.chat_name,
                    messages_count=len(result.messages),
                    chat_list_count=len(result.chat_list_items),
                )
            # 复制 SmartPipeline 的 debug_info（OCR/Layout/API 中间结果）
            if result.debug_info and isinstance(result.debug_info, dict):
                for k, v in result.debug_info.items():
                    if hasattr(self.debug_logger.current, k):
                        if k in ("tick_id",):
                            continue
                        if k.startswith("bot_"):
                            continue
                        if k.startswith("session_"):
                            continue
                        if k.startswith("action_"):
                            continue
                        setattr(self.debug_logger.current, k, v)

            if result.screenshot_path and self.replay_archive is None:
                try:
                    saved_path = self.global_store.save_screenshot(
                        result.screenshot_path, session_id=str(tick_id)
                    )
                    self.logger.debug(f"截图已保存: {saved_path}")
                    result.screenshot_path = str(saved_path)
                    if self.debug_logger.current is not None:
                        self.debug_logger.current.screenshot_path = str(saved_path)
                except Exception as e:
                    self.logger.warning("截图保存失败: %s", e)

            if self.replay_archive is not None:
                try:
                    self.replay_archive.capture_perception(tick_id, result)
                except Exception as e:
                    raise DecisionPointCutoff("生产回放感知结果归档失败，已安全停止") from e

            messages = result.messages
            raw_chat_name = result.chat_name or ""
            chat_name = _normalize_chat_name(raw_chat_name)
            is_group = result.is_group

            if not chat_name:
                if messages:
                    # 右侧有消息但标题栏 OCR 失败，不切换避免误点当前聊天
                    self.logger.warning("当前聊天名为空但检测到消息，标题栏识别失败，跳过切换避免误点")
                    self.debug_logger.log_action("none", action_input="", success=False, error="标题栏识别失败，跳过避免误点")
                else:
                    self.logger.warning("当前聊天名为空且无消息，可能未打开任何聊天窗口")
                    # 先尝试从服务号/公众号/文章列表等异常视图返回
                    recovered = (
                        self._recover_from_non_chat_view(result)
                        if self.replay_archive is None else False
                    )
                    if recovered:
                        self.debug_logger.log_action("recover", action_input="back_button", success=True, error="尝试从服务号/公众号列表返回")
                        return
                    # 恢复失败或本身就是普通视图，尝试切换到未读
                    self.logger.warning("尝试切换到未读")
                    switch_target = self._try_switch_to_unread_chat(result)
                    if switch_target:
                        self.debug_logger.log_action("switch", action_input=switch_target, success=True)
                    else:
                        self.debug_logger.log_action("none", action_input="", success=False, error="聊天名为空且无未读")
                return

            # API/Layout 识别到当前是服务号/订阅号/公众号列表，触发返回
            if chat_name in self._SERVICE_ACCOUNT_NAMES:
                self.logger.warning(f"当前聊天名为'{chat_name}'，处于服务号/公众号列表，尝试返回")
                recovered = (
                    self._recover_from_non_chat_view(result)
                    if self.replay_archive is None else False
                )
                if recovered:
                    self.debug_logger.log_action("recover", action_input="back_button", success=True, error=f"尝试从{chat_name}列表返回")
                    return

            self.logger.log_layout(
                tick_id=tick_id,
                chat_name=chat_name,
                title_elem_count=0,
                input_elem_count=0,
                timestamp_elem_count=0,
                self_bubble_count=sum(1 for m in messages if m.sender_type.value == "self"),
                message_candidate_count=len(messages),
            )

            state, unreplied = self.global_store.merge_tick(
                chat_name, messages, is_group=is_group
            )
            new_self = getattr(state, "new_self_messages", None)
            if self.replay_archive is None and isinstance(new_self, list) and new_self:
                try:
                    from src.badcase.case_db import get_db
                    for row_id, original_tick, items, indices in confirmed_batches(get_db(), chat_name, result, new_self):
                        if self._update_tick_send_result(row_id, items):
                            for index in indices:
                                self.logger.log_send_confirmation(original_tick, row_id, index, items[index]["confirmed_at"])
                except Exception as exc:
                    self.logger.warning("确认微信回复失败，保留待确认状态: %s", exc)

            # 记录 Session 层输入输出
            msg_dicts = [
                {
                    "sender": m.sender,
                    "sender_type": m.sender_type.value,
                    "text": m.text,
                    "type": m.message_type,
                    "image_desc": m.image_description,
                    "image_dup": m.is_image_duplicate,
                    "replied": m.replied,
                }
                for m in messages
            ]
            unreplied_dicts = [
                {
                    "sender": m.sender,
                    "sender_type": m.sender_type.value,
                    "text": m.text,
                    "type": m.message_type,
                    "image_desc": m.image_description,
                    "image_dup": m.is_image_duplicate,
                    "replied": m.replied,
                }
                for m in unreplied
            ]
            try:
                total_stored = len(state.messages)
            except (TypeError, AttributeError):
                total_stored = 0
            self.debug_logger.log_session(
                input_chat_name=chat_name,
                input_messages=msg_dicts,
                output_unreplied=unreplied_dicts,
                total_stored=total_stored,
            )

            self.logger.log_messages(
                tick_id=tick_id,
                total_messages=len(messages),
                new_messages=len(unreplied),
                message_details=msg_dicts,
            )

            if is_group and not self.group_reply_enabled:
                self.logger.log_decision(
                    tick_id, should_reply=False, reason="群聊回复已关闭",
                    latest_text=unreplied[-1].text if unreplied else "",
                )
                self.debug_logger.log_action("none", action_input="", success=False, error="群聊回复已关闭")
                switch_target = self._try_switch_to_unread_chat(result)
                if switch_target:
                    self.debug_logger.log_action("switch", action_input=switch_target, success=True)
                return

            if not unreplied:
                self._target_retries.pop((raw_chat_name, is_group), None)
                self.logger.log_decision(tick_id, should_reply=False, reason="无未回复消息", latest_text="")
                self.debug_logger.log_action("none", action_input="", success=False, error="无未回复消息")
                # 当前聊天无未回复消息，尝试切换到其他未读聊天
                switch_target = self._try_switch_to_unread_chat(result)
                if switch_target:
                    self.debug_logger.log_action(f"switch:{switch_target}")
                return

            for msg in unreplied:
                if self.on_message and self.replay_archive is None:
                    try:
                        self.on_message(msg, state)
                    except Exception as e:
                        # 回调（如 admin 通知）异常不得中断本 tick 的回复流程
                        self.logger.warning(f"on_message 回调异常，已跳过该消息: {e}")

            # 收集所有需要回复的未读消息
            to_reply = [msg for msg in unreplied if self.policy.should_reply(msg, state)]
            if not to_reply:
                skip_reason = "无符合条件的消息可回复"
                self.logger.log_decision(
                    tick_id, should_reply=False,
                    reason=skip_reason,
                    latest_text=unreplied[-1].text if unreplied else ""
                )
                self.debug_logger.log_bot_decision(
                    chat_name=chat_name,
                    new_messages_count=len(unreplied),
                    should_reply=False,
                    switch_reason=skip_reason,
                )
                self.debug_logger.log_action("none", action_input="", success=False, error=skip_reason)
                return

            # 静默模式：非白名单聊天直接跳过 LLM，不生成回复
            if self.sender.silent_mode and not self.sender.in_silent_whitelist(chat_name):
                skip_reason = f"静默模式非白名单，跳过 LLM: {chat_name}"
                self.logger.log_decision(
                    tick_id, should_reply=False, reason=skip_reason,
                    latest_text=unreplied[-1].text if unreplied else "",
                )
                self.debug_logger.log_action("none", action_input="", success=False, error=skip_reason)
                # 标记为已处理，避免反复重试占满轮询
                if self.replay_archive is None:
                    for msg in unreplied:
                        self.global_store.mark_replied(chat_name, msg, "")
                # 尝试切换到其他未读聊天（可能是白名单）
                switch_target = self._try_switch_to_unread_chat(result)
                if switch_target:
                    self.debug_logger.log_action("switch", action_input=switch_target, success=True)
                return

            # 免回复聊天无需调用 LLM；标记为已处理，避免每轮重复消耗。
            if chat_name in {_normalize_chat_name(c) for c in self.no_reply_chats}:
                skip_reason = f"当前聊天 '{chat_name}' 在免回复列表中"
                self.logger.log_decision(
                    tick_id, should_reply=False, reason=skip_reason,
                    latest_text=unreplied[-1].text if unreplied else "",
                )
                self.debug_logger.log_action("none", action_input="", success=False, error="免回复聊天")
                if self.replay_archive is None:
                    for msg in unreplied:
                        self.global_store.mark_replied(chat_name, msg, "")
                switch_target = self._try_switch_to_unread_chat(result)
                if switch_target:
                    self.debug_logger.log_action("switch", action_input=switch_target, success=True)
                return

            # 传递完整消息上下文 + 所有未读消息，让 AI 生成多条回复
            all_messages = getattr(state, "messages", [])
            if not isinstance(all_messages, list):
                all_messages = []
            target = (raw_chat_name, is_group)
            reference = title_reference(result)
            title_options = {"reference": reference} if reference is not None else {}
            pending = self._target_retries.get(target)
            if pending is not None:
                previous, ambiguous = pending
                same_batch = len(previous) == len(to_reply) and all(a is b for a, b in zip(previous, to_reply))
                needs_list = ambiguous and not (result.debug_info or {}).get("api_chat_list")
                if (same_batch and not new_self
                        and (needs_list or not self.sender.target_matches(raw_chat_name, **title_options))):
                    reason = "会话标题仍未确认，保留待回复，跳过重复生成"
                    self.logger.log_decision(tick_id, should_reply=False, reason=reason, latest_text="")
                    self.debug_logger.log_action("none", action_input="", success=False, error=reason)
                    if messages:
                        self._try_switch_to_unread_chat(result)
                    return
                self._target_retries.pop(target)
            t_gen_start = time.time()
            if self.replay_archive is not None:
                try:
                    self.replay_archive.capture_generator_pre_state(tick_id, self.generator)
                except Exception as e:
                    raise DecisionPointCutoff("生产回放生成前状态归档失败，已安全停止") from e
            with pipeline_log.step("reply", dict(chat_name=chat_name, is_group=is_group,
                    messages=all_messages, targets=to_reply),
                    session_id=getattr(self, 'session_id', None), tick_id=tick_id) as record:
                reply_trace_context = pipeline_log.context()
                replies = self.generator.generate(to_reply, all_messages, is_group=is_group, tick_id=tick_id)
                record.result = dict(replies=replies,
                    trace=getattr(self.generator, 'last_generation_trace', []),
                    generation_failed=getattr(self.generator, 'last_generation_failed', False),
                    raw_response=getattr(self.generator, 'last_raw_response', ''),
                    exposure_block=getattr(self.generator, 'last_exposure_block', None))
            t_gen_ms = (time.time() - t_gen_start) * 1000
            reply_text = " | ".join(replies) if replies else ""
            # 先封存生成决策，再写 tick_log、发送或推进状态。
            if self.debug_logger.current is not None:
                self.debug_logger.log_reply_generation(
                    system_prompt=getattr(self.generator, 'last_system_prompt', ''),
                    user_prompt=self.generator.text_for_logging(getattr(self.generator, 'last_user_prompt', '')),
                    raw_response=getattr(self.generator, 'last_raw_response', ''),
                    llm_calls=getattr(self.generator, 'last_llm_calls', []),
                    tool_calls=getattr(self.generator, 'last_tool_calls', []),
                    trace=getattr(self.generator, 'last_generation_trace', []),
                    loaded_skills=getattr(self.generator, 'last_loaded_skills', []),
                    skill_injected_content=getattr(self.generator, 'last_skill_injected_content', ''),
                    active_llm=getattr(self.generator, 'last_active_llm', ''),
                )
            self.debug_logger.log_bot_decision(
                chat_name=chat_name,
                new_messages_count=len(unreplied),
                should_reply=True,
                reply_target=unreplied[-1].text if unreplied else "",
                reply_text=reply_text,
            )
            if self.replay_archive is not None:
                try:
                    self.replay_archive.capture_decision_point(
                        tick_id,
                        self.debug_logger.current,
                        list(replies),
                        generator=self.generator,
                    )
                    raise DecisionPointCutoff(
                        "single-step replay stopped at archived decision point"
                    )
                except DecisionPointCutoff:
                    raise
                except Exception as e:
                    raise DecisionPointCutoff("生产回放决策点归档失败，已安全停止") from e

            self.logger.info(f"[Perf][Tick] LLM generate total={t_gen_ms:.0f}ms replies={len(replies)}")
            # 写 tick_log
            conn = None
            tick_row_id = None
            send_results: list[dict] = [dict(text=reply, status="not_attempted") for reply in replies]
            try:
                import json as _json

                from src.badcase.case_db import get_db
                conn = get_db()._get_conn()
                # 提取工具执行结果（从 generation_trace 中过滤 tool_execution 事件）
                trace = getattr(self.generator, 'last_generation_trace', []) or []
                tool_results = [
                    {"tool": t.get("tool_name", ""), "args": t.get("arguments", ""), "result": str(t.get("result", ""))[:2000]}
                    for t in trace if t.get("type") == "tool_execution"
                ]

                # 序列化原始消息数据供实验复跑使用
                # NFR-5: input 只存最近 50 条上下文（足够复跑），不存全量 state.messages。
                # 全量历史会在每个 tick 重复存（单 tick 曾达 2078 条/927KB）导致膨胀。
                def _serialize_msgs(msgs):
                    from dataclasses import asdict
                    data = []
                    for m in msgs:
                        d = asdict(m)
                        d['sender_type'] = m.sender_type.value
                        d.pop('source_elements', None)
                        data.append(d)
                    return _json.dumps(data, ensure_ascii=False, default=str)

                # 序列化 LLM 完整消息流（含 system/user/assistant/tool/feedback/iterate）
                def _serialize_llm_messages(msgs):
                    data = []
                    for m in msgs:
                        d = dict(m)
                        # 截断单条消息内容，避免单 tick 存储过大
                        for key in ("content", "reasoning_content"):
                            val = d.get(key)
                            if isinstance(val, str) and len(val) > 12000:
                                d[key] = val[:12000] + "\n\n... [truncated]"
                        # tool_calls 参数可能很长，也做截断
                        if d.get("tool_calls"):
                            d["tool_calls"] = [
                                {
                                    "id": tc.get("id") or tc.get("tool_call_id"),
                                    "type": tc.get("type", "function"),
                                    "function": {
                                        "name": tc.get("function", {}).get("name") if isinstance(tc.get("function"), dict) else tc.get("tool_name"),
                                        "arguments": (tc.get("function", {}).get("arguments") if isinstance(tc.get("function"), dict) else tc.get("arguments", ""))[:2000],
                                    },
                                }
                                for tc in d["tool_calls"]
                            ]
                        data.append(d)
                    return _json.dumps(data, ensure_ascii=False, default=str)

                cursor = conn.execute("""INSERT INTO tick_log
                    (session_id, tick_id, chat_name, is_group,
                     messages_count, new_messages_count,
                     system_prompt, user_prompt, raw_response, tool_calls_json, tool_results_json,
                     session_input_messages_json, session_output_unreplied_json,
                     should_reply, replies_sent_json, send_results_json, send_success, screenshot_path,
                     self_refine_applied, feedback_decision, feedback_issues, iterate_count,
                     react_round_count, think_tool_called,
                     feedback_raw_response, iterate_raw_response, llm_messages_json)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                    self.session_id,
                    tick_id, chat_name, 1 if is_group else 0,
                    len(all_messages) if all_messages else 0,
                    len(unreplied),
                    getattr(self.generator, 'last_system_prompt', '') or '',
                    self.generator.text_for_logging(getattr(self.generator, 'last_user_prompt', '') or ''),
                    _raw_with_thinking(getattr(self.generator, 'last_raw_response', '') or '', getattr(self.generator, 'last_thinking', '')),
                    _json.dumps(getattr(self.generator, 'last_tool_calls', []) or [], ensure_ascii=False),
                    _json.dumps(tool_results, ensure_ascii=False),
                    _serialize_msgs(all_messages[-50:]) if all_messages else '[]',
                    _serialize_msgs(unreplied) if unreplied else '[]',
                    1 if replies else 0,
                    '[]',
                    _json.dumps(send_results, ensure_ascii=False),
                    None,  # send_success 预写为 NULL（待终结），发送完成后由 _update_tick_send_result 置 0/1
                    result.screenshot_path or '',
                    1 if getattr(self.generator, 'last_self_refine_applied', False) else 0,
                    getattr(self.generator, 'last_feedback_decision', '') or '',
                    _json.dumps(getattr(self.generator, 'last_feedback_issues', []) or [], ensure_ascii=False),
                    getattr(self.generator, 'last_iterate_count', 0) or 0,
                    len(getattr(self.generator, 'last_tool_calls', []) or []),
                    1 if any(tc.get('tool_name') == 'think' for tc in getattr(self.generator, 'last_tool_calls', []) or []) else 0,
                    getattr(self.generator, 'last_feedback_raw', '') or '',
                    getattr(self.generator, 'last_iterate_raw', '') or '',
                    _serialize_llm_messages(self.generator.messages_for_logging(getattr(self.generator, 'last_llm_messages', []) or [])),
                ))
                conn.commit()
                tick_row_id = cursor.lastrowid
            except Exception as e:
                self.logger.warning("tick_log 写入失败: %s", e)
            finally:
                if conn:
                    try:
                        conn.close()
                    except Exception as e:
                        self.logger.warning("close tick_log connection failed: %s", e)
            self.logger.log_decision(
                tick_id, should_reply=True,
                reason=f"触发回复条件 (未读 {len(unreplied)} 条，需回复 {len(to_reply)} 条，生成 {len(replies)} 条回复)",
                latest_text=unreplied[-1].text, reply_text=reply_text
            )
            if not replies:
                if getattr(self.generator, "last_generation_failed", False) is True:
                    self.logger.log_decision(
                        tick_id,
                        should_reply=False,
                        reason=f"LLM 生成失败，保留未读等待重试 ({len(unreplied)} 条)",
                        latest_text=unreplied[-1].text if unreplied else "",
                    )
                    self.debug_logger.log_action(
                        "none",
                        action_input="",
                        success=False,
                        error="LLM 生成失败，未标记已处理",
                    )
                    return
                exposure_block = getattr(self.generator, "last_exposure_block", None)
                if isinstance(exposure_block, dict) and exposure_block:
                    self.logger.log_decision(
                        tick_id, should_reply=False,
                        reason=f"大模型回复审查拦截，本轮不发送 ({exposure_block['rule']}，未读 {len(unreplied)} 条)",
                        latest_text=unreplied[-1].text if unreplied else ""
                    )
                    self.debug_logger.log_action("none", action_input="", success=False,
                                                 error=f"大模型回复审查拦截: {exposure_block.get('issues', [])}")
                    for msg in to_reply:
                        self.global_store.mark_replied(chat_name, msg, "(未回复)")
                    return
                # LLM 返回空 replies = 判断无需回复（群聊没@我/纯表情包等），
                # 属正常决策。补明确日志，避免被误读为"漏回"。
                self.logger.log_decision(
                    tick_id, should_reply=False,
                    reason=f"LLM 判断无需回复 (未读 {len(unreplied)} 条，均已处理)",
                    latest_text=unreplied[-1].text if unreplied else ""
                )
                self.debug_logger.log_action("none", action_input="", success=False, error="LLM 判断无需回复")
                # 即使不回复，也标记为已处理，避免下一轮又当成未读
                for msg in to_reply:
                    self.global_store.mark_replied(chat_name, msg, "(未回复)")
                return

            # 逐条发送回复，间隔 1.5 秒
            send_failed = False
            send_skipped = False  # 静默模式跳过（非真实失败），应视为已处理避免卡循环
            sent_replies = []
            for i, reply in enumerate(replies):
                with pipeline_log.bind(reply_trace_context), pipeline_log.step(
                        "send", dict(chat_name=chat_name, text=reply, index=i)) as record:
                    item = send_results[i]
                    item["status"] = "unconfirmed"
                    self._update_tick_send_result(tick_row_id, send_results)
                    action_result = self.sender.send(reply, chat_name=raw_chat_name, **title_options)
                    record.result = action_result
                    item["status"] = action_result.send_status
                    if item["status"] == "unconfirmed":
                        item.update(send_context(result, reply), submitted_at=time.time())
                    if action_result.error:
                        item["error"] = action_result.error
                    self._update_tick_send_result(tick_row_id, send_results)
                self.logger.log_send(tick_id, success=None if item["status"] == "unconfirmed" else False, text=reply,
                                     error=action_result.error, index=i, status=item["status"])
                if action_result.success:
                    sent_replies.append(reply)
                    self.debug_logger.log_action("send", action_input=reply, success=True)
                elif action_result.skipped:
                    # 静默模式主动跳过（非白名单聊天）：不真实发送，但视为已处理，
                    # mark_replied 避免该聊天因"未回复"反复重试占满轮询、挡住白名单群。
                    self.debug_logger.log_action("send", action_input=reply, success=False, error=action_result.error or "")
                    send_skipped = True
                    break
                else:
                    self.debug_logger.log_action("send", action_input=reply, success=False, error=action_result.error or "")
                    if i == 0 and item["status"] == "failed" and action_result.error == TARGET_MISMATCH:
                        self._target_retries[target] = (tuple(to_reply), bool(reference and reference.ambiguous))
                    send_failed = True
                    break
                if i < len(replies) - 1:
                    time.sleep(1.5)

            # 首条真实发送失败时保留未处理以便重试；若已有部分发送成功，则整批结束，
            # 避免下一轮再次发送前面已经送达的回复。
            # 静默跳过 mark_replied：本就不打算发，不卡循环让 bot 能轮到其他聊天。
            # 注意：这里标记的是本轮所有 unreplied（不只是 to_reply），
            # 因为 bot 已经看过并决策过，不需要反复处理。
            if not send_failed or sent_replies:
                delivered_text = " | ".join(sent_replies)
                to_reply_set = set(id(m) for m in to_reply)
                for msg in unreplied:
                    # 实际回复的消息用真实 reply_text，选择不回复的消息用空字符串标记为已处理
                    self.global_store.mark_replied(
                        chat_name, msg,
                        delivered_text if id(msg) in to_reply_set else ""
                    )
                if send_skipped:
                    self.logger.info("[Bot] 静默跳过已 mark_replied，下轮不再重试 %s", chat_name)
            else:
                self.logger.info("[Bot] 发送失败，未 mark_replied，下轮仍会重试 %s", chat_name)

            # Judge 评分已由 generator._submit_to_judge 异步处理（唯一路径）

            # 触发记忆更新（异步，不阻塞）
            if self.memory_engine is not None and sent_replies:
                if is_group:
                    # 群聊：同时更新群 wiki 和最后发言者 wiki
                    self.memory_engine.update_group_wiki(
                        group_name=chat_name,
                        chat_name=chat_name,
                        messages=to_reply,
                        bot_replies=sent_replies,
                    )
                    user_name = to_reply[-1].sender if to_reply else ""
                    if user_name:
                        self.memory_engine.update_user_wiki(
                            user_name=user_name,
                            chat_name=chat_name,
                            messages=to_reply,
                            bot_replies=sent_replies,
                        )
                else:
                    # 私聊：只更新用户 wiki
                    self.memory_engine.update_user_wiki(
                        user_name=chat_name,
                        chat_name=chat_name,
                        messages=to_reply,
                        bot_replies=sent_replies,
                    )
            return

        except DecisionPointCutoff:
            self._replay_cutoff_reached = True
            raise
        except Exception as exc:
            self.logger.log_exception(tick_id, phase="tick", exc=exc)
            if self.debug_logger.current:
                self.debug_logger.log_action("none", action_input="", success=False, error=f"异常: {exc}")
            raise
        finally:
            if self.debug_logger.current is not None:
                if self.replay_archive is not None:
                    try:
                        self.replay_archive.finish_tick(tick_id, self.debug_logger.current)
                    except Exception as e:
                        self.logger.warning("生产回放归档失败: %s", e)
                try:
                    path = self.debug_logger.save()
                    self.logger.debug(f"调试日志已保存: {path}")
                except Exception as e:
                    self.logger.warning("调试日志保存失败: %s", e)
                self.debug_logger.current = None
            if self.replay_archive is None:
                self.save_sessions()

    def save_sessions(self) -> None:
        """保存全局状态到磁盘（增量保存，只保存有变化的聊天）。"""
        if self.replay_archive is not None:
            self.logger.info("生产单步回放不保存全局状态")
            return
        try:
            self.global_store.save()
        except Exception as e:
            self.logger.warning(f"保存全局状态失败: {e}")

    def _update_tick_send_result(self, row_id: int | None, results: list[dict]) -> bool:
        """逐条提交发送进度，整批未终结时保留 NULL。"""
        if row_id is None:
            return False
        conn = None
        try:
            import json

            from src.badcase.case_db import get_db
            sent = [item["text"] for item in results if confirmed_send(item)]
            success = None
            if len(sent) == len(results):
                success = 1
            elif (not any(item["status"] == "unconfirmed" for item in results)
                  and any(item["status"] in ("failed", "skipped") for item in results)):
                success = 0
            conn = get_db()._get_conn()
            cursor = conn.execute(
                """UPDATE tick_log SET send_results_json=?, replies_sent_json=?, send_success=? WHERE id=?""",
                (json.dumps(results, ensure_ascii=False), json.dumps(sent, ensure_ascii=False), success, row_id),
            )
            conn.commit()
            return cursor.rowcount == 1
        except Exception as e:
            self.logger.warning("tick_log 发送结果更新失败: %s", e)
            return False
        finally:
            if conn:
                try:
                    conn.close()
                except Exception as e:
                    self.logger.warning("close tick_log connection failed: %s", e)

    def run_auto(self, interval: float = 5.0) -> None:
        """自动运行主循环"""
        self.running = True
        self._interval = interval
        while self.running:
            tick_started = time.monotonic()
            try:
                self.tick()
            except DecisionPointCutoff as e:
                self.running = False
                self.logger.info("生产单步回放已在安全边界停止: %s", e)
            except Exception as e:
                self.logger.error(f"Tick #{self._tick_id} 未捕获异常: {e}", exc_info=True)
            # 每 60 个 tick（约 15 分钟，按 15s 间隔）输出一次 DeepSeek token 统计
            if self._tick_id > 0 and self._tick_id % 60 == 0:
                from src.utils.qwen_client import QwenClient
                QwenClient.log_token_stats(self.logger.runtime_logger)
            time.sleep(max(0.0, interval - (time.monotonic() - tick_started)))

    _SERVICE_ACCOUNT_NAMES = {"服务号", "订阅号", "公众号"}

    def _recover_from_non_chat_view(self, result: PerceptionResult) -> bool:
        """当当前视图为服务号/订阅号/公众号列表时，点击左上角返回按钮回到聊天视图。

        检测依据：
        1. layout 层识别到标题栏包含"服务号/订阅号/公众号"字样；
        2. fallback：API/OCR 返回的 chat_name 本身就是这三个名称之一。
        只在明确识别为该视图时才点击返回，避免在其他非聊天视图误操作。
        """
        is_service = result.is_service_account_list
        if not is_service:
            # API 路径（如 SmartPipeline）可能更准确地识别出 chat_name='服务号'
            chat_name = _normalize_chat_name(result.chat_name or "")
            if chat_name in self._SERVICE_ACCOUNT_NAMES:
                is_service = True
        if not is_service:
            return False

        # 冷却：避免连续 tick 高频点击返回
        now = time.time()
        if getattr(self, '_last_recovery_time', 0) and now - self._last_recovery_time < 3.0:
            self.logger.info("[Recovery] 恢复冷却中，跳过本次返回")
            return False

        window_rect = result.window_rect
        scale_factor = result.scale_factor
        if window_rect is None:
            self.logger.warning("[Recovery] window_rect 为空，无法点击返回")
            return False

        self.logger.warning("[Recovery] 检测到服务号/公众号列表，点击左上角返回按钮")
        try:
            clicker = ChatListClicker(window_rect, scale_factor)
            if clicker.click_back_button():
                self._last_recovery_time = time.time()
                self.logger.info("[Recovery] 返回按钮已点击，等待下一轮重新感知")
                return True
            self.logger.warning("[Recovery] 点击返回按钮失败")
            return False
        except Exception as e:
            self.logger.warning(f"[Recovery] 点击返回按钮异常: {e}")
            return False

    def _try_switch_to_unread_chat(self, result: PerceptionResult) -> str:
        """根据截图未读角标，切换到未读数最多的聊天。"""
        if not getattr(self, 'enable_chat_switch', True):
            return ""

        unread_items = [
            item for item in result.chat_list_items
            if item.unread_count
            and not _chat_names_match(item.nickname, result.chat_name)
            and not any(_chat_names_match(item.nickname, name) for name in self.no_reply_chats)
        ]
        if not unread_items:
            return ""

        target = max(unread_items, key=lambda item: int(item.unread_count) if item.unread_count.isdigit() else 0)
        target_name = target.nickname
        now = time.time()
        if _chat_names_match(target_name, self._last_switch_target) and (now - self._last_switch_time) < self._switch_debounce_seconds:
            self.logger.info(f"防抖: {target_name} 最近已切换，跳过")
            return ""
        if result.window_rect is None:
            self.logger.info("window_rect 为 None，无法切换")
            return ""

        clicker = ChatListClicker(result.window_rect, result.scale_factor)
        if not clicker.click_item(target):
            self.logger.info(f"点击失败: '{target_name}'")
            return ""

        self._last_switch_target = target_name
        self._last_switch_time = now
        self.logger.info(f"🔄 切换聊天: {target_name!r} (未读 {target.unread_count})")
        self.debug_logger.log_bot_decision(switch_target=target_name, switch_reason=f"未读 {target.unread_count}")
        return target_name

    def send_to_chat(self, chat_name: str, text: str) -> ActionResult:
        """外部系统调用此接口主动发消息到指定聊天。"""
        result = self.sender.send(text, chat_name=chat_name)
        if result.success:
            norm = _normalize_chat_name(chat_name)
            # 创建一条虚拟的已回复消息记录，放入 pending 等感知层确认
            from src.models.base import ChatMessage, SenderType
            msg = ChatMessage(
                text=text, sender="自己", sender_type=SenderType.SELF,
                chat_name=norm, replied=True, reply_text=text, reply_time=time.time()
            )
            state = self.global_store.chats.get(norm)
            if state is not None:
                with self._pending_lock:
                    state.pending_self_messages.append(msg)
                self.logger.info("[Pending] %s 记录 pending self 消息 (pending 队列长度=%d): %.60s",
                                     norm, len(state.pending_self_messages), text)
        return result
