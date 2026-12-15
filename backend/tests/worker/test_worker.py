import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import replace

import pytest
from shared import do_run, start_next_run, task_service, worker_config
from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from capri.core.agent.usage import TokenUsage
from capri.core.llm import Endpoint, save_endpoint
from capri.core.sandbox.cleanup import CleanupError
from capri.core.settings.dto import WorkerConfig
from capri.core.settings.store import open_user_config_store
from capri.core.tasks.db_models import Run
from capri.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_store import TaskStore
from capri.core.worker import cleanup, worker
from capri.core.worker.cleanup import CleanupWorker
from capri.core.worker.process_lock import process_lock

REQUEST = TaskDTO(instruction="Fix the bug", repos=["owner/repo"], model="model-a")


class FakeAgent:
    def __init__(self, run=lambda: "done"):
        self.calls = []
        self._run = run

    def tokens(self):
        return TokenUsage()

    def start(self, is_stopping=lambda: False, save_history=lambda _: None):
        self.calls.append(is_stopping)
        yield {"type": "ai", "content": "Working"}
        yield {"type": "ai", "content": self._run()}


@pytest.fixture
def tasks(tmp_path):
    return TaskStore(tmp_path / "tasks.db")


@pytest.fixture
def runs(tmp_path):
    return RunStore(tmp_path / "tasks.db")


@pytest.fixture
def start_worker(tmp_path, runs, monkeypatch):
    """Starts a worker of `runs`' database, with `agent` in place of the real one."""

    def start(agent, stop_sandbox=print, service=None):
        monkeypatch.setattr(worker.Worker, "_create_agent", lambda self, run: agent)
        config = worker_config(tmp_path / "tasks.db")
        worker.Worker(service or task_service(runs), config, stop_sandbox).start()

    return start


@pytest.fixture
def restore_signals():
    handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    yield
    for sig, handler in handlers.items():
        signal.signal(sig, handler)


def test_run_stores_the_result(tasks, runs, tmp_path, monkeypatch):
    def create_agent(*args, **kwargs):
        created.append((args, kwargs))
        return agent

    created = []
    agent = FakeAgent()
    monkeypatch.setattr(worker, "TaskAgent", create_agent)
    save_endpoint(tmp_path / "tasks.db", Endpoint(url="http://localhost", token="k"))
    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    worker.Worker(task_service(runs), worker_config(tmp_path / "tasks.db")).do_run(run)
    # Not the task's ID, so runs don't share a folder
    assert run.id != task_id
    [(args, kwargs)] = created
    assert args == (task_id, run.id, "model-a", ["owner/repo"], "Fix the bug")
    assert kwargs["system_prompt"] is None
    assert len(agent.calls) == 1
    saved = runs.list_runs(task_id, 1)["items"][0]
    assert (saved.status, saved.result) == (TaskStatus.SUCCESS, "done")
    assert tasks.get_task(task_id).status == TaskStatus.SUCCESS


def test_run_stores_the_error(tasks, runs):
    def fail():
        raise RuntimeError("broken")

    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    do_run(run, FakeAgent(fail), task_service(runs))
    saved = runs.list_runs(task_id, 1)["items"][0]
    assert (saved.status, saved.result) == (TaskStatus.FAILED, "broken")
    assert [(log["type"], log["content"]) for log in runs.get_logs(run.id)] == [
        ("ai", "Working"),
        ("error", "broken"),
    ]


def test_failing_to_save_a_log_does_not_fail_the_run(tasks, runs, monkeypatch):
    def fail(*args):
        raise OperationalError(None, None, Exception("database is locked"))

    monkeypatch.setattr(runs, "add_log", fail)
    task_id = tasks.create_task(REQUEST)
    do_run(start_next_run(runs), FakeAgent(), task_service(runs))
    assert tasks.get_task(task_id).status == TaskStatus.SUCCESS


def test_worker_continues_interrupted_runs_first_and_finishes_before_stopping(
    tasks, runs, start_worker, restore_signals
):
    def run():
        os.kill(os.getpid(), signal.SIGINT)
        return "done"

    def stop_sandbox(id):
        stopped.append(id)
        raise RuntimeError("limactl failed")

    stopped = []
    interrupted = tasks.create_task(REQUEST)
    interrupted_run = start_next_run(runs)
    current, queued = tasks.create_task(REQUEST), tasks.create_task(REQUEST)

    start_worker(FakeAgent(run), stop_sandbox)

    assert stopped == [interrupted_run.id]
    statuses = [tasks.get_task(i).status for i in (interrupted, current, queued)]
    assert statuses == [TaskStatus.SUCCESS, TaskStatus.PENDING, TaskStatus.PENDING]
    assert [log["type"] for log in runs.get_logs(interrupted_run.id)] == [
        "interrupted",
        "ai",
        "ai",
    ]


def test_next_worker_stops_sandboxes_if_one_stops_during_recovery(
    tasks, runs, start_worker, restore_signals
):
    class Stopped(BaseException):
        pass

    def stop_during_recovery(id):
        raise Stopped

    def stop():
        os.kill(os.getpid(), signal.SIGINT)
        return "done"

    def status():
        return tasks.get_task(task_id).status

    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    tasks.create_task(REQUEST)  # Stops the second worker

    with pytest.raises(Stopped):
        start_worker(FakeAgent(stop), stop_during_recovery)
    assert status() == TaskStatus.RUNNING

    stopped = []
    start_worker(FakeAgent(stop), lambda id: stopped.append((id, status())))
    # It only continues once its sandbox is stopped
    assert stopped == [(run.id, TaskStatus.RUNNING)]
    assert status() == TaskStatus.SUCCESS


def test_worker_scans_again_after_the_interval(
    tasks, runs, start_worker, restore_signals, monkeypatch
):
    monkeypatch.setattr(worker, "SCAN_SECONDS", 0.2)
    monkeypatch.setattr(worker, "STOP_CHECK_SECONDS", 0.05)
    scans = []

    def scan():
        scans.append(time.monotonic())
        if len(scans) == 2:
            tasks.create_task(REQUEST)
        return start_next_run(runs)

    def stop():
        os.kill(os.getpid(), signal.SIGINT)
        return "done"

    agent = FakeAgent(stop)
    service = task_service(runs)
    monkeypatch.setattr(service, "start_next_run", scan)
    start_worker(agent, service=service)
    assert len(agent.calls) == 1
    assert scans[1] - scans[0] >= 0.2


def test_lock_blocks_other_processes_until_the_process_dies(tmp_path):
    path = tmp_path / "worker.lock"
    script = (
        "import sys, pathlib\n"
        "from capri.core.worker.process_lock import process_lock\n"
        "with process_lock(pathlib.Path(sys.argv[1])):\n"
        "    print('locked', flush=True)\n"
        "    sys.stdin.read()\n"
    )

    def start():
        return subprocess.Popen(
            [sys.executable, "-c", script, str(path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

    with start() as first:
        assert first.stdout.readline() == "locked\n"
        with start() as second:
            with pytest.raises(subprocess.TimeoutExpired):
                second.wait(timeout=3)
            first.kill()
            assert second.stdout.readline() == "locked\n"
            second.kill()

    with process_lock(path) as locked:
        assert locked


def test_lock_stops_waiting_when_stopping(tmp_path):
    path = tmp_path / "test.lock"
    with process_lock(path), process_lock(path, lambda: True) as locked:
        assert not locked


class CountingAgent:
    """Holds each run, and counts how many run at once."""

    lock = threading.Lock()

    def __init__(self, hold=0.3):
        self.hold = hold
        self.in_flight = 0
        self.most = 0

    def tokens(self):
        return TokenUsage()

    def start(self, is_stopping=lambda: False, save_history=lambda _: None):
        with self.lock:
            self.in_flight += 1
            self.most = max(self.most, self.in_flight)
        time.sleep(self.hold)
        with self.lock:
            self.in_flight -= 1
        yield {"type": "ai", "content": "Done"}


def run_until_done(the_worker, service, count):
    """Runs the worker's tasks until `count` of them succeeded, then stops it."""
    runs = threading.Thread(target=the_worker._run_tasks)
    runs.start()
    deadline = time.monotonic() + 30
    try:
        while time.monotonic() < deadline:
            items = service.list_tasks(100)["items"]
            if sum(task.status == TaskStatus.SUCCESS for task in items) == count:
                return
            time.sleep(0.05)
        pytest.fail("not every task succeeded in time")
    finally:
        the_worker.stop()
        runs.join()


@pytest.mark.parametrize(
    "limit, tasks_count, most",
    [
        (None, 3, 1),
        # Three start together, and the fourth once one of them ends
        (3, 4, 3),
    ],
)
def test_worker_runs_up_to_the_limit_at_once(
    tasks, runs, tmp_path, monkeypatch, limit, tasks_count, most
):
    path = tmp_path / "tasks.db"
    if limit is not None:
        open_user_config_store(path).save_worker(
            WorkerConfig(max_concurrent_runs=limit)
        )
    for _ in range(tasks_count):
        tasks.create_task(REQUEST)
    agent = CountingAgent()
    monkeypatch.setattr(worker.Worker, "_create_agent", lambda self, run: agent)
    service = task_service(runs)
    run_until_done(worker.Worker(service, worker_config(path)), service, tasks_count)
    assert agent.most == most


def test_the_runs_usage_is_saved_as_it_goes(tasks, runs):
    class Agent:
        used = TokenUsage()

        def tokens(self):
            return self.used

        def start(self, is_stopping=lambda: False, save_history=lambda _: None):
            self.used = TokenUsage(100, 10, 110)
            save_history([])
            yield {"type": "ai", "content": "Working"}
            # Such as a model call that failed after the last step
            self.used = TokenUsage(250, 30, 180)
            yield {"type": "ai", "content": "Done"}

    tasks.create_task(REQUEST)
    run = start_next_run(runs)
    added = []
    service = task_service(runs)
    service.add_usage = lambda *args: added.append(args)
    do_run(run, Agent(), service)
    assert added == [(run.id, 100, 10, 110), (run.id, 150, 20, 180)]


def test_recovery_stops_the_sandbox_instead_of_deleting_it(tasks, runs, tmp_path):
    tasks.create_task(REQUEST)
    run = start_next_run(runs)
    stopped = []
    the_worker = worker.Worker(
        task_service(runs), worker_config(tmp_path / "tasks.db"), stopped.append
    )
    the_worker._recover_runs()
    assert stopped == [run.id]


@pytest.mark.parametrize("interruptions, status", [(5, "interrupted"), (6, "failed")])
def test_recovery_follows_the_interruption_limit(
    tasks, runs, tmp_path, interruptions, status
):
    tasks.create_task(REQUEST)
    run = start_next_run(runs)
    with runs._session() as session:
        session.execute(
            update(Run)
            .where(Run.id == run.id)
            .values(status=RunStatus.INTERRUPTED, interruptions=interruptions)
        )
    config = worker_config(tmp_path / "tasks.db").model_copy(
        update={"max_interruptions": 6}
    )
    worker.Worker(task_service(runs), config, print)._recover_runs()
    saved = runs.get_run(run.id)
    assert saved["status"] == status
    if status == "failed":
        assert "interrupted 6 times" in saved["result"]


def test_a_run_without_a_model_fails(tasks, runs):
    task_id = tasks.create_task(replace(REQUEST, model=None))
    run = start_next_run(runs)
    do_run(run, FakeAgent(), task_service(runs))
    saved = runs.list_runs(task_id, 1)["items"][0]
    assert (saved.status, saved.result) == (
        TaskStatus.FAILED,
        "Choose a model for this task, then run it again",
    )


def start_cleanup(tmp_path, scan):
    cleanup_worker = CleanupWorker(
        worker_config(tmp_path / "test.db"), scan, interval=0.02
    )
    thread = threading.Thread(target=cleanup_worker._run_cleanups)
    thread.start()
    return cleanup_worker, thread


def test_cleanup_worker_scans_when_it_starts(tmp_path):
    """So a VM left by a crash goes without waiting an hour."""
    scanned = threading.Event()
    hours = []

    def scan(retention):
        hours.append(retention)
        scanned.set()
        return []

    cleanup_worker, thread = start_cleanup(tmp_path, scan)
    assert scanned.wait(10)
    cleanup_worker.stop()
    thread.join(10)
    assert not thread.is_alive()
    assert hours[0] == cleanup.RETENTION_HOURS


def test_cleanup_worker_scans_again_after_a_failure(tmp_path):
    """Such as a database another process holds."""
    attempts = []
    again = threading.Event()

    def scan(_):
        attempts.append(1)
        if len(attempts) == 1:
            raise CleanupError("the database is locked")
        again.set()
        return ["old"]

    cleanup_worker, thread = start_cleanup(tmp_path, scan)
    assert again.wait(10)
    cleanup_worker.stop()
    thread.join(10)


def test_cleanup_worker_stops(tmp_path, restore_signals):
    cleanup_worker = CleanupWorker(
        worker_config(tmp_path / "test.db"), lambda _: [], interval=0.02
    )
    threading.Timer(0.2, cleanup_worker.stop).start()
    started = time.monotonic()
    cleanup_worker.start()
    assert time.monotonic() - started < 10
