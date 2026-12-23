import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from contextlib import nullcontext

import pytest
from wechat_reader import capture_lease


@pytest.mark.parametrize('stop_signal', [signal.SIGTERM, signal.SIGINT])
@pytest.mark.parametrize('phase', ['lock', 'tick'])
def test_entry_stop_interrupts_current_work_and_releases_resources(tmp_path, phase, stop_signal):
    code = '''
import signal
import sys
from pathlib import Path
from types import SimpleNamespace
import run_bot
from src.bot.wechat_bot import WeChatBot
from wechat_reader import capture_lease

root, phase = Path(sys.argv[1]), sys.argv[2]
(root / 'imports_done').touch()
capture_lease.Path = lambda _: root
flock = capture_lease.fcntl.flock

def observe_wait(fd, operation):
    if operation == capture_lease.fcntl.LOCK_EX:
        (root / 'waiting').touch()
    return flock(fd, operation)

capture_lease.fcntl.flock = observe_wait

class Bot:
    run_auto = WeChatBot.run_auto

    def __init__(self, **kwargs):
        self.running = False
        self._tick_id = 1
        self.generator = SimpleNamespace(close=lambda: (root / 'worker_closed').touch())
        self.memory_engine = SimpleNamespace(shutdown=lambda: (root / 'memory_closed').touch())

    @capture_lease.exclusive_capture
    def tick(self):
        (root / 'tick_started').touch()
        if phase == 'tick':
            signal.pause()
        (root / 'tick_completed').touch()
        self.running = False

    def save_sessions(self):
        (root / 'saved').touch()

lock_type = run_bot.SingleInstanceLock
run_bot.SingleInstanceLock = lambda: lock_type(str(root / 'bot.pid'))
run_bot.load_digital_human_config = lambda: dict(repository=root, instance='test', timeout=10)
run_bot.WeChatBot = Bot
run_bot.main()
'''
    lease = capture_lease.CaptureLease() if phase == 'lock' else nullcontext()
    with lease:
        process = subprocess.Popen(
            [sys.executable, '-u', '-c', code, str(tmp_path), phase],
            cwd=Path(__file__).resolve().parents[2],
            env={**os.environ, 'WECHAT_BOT_LOGS_DIR': str(tmp_path / 'logs')},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            ready = tmp_path / ('waiting' if phase == 'lock' else 'tick_started')
            for marker, timeout in ((tmp_path / 'imports_done', 60), (ready, 10)):
                deadline = time.monotonic() + timeout
                while not marker.exists():
                    if process.poll() is not None:
                        _, stderr = process.communicate()
                        pytest.fail(f'子进程在 {marker.name} 前退出，返回码 {process.returncode}，{stderr.decode(errors="replace")}')
                    if time.monotonic() >= deadline:
                        pytest.fail(f'等待子进程 {marker.name} 超过 {timeout} 秒')
                    time.sleep(0.01)
            process.send_signal(stop_signal)
            try:
                stdout, stderr = process.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                pytest.fail('收到停止信号后，Bot 仍等待界面锁或继续处理')
            assert process.returncode == 0, (stdout.decode(), stderr.decode())
            assert not (tmp_path / 'tick_completed').exists()
            if phase == 'lock':
                assert not (tmp_path / 'tick_started').exists()
            for marker in ('worker_closed', 'memory_closed', 'saved'):
                assert (tmp_path / marker).exists()
            assert not (tmp_path / 'bot.pid').exists()
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=3)
    with capture_lease.CaptureLease():
        pass
