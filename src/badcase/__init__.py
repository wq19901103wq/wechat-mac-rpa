"""Badcase 自动化闭环模块"""

from typing import TYPE_CHECKING

from .case_generator import CaseGenerator

if TYPE_CHECKING:
    from .judge_worker import JudgeWorker

__all__ = ["JudgeWorker", "CaseGenerator"]


def __getattr__(name):
    if name == "JudgeWorker":
        from .judge_worker import JudgeWorker
        return JudgeWorker
    raise AttributeError(name)
