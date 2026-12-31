import sqlite3


def test_snapshot_uses_only_new_captures_and_tracks_revocations(tmp_path):
    from src.reply.snapshot_history import SnapshotHistory

    snapshot, live = tmp_path / "export.sqlite", tmp_path / "live.sqlite"
    for path in (snapshot, live):
        with sqlite3.connect(path) as db:
            db.executescript("""
                CREATE TABLE chatrooms(id INTEGER PRIMARY KEY, chatroom_id TEXT UNIQUE, display_name, chat_type);
                CREATE TABLE messages(id INTEGER PRIMARY KEY, chatroom_id, wxid, sender_display_name, content,
                  create_time, is_self, observed_at, created_at, is_revoked, message_type, category, server_id);
                INSERT INTO chatrooms VALUES(1,'group-id','Example','group');
                INSERT INTO messages(id,chatroom_id,content,message_type) VALUES(1,1,'prior','text');
            """)
    with sqlite3.connect(live) as db:
        db.executescript("""
            INSERT INTO chatrooms VALUES(2,'local-id','Example','group');
            INSERT INTO messages(id,chatroom_id,content,message_type) VALUES(2,1,'excluded send','text');
            INSERT INTO messages(id,chatroom_id,content,message_type) VALUES(3,2,'after export','text');
        """)
    history = SnapshotHistory(snapshot, live, 2)
    try:
        def rows():
            with sqlite3.connect(history.path) as db:
                return db.execute("SELECT chatroom_id,content FROM messages WHERE NOT coalesce(is_revoked,0) "
                                  "ORDER BY id").fetchall()

        history.refresh()
        assert rows() == [(1, "prior"), (2, "after export")]
        with sqlite3.connect(live) as db:
            db.execute("UPDATE messages SET is_revoked=1 WHERE id=3")
            db.execute("INSERT INTO messages(id,chatroom_id,content,message_type) VALUES(4,1,'new','text')")
        history.refresh()
        history.refresh()
        assert rows() == [(1, "prior"), (1, "new")]
        before = history._db.total_changes
        with sqlite3.connect(live) as db:
            db.execute("INSERT INTO messages(id,chatroom_id,content,message_type) VALUES(5,1,'append','text')")
        history.refresh()
        assert history._db.total_changes - before == 1
        with sqlite3.connect(live) as db:
            db.execute("DELETE FROM messages WHERE id=3")
            db.execute("UPDATE messages SET content='corrected', observed_at=42 WHERE id=4")
            db.execute("UPDATE messages SET message_type='file' WHERE id=5")
        history.refresh()
        assert rows() == [(1, "prior"), (1, "corrected")]
        assert history._db.execute("SELECT observed_at FROM main.messages ORDER BY id").fetchall() == [(None,), (42,)]
        with sqlite3.connect(snapshot) as db:
            assert db.execute("SELECT count(*) FROM messages").fetchone() == (1,)
    finally:
        history.close()
