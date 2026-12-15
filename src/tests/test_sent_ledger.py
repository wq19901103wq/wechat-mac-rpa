import json
import sqlite3
from types import SimpleNamespace

import pytest

import src.reply.sent_ledger as sent_ledger
from src.reply.sent_ledger import SentReplyLedger, load_sent_replies


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / 'cases.db'
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE tick_log (id INTEGER PRIMARY KEY, created_at TEXT, '
                           'session_input_messages_json TEXT, replies_sent_json TEXT, send_success INTEGER)')

    def insert(identity, replies, success=1, created='2026-07-06 12:00:00'):
        inputs = identity if isinstance(identity, list) else [dict(chatroom_id=identity)]
        with sqlite3.connect(path) as connection:
            connection.execute('INSERT INTO tick_log (created_at,session_input_messages_json,'
                               'replies_sent_json,send_success) VALUES (?,?,?,?)',
                               (created, json.dumps(inputs), json.dumps(replies), success))
        return path

    return path, insert


def test_confirmed_and_partial_sends_are_ordered_without_mutating_database(ledger):
    path, insert = ledger
    insert('group-1', ['later'], created='2026-07-06 12:01:00')
    insert('group-1', ['first', 'second'], success=0)
    insert('group-1', ['not confirmed'], success=None)
    insert('group-1', [])
    before = path.read_bytes()
    sends = load_sent_replies(path)
    assert [s['text'] for s in sends] == ['first', 'second', 'later']
    assert all(s['source_chat_id'] == 'group-1' for s in sends)
    assert sends[0]['timestamp'] == 1783310400
    assert sends[-1]['timestamp'] - sends[0]['timestamp'] == 60
    assert path.read_bytes() == before


def test_ocr_mapping_uses_identity_and_does_not_merge_same_named_groups(ledger):
    path, insert = ledger
    insert('_chats_same_name_a', ['mapped'])
    insert('_chats_same_name_b', ['unmapped'])
    insert([dict(chatroom_id='group-1'), dict(chatroom_id='group-2')], ['ambiguous'])
    insert('group-2', ['raw'])
    assert [(s['source_chat_id'], s['text']) for s in
            load_sent_replies(path, {'_chats_same_name_a': 'group-1'})] == [
                ('group-1', 'mapped'), ('group-2', 'raw')]


@pytest.mark.parametrize('identity,replies', [(123, ['text']), ('group-1', [None]),
                                            ('group-1', [' ']), ('group-1', {}),
                                            ('group-1', ['partial', None])])
def test_malformed_send_evidence_does_not_discard_valid_rows(ledger, identity, replies, caplog):
    path, insert = ledger
    insert('group-1', ['before'])
    insert(identity, replies)
    insert('group-1', ['after'])
    assert [item['text'] for item in load_sent_replies(path)] == ['before', 'after']
    assert 'id=2' in caplog.text
    assert 'partial' not in caplog.text


def test_incremental_reads_capture_latest_send_finalization_once(ledger, history):
    path, insert = ledger
    history_path, observe = history
    message = dict(observed_at=1783310300.25, text='observed', sender='Alice', sender_type='other')
    observe('group-1', message)
    insert([message], [])
    reader = SentReplyLedger(path, history_database=history_path)
    assert reader.read() == []
    history_path.unlink()
    with sqlite3.connect(path) as connection:
        connection.execute('UPDATE tick_log SET replies_sent_json=?,send_success=0 WHERE id=1',
                           (json.dumps(['partial send']),))
    assert [item['text'] for item in reader.read()] == ['partial send']
    assert reader.read() == []
    insert('group-1', [])
    insert('group-2', ['new send'])
    assert [item['text'] for item in reader.read()] == ['new send']
    assert reader.cursor == 3
    assert reader.read() == []


def test_pending_row_finalized_later_is_not_lost(ledger):
    """预写 send_success=NULL 的行在游标越过后 UPDATE 进来，复认必须补发且只发一次。"""
    path, insert = ledger
    insert('group-1', ['planned'], success=None)
    insert('group-1', ['later'], created='2026-07-06 12:01:00')
    reader = SentReplyLedger(path)
    assert [item['text'] for item in reader.read()] == ['later']
    with sqlite3.connect(path) as connection:
        connection.execute('UPDATE tick_log SET replies_sent_json=?,send_success=1 WHERE id=1',
                           (json.dumps(['planned']),))
    assert [item['text'] for item in reader.read()] == ['planned']
    assert reader.read() == []


def test_pending_row_never_finalized_is_not_evidence(ledger):
    path, insert = ledger
    insert('group-1', ['planned'], success=None)
    reader = SentReplyLedger(path)
    assert reader.read() == []
    assert reader.read() == []


def test_confirmed_prefix_of_pending_batch_is_seen_once_across_finalization(ledger):
    path, insert = ledger
    insert("group-1", ["重复"], success=None)
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE tick_log ADD COLUMN send_results_json TEXT")
        db.execute("UPDATE tick_log SET send_results_json=? WHERE id=1", (json.dumps([
            dict(text="重复", status="sent", submitted_at=10, confirmed_at=12),
            dict(text="重复", status="unconfirmed"),
        ]),))
    reader = SentReplyLedger(path)
    assert [item["text"] for item in reader.read()] == ["重复"]
    insert("group-1", ["无依据"], success=None)
    assert reader.read() == []
    with sqlite3.connect(path) as db:
        db.execute("UPDATE tick_log SET send_success=1, replies_sent_json=?, send_results_json=? WHERE id=1",
                   (json.dumps(["重复", "重复"]),
                    json.dumps([dict(text="重复", status="sent", submitted_at=10, confirmed_at=12)] * 2)))
        db.execute("UPDATE tick_log SET send_results_json=? WHERE id=2",
                   (json.dumps([dict(text="无依据", status="unconfirmed")]),))
    assert [item["text"] for item in reader.read()] == ["重复"]
    assert reader.read() == []


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / 'missing.db'
    with pytest.raises(sqlite3.OperationalError):
        load_sent_replies(path)
    assert not path.exists()


def test_explicit_no_reply_rows_do_not_accumulate_or_load_inputs(ledger, archive, monkeypatch):
    path, insert = ledger
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE tick_log ADD COLUMN should_reply INTEGER")
        db.execute("ALTER TABLE tick_log ADD COLUMN send_results_json TEXT")
    unused = "unused" + "x" * 65536
    for i in range(32):
        insert(unused, [], success=None if i % 2 else 0)
    insert("group-1", ["kept"])
    with sqlite3.connect(path) as db:
        db.execute("UPDATE tick_log SET should_reply=0 WHERE id<=32 AND send_success IS NULL")
    original_connect = sqlite3.connect
    loaded = []

    class TrackingConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            rows = super().execute(sql, parameters)
            if "session_input_messages_json" not in sql:
                return rows

            def track():
                for row in rows:
                    loaded.append(row[2] if sql.startswith("SELECT id,") else row[0])
                    yield row

            return track()

    monkeypatch.setattr(sent_ledger.sqlite3, "connect",
                        lambda *a, **kw: original_connect(*a, factory=TrackingConnection, **kw))
    reader = SentReplyLedger(path, history_sources=archive([]))
    assert [item["text"] for item in reader.read()] == ["kept"]
    assert reader._pending == {}
    assert all(raw is None or "unused" not in raw for raw in loaded)
    loaded.clear()
    assert reader.read() == []
    assert len(loaded) == 1
    assert reader.cursor == 33


@pytest.mark.parametrize("modern", [False, "should_reply_only", True])
def test_empty_pending_rows_survive_cursor_and_later_update(ledger, modern):
    path, insert = ledger
    if modern:
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE tick_log ADD COLUMN should_reply INTEGER")
            if modern is True:
                db.execute("ALTER TABLE tick_log ADD COLUMN send_results_json TEXT")
    insert("group-1", [], success=None)
    insert("group-1", ["same"])
    reader = SentReplyLedger(path)
    assert [item["text"] for item in reader.read()] == ["same"]
    assert 1 in reader._pending
    with sqlite3.connect(path) as db:
        db.execute("UPDATE tick_log SET replies_sent_json=?,send_success=0 WHERE id=1",
                   (json.dumps(["same"]),))
    assert [item["text"] for item in reader.read()] == ["same"]
    assert reader.read() == []


def test_no_reply_frontier_is_still_overlapped(ledger):
    path, insert = ledger
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE tick_log ADD COLUMN should_reply INTEGER")
        db.execute("ALTER TABLE tick_log ADD COLUMN send_results_json TEXT")
    insert("group-1", [], success=None)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE tick_log SET should_reply=0")
    reader = SentReplyLedger(path)
    assert reader.read() == []
    assert reader.cursor == 1
    assert reader._pending == {}
    with sqlite3.connect(path) as db:
        db.execute("UPDATE tick_log SET replies_sent_json=?,send_success=1",
                   (json.dumps(["boundary"]),))
    assert [item["text"] for item in reader.read()] == ["boundary"]
    assert reader.read() == []


@pytest.mark.parametrize("state", ["legacy", "planned", "results", "partial"])
def test_history_wanted_preserves_mutable_rows_and_conflicts(ledger, archive, state):
    path, insert = ledger
    message = dict(create_time=1783310300, text="same", sender="Alice", sender_type="other")
    insert([message], ["bot"] if state == "partial" else [], success=None)
    if state != "legacy":
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE tick_log ADD COLUMN should_reply INTEGER")
            db.execute("ALTER TABLE tick_log ADD COLUMN send_results_json TEXT")
            db.execute("UPDATE tick_log SET should_reply=?", (1 if state == "planned" else 0,))
            if state in ("results", "partial"):
                db.execute("UPDATE tick_log SET send_results_json=?", (json.dumps([
                    dict(text="bot", status="sent", submitted_at=10, confirmed_at=12)]),))
    sources = archive([dict(source_chat_id=identity, timestamp=1783310300, text="same",
                            sender="Alice", is_self=False, time_basis="recorded")
                       for identity in ("group-1", "group-2")])
    reader = SentReplyLedger(path, history_sources=sources)
    assert reader.history[sent_ledger._observation(message)] == {"group-1", "group-2"}
    assert reader.read() == []
    if state != "partial":
        with sqlite3.connect(path) as db:
            db.execute("UPDATE tick_log SET replies_sent_json=?,send_success=1",
                       (json.dumps(["bot"]),))
        assert reader.read() == []


@pytest.fixture
def history(tmp_path):
    path = tmp_path / 'history.db'
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE chatrooms (id INTEGER PRIMARY KEY, chatroom_id TEXT)')
        connection.execute('CREATE TABLE messages (chatroom_id INTEGER, observed_at REAL, create_time REAL, '
                           'content TEXT, sender_display_name TEXT, is_self INTEGER)')

    def insert(identity, observation):
        with sqlite3.connect(path) as connection:
            room = connection.execute('INSERT INTO chatrooms (chatroom_id) VALUES (?)', (identity,)).lastrowid
            connection.execute('INSERT INTO messages VALUES (?,?,?,?,?,?)', (room, observation.get('observed_at'),
                observation.get('create_time'),
                observation['text'], observation['sender'], observation['sender_type'] == 'self'))
        return path

    return path, insert


@pytest.mark.parametrize('time_field', ['observed_at', 'create_time'])
def test_missing_identity_recovers_only_exact_observation_and_explicit_mapping(ledger, history, time_field):
    path, insert = ledger
    history_path, observe = history
    message = dict(text='same text', sender='Alice', sender_type='other', **{time_field: 1783310300.25})
    observe('_chats_same_name_a', message)
    insert([message], ['known bot'])
    before = path.read_bytes(), history_path.read_bytes()
    assert load_sent_replies(path, history_database=history_path) == []
    sends = load_sent_replies(path, {'_chats_same_name_a': 'group-1'}, history_database=history_path)
    assert sends == [dict(source_chat_id='group-1', timestamp=1783310400, text='known bot')]
    assert (path.read_bytes(), history_path.read_bytes()) == before


@pytest.mark.parametrize('change', [dict(observed_at=1783310300.26), dict(text='different'),
    dict(sender='Bob'), dict(sender_type='self'), dict(is_self=True), dict(observed_at=None)])
def test_incomplete_or_mismatched_observation_does_not_infer_identity(ledger, history, change):
    path, insert = ledger
    history_path, observe = history
    message = dict(observed_at=1783310300.25, text='same text', sender='Alice', sender_type='other')
    observe('group-1', message)
    insert([{**message, **change}], ['unknown source'])
    assert load_sent_replies(path, history_database=history_path) == []


@pytest.mark.parametrize('time_field', ['observed_at', 'create_time'])
@pytest.mark.parametrize('conflict', ['history', 'explicit', 'inputs'])
def test_conflicting_chat_sources_are_not_guessed(ledger, history, conflict, time_field):
    path, insert = ledger
    history_path, observe = history
    message = dict(text='same text', sender='Alice', sender_type='other', **{time_field: 1783310300.25})
    observe('group-1', message)
    inputs = [message]
    if conflict == 'history':
        observe('group-2', message)
    elif conflict == 'explicit':
        inputs = [{**message, 'chatroom_id': 'group-2'}]
    else:
        other = {**message, 'text': 'different'}
        observe('group-2', other)
        inputs.append(other)
    insert(inputs, ['ambiguous'])
    assert load_sent_replies(path, history_database=history_path) == []


def test_missing_history_database_is_not_created(ledger, tmp_path):
    history_path = tmp_path / 'absent-history.db'
    with pytest.raises(sqlite3.OperationalError):
        load_sent_replies(ledger[0], history_database=history_path)
    assert not history_path.exists()


@pytest.mark.parametrize('change', [dict(create_time=1783310301), dict(text='different'),
    dict(sender='Bob'), dict(sender_type='self'), dict(is_self=True), dict(create_time=None),
    dict(observed_at=1783310300), dict(observed_at=False)])
def test_legacy_identity_requires_exact_fields_and_time_basis(ledger, history, change):
    path, insert = ledger
    history_path, observe = history
    message = dict(create_time=1783310300, text='same text', sender='Alice', sender_type='other')
    observe('group-1', message)
    insert([{**message, **change}], ['unknown source'])
    assert load_sent_replies(path, history_database=history_path) == []


def test_recorded_time_does_not_replace_available_observation_time(ledger, history):
    path, insert = ledger
    history_path, observe = history
    message = dict(create_time=1783310300, observed_at=1783310300.25,
                   text='same text', sender='Alice', sender_type='other')
    observe('group-1', message)
    insert([{**message, 'observed_at': None}], ['unknown source'])
    assert load_sent_replies(path, history_database=history_path) == []


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / 'messages.jsonl'

    def write(rows):
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        return SimpleNamespace(files=[path], check=lambda: None)

    return write


@pytest.mark.parametrize('basis,field', [('recorded', 'create_time'), ('first_observed', 'observed_at')])
def test_full_history_recovers_sends_missing_from_recent_database(ledger, history, archive, basis, field):
    path, insert = ledger
    message = dict(text='old message', sender='Alice', sender_type='other', **{field: 1783310300})
    insert([message], ['old bot reply'], success=0)
    insert('group-1', ['later'], created='2026-07-06 12:01:00')
    sources = archive([dict(source_chat_id='group-1', timestamp=1783310300, text='old message',
                            sender='Alice', is_self=False, time_basis=basis)])
    reader = SentReplyLedger(path, history_database=history[0], history_sources=sources)
    assert [item['text'] for item in reader.read()] == ['old bot reply', 'later']
    assert reader.read() == []


@pytest.mark.parametrize('change', [dict(timestamp=1783310301), dict(text='different'),
    dict(sender='Bob'), dict(is_self=True), dict(is_self=0), dict(source_chat_id=None),
    dict(time_basis='first_observed'), dict(time_basis='unknown')])
def test_full_history_does_not_relax_exact_identity_matching(ledger, archive, change):
    path, insert = ledger
    insert([dict(create_time=1783310300, text='old message', sender='Alice', sender_type='other')], ['bot'])
    sources = archive([{**dict(source_chat_id='group-1', timestamp=1783310300, text='old message',
                               sender='Alice', is_self=False, time_basis='recorded'), **change}])
    assert SentReplyLedger(path, history_sources=sources).read() == []


def test_full_history_conflicts_with_recent_identity_are_not_guessed(ledger, history, archive):
    path, insert = ledger
    message = dict(create_time=1783310300, text='same', sender='Alice', sender_type='other')
    history[1]('group-2', message)
    insert([message], ['bot'])
    sources = archive([dict(source_chat_id='group-1', timestamp=1783310300, text='same',
                            sender='Alice', is_self=False, time_basis='recorded')])
    assert SentReplyLedger(path, history_database=history[0], history_sources=sources).read() == []
