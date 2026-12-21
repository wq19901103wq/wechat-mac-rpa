"""Offline screening of one group-draft change against the retained version."""

from copy import deepcopy
from math import isfinite

CONDITION = (
    "大家在比较、纠结或下判断时，想想换个什么具体条件，结果就不同了。"
    "能顺着上文补出这一点，就用平常聊天的口气直接说出来。"
    "没有合适的就照常接，别硬讲道理或拿示例当自己的经历。"
)
TRIM = (
    "起草时只去掉刚刚已经说过、意思没变的一句，或者把前半句又解释一遍的尾巴。"
    "有新意思的别删，保留对象、时间、条件、语气和不确定性。"
    "正常的应答、起哄和一起接龙照旧，没重复就照常接。"
)
ADDRESSEE = (
    "末句明确单独叫另一位群友、向他道谢或大家在欢迎他时，别替他报近况、答应办事或领谢。"
    "有问我的只接那句，我也参与了可以补自己的部分，一起致谢或欢迎也行。"
    "同时问我、问大家、只是提到别人或称呼可能是我时照常接。"
)
RETAINED = (CONDITION, ADDRESSEE)


def extend(messages, feature):
    """Add one hint without altering chat, examples, or previous hints."""
    hint = f"<skill>{feature}</skill>\n"
    prompt = messages[1]["content"]
    if feature not in (CONDITION, TRIM, ADDRESSEE) or prompt.count("<force_reply>") != 1 or hint in prompt:
        raise ValueError("expected one insertion point and one new feature")
    result = deepcopy(messages)
    result[1]["content"] = prompt.replace("<force_reply>", hint + "<force_reply>")
    return result


def combined(messages):
    """Replay the retained development hints in their screened order."""
    for feature in RETAINED:
        messages = extend(messages, feature)
    return messages


def resolve(luna, left, right, review=None):
    """Require a contextual review exactly when the two preferences differ."""
    if not (isfinite(left) and isfinite(right)) or luna not in ("左", "右", "平", "难"):
        raise ValueError("invalid comparison")
    jev = "左" if left > right else "右" if right > left else "平"
    if jev == luna:
        if review is not None:
            raise ValueError("already agreed")
        return jev
    if review not in ("左", "右", "平", "难"):
        raise ValueError("review required")
    return review


def retain(outcomes):
    """Count one unblinded whole-draft outcome per distinct development case."""
    if len(outcomes) != 20 or set(outcomes.values()) - {"胜", "负", "平", "难"}:
        raise ValueError("expected 20 case outcomes")
    return sum((vote == "胜") - (vote == "负") for vote in outcomes.values()) > 0
