#!/usr/bin/env python3
"""L5 Bot Orchestrator - 主循环编排"""

import logging as _logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from src.action.chat_list_clicker import ChatListClicker
from src.action.chat_title import TitleReference, title_reference
from src.action.login_recovery import LoginRecoveryStatus, WeChatLoginHandler
from src.action.message_sender import TARGET_MISMATCH, WeChatMessageSender
from src.benchmarks.production_replay_archive import (
    DecisionPointCutoff,
    ProductionReplayArchive,
    ReplaySender,
    ReplaySideEffectSink,
)
from src.bot import reply_log
from src.capture.window_capture import WeChatNotReadyError
from src.logging.bot_logger import BotLogger, get_logger
from src.memory import MemoryEngine
from src.models.base import ActionResult, ChatMessage, PerceptionResult, SenderType
from src.perception.bot_pipeline import BotPerceptionPipeline
from src.reply.digital_human import DigitalHumanReplyGenerator, load_digital_human_config
from src.reply.policy import ReplyPolicy
from src.reply import pipeline_log
from src.reply.send_confirmation import send_context
from src.session.global_store import ChatState, GlobalStore
from wechat_reader.capture_lease import exclusive_capture
from src.utils.chat_utils import _chat_name_key, _chat_names_match, _normalize_chat_name
from src.utils.debug_logger import DebugLogger


@dataclass(frozen=True)
class _ReplyBatch:
    tick_id: int
    chat_name: str
    frame: PerceptionResult
    history: list[ChatMessage]
    unread: list[ChatMessage]
    targets: list[ChatMessage]
    reference: TitleReference | None
    draft_only: bool

    @property
    def target(self) -> tuple[str, bool]:
        return self.frame.chat_name, self.frame.is_group

    @property
    def title_options(self) -> dict:
        return {"reference": self.reference} if self.reference is not None else {}


class WeChatBot:
    def __init__(self, profile=None, on_message: Optional[Callable] = None, llm_client=None,
                 debug_mode: bool = False, *, perception=None,
                 enable_chat_switch: bool = True):
        try:
            self._initialize(profile, on_message, llm_client, debug_mode,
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

    def _initialize(self, profile, on_message, llm_client, debug_mode, perception,
                    enable_chat_switch: bool = True):
        # 先初始化 logger，后续各步骤都可能需要记录日志
        self.logger: BotLogger = get_logger()
        if perception is not None:
            self.perception = perception
        else:
            self.perception = BotPerceptionPipeline(profile)
        self.global_store = GlobalStore()
        self.policy = ReplyPolicy(require_at_in_group=False)
        self.group_reply_enabled = os.environ.get("WECHAT_GROUP_REPLY_ENABLED", "0") == "1"
        self.live_lists: Callable[[], tuple[str, str]] | None = None
        self._lists = os.environ.get("SILENT_WHITELIST", ""), os.environ.get("WECHAT_DRAFT_ONLY_GROUPS", "")
        self.draft_only_groups = self._draft_groups(self._lists[1])
        if self.draft_only_groups:
            self.logger.info("仅生成群聊已启用，JEV 发送阈值 1.0，禁止发送：%s", sorted(self.draft_only_groups))

        # 启动时自动同步 knowledge_source.md → JSON / wiki
        try:
            import sys
            sys.path.insert(0, str(Path(__file__).parent.parent.parent))
            from scripts.sync_knowledge import sync
            if sync():
                print("[knowledge] 已自动同步 knowledge_source.md")
        except Exception as e:
            print(f"[knowledge] 同步失败: {e}")

        self.memory_engine = MemoryEngine(llm_client=llm_client) if llm_client is not None else None
        self.logger.info("正在初始化 digital-human，完成后开始聊天轮询...")
        startup_started = time.monotonic()
        config = load_digital_human_config()
        parallel_review = config.get("direct_context") is True and os.environ.get("WECHAT_PARALLEL_REVIEW") == "1"
        self.generator = DigitalHumanReplyGenerator(**config, parallel_review=parallel_review)
        self.logger.info("digital-human 初始化完成，耗时 %.2f 秒；使用 production；群聊回复%s；并行审核%s；禁止回退原 C0",
                         time.monotonic() - startup_started, "已开启" if self.group_reply_enabled else "已关闭",
                         "已开启" if parallel_review else "已关闭")
        self.sender: WeChatMessageSender | ReplaySender = WeChatMessageSender(
            silent_mode=os.environ.get("WECHAT_SILENT_MODE") == "1")

        self._login_handler = WeChatLoginHandler()
        self.on_message = on_message
        self.enable_chat_switch = enable_chat_switch
        self.running = False
        self.session_id = time.strftime("%Y%m%d%H%M%S") + "_" + str(os.getpid())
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
                dependency_files = [
                    Path(__file__),
                    project_root / "src" / "reply" / "policy.py",
                    project_root / "src" / "reply" / "digital_human.py",
                    project_root / "src" / "reply" / "dh_runtime.py",
                    project_root / "src" / "reply" / "dh_worker.py",
                    project_root / "config" / "digital_human.json",
                ]
                replay_archive.capture_session_start(
                    self.global_store,
                    source_files=dependency_files,
                )
                side_effect_sink = ReplaySideEffectSink(
                    replay_archive.session_dir / "blocked_side_effects.jsonl"
                )
                self.sender = ReplaySender(side_effect_sink, self.sender)
                self.replay_archive = replay_archive
                self.enable_chat_switch = False
            except Exception as e:
                raise RuntimeError("生产回放安全初始化失败；已拒绝退回普通生产模式") from e

    @staticmethod
    def _draft_groups(raw: str) -> set[str]:
        return {_chat_name_key(name) for name in raw.split(",") if name.strip()}

    def _draft_only(self, frame: PerceptionResult) -> bool:
        return frame.is_group and _chat_name_key(frame.chat_name) in self.draft_only_groups

    def _refresh_lists(self) -> bool:
        if self.live_lists is None or self.replay_archive is not None:
            return False
        try:
            lists = self.live_lists()
        except (OSError, UnicodeError):
            self.logger.error("读取 .env 失败，保留原白名单", exc_info=True)
            return False
        if lists == self._lists:
            return False
        self.sender.set_silent_whitelist(lists[0])
        self.draft_only_groups = self._draft_groups(lists[1])
        self._lists = lists
        self.logger.info("白名单已热更新，静默例外=%s，仅生成群聊=%s", lists[0], sorted(self.draft_only_groups))
        return True

    @exclusive_capture
    def tick(self) -> None:
        """执行一轮: 感知 -> 去重 -> 决策 -> 回复."""
        self._tick_id += 1
        tick_id = self._tick_id
        self.logger.log_tick_start(tick_id, interval=getattr(self, '_interval', 5.0))

        # 在 tick 一开始就初始化调试日志，即使 perceive() 失败也有记录
        self.debug_logger.start_tick(tick_id, "")
        if self.replay_archive is not None:
            try:
                self.replay_archive.begin_tick(tick_id, self.global_store)
            except Exception as e:
                raise DecisionPointCutoff("生产回放 tick 起点归档失败，已安全停止") from e

        try:
            self._refresh_lists()
            result = self._perceive(tick_id)
            if result is None:
                return

            chat_name = self._current_chat(result)
            if not chat_name:
                return
            messages = result.messages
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
                chat_name, messages, is_group=result.is_group
            )
            new_self = getattr(state, "new_self_messages", None)
            if self.replay_archive is None and isinstance(new_self, list) and new_self:
                reply_log.confirm_pending(self.logger, chat_name, result, new_self)

            self._log_session(tick_id, chat_name, messages, unreplied, state)
            draft_only = self._draft_only(result)
            targets = self._reply_targets(tick_id, result, chat_name, state, unreplied, draft_only)
            if not targets:
                return

            history = getattr(state, "messages", [])
            batch = _ReplyBatch(
                tick_id=tick_id, chat_name=chat_name, frame=result,
                history=history if isinstance(history, list) else [],
                unread=unreplied, targets=targets, reference=title_reference(result), draft_only=draft_only,
            )
            if self._waiting_for_title(batch, new_self):
                return
            replies, trace, send_policy = self._generate_replies(batch)
            results = [] if send_policy else [dict(text=reply, status="not_attempted") for reply in replies]
            row_id = reply_log.record_generation(
                self.logger, session_id=self.session_id, tick_id=tick_id, chat_name=chat_name,
                frame=result, history=batch.history, unread=unreplied, generator=self.generator, results=results,
            )
            if send_policy and replies:
                reason = "生成期间移出白名单，不发送" if send_policy.get("revoked") else "群聊仅生成，不发送"
                if send_policy.get("below_threshold"):
                    reason += f"（JEV {send_policy['score']:.5f} 低于发送阈值 {send_policy['threshold']}）"
                self.logger.log_decision(tick_id, should_reply=False, reason=reason,
                                         latest_text=unreplied[-1].text, reply_text=" | ".join(replies))
                self.debug_logger.log_action("none", action_input="", success=True)
                self._finish_batch(batch, [])
                return
            self.logger.log_decision(
                tick_id, should_reply=True,
                reason=f"触发回复条件 (未读 {len(unreplied)} 条，需回复 {len(targets)} 条，生成 {len(replies)} 条回复)",
                latest_text=unreplied[-1].text, reply_text=" | ".join(replies),
            )
            if not replies:
                self._handle_empty_reply(batch)
                return
            self._send_replies(batch, trace, row_id, results)

        except DecisionPointCutoff:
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

    def _perceive(self, tick_id: int) -> PerceptionResult | None:
        try:
            result = self.perception.perceive()
        except WeChatNotReadyError:
            if self.replay_archive is not None:
                raise DecisionPointCutoff("生产回放不执行登录恢复，已安全停止")
            now = time.monotonic()
            if now - self._last_login_recovery_at < self._login_recovery_cooldown_seconds:
                self.logger.log_capture(tick_id, success=False, error="微信未就绪，登录恢复冷却中，跳过本 tick")
                self.debug_logger.log_action("none", action_input="", success=False, error="微信未就绪: 登录恢复冷却中")
                return None
            self._last_login_recovery_at = now
            recovery = self._login_handler.handle()
            if recovery.status == LoginRecoveryStatus.SUCCESS:
                try:
                    result = self.perception.perceive()
                except WeChatNotReadyError:
                    # 每 tick 最多恢复一次：恢复后仍不就绪则本 tick 直接结束，避免单 tick 内无限往复
                    self.logger.log_capture(tick_id, success=False, error="登录恢复后微信仍未就绪，下个 tick 再试")
                    self.debug_logger.log_action("none", action_input="", success=False, error="恢复后仍微信未就绪")
                    return None
            else:
                self.logger.log_capture(tick_id, success=False, error=f"微信未就绪且恢复失败: {recovery.message}")
                self.debug_logger.log_action("none", action_input="", success=False, error=f"微信未就绪: {recovery.message}")
                return None

        if result is None:
            capture_error = (
                "未能获取微信窗口画面。请确认微信已登录且窗口未最小化，并检查实际启动 Bot "
                "的应用是否已获得屏幕录制权限；如从自动化开发环境启动，请改用已授权的普通终端重试"
            )
            self.logger.log_capture(tick_id, success=False, error=capture_error)
            self.logger.warning(capture_error)
            self.debug_logger.log_action("none", action_input="", success=False, error="perceive 返回 None")
            return None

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
        return result

    def _current_chat(self, result: PerceptionResult) -> str:
        messages = result.messages
        chat_name = _normalize_chat_name(result.chat_name or "")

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
                    return ""
                # 恢复失败或本身就是普通视图，尝试切换到未读
                self.logger.warning("尝试切换到未读")
                switch_target = self._try_switch_to_unread_chat(result)
                if switch_target:
                    self.debug_logger.log_action("switch", action_input=switch_target, success=True)
                else:
                    self.debug_logger.log_action("none", action_input="", success=False, error="聊天名为空且无未读")
            return ""

        # API/Layout 识别到当前是服务号/订阅号/公众号列表，触发返回
        if chat_name in self._SERVICE_ACCOUNT_NAMES:
            self.logger.warning(f"当前聊天名为'{chat_name}'，处于服务号/公众号列表，尝试返回")
            recovered = (
                self._recover_from_non_chat_view(result)
                if self.replay_archive is None else False
            )
            if recovered:
                self.debug_logger.log_action("recover", action_input="back_button", success=True, error=f"尝试从{chat_name}列表返回")
                return ""
        return chat_name

    def _log_session(self, tick_id: int, chat_name: str, messages: list[ChatMessage],
                     unreplied: list[ChatMessage], state: ChatState) -> None:
        def describe(m: ChatMessage) -> dict:
            return dict(sender=m.sender, sender_type=m.sender_type.value, text=m.text,
                        type=m.message_type, image_desc=m.image_description,
                        image_dup=m.is_image_duplicate, replied=m.replied)

        msg_dicts = [describe(m) for m in messages]
        try:
            total_stored = len(state.messages)
        except (TypeError, AttributeError):
            total_stored = 0
        self.debug_logger.log_session(
            input_chat_name=chat_name,
            input_messages=msg_dicts,
            output_unreplied=[describe(m) for m in unreplied],
            total_stored=total_stored,
        )

        self.logger.log_messages(
            tick_id=tick_id,
            total_messages=len(messages),
            new_messages=len(unreplied),
            message_details=msg_dicts,
        )

    def _reply_targets(self, tick_id: int, result: PerceptionResult, chat_name: str,
                       state: ChatState, unreplied: list[ChatMessage], draft_only: bool) -> list[ChatMessage]:
        raw_chat_name = result.chat_name
        is_group = result.is_group
        if is_group and not self.group_reply_enabled:
            self.logger.log_decision(
                tick_id, should_reply=False, reason="群聊回复已关闭",
                latest_text=unreplied[-1].text if unreplied else "",
            )
            self.debug_logger.log_action("none", action_input="", success=False, error="群聊回复已关闭")
            switch_target = self._try_switch_to_unread_chat(result)
            if switch_target:
                self.debug_logger.log_action("switch", action_input=switch_target, success=True)
            return []

        if not unreplied:
            self._target_retries.pop((raw_chat_name, is_group), None)
            self.logger.log_decision(tick_id, should_reply=False, reason="无未回复消息", latest_text="")
            self.debug_logger.log_action("none", action_input="", success=False, error="无未回复消息")
            # 当前聊天无未回复消息，尝试切换到其他未读聊天
            switch_target = self._try_switch_to_unread_chat(result)
            if switch_target:
                self.debug_logger.log_action(f"switch:{switch_target}")
            return []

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
                latest_text=unreplied[-1].text,
            )
            self.debug_logger.log_bot_decision(
                chat_name=chat_name,
                new_messages_count=len(unreplied),
                should_reply=False,
                switch_reason=skip_reason,
            )
            self.debug_logger.log_action("none", action_input="", success=False, error=skip_reason)
            return []

        if self.sender.silent_mode and not draft_only and not self.sender.in_silent_whitelist(chat_name):
            reason = error = f"静默模式非白名单，跳过 LLM: {chat_name}"
        elif chat_name in {_normalize_chat_name(c) for c in self.no_reply_chats}:
            reason = f"当前聊天 '{chat_name}' 在免回复列表中"
            error = "免回复聊天"
        else:
            return to_reply

        self.logger.log_decision(tick_id, should_reply=False, reason=reason, latest_text=unreplied[-1].text)
        self.debug_logger.log_action("none", action_input="", success=False, error=error)
        if self.replay_archive is None:
            for msg in unreplied:
                self.global_store.mark_replied(chat_name, msg, "")
        switch_target = self._try_switch_to_unread_chat(result)
        if switch_target:
            self.debug_logger.log_action("switch", action_input=switch_target, success=True)
        return []

    def _waiting_for_title(self, batch: _ReplyBatch, new_self: list[ChatMessage] | None) -> bool:
        pending = self._target_retries.get(batch.target)
        if pending is None:
            return False
        previous, ambiguous = pending
        same_batch = len(previous) == len(batch.targets) and all(a is b for a, b in zip(previous, batch.targets))
        needs_list = ambiguous and not (batch.frame.debug_info or {}).get("api_chat_list")
        if (same_batch and not new_self
                and (needs_list or not self.sender.target_matches(batch.frame.chat_name, **batch.title_options))):
            reason = "会话标题仍未确认，保留待回复，跳过重复生成"
            self.logger.log_decision(batch.tick_id, should_reply=False, reason=reason, latest_text="")
            self.debug_logger.log_action("none", action_input="", success=False, error=reason)
            if batch.frame.messages:
                self._try_switch_to_unread_chat(batch.frame)
            return True
        self._target_retries.pop(batch.target)
        return False

    def _generate_replies(self, batch: _ReplyBatch) -> tuple[list[str], dict, dict]:
        tick_id = batch.tick_id
        is_group = batch.frame.is_group
        started = time.monotonic()
        if self.replay_archive is not None:
            try:
                self.replay_archive.capture_generator_pre_state(tick_id, self.generator)
            except Exception as e:
                raise DecisionPointCutoff("生产回放生成前状态归档失败，已安全停止") from e

        inputs = dict(chat_name=batch.chat_name, is_group=is_group, messages=batch.history, targets=batch.targets)
        with pipeline_log.step("reply", inputs, session_id=self.session_id, tick_id=tick_id) as record:
            trace = pipeline_log.context()
            replies = self.generator.generate(batch.targets, batch.history, is_group=is_group, tick_id=tick_id)
            record.result = dict(
                replies=replies, trace=self.generator.last_generation_trace,
                generation_failed=self.generator.last_generation_failed,
                raw_response=self.generator.last_raw_response,
                exposure_block=self.generator.last_exposure_block,
            )
            send_policy = {}
            changed = bool(replies) and self._refresh_lists()
            if batch.draft_only or (changed and self._draft_only(batch.frame)):
                score = next((step.get("score") for step in reversed(self.generator.last_generation_trace)
                              if step.get("type") == "reply_review"), None)
                threshold = 1.0
                send_policy = dict(draft_only=True, threshold=threshold, score=score,
                                   below_threshold=score < threshold if score is not None else None)
            elif changed and self.sender.silent_mode and not self.sender.in_silent_whitelist(batch.chat_name):
                send_policy = dict(revoked=True)
            if send_policy:
                record.result["send_policy"] = send_policy
        elapsed_ms = (time.monotonic() - started) * 1000
        if self.debug_logger.current is not None:
            self.debug_logger.log_reply_generation(
                user_prompt=self.generator.last_user_prompt,
                raw_response=self.generator.last_raw_response,
                trace=self.generator.last_generation_trace,
                active_llm=self.generator.last_active_llm,
            )
        self.debug_logger.log_bot_decision(
            chat_name=batch.chat_name, new_messages_count=len(batch.unread),
            should_reply=not send_policy, reply_target=batch.unread[-1].text, reply_text=" | ".join(replies),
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

        self.logger.info(f"[Perf][Tick] LLM generate total={elapsed_ms:.0f}ms replies={len(replies)}")
        return replies, trace, send_policy

    def _handle_empty_reply(self, batch: _ReplyBatch) -> None:
        count = len(batch.unread)
        latest = batch.unread[-1].text
        if self.generator.last_generation_failed is True:
            self.logger.log_decision(batch.tick_id, should_reply=False, latest_text=latest,
                                     reason=f"LLM 生成失败，保留未读等待重试 ({count} 条)")
            self.debug_logger.log_action("none", action_input="", success=False, error="LLM 生成失败，未标记已处理")
            return

        block = self.generator.last_exposure_block
        if block:
            reason = f"大模型回复审查拦截，本轮不发送 ({block['rule']}，未读 {count} 条)"
            error = f"大模型回复审查拦截: {block.get('issues', [])}"
        else:
            reason = f"LLM 判断无需回复 (未读 {count} 条，均已处理)"
            error = "LLM 判断无需回复"
        self.logger.log_decision(batch.tick_id, should_reply=False, latest_text=latest, reason=reason)
        self.debug_logger.log_action("none", action_input="", success=False, error=error)
        for msg in batch.targets:
            self.global_store.mark_replied(batch.chat_name, msg, "(未回复)")

    def _send_replies(self, batch: _ReplyBatch, trace: dict, row_id: int | None, results: list[dict]) -> None:
        submitted = []
        skipped = False
        for index, item in enumerate(results):
            text = item["text"]
            with pipeline_log.bind(trace), pipeline_log.step(
                    "send", dict(chat_name=batch.chat_name, text=text, index=index)) as record:
                item["status"] = "unconfirmed"
                reply_log.update_send_result(self.logger, row_id, results)
                action = self.sender.send(text, chat_name=batch.frame.chat_name, **batch.title_options)
                record.result = action
                item["status"] = action.send_status
                if item["status"] == "unconfirmed":
                    item.update(send_context(batch.frame, text), submitted_at=time.time())
                if action.error:
                    item["error"] = action.error
                reply_log.update_send_result(self.logger, row_id, results)
            self.logger.log_send(batch.tick_id, success=None if item["status"] == "unconfirmed" else False,
                                 text=text, error=action.error, index=index, status=item["status"])
            if not action.success:
                self.debug_logger.log_action("send", action_input=text, success=False, error=action.error or "")
                skipped = action.skipped
                if index == 0 and item["status"] == "failed" and action.error == TARGET_MISMATCH:
                    ambiguous = bool(batch.reference and batch.reference.ambiguous)
                    self._target_retries[batch.target] = (tuple(batch.targets), ambiguous)
                break

            submitted.append(text)
            self.debug_logger.log_action("send", action_input=text, success=True)
            if index < len(results) - 1:
                time.sleep(1.5)

        if not submitted and not skipped:
            self.logger.info("[Bot] 发送失败，未 mark_replied，下轮仍会重试 %s", batch.chat_name)
            return
        self._finish_batch(batch, submitted)
        if skipped:
            self.logger.info("[Bot] 静默跳过已 mark_replied，下轮不再重试 %s", batch.chat_name)

    def _finish_batch(self, batch: _ReplyBatch, submitted: list[str]) -> None:
        reply_text = " | ".join(submitted)
        target_ids = {id(msg) for msg in batch.targets}
        for msg in batch.unread:
            self.global_store.mark_replied(batch.chat_name, msg, reply_text if id(msg) in target_ids else "")

        if self.memory_engine is None or not submitted:
            return
        user_name = batch.chat_name
        if batch.frame.is_group:
            self.memory_engine.update_group_wiki(
                group_name=batch.chat_name, chat_name=batch.chat_name,
                messages=batch.targets, bot_replies=submitted,
            )
            user_name = batch.targets[-1].sender
        if user_name:
            self.memory_engine.update_user_wiki(
                user_name=user_name, chat_name=batch.chat_name,
                messages=batch.targets, bot_replies=submitted,
            )

    def save_sessions(self) -> None:
        """保存全局状态到磁盘（增量保存，只保存有变化的聊天）。"""
        if self.replay_archive is not None:
            self.logger.info("生产单步回放不保存全局状态")
            return
        try:
            self.global_store.save()
        except Exception as e:
            self.logger.warning(f"保存全局状态失败: {e}")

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
