#!/usr/bin/env python3
"""L4 Action Layer - Message Sender

负责发送消息到微信窗口。
"""

import logging
import os
import re
import tempfile
import threading
import time
import unicodedata
from abc import ABC, abstractmethod
from contextlib import contextmanager

from src.action.chat_title import TitleReference, read_title
from src.action.system_automation import MacOSSystemAutomation, SystemAutomation
from src.models.base import ActionResult
from src.utils.chat_utils import _chat_name_key

_logger = logging.getLogger("src.message_sender")
TARGET_MISMATCH = "无法确认当前微信会话与发送目标一致，已停止发送"


class MessageSender(ABC):
    """消息发送器抽象基类"""

    @abstractmethod
    def send(self, text: str) -> ActionResult:
        """发送文本消息"""
        pass

    @abstractmethod
    def send_image(self, image_path: str) -> ActionResult:
        """发送图片消息"""
        pass

    @abstractmethod
    def send_file(self, file_path: str, chat_name: str = "") -> ActionResult:
        """发送文件"""
        pass


class WeChatMessageSender(MessageSender):
    """基于 AppleScript 的微信消息发送器

    安全改进（2026-05-16）：
    1. 每次重试都从头开始（重新激活 + focus + pbcopy），避免窗口焦点丢失后后续重试白给。
    2. 粘贴前验证 WeChat 是 frontmost 进程，防止消息发到其他应用。
    3. 异常内容熔断：verify 读到的内容长度超过预期 3 倍时立即中止，防止误删/误发其他窗口内容。

    架构改进（2026-06-21）：
    1. 所有系统 UI 调用通过 SystemAutomation 抽象，便于 mock 和跨平台扩展。
    2. 移除 message_sender.py 中的直接 subprocess 调用。

    静默模式（2026-05-29）：
    - silent_mode=True 时不实际发送消息，只生成回复并记录日志
    - 用于数据收集、实验、调试，避免打扰用户
    """

    def __init__(
        self,
        silent_mode: bool = False,
        automation: SystemAutomation | None = None,
    ):
        self.silent_mode = silent_mode
        self.automation = automation or MacOSSystemAutomation()
        # 白名单：静默模式下仍然实际发送的聊天（逗号分隔的聊天名）
        self.set_silent_whitelist(os.environ.get("SILENT_WHITELIST", ""))
        # 发送锁：确保整个 save_clipboard → send → restore_clipboard 流程串行，
        # 防止并发 send 导致剪贴板内容互相覆盖/丢失
        self._send_lock = threading.Lock()
        self._title_reference: TitleReference | None = None

    def set_silent_whitelist(self, raw: str) -> None:
        self._silent_whitelist = {n.strip() for n in raw.split(",") if n.strip()}

    def _in_silent_whitelist(self, chat_name: str) -> bool:
        """判断 chat_name 是否在静默白名单内。

        群聊实际名常带未读数后缀（如「示例交流群 (45)」），而白名单写的是
        干净群名（「示例交流群」）。先剥掉末尾「 (N)」后缀并统一全半角、空格，
        再做精确匹配，避免相似名称的其他聊天被误发。
        """
        if not chat_name:
            return False
        # 剥掉末尾未读数后缀，如 "示例交流群 (45)" -> "示例交流群"
        cleaned = re.sub(r"\s*\(\d+\)\s*$", "", chat_name).strip()
        def normalize(value: str) -> str:
            return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()

        candidates = {normalize(chat_name), normalize(cleaned)}
        whitelist = {normalize(name) for name in self._silent_whitelist}
        return bool(candidates & whitelist)

    def in_silent_whitelist(self, chat_name: str) -> bool:
        """公开方法：判断 chat_name 是否在静默白名单内。"""
        return self._in_silent_whitelist(chat_name)

    # ------------------------------------------------------------------
    # 原子操作辅助方法
    # ------------------------------------------------------------------

    def _ensure_wechat_frontmost(self, max_retries: int = 3) -> tuple[bool, str]:
        """确保 WeChat 是当前 frontmost 进程，如果不是则重试激活。"""
        front_app = "unknown"
        for attempt in range(max_retries):
            is_front, info = self.automation.get_frontmost_app("WeChat")
            if is_front:
                _logger.info(f"[Sender] 窗口激活验证通过 (attempt {attempt + 1}/{max_retries})")
                return True, ""
            front_app = info
            _logger.warning(
                f"[Sender] frontmost 应用是 '{info}'，不是 WeChat "
                f"(attempt {attempt + 1}/{max_retries})"
            )
            if attempt < max_retries - 1:
                time.sleep(0.3)

        return False, f"无法将 WeChat 设为 frontmost，最后查询到的应用: {front_app}"

    def _focus_input(self) -> tuple[int, str]:
        """点击微信窗口底部中央（输入框大致位置）获取焦点。"""
        ok, rect, err = self.automation.get_window_rect("WeChat")
        if not ok or rect is None:
            _logger.warning(f"[Sender] 获取窗口坐标失败: {err}")
            return 1, f"获取窗口坐标失败: {err}"
        click_x = int(rect.x + rect.width / 2)
        click_y = int(rect.y + rect.height - 60)
        _logger.info(f"[Sender] focus 输入框: rect={rect}, click=({click_x}, {click_y})")
        if not self.automation.click_at(click_x, click_y):
            _logger.warning("[Sender] 点击输入框失败")
            return 1, "点击输入框失败"
        time.sleep(0.2)
        return 0, ""

    def _pbcopy(self, text: str) -> tuple[int, str]:
        """将文本复制到剪贴板。"""
        if self.automation.set_clipboard_text(text):
            return 0, ""
        return 1, "pbcopy 失败"

    @contextmanager
    def _target_scope(self, chat_name, reference):
        with self._send_lock:
            self._title_reference = reference if reference and reference.name == chat_name else None
            try:
                yield
            finally:
                self._title_reference = None

    def _read_chat_title(self) -> str:
        if not isinstance(self.automation, MacOSSystemAutomation):
            return ""
        ok, window, _ = self.automation.get_window_rect("WeChat")
        if not ok or window is None or window.height < 52:
            return ""
        return read_title(window, self._title_reference)

    def _require_target(self, chat_name: str) -> None:
        expected = _chat_name_key(chat_name)
        if not expected or "..." in expected or "⋯" in expected:
            raise RuntimeError(TARGET_MISMATCH)
        try:
            actual = self._read_chat_title()
        except Exception as exc:
            _logger.warning("无法读取微信窗口标题: %s", type(exc).__name__)
            raise RuntimeError(TARGET_MISMATCH) from exc
        if _chat_name_key(actual) != expected:
            raise RuntimeError(TARGET_MISMATCH)
        count = re.search(r"[（(](\d+)[）)]\s*$", chat_name)
        if count and not re.search(rf"[（(]{count[1]}[）)]\s*$", actual):
            raise RuntimeError(TARGET_MISMATCH)

    def target_matches(self, chat_name: str, *, reference=None) -> bool:
        try:
            with self._target_scope(chat_name, reference):
                self._require_target(chat_name)
            return True
        except Exception as exc:
            _logger.info("重试前未能确认微信会话: %s", exc)
            return False

    def _paste(self, delay: float, chat_name: str) -> tuple[int, str]:
        """执行 AppleScript Command+V 粘贴。"""
        self._require_target(chat_name)
        script = f'''
            tell application "System Events"
                tell process "WeChat"
                    if not frontmost then error "WeChat is not frontmost"
                    keystroke "v" using command down
                    delay {delay}
                end tell
            end tell
        '''
        rc, _, stderr = self.automation.run_applescript(script, timeout=5)
        _logger.info(f"[Sender] paste returncode: {rc}, delay={delay}s")
        return rc, stderr[:200]

    def _clear_clipboard(self) -> None:
        """清空剪贴板，防止 verify 读到旧内容。"""
        self.automation.set_clipboard_text("")

    def _verify(self) -> tuple[str, int, int]:
        """验证输入框内容：Command+A + Command+C + pbpaste。
        返回 (pasted_text, verify_script_rc, pbpaste_rc)。
        """
        script = '''
            tell application "System Events"
                tell process "WeChat"
                    keystroke "a" using command down
                    delay 0.2
                    keystroke "c" using command down
                    delay 0.2
                end tell
            end tell
        '''
        rc_verify, _, stderr = self.automation.run_applescript(script, timeout=5)
        verify_rc = rc_verify

        ok, pasted_text = self.automation.get_clipboard_text()
        pbpaste_rc = 0 if ok else 1
        if not ok:
            _logger.warning(f"[Sender] pbpaste 验证读取异常: {pasted_text}")
            pasted_text = ""

        _logger.info(
            f"[Sender] verify: len={len(pasted_text)}, verify_rc={verify_rc}, "
            f"pbpaste_rc={pbpaste_rc}, raw_repr={repr(pasted_text[:120])}"
        )
        return pasted_text, verify_rc, pbpaste_rc

    def _clear_input(self, chat_name: str) -> None:
        """清空微信输入框内容。"""
        self._require_target(chat_name)
        script = '''
            tell application "System Events"
                tell process "WeChat"
                    if not frontmost then error "WeChat is not frontmost"
                    keystroke "a" using command down
                    delay 0.1
                    key code 51
                    delay 0.1
                end tell
            end tell
        '''
        rc, _, _ = self.automation.run_applescript(script, timeout=5)
        _logger.info(f"[Sender] 清空输入框 returncode: {rc}")

    @staticmethod
    def _clipboard_text_matches(expected: str, actual: str) -> bool:
        """严格比较输入框内容，忽略换行格式和首尾空白差异。"""
        def normalize(value: str) -> str:
            return value.replace("\r\n", "\n").replace("\r", "\n").strip()

        return normalize(actual) == normalize(expected)

    def _keystroke(self, text: str) -> tuple[int, str]:
        """通过 AppleScript keystroke 逐字输入文本。"""
        escaped = text.replace('"', '\\"')
        script = f'''
            tell application "System Events"
                tell process "WeChat"
                    keystroke "{escaped}"
                    delay 0.5
                end tell
            end tell
        '''
        rc, _, stderr = self.automation.run_applescript(script, timeout=10)
        _logger.info(f"[Sender] keystroke returncode: {rc}, stderr: {stderr[:200]}")
        return rc, stderr[:200]

    def _send_return(self, chat_name: str) -> tuple[int, str]:
        """按 Return 键发送消息（先取消全选避免替换为换行）。"""
        self._require_target(chat_name)
        script = '''
            tell application "System Events"
                tell process "WeChat"
                    if not frontmost then error "WeChat is not frontmost"
                    key code 124
                    keystroke return
                end tell
            end tell
        '''
        rc, _, stderr = self.automation.run_applescript(script, timeout=5)
        _logger.info(f"[Sender] return 发送 returncode: {rc}")
        return rc, stderr[:200]

    # ------------------------------------------------------------------
    # 主发送方法
    # ------------------------------------------------------------------

    def send(self, text: str, chat_name: str = "", *, reference=None) -> ActionResult:
        """发送文本消息到当前微信聊天。

        静默模式下不实际发送，只记录日志并返回模拟成功。
        白名单内的聊天在静默模式下仍然实际发送。
        整个流程加锁，防止并发 send 导致剪贴板内容互相覆盖。
        """
        with self._target_scope(chat_name, reference):
            return self._send_impl(text, chat_name)

    def _send_impl(self, text: str, chat_name: str = "") -> ActionResult:
        """send 的实际实现，由 send() 持锁后调用。"""
        if self.silent_mode:
            if self._in_silent_whitelist(chat_name):
                _logger.info(f"[Sender] 白名单聊天 '{chat_name}' 跳过静默，实际发送")
            else:
                _logger.info(f"[Sender] [SILENT] 静默模式跳过发送, 文本长度: {len(text)} 字符, 内容: {text[:80]}...")
                # 返回 success=False：静默跳过 = 未真实发送，调用方据此不 mark_replied，
                # 避免误标已回复导致对方消息被永久跳过（sent_text 仍记录意图文本供诊断）
                return ActionResult(success=False, sent_text=text, error="静默模式跳过发送", skipped=True)

        t_send_start = time.time()
        perf = {}

        # 保存用户原始剪贴板内容（尽力恢复文本内容）
        original_clipboard = ""
        clipboard_read_ok = False
        clipboard_image_backup: str | None = None
        t0 = time.time()
        try:
            ok, cb_text = self.automation.get_clipboard_text()
            clipboard_read_ok = ok
            if ok:
                original_clipboard = cb_text
            else:
                # 剪贴板可能是图片/文件：图片备份到临时文件，发送后还原，
                # 避免 finally 用空文本覆盖用户的图片剪贴板
                backup_path = os.path.join(
                    tempfile.gettempdir(), f"wechat_sender_clipboard_{os.getpid()}.png"
                )
                if self.automation.backup_clipboard_image(backup_path):
                    clipboard_image_backup = backup_path
                    _logger.info("[Sender] 原始剪贴板非文本，已备份为图片")
            perf["read_clipboard"] = (time.time() - t0) * 1000
        except Exception as e:
            _logger.warning(f"[Sender] 读取原始剪贴板异常: {e}")
            perf["read_clipboard"] = 0

        _logger.info(
            f"[Sender] 开始发送, 文本长度: {len(text)} 字符, "
            f"原始剪贴板长度: {len(original_clipboard)} 字符"
        )

        def _try_once(delay: float, label: str) -> tuple[bool, str, str]:
            """执行一次完整的 激活→focus→pbcopy→paste→verify 流程。

            返回 (is_match, pasted_text, error_or_info)
            error_or_info 为空字符串表示流程正常执行到了 verify。
            """
            # 1. 确保 frontmost
            ok, err = self._ensure_wechat_frontmost()
            if not ok:
                return False, "", err

            # 2. focus 输入框
            rc, err = self._focus_input()
            if rc != 0:
                return False, "", f"focus 失败: {err}"

            # 3. pbcopy
            rc, err = self._pbcopy(text)
            if rc != 0:
                return False, "", f"pbcopy 失败: {err}"

            # 4. paste
            rc, err = self._paste(delay, chat_name)
            if rc != 0:
                return False, "", f"paste 失败: {err}"

            # 5. 清空剪贴板（确保 verify 读的是输入框内容）
            self._clear_clipboard()
            time.sleep(0.15)

            # 6. verify
            pasted_text, verify_rc, pbpaste_rc = self._verify()

            # 7. 异常内容熔断：焦点可能在错误窗口
            if len(pasted_text) > len(text) * 3:
                _logger.error(
                    f"[Sender] {label} 异常内容熔断: "
                    f"实际长度 {len(pasted_text)} >> 预期 {len(text)}, "
                    f"raw_repr={repr(pasted_text[:200])}"
                )
                return (
                    False,
                    pasted_text,
                    f"异常内容熔断（长度 {len(pasted_text)}，预期 {len(text)}）",
                )

            # 8. 匹配判断
            is_match = self._clipboard_text_matches(text, pasted_text)
            _logger.info(
                f"[Sender] {label} 结果: is_match={is_match}, "
                f"预期长度={len(text)}, 实际长度={len(pasted_text)}"
            )
            return is_match, pasted_text, ""

        uncertain_return: ActionResult | None = None

        def _press_return() -> tuple[int, str]:
            nonlocal uncertain_return
            rc, error = self._send_return(chat_name)
            if rc < 0:
                uncertain_return = ActionResult(success=False, unconfirmed=True, error=f"回车结果未确认: {error}")
            return rc, error

        try:
            # 主重试循环：每次失败都从头开始
            for attempt in range(3):
                delay = 0.3 if attempt < 2 else 0.8
                label = f"attempt {attempt + 1}/3"
                is_match, pasted_text, err = _try_once(delay, label)

                if is_match:
                    # 粘贴与回车之间焦点可能被用户/系统切走：回车前二次确认前台仍是微信，
                    # 避免把消息发到别的应用（verify 只验内容验不出错发窗口）
                    focused, focus_err = self._ensure_wechat_frontmost()
                    if not focused:
                        _logger.error(f"[Sender] {label} 回车前焦点丢失，放弃本次发送并重试: {focus_err}")
                        is_match, err = False, ""
                if is_match:
                    rc, err = _press_return()
                    if rc == 0:
                        t_total_ms = (time.time() - t_send_start) * 1000
                        _logger.info(
                            f"[Perf][Sender] total={t_total_ms:.0f}ms "
                            f"read_clipboard={perf.get('read_clipboard', 0):.0f}ms "
                            f"attempt={attempt}"
                        )
                        _logger.info(
                            f"[Sender] 发送成功, 文本长度: {len(text)}, "
                            f"重试次数: {attempt}"
                        )
                        return ActionResult(success=True, sent_text=text)
                    else:
                        return uncertain_return or ActionResult(success=False, error=f"回车发送失败: {err}")

                # 不是最后一次：如果流程正常走到了 verify（err 为空），先清空输入框
                if attempt < 2 and err == "":
                    _logger.warning(
                        f"[Sender] {label} 失败，清空输入框后从头重试"
                    )
                    self._clear_input(chat_name)
                    time.sleep(0.2)

            # fallback 1: 更长 delay
            _logger.warning(
                "[Sender] 3 次常规重试均失败，尝试 fallback paste (delay=1.0s)"
            )
            is_match, pasted_text, err = _try_once(1.0, "fallback paste")
            if is_match:
                rc, err = _press_return()
                if rc == 0:
                    _logger.info("[Sender] fallback paste 发送成功")
                    return ActionResult(success=True, sent_text=text)

            # fallback 2: pbcopy + Command+V 粘贴（比 keystroke 更可靠，支持中文）
            _logger.warning(
                "[Sender] fallback paste 仍失败，尝试 pbcopy+Command+V 粘贴"
            )
            ok, err = self._ensure_wechat_frontmost()
            if ok:
                rc, err = self._focus_input()
                if rc != 0:
                    return uncertain_return or ActionResult(success=False, error=f"focus 失败: {err}")
                self._clear_input(chat_name)
                rc, err = self._pbcopy(text)
                if rc == 0:
                    rc_paste, err_paste = self._paste(0.8, chat_name)
                    _logger.info(
                        f"[Sender] fallback paste via pbcopy: paste_rc={rc_paste}, err={err_paste}"
                    )
                    if rc_paste == 0:
                        self._clear_clipboard()
                        time.sleep(0.15)
                        pasted_text, _, _ = self._verify()
                        is_match = self._clipboard_text_matches(text, pasted_text)
                        _logger.info(
                            f"[Sender] fallback paste verify: is_match={is_match}, "
                            f"raw_repr={repr(pasted_text[:120])}"
                        )
                        if is_match:
                            rc2, err2 = _press_return()
                            if rc2 == 0:
                                _logger.info("[Sender] fallback paste 发送成功")
                                return ActionResult(success=True, sent_text=text)

            # 全部失败
            return uncertain_return or ActionResult(
                success=False,
                error=(
                    f"发送失败，3 次重试+fallback 后仍不匹配。"
                    f"最后信息: {err or repr(pasted_text[:200])}"
                ),
            )

        except Exception as e:
            _logger.error(f"[Sender] 发送异常: {e}")
            return uncertain_return or ActionResult(success=False, error=str(e))
        finally:
            # 恢复用户原始剪贴板内容
            try:
                if clipboard_image_backup is not None:
                    if self.automation.restore_clipboard_image(clipboard_image_backup):
                        _logger.info("[Sender] 恢复剪贴板图片完成")
                    else:
                        _logger.warning("[Sender] 恢复剪贴板图片失败，用户原剪贴板内容可能丢失")
                    try:
                        os.remove(clipboard_image_backup)
                    except OSError:
                        pass
                elif clipboard_read_ok:
                    self.automation.set_clipboard_text(original_clipboard)
                    _logger.info("[Sender] 恢复剪贴板完成")
                else:
                    _logger.warning("[Sender] 原始剪贴板既非文本也无法备份为图片，未能恢复")
            except Exception as e:
                _logger.warning(f"[Sender] 恢复剪贴板异常: {e}")

    def send_image(self, image_path: str) -> ActionResult:
        """预留：将图片复制到剪贴板后 Command+V 粘贴发送。"""
        return ActionResult(
            success=False,
            error="send_image is not implemented yet",
        )

    def send_file(self, file_path: str, chat_name: str = "") -> ActionResult:
        """发送文件到当前微信聊天。

        实现方式：通过 AppleScript 将文件设置到剪贴板（`set the clipboard to POSIX file ...`），
        然后在微信输入框粘贴并发送。

        静默模式下不实际发送，只记录日志并返回模拟成功。
        白名单内的聊天在静默模式下仍然实际发送。
        整个流程加锁，防止并发 send 导致剪贴板内容互相覆盖。

        注意：文件类剪贴板无法通过 pbpaste/pbcopy 完整保存/恢复，发送文件会覆盖当前剪贴板。
        """
        with self._send_lock:
            return self._send_file_impl(file_path, chat_name)

    def _send_file_impl(self, file_path: str, chat_name: str = "") -> ActionResult:
        """send_file 的实际实现，由 send_file() 持锁后调用。"""
        from pathlib import Path

        if not file_path:
            return ActionResult(success=False, error="文件路径为空")

        file_name = Path(os.path.basename(file_path)).name

        if self.silent_mode:
            if self._in_silent_whitelist(chat_name):
                _logger.info(f"[Sender] 白名单聊天 '{chat_name}' 跳过静默，实际发送文件")
            else:
                _logger.info(f"[Sender] [SILENT] 静默模式跳过发送文件: {file_path}")
                return ActionResult(success=False, sent_text=f"[文件] {file_name}", error="静默模式跳过发送文件")

        abs_path = os.path.abspath(file_path)
        if not os.path.exists(abs_path):
            return ActionResult(success=False, error=f"文件不存在: {file_path}")

        _logger.info(
            f"[Sender] 开始发送文件, 路径: {abs_path}, 大小: {os.path.getsize(abs_path)} bytes"
        )

        try:
            # 1. 确保 frontmost
            ok, err = self._ensure_wechat_frontmost()
            if not ok:
                return ActionResult(success=False, error=f"无法激活微信: {err}")

            # 2. focus 输入框
            rc, err = self._focus_input()
            if rc != 0:
                return ActionResult(success=False, error=f"focus 失败: {err}")

            # 3. 清空输入框，避免旧内容干扰
            self._clear_input(chat_name)

            # 4. 用 AppleScript 把文件复制到剪贴板
            safe_path = abs_path.replace('"', '\\"')
            script = f'''
                set the clipboard to (POSIX file "{safe_path}")
            '''
            rc, _, stderr = self.automation.run_applescript(script, timeout=5)
            if rc != 0:
                return ActionResult(success=False, error=f"复制文件到剪贴板失败: {stderr[:200]}")

            # 5. 粘贴（文件粘贴需要比文本更长的延迟）
            rc, err = self._paste(delay=0.8, chat_name=chat_name)
            if rc != 0:
                return ActionResult(success=False, error=f"粘贴文件失败: {err}")

            # 6. 等待文件卡片渲染
            time.sleep(0.5)

            # 7. 发送
            rc, err = self._send_return(chat_name)
            if rc != 0:
                return ActionResult(success=False, error=f"回车发送失败: {err}")

            _logger.info(f"[Sender] 文件发送成功: {file_name}")
            return ActionResult(success=True, sent_text=f"[文件] {file_name}")

        except Exception as e:
            _logger.error(f"[Sender] 发送文件异常: {e}")
            return ActionResult(success=False, error=str(e))
