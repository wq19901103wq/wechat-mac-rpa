"""Per-worker SQLite search copy. The collector and the frozen export stay read-only."""

from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory


class SnapshotHistory:
    def __init__(self, snapshot, live, source_id):
        live = Path(live).resolve()
        self._temp = TemporaryDirectory(prefix=".history-", dir=live.parent)
        self.path = Path(self._temp.name) / "history.sqlite"
        shutil.copyfile(snapshot, self.path)
        self._db = sqlite3.connect(self.path, uri=True)
        self._db.execute("ATTACH DATABASE ? AS live", (live.as_uri() + "?mode=ro",))
        self._base = self._db.execute("SELECT coalesce(max(id),0) FROM main.messages").fetchone()[0]
        self._source_id = source_id
        self._version = None
        self.refresh()

    def refresh(self):
        db = self._db
        version = db.execute("PRAGMA live.data_version").fetchone()[0]
        if version == self._version:
            return
        with db:
            db.execute("""
                DELETE FROM main.messages AS old WHERE old.id>? AND NOT EXISTS (
                    SELECT 1 FROM live.messages m JOIN live.chatrooms s ON s.id=m.chatroom_id
                    WHERE m.id=old.id-? AND m.message_type='text'
                )
            """, (self._base, self._base))
            db.execute("""
                INSERT OR IGNORE INTO main.chatrooms(chatroom_id,display_name,chat_type)
                SELECT chatroom_id,display_name,chat_type FROM live.chatrooms
                WHERE id IN (SELECT chatroom_id FROM live.messages WHERE id>?)
            """, (self._source_id,))
            db.execute("""
                INSERT OR REPLACE INTO main.messages(id,chatroom_id,wxid,sender_display_name,content,create_time,
                                          is_self,observed_at,created_at,is_revoked,message_type)
                SELECT ?+m.id,d.id,m.wxid,m.sender_display_name,m.content,m.create_time,
                       m.is_self,m.observed_at,m.created_at,m.is_revoked,m.message_type
                FROM live.messages m JOIN live.chatrooms s ON s.id=m.chatroom_id
                JOIN main.chatrooms d ON d.chatroom_id=s.chatroom_id
                LEFT JOIN main.messages old ON old.id=?+m.id
                WHERE m.id>? AND m.message_type='text' AND
                    (old.chatroom_id,old.wxid,old.sender_display_name,old.content,old.create_time,
                     old.is_self,old.observed_at,old.created_at,old.is_revoked,old.message_type)
                    IS NOT (d.id,m.wxid,m.sender_display_name,m.content,m.create_time,
                            m.is_self,m.observed_at,m.created_at,m.is_revoked,m.message_type)
            """, (self._base, self._base, self._source_id))
        self._version = version

    def close(self):
        self._db.close()
        self._temp.cleanup()
