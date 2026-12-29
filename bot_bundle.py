"""Private runtime files for a saved WeChat Bot. Live message stores stay shared."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Save behavior, never credentials. Connection URLs and their keys rotate together.
OPTIONS = {
    "WECHAT_RPA_PYTHON", "WECHAT_SILENT_MODE", "SILENT_WHITELIST", "WECHAT_GROUP_REPLY_ENABLED",
    "WECHAT_DRAFT_ONLY_GROUPS", "WECHAT_NO_REPLY_CHATS", "WECHAT_PARALLEL_REVIEW", "WECHAT_OVERLAP_REVIEW", "MAX_RUNTIME_MESSAGES",
    "USE_MULTIMODAL_OCR", "DH_DRAFT_SEAL_TTL", "LLM_MODEL", "ENABLE_SELF_REFINE",
    "ENABLE_PERSONA_FEW_SHOTS", "PERSONA_PATH", "PERSONA_FEW_SHOT_COUNT", "PERSONA_FEW_SHOT_MAX_CHARS",
    "PERSONA_FEW_SHOT_PATH", "GROUP_PERSONA_FEW_SHOT_PATH", "PERSONA_FEW_SHOT_RENDER_PATH",
    "GROUP_PERSONA_FEW_SHOT_RENDER_PATH", "PERSONA_FEW_SHOT_MIN_SIMILARITY", "PERSONA_FEW_SHOT_ALLOW_UNREVIEWED",
}
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", ".git", ".env", "*.bak*")


def env_file(path):
    values = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key and not key.startswith("#"):
                values.setdefault(key.strip(), value.strip())
    return values


def runtime_env(root, tree):
    values = env_file(root / ".env")
    if (tree / "bundle.json").is_file():
        for key in OPTIONS:
            values.pop(key, None)
        values.update(env_file(tree / ".env"))
    return values


def live_lists(root, tree):
    if tree != root:
        return None
    keys = ("SILENT_WHITELIST", "WECHAT_DRAFT_ONLY_GROUPS")
    explicit = {k: os.environ[k] for k in keys if k in os.environ}

    def read():
        values = env_file(root / ".env")
        values.update(explicit)
        return tuple(values.get(k, "") for k in keys)

    return read


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("实例或生成器版本名无效")
    return value


def _generator(root, tree):
    from dotenv import dotenv_values

    config = json.loads((root / "config/digital_human.json").read_text())
    repo = (root / config["repository"]).resolve()
    env = (root / Path(config.get("env_file") or repo / ".env").expanduser()).resolve()
    settings = config.get("settings_file")
    if settings:
        settings = root / Path(settings).expanduser()
    else:
        settings = repo / (dotenv_values(env).get("DH_SETTINGS_FILE") or "config/settings-default.yaml")
    instances = root / Path(config.get("instances_root") or repo / "instances").expanduser()
    instance = _name(config["instance"])
    source = instances.resolve() / instance
    generator = _name(config.get("generator_ref") or json.loads((source / "pointers.json").read_text())["production_gen"])
    destination = tree / "digital-human"
    for name in ("src", "prompts"):
        shutil.copytree(repo / name, destination / name, ignore=IGNORE)
    if (repo / ".venv").is_dir():
        (destination / ".venv").symlink_to(repo / ".venv")
    shutil.copyfile(settings, destination / "settings.yaml")
    private = destination / "instances" / instance
    model = private / "generators" / generator
    shutil.copytree(source / "generators" / generator, model, ignore=IGNORE)
    share = json.loads((model / "config.json").read_text()).get("share_ref")
    if share:
        share = _name(share)
        shutil.copytree(source / "share" / share, private / "share" / share)
    # The ranker's training records bind absolute Data and Judge paths.
    if (model / "ranker/provenance.json").is_file():
        instance_root = str(instances.resolve())
    else:
        instance_root = "digital-human/instances"
        (private / "data").symlink_to(source / "data")
    config.update(repository="digital-human", instances_root=instance_root,
                  settings_file="digital-human/settings.yaml", env_file=str(env), generator_ref=generator)
    for key in ("sent_replies_db", "sent_replies_history_db"):
        if config.get(key):
            config[key] = str((root / Path(config[key]).expanduser()).resolve())
    (tree / "config").mkdir(exist_ok=True)
    (tree / "config/digital_human.json").write_text(json.dumps(config, ensure_ascii=False))
    return generator


def digest(tree):
    result = hashlib.sha256()
    for path in sorted(tree.rglob("*")):
        if ("__pycache__" in path.parts or ".cache" in path.parts
                or path.name == ".DS_Store" or path == tree / "bundle.json"):
            continue
        if path.is_symlink():
            value = b"link:" + os.fsencode(os.readlink(path))
        elif path.is_file():
            value = hashlib.sha256(path.read_bytes()).digest()
        else:
            continue
        result.update(os.fsencode(path.relative_to(tree)) + b"\0" + value)
    return result.hexdigest()


def capture(root, tree, commit, *, reconstructed=False):
    options = {k: v for k, v in env_file(root / ".env").items() if k in OPTIONS}
    (tree / ".env").write_text("".join(f"{k}={v}\n" for k, v in options.items()))
    python = root / (options.get("WECHAT_RPA_PYTHON") or ".venv/bin/python")
    if not python.exists() and not options.get("WECHAT_RPA_PYTHON"):
        python = sys.executable
    reader = subprocess.check_output(
        [str(python), "-c", "import importlib.util, pathlib; "
         "print(pathlib.Path(importlib.util.find_spec('wechat_reader').origin).parent)"],
        cwd=root, text=True,
    ).strip()
    shutil.copytree(reader, tree / "wechat_reader", ignore=IGNORE)
    for name in ("data", "logs", "models"):
        (tree / name).symlink_to(root / name)
    for prompt in (root / "prompts").iterdir():
        dest = tree / "prompts" / prompt.name
        if not dest.exists() and not prompt.is_symlink() and ".bak" not in prompt.name:
            if prompt.is_dir():
                shutil.copytree(prompt, dest, ignore=IGNORE)
            elif prompt.is_file():
                shutil.copyfile(prompt, dest)
    tools = root / "third_party/digital-human"
    for name in ("digital_human", "src"):
        if (tools / name).is_dir():
            shutil.copytree(tools / name, tree / "third_party/digital-human" / name, ignore=IGNORE)
    generator = _generator(root, tree)
    manifest = dict(rpa=commit, generator=generator, reconstructed=reconstructed, sha256=digest(tree))
    (tree / "bundle.json").write_text(json.dumps(manifest))
    return manifest


def ensure_intact(tree):
    manifest = json.loads((tree / "bundle.json").read_text())
    if digest(tree) != manifest["sha256"]:
        raise ValueError("版本文件缺失或变化，请选择其他存档")
    config = json.loads((tree / "config/digital_human.json").read_text())
    instances = Path(config["instances_root"])
    if instances.is_absolute():
        saved = tree / "digital-human/instances" / config["instance"]
        for asset in saved.glob("*/*"):
            original = instances / asset.relative_to(tree / "digital-human/instances")
            if digest(original) != digest(asset):
                raise ValueError("原路径的生成材料与存档不一致，未切换")
    return manifest
