import pytest
from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from test_context_middleware import CONTEXT_WINDOW, TASK, FakeModel, big_output

from loom_code.core.agent.log import MessageLogger
from loom_code.core.agent.middleware import create_context_middleware
from loom_code.core.agent.task import TaskAgent
from loom_code.core.sandbox.workspace import WorkspaceSandboxProvider
from loom_code.core.settings.dto import LLMConfig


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
        "loom_code.core.agent.task.init_chat_model",
        lambda **kwargs: Model(messages=iter([AIMessage("", tool_calls=[call])])),
    )
    agent = TaskAgent(
        "task",
        "model",
        ["owner/repo"],
        "Fix",
        llm_config=LLMConfig.model_validate(
            {"api_url": "http://localhost", "api_key": "x"}
        ),
        context_window=CONTEXT_WINDOW,
        git_helper=None,  # ty: ignore[invalid-argument-type]
        sandbox_provider=WorkspaceSandboxProvider(tmp_path),
    )
    with pytest.raises(RuntimeError, match="LLM is down"):
        logs.extend(agent.start())
    assert seen == [["system", "human"], ["system", "human", "ai", "tool"]]


def test_logs_api(client, task_store):
    assert client.get("/runs/missing/logs").status_code == 404
    task_store.logs = [{"seq": 1}, {"seq": 2}]
    assert client.get("/runs/run-id/logs").json() == [{"seq": 1}, {"seq": 2}]
    assert client.get("/runs/run-id/logs?after=1").json() == [{"seq": 2}]
    assert client.get("/runs/run-id/logs?after=-1").status_code == 422
