"""Supply local group notes alongside the bound Wiki for observed chats."""

import hashlib
import json
import math
import unicodedata
from pathlib import Path


def _key(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


class GroupWiki:
    def __init__(self, library, path):
        self.library = library
        self.room_id = None
        raw = (Path(__file__).resolve().parents[2] / path).read_bytes()
        self.rooms = json.loads(raw)
        for room in self.rooms.values():
            if (not room["name"] or not math.isfinite(room["known_at"]) or room["known_at"] <= 0
                    or not room["records"]):
                raise ValueError("群 Wiki 缺少会话、补入时间或记录")
            for row in room["records"]:
                if (not row["text"] or not row["source"] or not isinstance(row["terms"], list)
                        or not row["terms"] or not all(_key(t) for t in row["terms"])):
                    raise ValueError("群 Wiki 缺少查询词、内容或来源")
        self.binding = dict(sha256=hashlib.sha256(raw).hexdigest(),
                            records=sum(len(r["records"]) for r in self.rooms.values()))

    def __getattr__(self, name):
        return getattr(self.library, name)

    def search(self, case, query, top_k=3, *, project_result=None, **options):
        result = self.library.search(case, query, top_k, project_result=project_result, **options)
        room = self.rooms.get(self.room_id)
        if (not room or case.get("input_kind") != "observed" or case.get("chat_type") != "group"
                or case.get("chat_name") != room["name"] or case["input_cutoff"]["timestamp"] < room["known_at"]):
            return result
        q = _key(query)
        hits = []
        for row in room["records"]:
            terms = [_key(t) for t in row["terms"]]
            score = max((len(t) for t in terms if t == q or (len(t) > 1 and t in q)), default=0)
            if score:
                card = dict(origin="旧群 Wiki", text=row["text"], source=row["source"])
                item = dict(card=card, sources=[dict(kind="group_wiki", source=row["source"])])
                hits.append((score, item))
        if not hits:
            return result
        hits.sort(key=lambda pair: -pair[0])
        local = [project_result(item) if project_result else item for _, item in hits]
        selected = []
        remaining = 16000  # WikiLibrary.search budgets the compact projected cards.
        for item in local + result["results"]:
            size = len(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            if size <= remaining:
                selected.append(item)
                remaining -= size
                if len(selected) == top_k:
                    break
        matched = len(hits) + result["matched_facts"]
        return dict(result, results=selected, matched_facts=matched, omitted=matched - len(selected))
