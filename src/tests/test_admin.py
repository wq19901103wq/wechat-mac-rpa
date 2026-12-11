import json
import os
from datetime import datetime
from unittest.mock import MagicMock, patch

import scripts.admin as admin
from scripts.admin import _expand_persona_few_shots, _format_last_tick, _get_bot_status


def test_expand_persona_few_shots_from_ids(tmp_path, monkeypatch):
    examples = tmp_path / "persona_examples.jsonl"
    examples.write_text(json.dumps({
        "id": "style_one",
        "context": ["在吗"],
        "reply": ["咋啦"],
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setenv("PERSONA_FEW_SHOT_PATH", str(examples))

    result = _expand_persona_few_shots("【persona few-shot 正文已省略；ids=style_one】")

    assert "对方：在吗" in result
    assert "本人：咋啦" in result


def test_expand_persona_few_shots_uses_dotenv_path(tmp_path, monkeypatch):
    examples = tmp_path / "persona_examples.jsonl"
    examples.write_text(json.dumps({
        "id": "style_v4",
        "context": ["旧日志"],
        "reply": ["读当前库"],
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    (tmp_path / ".env").write_text(
        f"PERSONA_FEW_SHOT_PATH={examples}\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("PERSONA_FEW_SHOT_PATH", raising=False)
    monkeypatch.setattr(admin, "WORK_DIR", str(tmp_path))

    result = _expand_persona_few_shots("【persona few-shot 正文已省略；ids=style_v4】")

    assert "对方：旧日志" in result
    assert "本人：读当前库" in result


def test_get_bot_status_missing_pid_file(tmp_path):
    status = _get_bot_status(tmp_path / "bot.pid")
    assert status["online"] is False
    assert "未找到 bot.pid" in status["detail"]


def test_get_bot_status_online_when_pid_runs_bot(tmp_path):
    pid_file = tmp_path / "bot.pid"
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    proc = MagicMock(returncode=0, stdout=f"{os.getpid()} .venv/bin/python -u run_bot.py\n")
    with patch("scripts.admin.subprocess.run", return_value=proc):
        status = _get_bot_status(pid_file)

    assert status["online"] is True
    assert status["pid"] == os.getpid()


def test_get_bot_status_offline_for_stale_or_reused_pid(tmp_path):
    pid_file = tmp_path / "bot.pid"
    pid_file.write_text("999999", encoding="utf-8")
    with patch("scripts.admin.subprocess.run", return_value=MagicMock(returncode=1, stdout="")):
        stale = _get_bot_status(pid_file)
    assert stale["online"] is False
    assert "已退出" in stale["detail"]

    reused = MagicMock(returncode=0, stdout="999999 /usr/sbin/sshd\n")
    with patch("scripts.admin.subprocess.run", return_value=reused):
        occupied = _get_bot_status(pid_file)
    assert occupied["online"] is False
    assert "其他进程" in occupied["detail"]


def test_format_last_tick():
    assert _format_last_tick(None) == "暂无记录"
    now = datetime.now().isoformat(timespec="seconds")
    formatted = _format_last_tick(now)
    assert now in formatted
    assert "秒前" in formatted
    assert _format_last_tick("not-a-date") == "not-a-date"


def test_dashboard_renders_bot_status_and_last_tick():
    conn = MagicMock()
    conn.execute.return_value.fetchone.side_effect = [
        (1,), (1,), (80.0,), (0,), {"created_at": "2026-12-11 15:00:00"}
    ]
    db = MagicMock()
    db._get_conn.return_value = conn
    with patch("scripts.admin.get_db", return_value=db), \
         patch("scripts.admin._get_bot_status", return_value={"online": True, "pid": 1234, "detail": "PID 1234 运行中"}):
        response = admin.dashboard()

    body = response.body.decode("utf-8")
    assert "🟢 在线" in body
    assert "PID 1234 运行中" in body
    assert "2026-12-11 15:00:00" in body
