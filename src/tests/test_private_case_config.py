import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.private_case_config import archive_key
from scripts import private_case_config


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("contents", [None, "secret-invalid-json", "[]", "{}", '{"self_sender": ""}', '{"self_sender": ["secret-value"]}'])
def test_invalid_private_config_fails_without_exposing_contents(tmp_path, monkeypatch, contents):
    path = tmp_path / "case_config.json"
    monkeypatch.setattr(private_case_config, "PRIVATE_CASE_CONFIG", path)
    if contents is not None:
        path.write_text(contents, encoding="utf-8")

    with pytest.raises(RuntimeError) as error:
        private_case_config.load_private_case_config("self_sender")

    assert "secret" not in str(error.value)
    if contents is None or contents == "secret-invalid-json":
        assert error.value.__suppress_context__


def test_private_collection_fields_require_their_expected_types(tmp_path, monkeypatch):
    path = tmp_path / "case_config.json"
    monkeypatch.setattr(private_case_config, "PRIVATE_CASE_CONFIG", path)
    for field, value in (("case_ids", "secret-value"), ("user_confirmation", [])):
        path.write_text(json.dumps({field: value}), encoding="utf-8")
        with pytest.raises(RuntimeError, match=field):
            private_case_config.load_private_case_config(field)


def test_identity_review_help_works_without_private_config(tmp_path):
    script = """
import sys
from pathlib import Path
from scripts import private_case_config
private_case_config.PRIVATE_CASE_CONFIG = Path(sys.argv[1])
from scripts import build_group_b_identity_review
sys.argv = ["build_group_b_identity_review", "--help"]
build_group_b_identity_review.main()
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "missing.json")],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "--help" in result.stdout


def test_identity_review_resolves_shared_config_without_running_main():
    script_name = "build_group_b_identity_review.py"
    result = subprocess.run(
        [sys.executable, "-c", """
import runpy
import sys
from pathlib import Path
sys.path[0] = str(Path(sys.argv[1]).parent)
runpy.run_path(sys.argv[1], run_name='privacy_import_check')
""", str(ROOT / "scripts" / script_name)],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_synthetic_identity_and_target_group_are_isolated(
    tmp_path, monkeypatch, synthetic_private_case_config,
):
    from scripts import build_group_b_identity_review as review

    self_sender = synthetic_private_case_config["self_sender"]
    assert review.is_user_confirmed_human({"senderUsername": self_sender, "isSend": True})
    assert not review.is_user_confirmed_human({"senderUsername": "other", "isSend": True})
    assert not review.is_user_confirmed_human({"senderUsername": self_sender, "isSend": False})

    source = tmp_path / archive_key("group_b_verified_scope_page5k_example.json")
    payload = {"talker": "another-group", "messages": []}
    source.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RuntimeError, match="unexpected talker"):
        review.load_messages(tmp_path)
    payload["talker"] = synthetic_private_case_config["target_chat"]
    source.write_text(json.dumps(payload), encoding="utf-8")
    assert review.load_messages(tmp_path) == []


def test_existing_local_config_has_private_permissions():
    private_path = private_case_config.PRIVATE_CASE_CONFIG
    if not private_path.exists():
        pytest.skip("Local private config is not required in a fresh checkout")
    assert stat.S_IMODE(private_path.stat().st_mode) == 0o600


def test_private_config_is_ignored_and_example_is_shareable():
    private_path = private_case_config.PRIVATE_CASE_CONFIG
    result = subprocess.run(
        ["git", "check-ignore", "--quiet", os.fspath(private_path)], cwd=ROOT,
    )
    assert result.returncode == 0
    example_path = ROOT / "config/private_case_config.json.example"
    result = subprocess.run(["git", "check-ignore", "--quiet", os.fspath(example_path)], cwd=ROOT)
    assert result.returncode == 1
    assert isinstance(json.loads(example_path.read_text(encoding="utf-8")), dict)
