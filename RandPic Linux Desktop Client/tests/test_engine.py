"""The engine, driven synchronously against the stand-in server."""

from __future__ import annotations

import threading

import pytest

from randpic.core import engine as engine_module
from randpic.core.engine import SlideshowEngine
from randpic.core.errors import Unreachable
from randpic.core.models import Source
from randpic.core.tasks import Job, Priority


class ManualTasks:
    """Runs jobs only when told to, in order."""

    def __init__(self):
        self.jobs = []

    def submit(self, work, on_done=None, on_error=None, *, priority=Priority.NORMAL, order=0):
        job = Job(work, on_done, on_error, priority, order, len(self.jobs))
        self.jobs.append(job)
        return job

    def run(self):
        while self.jobs:
            job = self.jobs.pop(0)
            if job.cancelled.is_set():
                continue
            try:
                result = job.work(threading.Event())
            except Exception as error:
                if job.on_error:
                    job.on_error(error)
            else:
                if job.on_done and not job.cancelled.is_set():
                    job.on_done(result)


class ManualScheduler:
    def __init__(self):
        self.timers = []

    def call_later(self, _milliseconds, callback):
        scheduler = self

        class Timer:
            def cancel(self):
                if self in scheduler.timers:
                    scheduler.timers.remove(self)

        timer = Timer()
        timer.callback = callback
        self.timers.append(timer)
        return timer

    def fire(self):
        timers, self.timers = self.timers, []
        for timer in timers:
            timer.callback()


class Recorder:
    def __init__(self):
        self.sessions, self.positions, self.notices, self.failures = [], [], [], []

    def session_started(self, session):
        self.sessions.append(session.session_id)

    def position_changed(self, position, total):
        self.positions.append(position)

    def items_changed(self):
        pass

    def notice(self, text):
        self.notices.append(text)

    def failed(self, message):
        self.failures.append(message)


class Show:
    def __init__(self, client, sources, session_id=None):
        self.tasks, self.scheduler, self.seen = ManualTasks(), ManualScheduler(), Recorder()
        self.engine = SlideshowEngine(
            client, self.tasks, self.scheduler, self.seen, sources, session_id
        )

    def start(self, **options):
        self.engine.start(**options)
        self.tasks.run()
        return self


LANDSCAPES = (Source("Landscapes"),)


def test_forward_and_back_show_the_same_images(client):
    show = Show(client, LANDSCAPES).start()
    engine = show.engine
    seen = []
    for _ in range(150):
        seen.append(engine.item(engine.position))
        engine.next()
        show.tasks.run()
    for expected in reversed(seen):
        engine.previous()
        show.tasks.run()
        assert engine.item(engine.position) == expected
    engine.previous()
    assert show.seen.notices == [engine_module.NOTICE_FIRST]
    assert len({(item.scope, item.id) for item in seen}) == 150


def test_only_nearby_windows_are_kept(client):
    show = Show(client, LANDSCAPES).start()
    show.engine.set_lookahead(30)
    show.engine.seek(249)
    show.tasks.run()
    assert set(show.engine._windows) == {2}
    show.engine.seek(85)
    show.tasks.run()
    assert set(show.engine._windows) == {0, 1}


def test_moving_within_a_window_makes_no_requests(client, server):
    show = Show(client, LANDSCAPES).start()
    before = len(server.library.log)
    for _ in range(50):
        show.engine.next()
    show.tasks.run()
    assert len(server.library.log) == before


def test_rapid_steps_move_at_once_and_settle_on_the_last(client):
    show = Show(client, LANDSCAPES).start()
    for _ in range(12):
        show.engine.next(20)
    assert show.engine.position == 240
    show.tasks.run()
    assert show.engine.item(240).pos == 240


def test_cursor_is_debounced_and_sent_on_close(client):
    show = Show(client, LANDSCAPES).start()
    show.engine.next()
    show.engine.next()
    assert len(show.scheduler.timers) == 1
    show.scheduler.fire()
    show.tasks.run()
    session = show.seen.sessions[0]
    assert client.session(session).cursor == 2
    show.engine.next()
    show.engine.close()
    show.tasks.run()
    assert client.session(session).cursor == 3


def test_resume_continues_at_the_cursor(client):
    session = client.create_session(LANDSCAPES).session_id
    client.save_cursor(session, 42)
    show = Show(client, LANDSCAPES, session).start()
    assert show.engine.position == 42
    assert show.seen.sessions == [session]


def test_cursor_at_the_very_end_is_clamped(client):
    session = client.create_session(LANDSCAPES).session_id
    client.save_cursor(session, 250)
    assert Show(client, LANDSCAPES, session).start().engine.position == 249


def test_resuming_an_expired_session_starts_over_silently(client):
    show = Show(client, LANDSCAPES, "0" * 32).start()
    assert show.engine.ready
    assert show.engine.position == 0
    assert not show.seen.notices


def test_resuming_a_stale_session_says_so(client, server):
    session = client.create_session(LANDSCAPES).session_id
    server.library.rescan()
    show = Show(client, LANDSCAPES, session).start()
    assert show.seen.notices == [engine_module.NOTICE_LIBRARY_UPDATED]
    assert session not in server.library.sessions  # the replaced one was tidied up


def test_rescan_while_walking_starts_a_new_session(client, server):
    show = Show(client, LANDSCAPES).start()
    server.library.rescan()
    show.engine.seek(150)
    show.tasks.run()
    assert show.engine.position == 0
    assert show.engine.item(0) is not None
    assert show.seen.notices == [engine_module.NOTICE_LIBRARY_UPDATED]


def test_many_gone_images_cause_one_new_session(client, server):
    show = Show(client, LANDSCAPES).start()
    old = [show.engine.item(position) for position in range(3)]
    server.library.rescan()
    for item in old:
        show.engine.library_updated(item)
    show.tasks.run()
    for item in old:
        show.engine.library_updated(item)
    show.tasks.run()
    assert len(show.seen.sessions) == 2


def test_the_end_reshuffles(client):
    show = Show(client, LANDSCAPES).start()
    show.engine.seek(249)
    show.engine.next()
    show.tasks.run()
    assert show.engine.position == 0
    assert show.seen.notices == [engine_module.NOTICE_END]
    assert len(show.seen.sessions) == 2


@pytest.mark.parametrize("call", ["create_session", "items", "session"])
def test_retry_recovers_from_a_lost_connection(client, monkeypatch, call):
    session = client.create_session(LANDSCAPES).session_id
    resuming = session if call == "session" else None

    def offline(*_args):
        raise Unreachable

    with monkeypatch.context() as patch:
        patch.setattr(client, call, offline)
        show = Show(client, LANDSCAPES, resuming).start()
        assert len(show.seen.failures) == 1
    show.engine.retry()
    show.tasks.run()
    assert show.engine.item(0) is not None


def test_nothing_happens_after_close(client):
    show = Show(client, LANDSCAPES)
    show.engine.start()
    show.engine.close()
    show.tasks.run()
    assert not show.seen.sessions
