import os
import signal
import subprocess
import sys
import time

import pytest
from sqlalchemy.exc import OperationalError

from loom_code.core.process_lock import process_lock
from loom_code.core.tasks.dto import TaskFields, TaskStatus
from loom_code.core.tasks.run_store import RunStore
from loom_code.core.tasks.task_store import TaskStore
from loom_code.core.worker import run as worker
from loom_code.core.worker.run import do_run, run_worker

REQUEST = TaskFields(instruction="Fix the bug", repos=["owner/repo"], model="model-a")


class FakeAgent:
    def __init__(self, run=lambda: "done"):
        self.calls = []
        self._run = run

    def start_task(
        self, *args, system_prompt, on_log, repos=(), is_stopping=lambda: False
    ):
        self.calls.append(args)
        on_log({"type": "ai", "content": "Working"})
        return self._run()


@pytest.fixture
def tasks(tmp_path):
    return TaskStore(tmp_path / "tasks.db")


@pytest.fixture
def runs(tmp_path):
    return RunStore(tmp_path / "tasks.db")


@pytest.fixture
def restore_signals():
    handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    yield
    for sig, handler in handlers.items():
        signal.signal(sig, handler)


def test_run_stores_the_result(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    agent = FakeAgent()
    run = runs.start_next_run()
    do_run(run, agent, runs)
    # Not the task's ID, so runs don't share a folder
    assert run.id != task_id
    [(run_id, instruction, repo, get_model)] = agent.calls
    assert (run_id, instruction, repo) == (run.id, "Fix the bug", "owner/repo")
    assert get_model() == "model-a"
    saved = runs.list_runs(task_id, 1)["items"][0]
    assert (saved["status"], saved["result"]) == (TaskStatus.SUCCESS, "done")
    assert tasks.get_task(task_id)["status"] == TaskStatus.SUCCESS


def test_run_stores_the_error(tasks, runs):
    def fail():
        raise RuntimeError("broken")

    task_id = tasks.create_task(REQUEST)
    run = runs.start_next_run()
    do_run(run, FakeAgent(fail), runs)
    saved = runs.list_runs(task_id, 1)["items"][0]
    assert (saved["status"], saved["result"]) == (TaskStatus.FAILED, "broken")
    assert [(log["type"], log["content"]) for log in runs.get_logs(run.id)] == [
        ("ai", "Working"),
        ("error", "broken"),
    ]


def test_failing_to_save_a_log_does_not_fail_the_run(tasks, runs, monkeypatch):
    def fail(*args):
        raise OperationalError(None, None, Exception("database is locked"))

    monkeypatch.setattr(runs, "add_log", fail)
    task_id = tasks.create_task(REQUEST)
    do_run(runs.start_next_run(), FakeAgent(), runs)
    assert tasks.get_task(task_id)["status"] == TaskStatus.SUCCESS


def test_worker_fails_interrupted_runs_and_finishes_its_run_before_stopping(
    tasks, runs, tmp_path, restore_signals
):
    def run():
        os.kill(os.getpid(), signal.SIGINT)
        return "done"

    def discard(id):
        discarded.append(id)
        raise RuntimeError("limactl failed")

    discarded = []
    interrupted = tasks.create_task(REQUEST)
    interrupted_run = runs.start_next_run()
    current, queued = tasks.create_task(REQUEST), tasks.create_task(REQUEST)

    agent = FakeAgent(run)
    run_worker(
        tmp_path / "worker.lock", runs, lambda run: do_run(run, agent, runs), discard
    )

    assert discarded == [interrupted_run.id]
    statuses = [tasks.get_task(i)["status"] for i in (interrupted, current, queued)]
    assert statuses == [TaskStatus.FAILED, TaskStatus.SUCCESS, TaskStatus.PENDING]


def test_next_worker_deletes_sandboxes_if_one_stops_during_cleanup(
    tasks, runs, tmp_path, restore_signals
):
    class Stopped(BaseException):
        pass

    def stop_during_cleanup(id):
        raise Stopped

    def start_worker(discard):
        run_worker(
            tmp_path / "worker.lock",
            runs,
            lambda run: os.kill(os.getpid(), signal.SIGINT),
            discard,
        )

    def status():
        return tasks.get_task(task_id)["status"]

    task_id = tasks.create_task(REQUEST)
    run = runs.start_next_run()
    tasks.create_task(REQUEST)  # Stops the second worker

    with pytest.raises(Stopped):
        start_worker(stop_during_cleanup)
    assert status() == TaskStatus.RUNNING

    discarded = []
    start_worker(lambda id: discarded.append((id, status())))
    # It's only shown as failed once its sandbox is deleted
    assert discarded == [(run.id, TaskStatus.RUNNING)]
    assert status() == TaskStatus.FAILED


def test_worker_scans_again_after_the_interval(
    tasks, runs, tmp_path, restore_signals, monkeypatch
):
    monkeypatch.setattr(worker, "SCAN_SECONDS", 0.2)
    monkeypatch.setattr(worker, "STOP_CHECK_SECONDS", 0.05)
    scans = []
    start_next_run = runs.start_next_run

    def scan():
        scans.append(time.monotonic())
        if len(scans) == 2:
            tasks.create_task(REQUEST)
        return start_next_run()

    monkeypatch.setattr(runs, "start_next_run", scan)
    done = []

    def execute(run):
        done.append(run)
        os.kill(os.getpid(), signal.SIGINT)

    run_worker(tmp_path / "worker.lock", runs, execute, print)
    assert len(done) == 1
    assert scans[1] - scans[0] >= 0.2


def test_lock_blocks_other_processes_until_the_process_dies(tmp_path):
    path = tmp_path / "worker.lock"
    script = (
        "import sys, pathlib\n"
        "from loom_code.core.process_lock import process_lock\n"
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
