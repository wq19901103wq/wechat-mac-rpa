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

import bot_bundle
import bot_versions

ROOT = Path(__file__).resolve().parents[2]


def test_live_lists_respect_launch_environment_and_saved_versions(tmp_path, monkeypatch):
    monkeypatch.setenv("SILENT_WHITELIST", "explicit")
    monkeypatch.delenv("WECHAT_DRAFT_ONLY_GROUPS", raising=False)
    read = bot_bundle.live_lists(tmp_path, tmp_path)
    assert bot_bundle.live_lists(tmp_path, tmp_path / "bundle") is None
    monkeypatch.setenv("WECHAT_DRAFT_ONLY_GROUPS", "startup")
    (tmp_path / ".env").write_text("SILENT_WHITELIST=ignored\nWECHAT_DRAFT_ONLY_GROUPS=new")
    assert read() == ("explicit", "new")
    (tmp_path / ".env").write_text("SILENT_WHITELIST=other\n")
    assert read() == ("explicit", "")


def test_only_same_launcher_and_exact_bot_entry_are_accepted(monkeypatch):
    launcher = "/Library/Frameworks/Python.framework/Resources/Python.app/Contents/MacOS/Python"
    command = f"{launcher} -u {ROOT / 'run_bot.py'}"
    monkeypatch.setattr(bot_versions, "process_command", lambda pid: command + " --versions previous")
    monkeypatch.setattr(bot_versions, "state", lambda: {"python": "/saved/bin/python"})
    assert bot_versions.is_bot_command(f"/saved/bin/python -u {ROOT / 'run_bot.py'}")
    assert bot_versions.is_bot_command(command)
    assert bot_versions.is_bot_command(f"{sys.executable} -u {ROOT / 'run_bot.py'}")
    assert not bot_versions.is_bot_command(command + " --versions previous")
    assert not bot_versions.is_bot_command(f"{launcher} -u /another/run_bot.py")
    assert not bot_versions.is_bot_command(f"/other/python -u {ROOT / 'run_bot.py'}")


def test_pinned_training_inputs_keep_their_original_paths(tmp_path):
    tree = tmp_path / "bundle"
    instance = tmp_path / "dh/instances/test"
    gen = instance / "generators/g-1"
    share = instance / "share/s-1"
    for path in ("config", "dh/src", "dh/prompts", gen / "ranker", share):
        (tmp_path / path).mkdir(parents=True)
    (tmp_path / "config/digital_human.json").write_text(json.dumps(dict(
        repository="dh", settings_file="settings.yaml", instance="test", generator_ref="g-1")))
    (tmp_path / "settings.yaml").write_text("settings")
    (gen / "config.json").write_text('{"share_ref":"s-1"}')
    (gen / "ranker/provenance.json").write_text("{}")
    (share / "manifest.json").write_text("original")
    assert bot_bundle._generator(tmp_path, tree) == "g-1"
    (tree / "bundle.json").write_text(json.dumps(dict(sha256=bot_bundle.digest(tree))))
    config = json.loads((tree / "config/digital_human.json").read_text())
    assert Path(config["instances_root"]) == instance.parent.resolve()
    bot_bundle.ensure_intact(tree)
    (share / "manifest.json").write_text("modified")
    with pytest.raises(ValueError, match="生成材料"):
        bot_bundle.ensure_intact(tree)


def test_saved_versions_switch_idle_and_restore_on_start_failure(tmp_path):
    root = tmp_path / "sample"
    root.mkdir()
    for name in ("run_bot.py", "bot_versions.py", "bot_bundle.py"):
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
import json
import os
import signal
from pathlib import Path
from types import SimpleNamespace
import wechat_reader

class WeChatBot:
    def __init__(self, **kwargs):
        root = Path(__file__).resolve().parents[2]
        version = (root / 'prompts/test').read_text()
        config = json.loads((root / 'config/digital_human.json').read_text())
        repo = root / config['repository']
        gen = config['generator_ref']
        assert (repo / 'src/generator/draft.py').read_text() == version
        assert (root / config['settings_file']).read_text() == version
        instance = root / config['instances_root'] / 'test'
        model = json.loads((instance / 'generators' / gen / 'config.json').read_text())
        assert model['share_ref'] == version
        assert (instance / 'share' / version / 'manifest.json').read_text() == version
        assert wechat_reader.READER == version
        assert os.environ['SILENT_WHITELIST'] == version
        assert os.environ['DASHSCOPE_API_KEY'] == 'rotated'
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
    run("git", "add", "skills/example")
    write("skills/personal-chat-scenes/SKILL.md", "untracked private profile")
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
    write("config/digital_human.json", json.dumps(dict(repository="../dh", instance="test")))
    write("../dh/.env", "DH_SETTINGS_FILE=config/test.yaml")
    write("../dh/prompts/input.md", "")
    write("../dh/instances/test/data/test/manifest.json", "{}")
    commits = {}
    for label in ("old", "new", "bad"):
        write(".env", f"WECHAT_SILENT_MODE=1\nSILENT_WHITELIST={label}\nDASHSCOPE_API_KEY=synthetic")
        write("wechat_reader/__init__.py", f"READER = {label!r}")
        write("../dh/src/generator/draft.py", label)
        write("../dh/config/test.yaml", label)
        write("../dh/instances/test/pointers.json", json.dumps(dict(production_gen=label)))
        write(f"../dh/instances/test/generators/{label}/config.json", json.dumps(dict(share_ref=label)))
        write(f"../dh/instances/test/share/{label}/manifest.json", label)
        write("prompts/test", label)
        if label == "new":
            run("git", "rm", "-q", "skills/example")
        run("git", "add", "src", "scripts", "prompts")
        run("git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", label)
        commits[label] = run("git", "rev-parse", "HEAD").strip()
        if label == "new":
            legacy = store / commits[label]
            (legacy / "src/bot").mkdir(parents=True)
            (legacy / "src/bot/wechat_bot.py").write_text("legacy")
            (legacy / "label").write_text(label)
            before = selected()
            run(*controller, "complete", commits[label])
            status = run(*controller, "status")
            assert "补录" in status and "仅白名单可发" in status
            assert "未覆盖" in run(*controller, "complete", commits[label], success=False)
            assert (legacy / "src/bot/wechat_bot.py").read_text() == "legacy"
            assert selected() == before
        else:
            run(*controller, "baseline" if label == "old" else "save", "HEAD", label)
        assert "synthetic" not in (store / commits[label] / "bundle/.env").read_text()
        if label == "old":
            assert (store / commits[label] / "bundle/skills/example").is_file()
            assert not (store / commits[label] / "bundle/skills/personal-chat-scenes").exists()
        else:
            assert not (store / commits[label] / "bundle/skills").exists()

    write(".env", "SILENT_WHITELIST=other\nDASHSCOPE_API_KEY=rotated")
    run(*controller, "save", "HEAD", "other")
    run(*controller, "save", "HEAD", "other")
    assert len(list(store.glob("*/bundle/bundle.json"))) == 4
    write("wechat_reader/__init__.py", "raise RuntimeError('live reader changed')")
    write("../dh/instances/test/generators/old/config.json", "changed")
    write("config/digital_human.json", "{}")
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
        prior = selected()
        (store / commits["old"] / "bundle" / "wechat_reader" / "__init__.py").unlink()
        assert "未切换" in run(*controller, "previous", success=False)
        assert selected() == prior and pid_file.read_text() == str(prior["pid"])
        os.kill(selected()["pid"], signal.SIGTERM)
        wait_for(stopped)
        with subprocess.Popen(entry, cwd=root, env=env) as restart:
            try:
                wait_for(lambda: selected()["pid"] == restart.pid)
                assert selected()["current"] == commits["new"]
                assert "正在运行" in run(*controller, "select-base", success=False)
            finally:
                restart.terminate()
                restart.wait(timeout=5)
        write("config/digital_human.json", json.dumps(dict(repository="../dh", instance="test", generator_ref="old")))
        assert "generator_ref" in run(*controller, "select-base", success=False)
        assert selected()["current"] == commits["new"]
        write("config/digital_human.json", json.dumps(dict(repository="../dh", instance="test")))
        write("../dh/instances/test/pointers.json", json.dumps(dict(production_gen="g-live", iteration_gen="g-dev")))
        write("wechat_reader/__init__.py", "")
        write("src/bot/wechat_bot.py", """
import os, signal
from pathlib import Path
from types import SimpleNamespace

class WeChatBot:
    def __init__(self, **kwargs):
        self.generator = SimpleNamespace(close=lambda: None)
        Path("data/started").write_text(os.environ["SILENT_WHITELIST"])
    def run_auto(self, interval):
        signal.pause()
    def save_sessions(self):
        pass
""")
        assert "g-live" in run(*controller, "select-base")
        run(*controller, "select-base")
        assert stopped() and selected()["current"] == "base" and selected()["previous"] == commits["new"]
        write("../dh/instances/test/pointers.json", json.dumps(dict(production_gen="g-next")))
        assert "g-next" in run(*controller, "status")
        with subprocess.Popen(entry, cwd=root, env=env) as daily:
            try:
                wait_for(lambda: selected()["pid"] == daily.pid)
                assert (root / "data/started").read_text() == "other"
                run(*controller, "previous")
            finally:
                daily.terminate()
                daily.wait(timeout=5)
            assert selected()["current"] == commits["new"] and selected()["previous"] == "base"
            assert (root / "data/started").read_text() == "new"
            run(*controller, "previous")
            assert selected()["current"] == "base" and (root / "data/started").read_text() == "other"
    finally:
        if pid_file.exists() and pid_file.read_text() == str(selected()["pid"]):
            os.kill(selected()["pid"], signal.SIGTERM)
            wait_for(stopped)
