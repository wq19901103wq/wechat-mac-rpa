"""Offline reply supervision and shared-prefix checks for MLX."""

import re
import unicodedata

import numpy as np


def clean_text(text):
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"(?i)(?:https?://|www\.)\S+", "[链接]", text)
    return " ".join(text.split())


def reply_body(message):
    event = message.get("event") or {}
    if message.get("is_self") is not True or not event.get("reply_eligible"):
        return None
    text = message["text"].strip()
    if event.get("kind") == "quote":
        quote = event.get("quote") or {}
        sender, content = quote.get("quotedSender"), quote.get("quotedContent")
        suffix = f"[引用 {sender}：{content}]"
        if not sender or not content or not text.endswith(suffix):
            return None
        text = text[:-len(suffix)].strip()
    elif event.get("kind") != "text":
        return None
    if not text or re.search(r"\[引用|「引用|<\||https?://|www\.", text, re.I):
        return None
    if re.fullmatch(r"\[(?:表情包|图片|视频|文件|语音|链接|动画表情|红包|转账)\]", text):
        return None
    return clean_text(text)


def outside_window(context, replies, policy):
    before = [m["timestamp"] for m in context]
    after = [m["timestamp"] for m in replies]
    if not before or not after or context[-1]["is_self"]:
        return True
    if not 0 < after[0] - before[-1] <= policy["response_gap_seconds"]:
        return True
    return any(
        not 0 <= b - a <= policy[limit]
        for times, limit in ((before, "context_gap_seconds"), (after, "reply_gap_seconds"))
        for a, b in zip(times, times[1:])
    )


def answer_weights(answer, offsets):
    """Ignore the unobserved analysis body. Retain the envelope, reply array and EOS."""
    start = len('{"analysis":"')
    end = answer.index('","replies":')
    array = end + len('","replies":')
    if not answer.startswith('{"analysis":"') or end <= start or answer[array] != "[":
        raise ValueError("Unexpected assistant envelope")
    body = np.array([left < end and right > start for left, right in offsets])
    reply = np.array([right > array for _, right in offsets]) & ~body
    envelope = ~reply & ~body
    if not body.any() or not reply.any() or not envelope.any():
        raise ValueError("Missing supervision region")
    return (0.8 * reply / reply.sum() + 0.2 * envelope / envelope.sum()).astype(np.float32)


def shared_prefix(ids, bounds, indices, targets):
    """Only cache input tokens shared byte-for-byte across every sequence in one mode."""
    if not len(indices):
        raise ValueError("Empty mode")
    n = int(np.min(bounds[indices + 1] - bounds[indices] - targets[indices] - 1))
    if n <= 0:
        raise ValueError("Missing prediction context")
    first = bounds[indices[0]]
    prefix = ids[first:first + n]
    for i in indices[1:]:
        mismatches = np.flatnonzero(ids[bounds[i]:bounds[i] + len(prefix)] != prefix)
        if mismatches.size:
            prefix = prefix[:mismatches[0]]
        if not len(prefix):
            break
    return prefix.copy()
