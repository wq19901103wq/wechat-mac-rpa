"""Offline C0 scenario pilot. No changes to the running bot or its persona."""
import re


def incoming_turn(context, self_names=()):
    """Infer the pending suffix in a bounded historical window without read flags."""
    start = max((i + 1 for i, msg in enumerate(context) if msg["is_self"]), default=0)
    if start == len(context):
        raise ValueError("history has no incoming turn")
    names = set(self_names) | {msg["sender"] for msg in context if msg["is_self"]}
    mentioned = set()
    for i, msg in enumerate(context[start:], start):
        text = msg["text"].split("[引用", 1)[0]
        if any(name and re.search(r"@" + re.escape(name) + r"(?=$|[\s，,：:！？?!])", text)
               for name in names):
            mentioned.add(i)
    return start, mentioned
