"""Local WeChat Bot releases. This controller never imports the selected Bot."""
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
STORE = ROOT / "backups/bot-versions"
START_TIMEOUT = 360


def state():
    path = STORE / "selected.json"
    return json.loads(path.read_text()) if path.exists() else {}


def record(version, pid):
    old = state()
    previous = old.get("previous") if old.get("current") == version else old.get("current")
    tmp = STORE / f".selected-{os.getpid()}"
    tmp.write_text(json.dumps(dict(current=version, previous=previous, pid=pid)))
    tmp.replace(STORE / "selected.json")


def release(version):
    if not re.fullmatch("[0-9a-f]{40}", version or ""):
        raise SystemExit("无效版本号")
    path = STORE / version
    if not (path / "src/bot/wechat_bot.py").is_file() or not (path / "label").is_file():
        raise SystemExit(f"本地版本不完整 {version[:10]}")
    return path


def save(ref, label):
    version = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    if not (STORE / version).exists():
        with tempfile.TemporaryDirectory(dir=STORE) as tmp:
            tree = Path(tmp) / "tree"
            archive = Path(tmp) / "code.zip"
            subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), version,
                            "src", "scripts", "prompts", "skills"], cwd=ROOT, check=True)
            with ZipFile(archive) as files:
                files.extractall(tree)
            for name in ("data", "config", "logs", "models", "third_party", ".env"):
                (tree / name).symlink_to(ROOT / name)
            for prompt in (ROOT / "prompts").iterdir():
                destination = tree / "prompts" / prompt.name
                if not destination.exists() and not prompt.is_symlink():
                    destination.symlink_to(prompt)
            # Local DH configuration uses ../digital-human relative to the Bot.
            sibling = STORE / "digital-human"
            if not sibling.is_symlink():
                sibling.symlink_to(ROOT.parent / "digital-human")
            (tree / "label").write_text(label)
            tree.rename(STORE / version)
    release(version)
    print(f"已保存 {version[:10]}  {(STORE / version / 'label').read_text()}")
    return version


def running_pid():
    try:
        handle = (ROOT / "bot.pid").open()
    except FileNotFoundError:
        return None
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pid = int(handle.read().strip())
            if pid > 1:
                return pid
            raise SystemExit("无法识别 Bot 进程")
        return None


def process_command(pid):
    return subprocess.check_output(["ps", "-ww", "-p", str(pid), "-o", "command="], text=True).strip()


def is_bot_command(command):
    entry = f" -u {ROOT / 'run_bot.py'}"
    if command == sys.executable + entry:
        return True
    # Framework Python can appear in ps as Python.app instead of sys.executable.
    launcher, flag, _ = process_command(os.getpid()).partition(" -u ")
    return bool(flag and launcher and command == launcher + entry)


def stop_idle(pid):
    from wechat_reader.capture_lease import CaptureLease

    print("等待当前轮次结束…", flush=True)
    with CaptureLease(blocking=True):
        if running_pid() != pid:
            raise SystemExit("Bot 进程已改变，停止切换")
        if not is_bot_command(process_command(pid)):
            raise SystemExit("进程与本项目入口不符，未停止")
        os.kill(pid, signal.SIGTERM)
        for _ in range(300):
            if not (ROOT / "bot.pid").exists():
                return
            time.sleep(0.1)
        raise SystemExit("原进程尚未退出，未启动第二个 Bot")


def start(version):
    log = ROOT / "data/logs/bot-switch.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"正在启动 {version[:10]}，请等待初始化完成…", flush=True)
    with log.open("ab") as output:
        child = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "run_bot.py")], cwd=ROOT,
            env=dict(os.environ, WECHAT_BOT_START_VERSION=version),
            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, start_new_session=True,
        )
    deadline = time.monotonic() + START_TIMEOUT
    while child.poll() is None:
        selected = state()
        if selected.get("pid") == child.pid and selected.get("current") == version:
            print(f"已启用 {version[:10]}  PID {child.pid}")
            return True
        if time.monotonic() >= deadline:
            from wechat_reader.capture_lease import CaptureLease

            with CaptureLease(blocking=True):
                if state().get("pid") == child.pid:
                    return True
                child.terminate()
                child.wait(timeout=30)
            break
        time.sleep(0.25)
    print(f"启动失败，日志见 {log}")
    return False


def switch(target):
    old = state()["current"]
    pid = running_pid()
    if pid and target == old and state().get("pid") == pid:
        print("已在运行该版本")
        return
    release(target)
    if pid:
        stop_idle(pid)
    if not start(target):
        if old != target and not running_pid() and start(old):
            raise SystemExit("目标启动失败，已恢复原版本")
        raise SystemExit("启动未成功，请检查日志和进程状态")


def menu(args):
    if not args or args == ["status"]:
        selected = state()
        pid = running_pid()
        print(f"Bot PID {pid or '未运行'} · 已选版本 {(selected.get('current') or '工作区')[:10]}")
        if pid and selected and pid != selected.get("pid"):
            print("进程尚未报告初始化完成")
        versions = sorted((p for p in STORE.glob("*") if re.fullmatch("[0-9a-f]{40}", p.name)),
                          key=lambda p: p.stat().st_mtime, reverse=True)
        for i, path in enumerate(versions, 1):
            tag = "当前" if path.name == selected.get("current") else (
                "上一版" if path.name == selected.get("previous") else "")
            print(f"  {i}  {path.name[:10]}  {(path / 'label').read_text()}  {tag}")
        if args or not versions:
            return
        choice = input("输入版本序号切换，直接回车退出 > ").strip()
        if not choice:
            return
        if not choice.isdecimal() or not 1 <= int(choice) <= len(versions):
            raise SystemExit("无效序号")
        args = [versions[int(choice) - 1].name]

    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STORE / "switch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("已有版本切换在进行")
        if len(args) == 3 and args[0] in ("baseline", "save"):
            if args[0] == "baseline" and state():
                raise SystemExit("已有基线，请用 save 添加版本")
            version = save(*args[1:])
            if args[0] == "baseline":
                record(version, running_pid())
            return
        if len(args) != 1 or not state():
            raise SystemExit("请先用 baseline 登记现用版本，再用 save 保存候选版本")
        prefix = state().get("previous") if args[0] == "previous" else args[0]
        if not re.fullmatch("[0-9a-f]{7,40}", prefix or ""):
            raise SystemExit("请指定已保存的版本号或 previous")
        matches = [p.name for p in STORE.glob(prefix + "*") if len(p.name) == 40]
        if len(matches) != 1:
            raise SystemExit("找不到唯一匹配的本地版本")
        switch(matches[0])
