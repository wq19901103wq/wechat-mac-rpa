import json
import os
import sqlite3
from datetime import datetime
from unittest.mock import MagicMock, patch

import scripts.admin as admin
from scripts.admin import _expand_persona_few_shots, _format_last_tick, _get_bot_status
from src.badcase.case_db import CaseDB, SCHEMA_SQL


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


def test_experiment_detail_reads_archived_results_without_experiment_scripts(tmp_path, monkeypatch):
    cases = CaseDB(tmp_path / "cases.db")
    monkeypatch.setattr(admin, "get_db", lambda: cases)
    with sqlite3.connect(cases.db_path) as db:
        db.execute("INSERT INTO experiments(id, name, control_avg_score, exp_avg_score) VALUES (1, 'no_time', 5, 6)")
        db.execute("INSERT INTO experiment_results(experiment_id, tick_id, config_name, bot_reply) "
                   "VALUES (1, 1, 'no_time', 'sample reply')")
    body = admin.experiment_detail(1).body.decode()
    assert "历史 CONTROL" in body and "关闭时间感知和时间戳" in body and "sample reply" in body
    with sqlite3.connect(cases.db_path) as db:
        db.execute("ALTER TABLE experiment_results ADD COLUMN system_prompt TEXT")
        db.execute("ALTER TABLE experiment_results ADD COLUMN user_prompt TEXT")
        db.execute("UPDATE experiment_results SET user_prompt='stored input'")
        db.execute("UPDATE experiments SET name='other'")
    body = admin.experiment_detail(1).body.decode()
    assert "未找到对应的历史预设" in body and "stored input" in body


def test_tick_send_results_show_each_attempt_and_escape_text(tmp_path, monkeypatch):
    cases = CaseDB(tmp_path / "cases.db")
    monkeypatch.setattr(admin, "get_db", lambda: cases)
    items = [
        dict(text="第一条", status="sent", submitted_at=100, confirmed_at=101),
        dict(text="<第二条>", status="failed", error="<错误>"),
        dict(text="第三条", status="not_attempted"),
    ]
    with sqlite3.connect(cases.db_path) as db:
        db.execute("INSERT INTO tick_log (tick_id, chat_name, should_reply, replies_sent_json, send_results_json) "
                   "VALUES (1, 'example', 1, ?, ?)", (json.dumps(["第一条"]), json.dumps(items)))
    listing = admin.tick_list(1, "replied").body.decode()
    assert "部分发送（1/3）" in listing and "第一条" in listing and "第二条" not in listing
    detail = admin.tick_detail(1).body.decode()
    assert "部分发送（1/3）" in detail and "未发送（有草稿）" not in detail
    assert "第 1 条 · 已发出" in detail and "第 2 条 · 发送失败" in detail and "第 3 条 · 未尝试" in detail
    assert "&lt;第二条&gt;" in detail and "&lt;错误&gt;" in detail
    items[1] = dict(text="第二条", status="unconfirmed")
    with sqlite3.connect(cases.db_path) as db:
        db.execute("UPDATE tick_log SET send_results_json=?, send_success=NULL", (json.dumps(items),))
    assert "部分待确认" in admin.tick_list(1, "all").body.decode()
    assert "第 2 条 · 待确认" in admin.tick_detail(1).body.decode()
    for evidence in ({}, {"submitted_at": 102, "confirmed_at": 101}, {"submitted_at": 100, "confirmed_at": 230}):
        items[0] = dict(text="第一条", status="sent", **evidence)
        with sqlite3.connect(cases.db_path) as db:
            db.execute("UPDATE tick_log SET send_results_json=?, send_success=1", (json.dumps(items),))
        assert "第 1 条 · 待确认" in admin.tick_detail(1).body.decode()
        assert "已发出" not in admin.tick_list(1, "all").body.decode()


def test_legacy_send_rows_survive_migration_without_guessed_results(tmp_path, monkeypatch):
    path = tmp_path / "cases.db"
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA_SQL.replace("send_results_json TEXT,", ""))
        db.executemany("INSERT INTO tick_log (tick_id, chat_name, should_reply, replies_sent_json, send_success) "
                       "VALUES (1, 'example', 1, ?, ?)", [(json.dumps(["旧回复"]), 0), ("[]", None),
                                                          (json.dumps(["旧成功"]), 1)])
    cases = CaseDB(path)
    monkeypatch.setattr(admin, "get_db", lambda: cases)
    listing = admin.tick_list(1, "all").body.decode()
    assert "已发出" not in listing and "待确认" in listing
    assert "待确认" in admin.tick_detail(3).body.decode()
    assert "旧回复" in admin.tick_detail(1).body.decode()
    assert "第 1 条" not in admin.tick_detail(1).body.decode()
    assert "发送失败" not in admin.tick_detail(2).body.decode()
