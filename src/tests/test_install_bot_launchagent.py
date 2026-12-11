import os
import plistlib
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT_ROOT / "scripts" / "install_bot_launchagent.sh"


def _make_repo_layout(home: Path) -> Path:
    repo = home / "repo"
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / "config").mkdir(parents=True, exist_ok=True)
    (repo / "scripts" / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    template = PROJECT_ROOT / "config" / "com.wechat-mac-rpa.bot.plist.example"
    (repo / "config" / template.name).write_bytes(template.read_bytes())
    fake_python = repo / ".venv" / "bin" / "python"
    fake_python.parent.mkdir(parents=True, exist_ok=True)
    fake_python.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_python.chmod(0o755)
    return repo


def _run_installer(home: Path, repo: Path, *args: str) -> subprocess.CompletedProcess:
    fake_bin = home / "bin"
    fake_bin.mkdir(parents=True, exist_ok=True)
    fake_launchctl = fake_bin / "launchctl"
    if not fake_launchctl.exists():
        fake_launchctl.write_text('#!/bin/sh\necho "$@" >> "$HOME/launchctl_calls"\n', encoding="utf-8")
        fake_launchctl.chmod(0o755)
    env = {**os.environ, "HOME": str(home), "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    return subprocess.run(
        ["bash", str(repo / "scripts" / SCRIPT.name), *args],
        env=env, capture_output=True, text=True, check=True,
    )


def test_install_no_start_writes_valid_plist_without_launchctl(tmp_path):
    repo = _make_repo_layout(tmp_path)
    _run_installer(tmp_path, repo, "install", "--no-start")

    plist_path = tmp_path / "Library" / "LaunchAgents" / "com.wechat-mac-rpa.bot.plist"
    raw = plist_path.read_bytes()
    assert b"__REPO_DIR__" not in raw
    plist = plistlib.loads(raw)
    assert plist["Label"] == "com.wechat-mac-rpa.bot"
    assert plist["ProgramArguments"] == [f"{repo}/.venv/bin/python", "-u", f"{repo}/run_bot.py"]
    assert plist["WorkingDirectory"] == str(repo)
    assert plist["RunAtLoad"] is True
    assert plist["KeepAlive"] == {"SuccessfulExit": False}
    assert not (tmp_path / "launchctl_calls").exists()


def test_install_and_uninstall_call_launchctl(tmp_path):
    repo = _make_repo_layout(tmp_path)
    _run_installer(tmp_path, repo, "install")
    calls = (tmp_path / "launchctl_calls").read_text(encoding="utf-8")
    assert "bootstrap gui/" in calls
    assert "enable gui/" in calls

    _run_installer(tmp_path, repo, "uninstall")
    assert "bootout gui/" in (tmp_path / "launchctl_calls").read_text(encoding="utf-8")
    assert not (tmp_path / "Library" / "LaunchAgents" / "com.wechat-mac-rpa.bot.plist").exists()
