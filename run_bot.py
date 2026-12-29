#!/usr/bin/env python3
"""wechat-twin Bot — 合并重构版本"""
import logging
import platform
import sys, os, fcntl, signal
from pathlib import Path

import bot_bundle

entry = Path(__file__).absolute()
version = None
source = entry.parent
if __name__ == "__main__":
    import bot_versions

    if sys.argv[1:2] == ["--versions"]:
        bot_versions.menu(sys.argv[2:])
        sys.exit(0)
    if (entry.parent / "backups/bot-versions").is_dir():
        version = os.environ.get("WECHAT_BOT_START_VERSION") or bot_versions.state().get("current")
        if version:
            source = bot_versions.release(version)
            if source.name == "bundle":
                bot_bundle.ensure_intact(source)

options = bot_bundle.runtime_env(entry.parent, source)
if __name__ == "__main__":
    configured_python = os.environ.get("WECHAT_RPA_PYTHON", options.get("WECHAT_RPA_PYTHON"))
    if configured_python:
        project_python = Path(os.path.abspath(entry.parent / configured_python))
        switch_python = project_python != Path(sys.executable)
    else:
        project_python = entry.parent / ".venv" / "bin" / "python"
        switch_python = (
            project_python.is_file() and Path(sys.prefix).absolute() != project_python.parent.parent
        )
    if switch_python:
        print(f"使用项目 Python: {project_python}", flush=True)
        os.execv(str(project_python), [str(project_python), "-u", str(entry), *sys.argv[1:]])

    os.environ.pop("WECHAT_BOT_START_VERSION", None)

live_lists = bot_bundle.live_lists(entry.parent, source)
for key, value in options.items():
    if key != "WECHAT_RPA_PYTHON" or __name__ == "__main__":
        os.environ.setdefault(key, value)

sys.path.insert(0, str(source))

from src.bot.wechat_bot import WeChatBot
from src.layout.profile import PROFILE_WECHAT_MAC_1760X1280
from src.logging.bot_logger import get_logger
from src.reply.digital_human import load_digital_human_config

_logger = logging.getLogger(__name__)


class SingleInstanceLock:
    def __init__(self, pid_file=""):
        if not pid_file:
            pid_file = str(Path(__file__).parent / "bot.pid")
        self.pid_file = pid_file

    def __enter__(self):
        old_pid = ""
        try:
            with open(self.pid_file) as f: old_pid = f.read().strip()
        except Exception as e:
            _logger.warning("read pid file failed: %s", e)
        try:
            self.fd = open(self.pid_file, "r+")
        except FileNotFoundError:
            self.fd = open(self.pid_file, "w+")
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (IOError, OSError):
            self.fd.close()
            print(f"❌ Bot 已在运行 (PID {old_pid or 'unknown'})")
            sys.exit(1)
        self.fd.seek(0); self.fd.truncate()
        self.fd.write(str(os.getpid())); self.fd.flush()
        return self

    def __exit__(self, *args):
        if self.fd:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            self.fd.close()
            try: os.remove(self.pid_file)
            except Exception as e:
                _logger.warning("remove pid file failed: %s", e)


def main():
    with SingleInstanceLock():
        bot = None

        def _request_stop(signum, _frame):
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, signal.SIG_IGN)
            if bot is not None:
                bot.running = False
            print(f"\n👋 收到信号 {signum}，正在中断当前处理并停止...")
            raise KeyboardInterrupt

        previous_handlers = {sig: signal.signal(sig, _request_stop)
                             for sig in (signal.SIGTERM, signal.SIGINT)}

        try:
            get_logger().info(
                "Bot 启动环境: pid=%s python=%s arch=%s", os.getpid(), sys.executable, platform.machine()
            )
            print("=" * 60)
            print("🤖 wechat-twin Bot")
            print("=" * 60)
            print("配置:")
            digital_human = load_digital_human_config()
            print(f"  • 私聊/群聊: digital-human production ({digital_human['instance']})")
            print(f"  • 仓库: {digital_human['repository']}")
            print(f"  • 请求超时: {digital_human['timeout']}s；失败不回退旧生成器")
            print("  • 消息来源: 微信窗口截图 / OCR")
            interval = 5.0
            print(f"  • 轮询: 每 {interval:.0f} 秒")

            try:
                bot = WeChatBot(
                    profile=PROFILE_WECHAT_MAC_1760X1280,
                )
                if live_lists is not None:
                    bot.live_lists = live_lists
            except Exception:
                get_logger().error("Bot 启动失败", exc_info=True)
                raise

            if version:
                bot_versions.record(version, os.getpid(), bundled=source.name == "bundle")
                get_logger().info("Bot 已启用本地版本 %s", version)
            bot.run_auto(interval=interval)
        except KeyboardInterrupt:
            pass
        finally:
            for sig in previous_handlers:
                signal.signal(sig, signal.SIG_IGN)
            try:
                if bot is not None:
                    bot.running = False
                    print("\n👋 正在保存状态并停止后台任务...")
                    try:
                        bot.generator.close()
                    except Exception as e:
                        _logger.warning("关闭 digital-human 失败: %s", e)
                    try:
                        bot.save_sessions()
                    except Exception as e:
                        _logger.warning("保存状态失败: %s", e)
                    try:
                        if getattr(bot, 'memory_engine', None) is not None:
                            bot.memory_engine.shutdown()
                    except Exception as e:
                        _logger.warning("关闭记忆后台任务失败: %s", e)
            finally:
                for sig, handler in previous_handlers.items():
                    signal.signal(sig, handler)


if __name__ == "__main__":
    main()
