import os
import plistlib
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT_ROOT / "scripts" / "install_bot_launchagent.sh"


def _run_installer(home: Path, *args: str) -> subprocess.CompletedProcess:
    fake_bin = home / "bin"
    fake_bin.mkdir(parents=True, exist_ok=True)
    fake_launchctl = fake_bin / "launchctl"
    if not fake_launchctl.exists():
        fake_launchctl.write_text('#!/bin/sh\necho "$@" >> "$HOME/launchctl_calls"\n', encoding="utf-8")
        fake_launchctl.chmod(0o755)
    env = {**os.environ, "HOME": str(home), "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        env=env, capture_output=True, text=True, check=True,
    )


def test_install_no_start_writes_valid_plist_without_launchctl(tmp_path):
    _run_installer(tmp_path, "install", "--no-start")

    plist_path = tmp_path / "Library" / "LaunchAgents" / "com.wechat-mac-rpa.bot.plist"
    raw = plist_path.read_bytes()
    assert b"__REPO_DIR__" not in raw
    plist = plistlib.loads(raw)
    assert plist["Label"] == "com.wechat-mac-rpa.bot"
    assert plist["ProgramArguments"] == [f"{PROJECT_ROOT}/.venv/bin/python", "-u", f"{PROJECT_ROOT}/run_bot.py"]
    assert plist["WorkingDirectory"] == str(PROJECT_ROOT)
    assert plist["RunAtLoad"] is True
    assert plist["KeepAlive"] == {"SuccessfulExit": False}
    assert not (tmp_path / "launchctl_calls").exists()


def test_install_and_uninstall_call_launchctl(tmp_path):
    _run_installer(tmp_path, "install")
    calls = (tmp_path / "launchctl_calls").read_text(encoding="utf-8")
    assert "bootstrap gui/" in calls
    assert "enable gui/" in calls

    _run_installer(tmp_path, "uninstall")
    assert "bootout gui/" in (tmp_path / "launchctl_calls").read_text(encoding="utf-8")
    assert not (tmp_path / "Library" / "LaunchAgents" / "com.wechat-mac-rpa.bot.plist").exists()
