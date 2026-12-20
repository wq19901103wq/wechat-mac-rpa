"""Offline retrieval of earlier group messages. No generation or sending."""

import math
import re
from collections import Counter


def words(text, sizes=(2, 3)):
    return {
        run[i:i + n]
        for run in re.findall(r"[a-z0-9\u3400-\u9fff]+", text.split("[引用 ", 1)[0].casefold())
        for n in sizes for i in range(len(run) - n + 1)
    }


def candidates(rows, *, group, start, cutoff, context, excluded, days=7):
    """The caller must independently verify provenance, including the speaker ID."""
    if not group or not context or not 0 < start <= cutoff or not 1 <= days <= 30:
        return []
    present = {"".join(text.split()) for text in context}
    batch = {}
    for row in rows:
        if row["group"] != group or not row["id"] or row["id"] in excluded:
            continue
        if row["id"] in batch and batch[row["id"]] != row:
            raise ValueError("conflicting evidence for one message")
        batch[row["id"]] = row
    result = []
    for row in batch.values():
        if row["source"] not in ("verified_self", "other"):
            continue
        if row["is_self"] is not (row["source"] == "verified_self"):
            continue
        if row["is_self"] and (not row.get("verified_author") or row["verified_author"].startswith("_")):
            continue
        if not cutoff - days * 86400 <= row["ts"] < start:
            continue
        if not row["ts"] <= row["known_at"] <= cutoff:
            continue
        if row.get("withdrawn_at") is not None and row["withdrawn_at"] <= cutoff:
            continue
        text = "".join(row["text"].split())
        if text and text not in present:
            result.append(row)
    return result


def target_text(context, target_indices):
    """Never infer the intended addressee from the last observed message."""
    if not target_indices or any(type(i) is not int or not 0 <= i < len(context) for i in target_indices):
        return ""
    message = context[max(target_indices)]
    return message["text"] if message["is_self"] is False else ""


def _strong_match(query, text):
    def body(value):
        value = re.sub(r"「引用：[^」]*」", "", value)
        return re.split(r"\[引用 |\[图片\]|\[链接卡片\]", value)[0].casefold()

    left, right = body(query), body(text)
    common = words(left, (3, 4)) & words(right, (3, 4))
    triples = []
    for term in common:
        if not re.search(r"[\u3400-\u9fff]", term) or len(set(term)) < 3:
            continue
        if len(term) == 4:
            return True
        triples.append(term)
    return any(abs(left.index(a) - left.index(b)) >= 3 and abs(right.index(a) - right.index(b)) >= 3
               for a in triples for b in triples)


def rank(rows, query, *, cutoff, speaker=None, mode="combined", strict=False):
    """Compare orderings on the same admitted pool, returning up to three IDs."""
    if mode not in ("recent", "speaker", "topic", "decay", "combined"):
        raise ValueError("unknown ordering")
    if len({row["group"] for row in rows}) > 1:
        raise ValueError("mixed groups")
    terms = words(query)
    overlap = [words(row["text"]) & terms for row in rows]
    counts = Counter(term for hits in overlap for term in hits)
    weight = {t: math.log1p(len(rows) / count) for t, count in counts.items()}
    ranked = []
    for row, hits in zip(rows, overlap):
        same = bool(speaker and not speaker.startswith("_") and speaker == row["verified_author"])
        if mode in ("recent", "speaker"):
            score = int(mode == "speaker" and same)
        else:
            if not hits or (strict and not _strong_match(query, row["text"])):
                continue
            score = math.fsum(weight[t] for t in hits)
            if mode in ("decay", "combined"):
                score *= 0.5 ** ((cutoff - row["ts"]) / 86400)
            if mode == "combined" and same:
                score *= 1.5
        ranked.append((-score, -row["ts"], row["id"]))
    return [item[2] for item in sorted(ranked)[:3]]
