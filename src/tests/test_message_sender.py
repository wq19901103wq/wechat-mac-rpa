#!/usr/bin/env python3
"""MessageSender paste 验证单元测试

通过 Mock SystemAutomation 验证 WeChatMessageSender 的发送逻辑，
不再直接依赖 subprocess.run。
"""

from unittest.mock import Mock

import pytest

from src.action.message_sender import WeChatMessageSender
from src.action.system_automation import MacOSSystemAutomation, SystemAutomation
from src.models.base import Rect


class MockSystemAutomation(SystemAutomation):
    """可编程的 SystemAutomation mock，用于测试发送流程。"""

    def __init__(
        self,
        frontmost: bool = True,
        pasted_texts: list[str] | None = None,
        original_clipboard: str = "original_clipboard",
        clipboard_image: bool = False,
    ):
        self.frontmost = frontmost
        self.pasted_texts = list(pasted_texts or [])
        self.original_clipboard = original_clipboard
        self.clipboard_image = clipboard_image
        self.image_backup_path: str | None = None
        self._pbpaste_call_index = 0
        self.calls: list[tuple[str, tuple, dict]] = []

    def _log(self, name: str, *args, **kwargs):
        self.calls.append((name, args, kwargs))

    def activate_app(self, app_name: str) -> bool:
        self._log("activate_app", app_name)
        return True

    def get_frontmost_app(self, app_name: str) -> tuple[bool, str]:
        self._log("get_frontmost_app", app_name)
        return self.frontmost, "WeChat" if self.frontmost else "Other"

    def get_window_rect(self, app_name: str) -> tuple[bool, Rect | None, str]:
        self._log("get_window_rect", app_name)
        return True, Rect(x=100, y=100, width=800, height=600), ""

    def click_at(self, x: int, y: int) -> bool:
        self._log("click_at", x, y)
        return True

    def send_keys(self, key_spec: str) -> bool:
        self._log("send_keys", key_spec)
        return True

    def run_applescript(self, script: str, timeout: int = 5) -> tuple[int, str, str]:
        self._log("run_applescript", script, timeout=timeout)
        return 0, "", ""

    def set_clipboard_text(self, text: str) -> bool:
        self._log("set_clipboard_text", text)
        return True

    def get_clipboard_text(self) -> tuple[bool, str]:
        self._log("get_clipboard_text")
        # 第一次调用：读取原始剪贴板；后续调用：读取验证时的输入框内容
        if self._pbpaste_call_index == 0:
            self._pbpaste_call_index += 1
            if self.clipboard_image:
                return False, "非文本剪贴板"
            return True, self.original_clipboard
        idx = self._pbpaste_call_index - 1
        self._pbpaste_call_index += 1
        if idx < len(self.pasted_texts):
            return True, self.pasted_texts[idx]
        return True, ""

    def backup_clipboard_image(self, dest_path: str) -> bool:
        self._log("backup_clipboard_image", dest_path)
        if self.clipboard_image:
            self.image_backup_path = dest_path
            return True
        return False

    def restore_clipboard_image(self, src_path: str) -> bool:
        self._log("restore_clipboard_image", src_path)
        return True

    def capture_screen(
        self,
        rect: Rect,
        output_path: str,
        window_id: int | None = None,
    ) -> tuple[bool, str]:
        self._log("capture_screen", rect, output_path, window_id=window_id)
        return True, ""


@pytest.fixture
def sender():
    return WeChatMessageSender()


def test_input_and_title_follow_keyboard_focus_when_panel_is_first(monkeypatch):
    automation = MacOSSystemAutomation()
    sender = WeChatMessageSender(automation=automation)

    def window(script, timeout):
        bounds = "10,20,900,700" if '"AXFocusedWindow"' in script else "400,300,80,70"
        return 0, bounds, ""

    click = Mock(return_value=True)
    title = Mock(return_value="测试群")
    monkeypatch.setattr(automation, "run_applescript", window)
    monkeypatch.setattr(automation, "click_at", click)
    monkeypatch.setattr("src.action.message_sender.read_title", title)
    monkeypatch.setattr("src.action.message_sender.time.sleep", lambda _: None)

    assert sender._focus_input() == (0, "")
    click.assert_called_once_with(460, 660)
    assert sender.target_matches("测试群")
    title.assert_called_once_with(Rect(10, 20, 900, 700), None)


class TestPasteVerification:
    """修复方向：paste 后验证输入框内容，不匹配则重试"""

    @pytest.fixture(autouse=True)
    def matching_title(self, monkeypatch):
        monkeypatch.setattr(WeChatMessageSender, "_read_chat_title", lambda self: "测试群（12）")

    def test_paste_verification_success(self):
        """paste 验证通过，直接发送，无需重试"""
        automation = MockSystemAutomation(pasted_texts=["测试消息"])
        sender = WeChatMessageSender(automation=automation)

        result = sender.send("测试消息", chat_name="测试群")

        assert result.success is True
        assert automation.get_frontmost_app("WeChat")[0] is True
        # 至少应包含 focus、paste、verify、return 相关的 automation 调用
        assert any(c[0] == "run_applescript" for c in automation.calls)
        assert any(c[0] == "get_clipboard_text" for c in automation.calls)

    @pytest.mark.parametrize("pasted", [["测试消息"], ["", "", "", "测试消息", ""],
                                         ["", "", "", "", "测试消息"]])
    def test_return_timeout_is_unconfirmed(self, monkeypatch, pasted):
        sender = WeChatMessageSender(automation=MockSystemAutomation(pasted_texts=pasted))
        monkeypatch.setattr(sender, "_send_return", lambda chat: (-1, "timeout"))
        monkeypatch.setattr("src.action.message_sender.time.sleep", lambda _: None)
        result = sender.send("测试消息", chat_name="测试群")
        assert not result.success and result.send_status == "unconfirmed"
        assert "未确认" in result.error and "timeout" in result.error

    def test_clipboard_image_backup_and_restore(self):
        """剪贴板是图片时：备份图片、发送后还原，不得用空文本覆盖。"""
        automation = MockSystemAutomation(pasted_texts=["测试消息"], clipboard_image=True)
        sender = WeChatMessageSender(automation=automation)

        result = sender.send("测试消息", chat_name="测试群")

        assert result.success is True
        assert automation.image_backup_path is not None
        assert any(c[0] == "backup_clipboard_image" for c in automation.calls)
        restore_index = next(
            i for i, c in enumerate(automation.calls) if c[0] == "restore_clipboard_image"
        )
        # 恢复图片之后不得再调用 set_clipboard_text（那会清空用户的图片剪贴板）
        assert not any(
            c[0] == "set_clipboard_text" for c in automation.calls[restore_index:]
        )

    def test_paste_verification_fail_then_retry(self):
        """paste 验证失败，重试后成功"""
        automation = MockSystemAutomation(pasted_texts=["", "测试消息"])
        sender = WeChatMessageSender(automation=automation)

        result = sender.send("测试消息", chat_name="测试群")

        assert result.success is True
        # 原始剪贴板 + 验证1 + 验证2 = 至少 3 次 get_clipboard_text
        pbpaste_count = sum(1 for c in automation.calls if c[0] == "get_clipboard_text")
        assert pbpaste_count >= 3

    def test_paste_verification_fail_after_max_retries(self):
        """paste 验证多次失败，最终返回失败"""
        automation = MockSystemAutomation(pasted_texts=["", "", "", ""])
        sender = WeChatMessageSender(automation=automation)

        result = sender.send("测试消息", chat_name="测试群")

        assert result.success is False
        assert "paste" in result.error.lower() or "验证" in result.error.lower() or "发送" in result.error.lower()

    def test_paste_verification_rejects_existing_draft(self):
        """输入框中混有旧草稿时不得发送。"""
        automation = MockSystemAutomation(
            pasted_texts=["前缀测试消息后缀", "", "", "", ""]
        )
        sender = WeChatMessageSender(automation=automation)

        result = sender.send("测试消息", chat_name="测试群")

        assert result.success is False

    def test_silent_mode(self):
        """静默模式下不调用任何 UI 自动化，返回 skipped 标志避免误标 replied"""
        automation = MockSystemAutomation()
        sender = WeChatMessageSender(silent_mode=True, automation=automation)

        result = sender.send("测试消息")

        assert result.success is False
        assert result.skipped is True
        assert result.sent_text == "测试消息"
        assert "静默模式跳过发送" in result.error
        # 静默模式不应触发任何 UI 调用
        assert len(automation.calls) == 0

    def test_silent_whitelist_requires_exact_normalized_name(self, monkeypatch):
        monkeypatch.setenv("SILENT_WHITELIST", "目标群乙")
        sender = WeChatMessageSender(silent_mode=True, automation=MockSystemAutomation())

        assert sender.in_silent_whitelist("目标群乙 (12)") is True
        assert sender.in_silent_whitelist("旧目标群乙备份") is False


@pytest.mark.parametrize("title,match", [("测试群（12）", True), ("测试群…", False), ("旧测试群", False),
                                       ("测•试群", False), ("", False), (OSError("OCR"), False)])
def test_retry_checks_only_local_title(monkeypatch, title, match):
    automation = MockSystemAutomation()
    sender = WeChatMessageSender(automation=automation)
    def read_title():
        if isinstance(title, Exception):
            raise title
        return title
    monkeypatch.setattr(sender, "_read_chat_title", read_title)
    assert sender.target_matches("测试群") is match
    assert not automation.calls


@pytest.mark.parametrize("seen,pastes", [
    (["其他群"], 0), ([""], 0), (["测试群…"], 0), (["1测试群"], 0),
    (["测试群", "其他群"], 1), (["测试群", ""], 1), (["测试群", "测试群…"], 1),
])
def test_target_change_stops_send(monkeypatch, seen, pastes):
    automation = MockSystemAutomation(pasted_texts=["测试消息"])
    sender = WeChatMessageSender(automation=automation)
    monkeypatch.setattr(sender, "_read_chat_title", iter(seen).__next__)
    result = sender.send("测试消息", chat_name="测试群")
    assert not result.success and not result.skipped and "会话" in result.error
    assert result.send_status == "failed"
    scripts = [args[0] for name, args, _ in automation.calls if name == "run_applescript"]
    assert sum('keystroke "v"' in s for s in scripts) == pastes
    assert not any("keystroke return" in s or "key code 51" in s for s in scripts)


def test_title_count_and_truncated_names_cannot_cross_targets(monkeypatch):
    sender = WeChatMessageSender(automation=MockSystemAutomation())
    monkeypatch.setattr(sender, "_read_chat_title", lambda: "测试群（12）")
    assert sender.target_matches("测试群 (12)")
    assert not sender.target_matches("测试群 (13)")
    assert not sender.target_matches("测试群⋯")


@pytest.mark.parametrize("titles", [["其他群"], ["测试群", "其他群"], ["测试群", "测试群", "其他群"]])
def test_file_stops_on_target_change(monkeypatch, tmp_path, titles):
    path = tmp_path / "example.txt"
    path.write_text("test")
    automation = MockSystemAutomation()
    sender = WeChatMessageSender(automation=automation)
    monkeypatch.setattr(sender, "_read_chat_title", iter(titles).__next__)
    result = sender.send_file(str(path), chat_name="测试群")
    assert not result.success and "会话" in result.error
    assert not any("keystroke return" in args[0] for name, args, _ in automation.calls if name == "run_applescript")
