import threading
from unittest.mock import Mock

import pytest

from wechat_reader import capture_lease
from wechat_reader.collector import CollectionResult, WeChatCollector


def assert_ui_owned():
    with pytest.raises(capture_lease.CaptureBusy):
        with capture_lease.CaptureLease():
            pass


def test_collector_releases_ui_before_callback_and_sleep(monkeypatch):
    collector = WeChatCollector(None, None)
    captures = []
    callbacks = []
    sleeps = []

    def capture(**kwargs):
        assert_ui_owned()
        captures.append(kwargs)
        return CollectionResult("friend", 1, True)

    def on_result(result):
        with capture_lease.CaptureLease():
            callbacks.append(result)

    def sleep(seconds):
        with capture_lease.CaptureLease():
            sleeps.append(seconds)

    collector._tick = capture
    monkeypatch.setattr("wechat_reader.collector.time.sleep", sleep)
    collector.run(interval=5, on_result=on_result, max_ticks=2)

    assert captures == [{"switch_unread": True}] * 2
    assert len(callbacks) == 2
    assert len(sleeps) == 1


def test_busy_collector_skips_ui_then_resumes(monkeypatch):
    collector = WeChatCollector(None, None)
    result = CollectionResult("friend", 1, True)
    collector._tick = Mock(return_value=result)
    callback = Mock()
    lease = capture_lease.CaptureLease()
    lease.__enter__()

    def sleep(seconds):
        collector._tick.assert_not_called()
        callback.assert_not_called()
        assert seconds > 0
        lease.__exit__(None, None, None)

    monkeypatch.setattr("wechat_reader.collector.time.sleep", sleep)
    collector.run(interval=5, on_result=callback, max_ticks=2)

    collector._tick.assert_called_once_with(switch_unread=True)
    callback.assert_called_once_with(result)


def test_collect_once_still_refuses_busy_ui():
    collector = WeChatCollector(None, None)
    collector._tick = Mock()
    with capture_lease.CaptureLease():
        with pytest.raises(capture_lease.CaptureBusy):
            collector.collect_once()
    collector._tick.assert_not_called()


def test_waiting_bot_enters_after_current_capture_without_skipping(monkeypatch):
    waiting = threading.Event()
    entered = threading.Event()
    finished = threading.Event()
    errors = []
    flock = capture_lease.fcntl.flock

    def observed_flock(fd, operation):
        if operation == capture_lease.fcntl.LOCK_EX:
            waiting.set()
        return flock(fd, operation)

    monkeypatch.setattr(capture_lease.fcntl, "flock", observed_flock)

    @capture_lease.exclusive_capture
    def bot_tick():
        entered.set()
        for _ in ("perception", "generation", "review", "send"):
            assert_ui_owned()
        return "sent"

    def run_bot():
        try:
            assert bot_tick() == "sent"
        except BaseException as exc:
            errors.append(exc)
        finally:
            finished.set()

    with capture_lease.CaptureLease():
        bot = threading.Thread(target=run_bot, daemon=True)
        bot.start()
        assert waiting.wait(2)
        assert not entered.is_set()

    assert finished.wait(2)
    bot.join(2)
    assert entered.is_set()
    assert errors == []


@pytest.mark.parametrize("entry", ["collector", "bot"])
def test_ui_released_after_failure(entry):
    def fail(**kwargs):
        assert_ui_owned()
        raise RuntimeError("capture failed")

    if entry == "collector":
        collector = WeChatCollector(None, None)
        collector._tick = fail
        action = lambda: collector.run(max_ticks=1)
    else:
        action = capture_lease.exclusive_capture(fail)

    with pytest.raises(RuntimeError, match="capture failed"):
        action()
    with capture_lease.CaptureLease():
        pass
