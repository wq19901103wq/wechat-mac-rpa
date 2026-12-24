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

import bot_bundle

ROOT = Path(__file__).resolve().parent
STORE = ROOT / "backups/bot-versions"
START_TIMEOUT = 360
BASE = "base"


def state():
    path = STORE / "selected.json"
    return json.loads(path.read_text()) if path.exists() else {}


def record(version, pid, *, bundled=False):
    old = state()
    previous = old.get("previous") if old.get("current") == version else old.get("current")
    tmp = STORE / f".selected-{os.getpid()}"
    tmp.write_text(json.dumps(dict(current=version, previous=previous, pid=pid, bundled=bundled,
                                   python=sys.executable if bundled else None)))
    tmp.replace(STORE / "selected.json")


def production_base():
    try:
        config = json.loads((ROOT / "config/digital_human.json").read_text())
        if config.get("generator_ref") is not None:
            raise ValueError("工作区已固定 generator_ref")
        repository = ROOT / config["repository"]
        instances = ROOT / Path(config.get("instances_root") or repository / "instances").expanduser()
        pointers = instances / config["instance"] / "pointers.json"
        return bot_bundle._name(json.loads(pointers.read_text())["production_gen"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ValueError(f"无法跟随 DH 生产 Base，{exc}") from exc


def release(version):
    if version == BASE:
        production_base()
        return ROOT
    if not re.fullmatch("[0-9a-f]{40}", version or ""):
        raise SystemExit("无效版本号")
    directory = STORE / version
    path = directory / "bundle" if (directory / "bundle").exists() else directory
    if not (path / "src/bot/wechat_bot.py").is_file() or not (directory / "label").is_file():
        raise SystemExit(f"本地版本不完整 {version[:10]}")
    return path


def save(ref, label, *, reconstruct=False):
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    if reconstruct and release(commit).name == "bundle":
        raise SystemExit("已有配套存档，未覆盖")
    with tempfile.TemporaryDirectory(dir=STORE) as tmp:
        package = Path(tmp) / "package"
        package.mkdir(mode=0o700)
        tree = package / "bundle"
        archive = Path(tmp) / "code.zip"
        paths = ["src", "scripts", "prompts"]
        if subprocess.check_output(["git", "ls-tree", "--name-only", commit, "--", "skills"], cwd=ROOT):
            paths.append("skills")
        subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), commit,
                        *paths], cwd=ROOT, check=True)
        with ZipFile(archive) as files:
            files.extractall(tree)
        tree.chmod(0o700)
        if not (tree / "src/bot/wechat_bot.py").is_file():
            raise SystemExit("所选提交缺少微信 Bot 入口")
        info = bot_bundle.capture(ROOT, tree, commit, reconstructed=reconstruct)
        version = commit
        if reconstruct:
            tree.rename(STORE / commit / "bundle")
        else:
            if (STORE / commit).exists():
                # An unchanged RPA commit may have a different generator or runtime configuration.
                existing = STORE / commit / "bundle/bundle.json"
                if not existing.exists() or json.loads(existing.read_text())["sha256"] != info["sha256"]:
                    version = info["sha256"][:40]
            (package / "label").write_text(label)
            if not (STORE / version).exists():
                package.rename(STORE / version)
            else:
                bot_bundle.ensure_intact(release(version))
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
    active = state()
    saved = STORE / active.get("current", "") / "bundle/.env"
    env = saved if saved.is_file() else ROOT / ".env"
    python = active.get("python") or bot_bundle.env_file(env).get("WECHAT_RPA_PYTHON")
    if python and command == os.path.abspath(ROOT / python) + entry:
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
    active = state()
    old = active["current"]
    pid = running_pid()
    if pid and target == old and active.get("pid") == pid:
        print("已在运行该版本")
        return
    try:
        path = release(target)
        if path.name == "bundle":
            bot_bundle.ensure_intact(path)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"未切换，目标版本不可用。{exc}") from exc
    if pid:
        current = STORE / old / "bundle"
        if (current / "wechat_reader/capture_lease.py").is_file():
            sys.path.insert(0, str(current))
        stop_idle(pid)
    if not start(target):
        if old != target and not running_pid() and start(old):
            raise SystemExit("目标启动失败，已恢复原版本")
        raise SystemExit("启动未成功，请检查日志和进程状态")


def sending_scope(tree):
    options = bot_bundle.env_file(tree / ".env")
    sending = "可自动发送"
    if os.environ.get("WECHAT_SILENT_MODE", options.get("WECHAT_SILENT_MODE")) == "1":
        whitelist = os.environ.get("SILENT_WHITELIST", options.get("SILENT_WHITELIST", ""))
        sending = "仅白名单可发" if any(name.strip() for name in whitelist.split(",")) else "静默"
    return sending


def describe_release(path):
    label = (path / "label").read_text()
    bundle = path / "bundle"
    if not bundle.exists():
        return f"{label}  旧存档 · 共用依赖"
    info = json.loads((bundle / "bundle.json").read_text())
    mode = "补录" if info["reconstructed"] else "配套"
    return f"{label}  {mode} RPA {info['rpa'][:7]} · 生成器 {info['generator']} · {sending_scope(bundle)}"


def menu(args):
    if not args or args == ["status"]:
        selected = state()
        pid = running_pid()
        print(f"Bot PID {pid or '未运行'} · 已选版本 {(selected.get('current') or '工作区')[:10]}")
        if pid and selected and pid != selected.get("pid"):
            print("进程尚未报告初始化完成")
        if selected:
            tag = "当前" if selected.get("current") == BASE else (
                "上一版" if selected.get("previous") == BASE else "")
            try:
                detail = f"工作区 · 跟随 DH 生产 Base {production_base()} · {sending_scope(ROOT)}"
            except ValueError as exc:
                detail = str(exc)
            print(f"  0  {BASE}  {tag}  {detail}")
        versions = sorted((p for p in STORE.glob("*") if re.fullmatch("[0-9a-f]{40}", p.name)),
                          key=lambda p: p.stat().st_mtime, reverse=True)
        for i, path in enumerate(versions, 1):
            tag = "当前" if path.name == selected.get("current") else (
                "上一版" if path.name == selected.get("previous") else "")
            try:
                detail = describe_release(path)
                if tag == "当前" and pid and not selected.get("bundled") and (path / "bundle").exists():
                    detail += " · 配套文件下次启动生效"
            except (OSError, ValueError, KeyError, TypeError):
                detail = "存档信息损坏，请选择其他版本"
            print(f"  {i}  {path.name[:10]}  {tag}  {detail}")
        if args or not (versions or selected):
            return
        choice = input("输入版本序号切换，直接回车退出 > ").strip()
        if not choice:
            return
        if not choice.isdecimal() or not (0 if selected else 1) <= int(choice) <= len(versions):
            raise SystemExit("无效序号")
        args = [BASE if int(choice) == 0 else versions[int(choice) - 1].name]

    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STORE / "switch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("已有版本切换在进行")
        if args == ["select-base"]:
            if running_pid():
                raise SystemExit("Bot 正在运行，未更改下次启动版本")
            try:
                generator = production_base()
            except ValueError as exc:
                raise SystemExit(str(exc)) from exc
            record(BASE, None)
            print(f"下次启动跟随 DH 生产 Base（当前 {generator}），未启动 Bot")
            return
        if len(args) == 2 and args[0] == "complete":
            if not re.fullmatch("[0-9a-f]{40}", args[1]):
                raise SystemExit("请指定旧存档的完整提交号")
            save(args[1], None, reconstruct=True)
            return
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
        if prefix == BASE:
            switch(BASE)
            return
        if not re.fullmatch("[0-9a-f]{7,40}", prefix or ""):
            raise SystemExit("请指定已保存的版本号或 previous")
        matches = [p.name for p in STORE.glob(prefix + "*") if len(p.name) == 40]
        if len(matches) != 1:
            raise SystemExit("找不到唯一匹配的本地版本")
        switch(matches[0])
