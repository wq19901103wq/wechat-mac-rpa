"""Search former RPA Wiki pages alongside the bound DH library."""

import hashlib
import json
import math
import unicodedata
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


def _key(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def _content(line):
    text = line.strip()
    return text and not text.startswith("#") and not text.endswith("：") and text != "（暂无）"


class LegacyWiki:
    def __init__(self, library, *, directory, known_at, room_notes=None):
        self.library = library
        self.room_id = None
        if not math.isfinite(known_at) or known_at <= 0:
            raise ValueError("旧 Wiki 缺少补入时间")
        self.known_at = known_at
        digest = hashlib.sha256(str(known_at).encode())
        self.rooms = {}
        if room_notes:
            raw = (_ROOT / room_notes).read_bytes()
            digest.update(raw)
            self.rooms = json.loads(raw)
        for room in self.rooms.values():
            if (not room["name"] or not math.isfinite(room["known_at"]) or room["known_at"] <= 0
                    or not room["records"]):
                raise ValueError("群 Wiki 缺少会话、补入时间或记录")
            for row in room["records"]:
                if (not row["text"] or not row["source"] or not isinstance(row["terms"], list)
                        or not row["terms"] or not all(_key(t) for t in row["terms"])):
                    raise ValueError("群 Wiki 缺少查询词、内容或来源")
        root = _ROOT / directory
        self.documents = []
        counts = {}
        empty = 0
        for kind in ("groups", "users", "topics"):
            files = sorted((root / kind).glob("*.md"))
            counts[kind] = len(files)
            for path in files:
                source = path.relative_to(root).as_posix()
                raw = path.read_bytes()
                digest.update(source.encode() + b"\0" + hashlib.sha256(raw).digest())
                lines = raw.decode().splitlines()
                if not any(map(_content, lines)):
                    empty += 1
                    continue
                title = next((s[2:].strip() for s in lines if s.startswith("# ")), path.stem)
                body = "\n".join(_key(s) for s in lines)
                self.documents.append((kind, title, _key(title), source, lines, body))
        if not self.documents:
            raise ValueError("旧 Wiki 目录下没有正式页面")
        self.binding = dict(sha256=digest.hexdigest(), pages=counts, empty=empty,
                            room_notes=sum(len(r["records"]) for r in self.rooms.values()))
        profiles = sum(len(r.get("peers", {})) for r in self.rooms.values())
        if profiles:
            self.binding["peer_profiles"] = profiles

    def __getattr__(self, name):
        return getattr(self.library, name)

    def _room(self, case):
        room = self.rooms.get(self.room_id)
        if (not room or case["chat_type"] != room.get("chat_type", "group") or case["chat_name"] != room["name"]
                or case["input_cutoff"]["timestamp"] < room["known_at"]):
            return None
        return room

    def peer_context(self, case, sender, *, scene=False):
        room = self._room(case)
        if not room or case.get("input_kind") != "observed" or case["input_cutoff"]["timestamp"] < self.known_at:
            return dict(status="outside_scope")
        peers = room.get("peers", {})
        source = case.get("source_chat_id", "")
        linked = room.get("source_chat_id")
        if linked and source and not source.startswith("observed-") and source != linked:
            return dict(status="outside_scope")
        if case["chat_type"] == "private":
            account = linked or source
            if account not in peers:
                return dict(status="unknown_speaker")
        else:
            matches = [key for key, row in peers.items() if sender in row["names"]]
            if len(matches) != 1:
                return dict(status="ambiguous" if matches else "unknown_speaker")
            account = matches[0]
        if scene:
            if "profile" not in peers[account]:
                return dict(status="missing_profile", account=account, errors=["人物索引缺少按场景取用的资料"])
            return dict(status="hit", account=account, profile=peers[account]["profile"])
        cards = peers[account]["cards"]
        return dict(status="hit" if cards else "empty", account=account, cards=cards)

    def _notes(self, case, query):
        room = self._room(case)
        if not room:
            return []
        phrase = _key(query)
        names = set(query.split()) | {query.strip()}
        hits = []
        for row in room["records"]:
            if row.get("match") == "name":
                score = max((len(t) for t in row["terms"] if t in names), default=0)
            else:
                terms = [_key(t) for t in row["terms"]]
                score = max((len(t) for t in terms if t == phrase or (len(t) > 1 and t in phrase)), default=0)
            if score:
                hits.append((score, dict(origin=row.get("origin", "旧群 Wiki"), text=row["text"], source=row["source"])))
        return [card for _, card in sorted(hits, key=lambda hit: -hit[0])]

    def _pages(self, case, query):
        current = "groups" if case["chat_type"] == "group" else "users"
        phrase = _key(query)
        terms = [_key(t) for t in query.split()]
        scoped = []
        other = []
        for kind, title, name, source, lines, body in self.documents:
            named = name in terms or (len(name) > 1 and phrase.startswith(name))
            if not named and not all(t in body for t in terms):
                continue
            keys = terms
            if named:
                keys = [t for t in terms if t != name] if name in terms else [phrase[len(name):]]
            local = kind == current and title == case["chat_name"]
            if len(phrase) == 1 and not (local or named):
                continue
            best = None
            for index, line in enumerate(lines):
                if not _content(line):
                    continue
                normalized = _key(line)
                matched = all(t in normalized for t in keys)
                if not matched and not (named and "别名" in line):
                    continue
                score = (matched, "纠正" in line or "用户明确" in line, "别名" in line, -index)
                if best is None or score > best[0]:
                    best = (score, index)
            if best is None:
                continue
            (matched, corrected, _, _), index = best
            start = index
            if kind == "topics":
                while start > 0 and not lines[start].startswith("- ["):
                    start -= 1
            text = "\n".join(lines[start:index + 1])
            card = dict(origin="旧 Wiki", title=title, source=f"{source}:{start + 1}", text=text)
            target = scoped if local or named else other
            target.append(((local, matched, named, corrected, kind == "topics"), card))
        return [card for _, card in sorted(scoped or other, key=lambda hit: hit[0], reverse=True)]

    def search(self, case, query, top_k=3, *, project_result=None, **options):
        result = self.library.search(case, query, top_k, project_result=project_result, **options)
        if (not self.room_id or case.get("input_kind") != "observed"
                or case["input_cutoff"]["timestamp"] < self.known_at):
            return result
        hits = self._notes(case, query) or self._pages(case, query)
        if not hits:
            return result
        local = []
        for card in hits:
            item = dict(card=card, sources=[dict(kind="legacy_wiki", source=card["source"])])
            local.append(project_result(item) if project_result else item)
        selected = []
        remaining = 16000  # WikiLibrary.search budgets the compact projected cards.
        split = max(1, top_k - 1)
        for item in local[:split] + result["results"] + local[split:]:
            size = len(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            if size <= remaining:
                selected.append(item)
                remaining -= size
                if len(selected) == top_k:
                    break
        matched = len(hits) + result["matched_facts"]
        return dict(result, results=selected, matched_facts=matched, omitted=matched - len(selected))
