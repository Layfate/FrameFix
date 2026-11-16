import threading
import time

from framefix.domain import CancellationToken
from framefix.services.jobs import JobManager


def wait_results(manager, timeout=3):
    deadline = time.monotonic() + timeout
    events = []
    while time.monotonic() < deadline:
        events.extend(manager.poll())
        if not manager.busy:
            return events
        time.sleep(0.005)
    raise AssertionError("Jobs did not finish")


def test_latest_result_wins_and_pending_queue_is_bounded():
    started, release = threading.Event(), threading.Event()
    calls = []
    manager = JobManager()

    def slow(token, progress):
        started.set()
        release.wait(2)
        return "old"

    try:
        manager.submit("preview", slow)
        assert started.wait(1)
        for number in range(20):

            def work(token, progress, value=number):
                calls.append(value)
                return value

            manager.submit("preview", work)
        assert manager.pending_count == 1
        release.set()
        results = wait_results(manager)
        assert [event.value for event in results if event.kind == "result"] == [19]
        assert calls == [19]
    finally:
        release.set()
        manager.close()


def test_cancel_is_nonblocking_and_suppresses_stale_errors():
    started, release = threading.Event(), threading.Event()
    manager = JobManager()

    def slow(token, progress):
        started.set()
        release.wait(2)
        raise RuntimeError("stale error")

    manager.submit("load", slow)
    assert started.wait(1)
    before = time.monotonic()
    manager.cancel()
    assert time.monotonic() - before < 0.1
    release.set()
    assert not [event for event in wait_results(manager) if event.kind == "error"]
    manager.close()


def test_worker_runs_off_calling_thread_and_reports_errors():
    caller = threading.get_ident()
    manager = JobManager()
    try:
        manager.submit("thread", lambda token, progress: threading.get_ident())
        events = wait_results(manager)
        assert events[-1].value != caller

        def bad(token, progress):
            raise ValueError("real failure")

        manager.submit("broken", bad)
        events = wait_results(manager)
        assert isinstance(events[-1].error, ValueError)
    finally:
        manager.close()


def test_token_check_raises_after_cancel():
    import pytest

    from framefix.domain import Cancelled

    token = CancellationToken()
    token.cancel()
    with pytest.raises(Cancelled):
        token.check()
