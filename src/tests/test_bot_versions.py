"""Exercise the real launcher with a synthetic Bot, private lock and temporary Git repository."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import bot_versions

ROOT = Path(__file__).resolve().parents[2]


def test_only_same_launcher_and_exact_bot_entry_are_accepted(monkeypatch):
    launcher = "/Library/Frameworks/Python.framework/Resources/Python.app/Contents/MacOS/Python"
    command = f"{launcher} -u {ROOT / 'run_bot.py'}"
    monkeypatch.setattr(bot_versions, "process_command", lambda pid: command + " --versions previous")
    assert bot_versions.is_bot_command(command)
    assert bot_versions.is_bot_command(f"{sys.executable} -u {ROOT / 'run_bot.py'}")
    assert not bot_versions.is_bot_command(command + " --versions previous")
    assert not bot_versions.is_bot_command(f"{launcher} -u /another/run_bot.py")
    assert not bot_versions.is_bot_command(f"/other/python -u {ROOT / 'run_bot.py'}")


def test_saved_versions_switch_idle_and_restore_on_start_failure(tmp_path):
    root = tmp_path / "sample"
    root.mkdir()
    for name in ("run_bot.py", "bot_versions.py"):
        shutil.copy(ROOT / name, root)
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "WECHAT_RPA_PYTHON": sys.executable}
    entry = [sys.executable, "-u", str(root / "run_bot.py")]
    controller = entry + ["--versions"]
    store = root / "backups/bot-versions"
    pid_file = root / "bot.pid"

    def run(*args, success=True):
        result = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, timeout=20)
        assert (result.returncode == 0) == success, (result.stdout, result.stderr)
        return result.stdout + result.stderr

    def write(name, text):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def selected():
        return json.loads((store / "selected.json").read_text())

    def stopped():
        return not pid_file.exists()

    def wait_for(predicate):
        limit = time.monotonic() + 10
        while not predicate():
            if time.monotonic() >= limit:
                pytest.fail("模拟进程未按时进入预期状态")
            time.sleep(0.02)

    run("git", "init", "-q")
    write("src/__init__.py", "")
    write("src/layout/profile.py", "PROFILE_WECHAT_MAC_1760X1280 = None")
    write("src/logging/bot_logger.py", "import logging\nget_logger = logging.getLogger")
    write("src/reply/digital_human.py",
          "def load_digital_human_config(): return dict(instance='test', repository='.', timeout=1)")
    write("src/bot/wechat_bot.py", """
import signal
from pathlib import Path
from types import SimpleNamespace

class WeChatBot:
    def __init__(self, **kwargs):
        root = Path(__file__).resolve().parents[2]
        version = (root / 'prompts/test').read_text()
        if version == 'bad':
            raise RuntimeError('synthetic failure')
        (root / 'data/started').write_text(version)
        self.generator = SimpleNamespace(close=lambda: None)

    def save_sessions(self):
        Path('data/saved').touch()

    def run_auto(self, interval):
        signal.pause()
""")
    write("scripts/example.py", "")
    write("skills/example", "")
    write("wechat_reader/__init__.py", "")
    write("wechat_reader/capture_lease.py", """
from contextlib import contextmanager
from pathlib import Path
import time

@contextmanager
def CaptureLease(blocking):
    Path('waiting').touch()
    while Path('busy').exists():
        time.sleep(0.02)
    yield
""")
    write("data/pending", "unconfirmed")
    commits = {}
    for label in ("old", "new", "bad"):
        write("prompts/test", label)
        run("git", "add", "src", "scripts", "prompts", "skills")
        run("git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", label)
        commits[label] = run("git", "rev-parse", "HEAD").strip()
        run(*controller, "baseline" if label == "old" else "save", "HEAD", label)

    write("src/bot/wechat_bot.py", "raise RuntimeError('unreleased')")
    write("busy", "")
    try:
        run(*controller, commits["old"][:10])
        before = selected()["pid"]
        switch = subprocess.Popen(controller + [commits["new"][:10]], cwd=root, env=env)
        try:
            wait_for((root / "waiting").exists)
            assert selected()["pid"] == before and switch.poll() is None
            run(*controller, commits["new"][:10], success=False)
        finally:
            (root / "busy").unlink()
            switch.wait(timeout=15)
        assert switch.returncode == 0
        assert (root / "data/saved").exists()
        assert (root / "data/started").read_text() == "new"
        assert selected()["previous"] == commits["old"]
        run(*controller, "previous")
        assert selected()["current"] == commits["old"]
        assert (root / "data/started").read_text() == "old"
        run(*controller, "previous")
        current = selected()
        run(*controller, commits["new"])
        assert selected() == current
        assert "已恢复原版本" in run(*controller, commits["bad"], success=False)
        assert selected()["current"] == commits["new"]
        assert selected()["previous"] == commits["old"]
        assert selected()["pid"] != current["pid"]
        assert (root / "data/pending").read_text() == "unconfirmed"
        os.kill(selected()["pid"], signal.SIGTERM)
        wait_for(stopped)
        with subprocess.Popen(entry, cwd=root, env=env) as restart:
            try:
                wait_for(lambda: selected()["pid"] == restart.pid)
                assert selected()["current"] == commits["new"]
            finally:
                restart.terminate()
                restart.wait(timeout=5)
    finally:
        if pid_file.exists() and pid_file.read_text() == str(selected()["pid"]):
            os.kill(selected()["pid"], signal.SIGTERM)
            wait_for(stopped)
