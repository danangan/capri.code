from datetime import UTC, datetime, timedelta

import pytest
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from shared import do_run, start_next_run, task_service, worker_config

from capri.core.agent.prompts import RESUME_PROMPT
from capri.core.agent.task import TaskAgent
from capri.core.agent.usage import TokenUsage
from capri.core.db.engine import connect
from capri.core.llm import Endpoint
from capri.core.llm.history import to_history
from capri.core.sandbox.workspace import WorkspaceSandboxProvider
from capri.core.tasks.dto import RunStatus, TaskDTO, TaskStatus
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_store import TaskStore
from capri.core.worker import worker

REQUEST = TaskDTO(instruction="Fix the bug", repos=["owner/repo"], model="model-a")
HOURLY = TaskDTO(
    instruction="Check", repos=["owner/repo"], model="model-a", schedule="0 * * * *"
)
HISTORY = [{"type": "human", "data": {"content": "Task", "type": "human"}}]


@pytest.fixture
def tasks(tmp_path):
    return TaskStore(tmp_path / "tasks.db")


@pytest.fixture
def runs(tmp_path):
    return RunStore(tmp_path / "tasks.db")


@pytest.fixture
def make_due(tmp_path):
    def make_due(task_id):
        due = datetime.now(UTC) - timedelta(minutes=1)
        with connect(tmp_path / "tasks.db") as conn:
            conn.execute(
                "UPDATE tasks SET next_run_at = ? WHERE id = ?",
                (due.isoformat(timespec="microseconds"), task_id),
            )

    return make_due


def interrupt(runs, history=HISTORY):
    """Starts a run and interrupts it, with `history` saved"""
    run = start_next_run(runs)
    task_service(runs).save_history(run.id, history)
    task_service(runs).interrupt_run(run.id)
    return run


def run_status(runs, run):
    return runs.get_run(run.id)["status"]


def test_an_interrupted_run_continues_first_with_its_history(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    run = interrupt(runs)
    assert tasks.get_task(task_id).status == TaskStatus.INTERRUPTED
    assert [log["type"] for log in runs.get_logs(run.id)] == ["interrupted"]
    tasks.create_task(REQUEST)

    resumed = start_next_run(runs)
    assert (resumed.id, resumed.history) == (run.id, HISTORY)
    assert run_status(runs, run) == RunStatus.RUNNING
    assert runs.list_runs(task_id, 10)["total"] == 1

    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    assert runs.get_history(run.id) is None
    assert start_next_run(runs).task_id != task_id


def test_an_interrupted_task_is_locked_until_it_continues(tasks, runs, make_due):
    task_id = tasks.create_task(HOURLY)
    make_due(task_id)
    run = interrupt(runs)
    make_due(task_id)
    assert not tasks.delete_task(task_id)
    assert not tasks.retry_task(task_id)
    # Its due time doesn't start another run
    assert start_next_run(runs).id == run.id
    assert start_next_run(runs) is None


def test_a_cancelled_interrupted_run_ends_when_the_worker_starts(tasks, runs):
    task_id = tasks.create_task(REQUEST)
    run = interrupt(runs)
    assert tasks.cancel_task(task_id)
    assert run_status(runs, run) == RunStatus.CANCELLING
    assert start_next_run(runs) is None
    task_service(runs).recover_runs(max_interruptions=3)
    assert run_status(runs, run) == RunStatus.CANCELLED


def test_recovering_interrupts_running_runs_until_the_limit(tasks, runs):
    tasks.create_task(REQUEST)
    run = start_next_run(runs)
    for interruptions in (1, 2):
        task_service(runs).recover_runs(max_interruptions=3)
        assert runs.get_run(run.id)["interruptions"] == interruptions
        assert run_status(runs, run) == RunStatus.INTERRUPTED
        assert start_next_run(runs).id == run.id
    # Such as a run that keeps crashing the worker
    task_service(runs).recover_runs(max_interruptions=3)
    assert run_status(runs, run) == RunStatus.FAILED
    assert runs.get_run(run.id)["result"] == (
        "Stopped after the worker was interrupted 3 times during this run"
    )


def test_interrupting_a_finished_run_does_nothing(tasks, runs):
    tasks.create_task(REQUEST)
    run = start_next_run(runs)
    task_service(runs).finish_run(run.id, RunStatus.SUCCESS, "done")
    task_service(runs).interrupt_run(run.id)
    assert run_status(runs, run) == RunStatus.SUCCESS
    assert runs.get_logs(run.id) == []


def test_a_run_saves_its_history_at_each_step(tasks, runs):
    class Agent:
        def tokens(self):
            return TokenUsage()

        def start(self, is_stopping, save_history):
            for step in range(2):
                save_history([{"step": step}])
                seen.append(runs.get_history(run.id))
                yield {"type": "ai", "content": "done"}

    seen = []
    tasks.create_task(REQUEST)
    run = start_next_run(runs)
    do_run(run, Agent(), task_service(runs))
    assert seen == [[{"step": 0}], [{"step": 1}]]
    assert runs.get_history(run.id) is None


def test_sigterm_interrupts_the_current_run(tasks, runs, tmp_path, monkeypatch):
    killed = []
    monkeypatch.setattr(worker.os, "killpg", lambda *args: killed.append(args))
    tasks.create_task(REQUEST)
    run = start_next_run(runs)
    the_worker = worker.Worker(task_service(runs), worker_config(tmp_path / "x.db"))

    class Agent:
        def tokens(self):
            return TokenUsage()

        def start(self, is_stopping, save_history):
            the_worker._terminate()
            yield {"type": "ai", "content": "done"}

    monkeypatch.setattr(worker.Worker, "_create_agent", lambda self, run: Agent())
    the_worker.do_run(run)
    assert killed
    # The run finished before the kill in this test, so it isn't interrupted anymore
    assert [log["type"] for log in runs.get_logs(run.id)] == ["interrupted", "ai"]
    the_worker._terminate()
    assert len(killed) == 2


def test_a_continued_agent_answers_interrupted_tool_calls(tmp_path, monkeypatch):
    seen = []

    class Model(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, *args, **kwargs):
            seen.append(messages)
            return super()._generate(messages, *args, **kwargs)

    monkeypatch.setattr(
        "capri.core.agent.task.create_chat_model",
        lambda *args, **kwargs: Model(messages=iter([AIMessage("Done")])),
    )
    call = {"name": "run_command", "args": {"command": "ls"}, "id": "call"}
    # As backend-go saves it
    history = to_history([HumanMessage("Task"), AIMessage("", tool_calls=[call])])
    saved = []
    agent = TaskAgent(
        "task",
        "run",
        "model",
        ["owner/repo"],
        "Fix",
        endpoint=Endpoint(url="http://localhost", token="x"),
        context_window=32_768,
        git_helper=None,  # ty: ignore[invalid-argument-type]
        sandbox_provider=WorkspaceSandboxProvider(tmp_path),
        history=history,
    )
    logs = list(agent.start(save_history=saved.append))

    *_, tool, resume = seen[0]
    assert isinstance(tool, ToolMessage)
    assert (tool.tool_call_id, tool.status) == ("call", "error")
    assert resume.text == RESUME_PROMPT
    # Only new messages, without the system prompt
    assert [log["type"] for log in logs] == ["tool", "human", "ai"]
    assert logs[-1]["content"] == "Done"
    assert [m["role"] for m in saved[-1]] == [
        "user",
        "assistant",
        "tool",
        "user",
        "assistant",
    ]
