"""Offline group draft hints. Inputs are anonymized turns and prior reply counts."""

import re
from collections import Counter
from copy import deepcopy
from statistics import median


def question(text):
    return bool(re.search(r"[?？]|怎么|为啥|什么|哪里|几个|几点|多少|谁|是不是|能不能|[吗嘛呢]$", text))


def correction(turns):
    """Select one documented owner preference, never reuse the old conversation."""
    others = [text for speaker, text in turns if speaker != "我"]
    recent = " ".join(others[-2:])
    if any(n >= 2 for t, n in Counter(others).items() if t and not t.startswith("[")):
        return "U03", "群里已经有人在重复同一句。想跟就原样跟，不加字也不少字，不在旁边评价大家复读。"
    if re.search(r"厉害|牛逼|真牛|大神|谦虚|大佬|这么强|荣耀|过奖|哪有那么", recent):
        return "U04", "熟人互捧时就跟着捧，别人自谦别顺势踩他。普通聊天不用替大家纠正夸张的说法。"
    if re.search(r"股价|大盘|恒指|行情|汇率|兑换|涨停|跌停", " ".join(others)):
        return "U11", "群友聊行情，我平常很少主动点评走势。可以接他的实际选择，不要顺手讲一段投资道理。"
    if others and question(others[-1]):
        return "U08", "先看上文有没有人答过。自己能弄明白的常识不丢回给人家，真缺对方的情况或想法时再问。"
    return "U06", "不把刚说过的话换个说法再讲一遍。能往下聊就接下一件有用的事，普通应和也可以，别替大家总结。"


def rhythm(samples, same_group):
    """Each observation contains per-bubble lengths and a terminal punctuation mark."""
    if len(samples) < 8:
        return ""
    lengths = [sum(parts) for parts, _ in samples]
    multi = sum(len(parts) > 1 for parts, _ in samples)
    plain = sum(not mark for _, mark in samples)
    scope = "这个群" if same_group else "其他群遇到同类来话时"
    return (
        f"我在{scope}最近{len(samples)}次回复，每次总字数中位数是{median(lengths):g}，"
        f"有{multi}次连发，有{plain}次末尾没加标点。"
        "只参考说话节奏，不要凑字数或硬拆，别省掉该说的意思。"
    )


def recipient(turns):
    """Use the latest speaker's contiguous messages, with normalized self and group mentions."""
    speaker = turns[-1][0]
    if speaker == "我":
        return ""
    for who, text in reversed(turns):
        if who != speaker:
            break
        if re.search(r"谢谢|感谢|辛苦", text):
            return "这位群友在致谢。先认清他谢的是谁，只有明确谢我时我才说不用客气。"
        mentions = re.findall(r"@(所有人|本人|我|朋友|友\d+|[甲乙丙丁]户)(?!\w)", text)
        if mentions:
            if "所有人" in mentions:
                return ""
            if {"我", "本人"}.intersection(mentions):
                return "刚才明确叫到了我，只说我自己的部分，不替同行的人确定时间地点。"
            return "最近这一段单独点了其他群友。这里的你指被点名的人。别替他接任务或回答他的情况。"
    return ""


def inject(messages, hint):
    """Insert the extra instruction without editing the existing request."""
    if not hint:
        return messages
    text = messages[1]["content"]
    if "<" in hint or ">" in hint or hint in text or text.count("<force_reply>") != 1:
        raise ValueError("invalid or duplicate hint, or missing unique insertion point")
    result = deepcopy(messages)
    result[1]["content"] = text.replace("<force_reply>", f"<skill>{hint}</skill>\n<force_reply>")
    return result
