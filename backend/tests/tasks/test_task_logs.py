import pytest
from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from shared import make_task
from test_context_middleware import CONTEXT_WINDOW, TASK, FakeModel, big_output

from capri.core.agent.log import MessageLogger
from capri.core.agent.middleware import create_context_middleware
from capri.core.agent.task import TaskAgent
from capri.core.llm import Endpoint
from capri.core.sandbox.workspace import WorkspaceSandboxProvider
from capri.core.tasks.dto import TaskStatus
from capri.core.tasks.run_store import RunStore


def contents(logs):
    return [log["content"] for log in logs]


def test_message_details():
    logs = list(
        MessageLogger().new_logs(
            [
                AIMessage(
                    [
                        {"type": "reasoning", "reasoning": "Hmm"},
                        {"type": "text", "text": "Checking"},
                    ],
                    id="1",
                    tool_calls=[{"name": "run", "args": {"command": "ls"}, "id": "a"}],
                    invalid_tool_calls=[
                        {"name": "run", "args": "{bad", "id": "b", "error": "not JSON"}
                    ],
                    usage_metadata={
                        "input_tokens": 10,
                        "output_tokens": 2,
                        "total_tokens": 12,
                    },
                ),
                ToolMessage(
                    "oops", id="2", name="run", tool_call_id="a", status="error"
                ),
            ]
        )
    )
    assert logs == [
        {
            "type": "ai",
            "content": "Checking",
            "reasoning": "Hmm",
            "tool_calls": [
                {"id": "a", "name": "run", "args": {"command": "ls"}},
                {"id": "b", "name": "run", "args": "{bad", "error": "not JSON"},
            ],
            "input_tokens": 10,
            "output_tokens": 2,
        },
        {
            "type": "tool",
            "content": "oops",
            "name": "run",
            "tool_call_id": "a",
            "failed": True,
        },
    ]


def test_summarized_messages_stay_in_the_logs_once():
    model, logs = FakeModel(turns=30), []
    agent = create_agent(
        model=model,
        tools=[big_output],
        middleware=create_context_middleware(model, CONTEXT_WINDOW),
    )
    logger = MessageLogger()
    for state in agent.stream(
        {"messages": [HumanMessage(TASK)]},
        {"recursion_limit": 200},
        stream_mode="values",
    ):
        logs.extend(logger.new_logs(state["messages"]))

    types = [log["type"] for log in logs]
    assert contents(logs).count(TASK) == 1
    assert (types.count("ai"), types.count("tool")) == (31, 30)
    assert types.count("summary") == len(model.summary_prompts) > 1


def test_agent_logs_each_step_before_the_next_one(monkeypatch, tmp_path):
    logs, seen = [], []

    class Model(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, *args, **kwargs):
            seen.append([log["type"] for log in logs])
            if len(seen) == 2:
                raise RuntimeError("LLM is down")
            return super()._generate(*args, **kwargs)

    call = {"name": "create_sandbox", "args": {}, "id": "1"}
    monkeypatch.setattr(
        "capri.core.agent.task.create_chat_model",
        lambda *args, **kwargs: Model(
            messages=iter([AIMessage("", tool_calls=[call])])
        ),
    )
    agent = TaskAgent(
        "task",
        "model",
        ["owner/repo"],
        "Fix",
        endpoint=Endpoint(url="http://localhost", token="x"),
        context_window=CONTEXT_WINDOW,
        git_helper=None,  # ty: ignore[invalid-argument-type]
        sandbox_provider=WorkspaceSandboxProvider(tmp_path),
    )
    with pytest.raises(RuntimeError, match="LLM is down"):
        logs.extend(agent.start())
    assert seen == [["system", "human"], ["system", "human", "ai", "tool"]]


def test_logs_api(client, tmp_path):
    assert client.get("/runs/missing/logs").status_code == 404
    path = tmp_path / "test.db"
    make_task(path, TaskStatus.RUNNING)
    run_store = RunStore(path)
    [run] = run_store.list_unfinished_runs()
    for text in ("first", "second"):
        run_store.add_log(run["id"], {"type": "text", "text": text})
    page = client.get(f"/runs/{run['id']}/logs?limit=1&order=desc").json()
    assert page["total"] == 2
    assert [log["text"] for log in page["items"]] == ["second"]
    assert client.get(f"/runs/{run['id']}/logs?offset=-1").status_code == 422
