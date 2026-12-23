"""Bounded, read-only recall of messages already known at the reply cutoff."""

import math
from pathlib import Path
import sqlite3


def valid_arguments(arguments):
    return (isinstance(arguments, dict) and set(arguments) == {'query', 'top_k'}
            and isinstance(arguments['query'], str) and 0 < len(arguments['query'].strip()) <= 160
            and len(arguments['query'].split()) <= 6
            and type(arguments['top_k']) is int and 1 <= arguments['top_k'] <= 5)


_VISIBLE = ("m.create_time BETWEEN ? AND ? AND "
            "max(coalesce(m.observed_at,m.create_time),coalesce(m.created_at,m.create_time)) <= ? "
            "AND coalesce(m.is_revoked,0)=0 AND m.message_type='text' AND length(m.content)>0")
_COLUMNS = ('m.id,m.chatroom_id,c.chatroom_id AS source_chat_id,c.display_name AS chat_name,c.chat_type,'
            'm.wxid,m.sender_display_name,m.is_self,m.content,m.create_time,m.observed_at,m.created_at')


class ChatHistorySearch:
    def __init__(self, database, *, history_days, sent_reply_index=None, source_chat_ids=None):
        self.database = Path(database).resolve().as_uri() + '?mode=ro'
        self.history_days = history_days
        self.sent_reply_index = sent_reply_index
        self.source_chat_ids = source_chat_ids or {}

    def search(self, query, *, cutoff, top_k=3):
        if (not valid_arguments(dict(query=query, top_k=top_k)) or type(cutoff) not in (int, float)
                or not math.isfinite(cutoff) or cutoff <= 0):
            return dict(error='invalid_history_query', matches=[])
        terms = list(dict.fromkeys(query.lower().split()))
        lower = cutoff - self.history_days * 86400
        connection = None
        try:
            connection = sqlite3.connect(self.database, uri=True, timeout=2)
            connection.row_factory = sqlite3.Row
            connection.execute('BEGIN')
            haystack = "lower(coalesce(m.content,'') || char(10) || coalesce(m.sender_display_name,'') || char(10) || c.display_name)"
            conditions = ' AND '.join(f'instr({haystack},?)>0' for _ in terms)
            score = ' + '.join("(4*(instr(lower(c.display_name),?)>0) + "
                               "3*(instr(lower(coalesce(m.sender_display_name,'')),?)>0) + "
                               "2*(instr(lower(m.content),?)>0))" for _ in terms)
            # Only fixed SQL fragments and placeholder counts vary. All search values are bound.
            rows = connection.execute(f'SELECT {_COLUMNS},({score}) AS score FROM messages m '  # nosec B608
                f'JOIN chatrooms c ON m.chatroom_id=c.id WHERE {_VISIBLE} AND {conditions} '
                'ORDER BY score DESC,m.create_time DESC,m.id DESC LIMIT ?',
                [*[term for term in terms for _ in range(3)], lower, cutoff, cutoff, *terms, top_k * 5]).fetchall()
            fallback = {}
            if not rows and len(terms) > 1:
                name_match = "(instr(lower(c.display_name),?)>0 OR instr(lower(coalesce(m.sender_display_name,'')),?)>0)"
                anchors = [term for term in terms if connection.execute(
                    f'SELECT 1 FROM messages m JOIN chatrooms c ON m.chatroom_id=c.id '  # nosec B608
                    f'WHERE {_VISIBLE} AND {name_match} LIMIT 1',
                    (lower, cutoff, cutoff, term, term)).fetchone()]
                if len(anchors) == 1:
                    anchor = anchors[0]
                    rows = connection.execute(f'SELECT {_COLUMNS},({score}) AS score FROM messages m '  # nosec B608
                        f'JOIN chatrooms c ON m.chatroom_id=c.id WHERE {_VISIBLE} AND {name_match} '
                        'ORDER BY score DESC,m.create_time DESC,m.id DESC LIMIT ?',
                        [*[term for term in terms for _ in range(3)], lower, cutoff, cutoff,
                         anchor, anchor, top_k * 5]).fetchall()
                    fallback = dict(fallback=dict(query=anchor, scope='chat_or_sender_name',
                        dropped_terms=[term for term in terms if term != anchor], reason='no_all_terms_match'))
            matches, included, by_chat = [], set(), {}
            for row in rows:
                if row['id'] in included:
                    continue
                before = connection.execute(f'SELECT {_COLUMNS} FROM messages m JOIN chatrooms c '  # nosec B608
                    f'ON m.chatroom_id=c.id WHERE {_VISIBLE} AND m.chatroom_id=? '
                    'AND (m.create_time,m.id)<(?,?) ORDER BY m.create_time DESC,m.id DESC LIMIT 1',
                    (max(lower, row['create_time'] - 600), cutoff, cutoff,
                     row['chatroom_id'], row['create_time'], row['id'])).fetchall()
                after = connection.execute(f'SELECT {_COLUMNS} FROM messages m JOIN chatrooms c '  # nosec B608
                    f'ON m.chatroom_id=c.id WHERE {_VISIBLE} AND m.chatroom_id=? '
                    'AND (m.create_time,m.id)>(?,?) ORDER BY m.create_time,m.id LIMIT 1',
                    (lower, min(cutoff, row['create_time'] + 600), cutoff,
                     row['chatroom_id'], row['create_time'], row['id'])).fetchall()
                messages = [*before, row, *after]
                included.update(item['id'] for item in messages)
                cache = by_chat.setdefault(row['source_chat_id'], {})
                matches.append(dict(source_chat_id=row['source_chat_id'], chat_name=row['chat_name'],
                    chat_type=row['chat_type'], matched_message_id=row['id'], messages=[cache.setdefault(item['id'], dict(
                        message_id=item['id'], sender_id=item['wxid'], sender=item['sender_display_name'],
                        is_self=bool(item['is_self']), text=item['content'],
                        truncated=len(item['content']) > 600, timestamp=item['create_time'],
                        known_at=max(item['observed_at'] or item['create_time'],
                                     item['created_at'] or item['create_time']))) for item in messages]))
                if len(matches) == top_k:
                    break
            for source, messages in by_chat.items():
                if self.sent_reply_index is not None:
                    self.sent_reply_index.annotate(self.source_chat_ids.get(source, source),
                        sorted(messages.values(), key=lambda message: (message['timestamp'], message['message_id'])))
                for message in messages.values():
                    message['text'] = message['text'][:600]
            return dict(cutoff=cutoff, history_days=self.history_days, matches=matches, **fallback)
        except sqlite3.Error as exc:
            return dict(error=type(exc).__name__, matches=[])
        finally:
            if connection is not None:
                connection.close()
