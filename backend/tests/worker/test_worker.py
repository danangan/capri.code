import os
import signal
import subprocess
import sys
import time

import pytest
from shared import do_run, start_next_run, task_service, worker_config
from sqlalchemy.exc import OperationalError

from loom_code.core.settings.dto import LLMConfig
from loom_code.core.settings.store import open_user_config_store
from loom_code.core.tasks.dto import TaskDTO, TaskStatus
from loom_code.core.tasks.run_store import RunStore
from loom_code.core.tasks.task_store import TaskStore
from loom_code.core.worker import worker
from loom_code.core.worker.process_lock import process_lock

REQUEST = TaskDTO(instruction="Fix the bug", repos=["owner/repo"], model="model-a")


class FakeAgent:
    def __init__(self, run=lambda: "done"):
        self.calls = []
        self._run = run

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

    def start(agent, discard=print, service=None):
        monkeypatch.setattr(worker.Worker, "_create_agent", lambda self, run: agent)
        config = worker_config(tmp_path / "tasks.db")
        worker.Worker(service or task_service(runs), config, discard).start()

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
    open_user_config_store(tmp_path / "tasks.db").save_llm(
        LLMConfig.model_validate({"api_url": "http://localhost", "api_key": "k"})
    )
    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    worker.Worker(task_service(runs), worker_config(tmp_path / "tasks.db")).do_run(run)
    # Not the task's ID, so runs don't share a folder
    assert run.id != task_id
    [(args, kwargs)] = created
    assert args == (run.id, "model-a", ["owner/repo"], "Fix the bug")
    assert kwargs["system_prompt"] is None
    assert len(agent.calls) == 1
    saved = runs.list_runs(task_id, 1)["items"][0]
    assert (saved["status"], saved["result"]) == (TaskStatus.SUCCESS, "done")
    assert tasks.get_task(task_id)["status"] == TaskStatus.SUCCESS


def test_run_stores_the_error(tasks, runs):
    def fail():
        raise RuntimeError("broken")

    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    do_run(run, FakeAgent(fail), task_service(runs))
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
    do_run(start_next_run(runs), FakeAgent(), task_service(runs))
    assert tasks.get_task(task_id)["status"] == TaskStatus.SUCCESS


def test_worker_continues_interrupted_runs_first_and_finishes_before_stopping(
    tasks, runs, start_worker, restore_signals
):
    def run():
        os.kill(os.getpid(), signal.SIGINT)
        return "done"

    def discard(id):
        discarded.append(id)
        raise RuntimeError("limactl failed")

    discarded = []
    interrupted = tasks.create_task(REQUEST)
    interrupted_run = start_next_run(runs)
    current, queued = tasks.create_task(REQUEST), tasks.create_task(REQUEST)

    start_worker(FakeAgent(run), discard)

    assert discarded == [interrupted_run.id]
    statuses = [tasks.get_task(i)["status"] for i in (interrupted, current, queued)]
    assert statuses == [TaskStatus.SUCCESS, TaskStatus.PENDING, TaskStatus.PENDING]
    assert [log["type"] for log in runs.get_logs(interrupted_run.id)] == [
        "interrupted",
        "ai",
        "ai",
    ]


def test_next_worker_deletes_sandboxes_if_one_stops_during_cleanup(
    tasks, runs, start_worker, restore_signals
):
    class Stopped(BaseException):
        pass

    def stop_during_cleanup(id):
        raise Stopped

    def stop():
        os.kill(os.getpid(), signal.SIGINT)
        return "done"

    def status():
        return tasks.get_task(task_id)["status"]

    task_id = tasks.create_task(REQUEST)
    run = start_next_run(runs)
    tasks.create_task(REQUEST)  # Stops the second worker

    with pytest.raises(Stopped):
        start_worker(FakeAgent(stop), stop_during_cleanup)
    assert status() == TaskStatus.RUNNING

    discarded = []
    start_worker(FakeAgent(stop), lambda id: discarded.append((id, status())))
    # It only continues once its sandbox is deleted
    assert discarded == [(run.id, TaskStatus.RUNNING)]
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
        "from loom_code.core.worker.process_lock import process_lock\n"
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
