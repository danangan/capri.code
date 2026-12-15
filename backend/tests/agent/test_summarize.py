"""Ports of backend-go's summarize_test.go and task_test.go."""

from langchain.messages import AIMessage, HumanMessage, ToolMessage
from openai_server import Reply, openai_server

from capri.core.agent.prompts import RESUME_PROMPT
from capri.core.agent.summarize import (
    MIN_SUMMARY_TOKENS,
    SUMMARY_MAX_SHARE,
    SUMMARY_NAME,
    SUMMARY_TARGET_SHARE,
    SummarizationMiddleware,
    summary_transcript,
    summary_words,
)
from capri.core.agent.task import TaskAgent
from capri.core.llm.chat_model import create_chat_model
from capri.core.sandbox.workspace import WorkspaceSandboxProvider


def test_summary_transcript_keeps_the_earlier_summary_and_the_newest_messages():
    messages = [
        AIMessage("earlier work", name=SUMMARY_NAME),
        *[ToolMessage("x" * 5000, tool_call_id=str(i)) for i in range(50)],
        HumanMessage("newest"),
    ]
    transcript = summary_transcript(messages, 20000)
    assert transcript.startswith("assistant: earlier work")
    assert transcript.endswith("user: newest\n")
    assert "earlier messages left out" in transcript
    assert len(transcript) <= 20000 + 100


def test_summary_transcript_keeps_the_newest_message_even_if_too_long():
    assert "user: only" in summary_transcript([HumanMessage("only")], 1)


def test_summarize_doesnt_split_a_tool_call_from_its_results():
    with openai_server(lambda _: Reply("the summary")) as server:
        model = create_chat_model(server.endpoint, "model", "session")
        middleware = SummarizationMiddleware(model, 4000, "", keep_first=True)
        calls = [{"id": i, "name": "run_command", "args": {}} for i in ("1", "2")]
        messages = [
            HumanMessage("the task"),
            AIMessage("a" * 3000),
            AIMessage("", tool_calls=calls),
            ToolMessage("b" * 1200, tool_call_id="1"),
            ToolMessage("c" * 900, tool_call_id="2"),
        ]
        got = middleware.summarize_if_needed(messages)
    assert got[0].text == "the task"
    assert got[1].name == SUMMARY_NAME
    assert got[1].text.endswith("the summary")
    assert isinstance(got[2], AIMessage) and len(got[2].tool_calls) == 2
    assert len(got) == 5


def test_summary_length_follows_the_context_window():
    with openai_server(lambda _: Reply("word " * 20000)) as server:
        model = create_chat_model(server.endpoint, "model", "session")
        for window in (32000, 200000):
            middleware = SummarizationMiddleware(model, window, "")
            got = middleware.summarize([HumanMessage("hi")])
            prompt = server.requests[-1]["messages"][0]["content"]
            words = window // SUMMARY_TARGET_SHARE * 3 // 4
            assert f"at most about {words} words" in prompt
            # Cut at an eighth of the window, plus the marker
            assert len(got) <= window // SUMMARY_MAX_SHARE * 2 + 100
    assert summary_words(1000) == MIN_SUMMARY_TOKENS * 3 // 4


def task_agent(endpoint, tmp_path, history=None) -> TaskAgent:
    return TaskAgent(
        "task-1",
        "run-1",
        "model",
        [],
        "Do the thing",
        endpoint,
        0,
        git_helper=None,  # ty: ignore[invalid-argument-type]
        sandbox_provider=WorkspaceSandboxProvider(tmp_path),
        history=history,
        signature_ids=True,
    )


def test_run_counts_the_usage_and_the_context(tmp_path):
    usage = {"prompt_tokens": 120, "completion_tokens": 7, "total_tokens": 127}
    with openai_server(lambda _: Reply("hi", usage=usage)) as server:
        agent = task_agent(server.endpoint, tmp_path)
        list(agent.start())
    tokens = agent.tokens()
    assert (tokens.input_tokens, tokens.output_tokens, tokens.context_tokens) == (
        120,
        7,
        127,
    )


def test_task_agent_logs_only_new_messages_on_resume(tmp_path):
    """The saved history was logged before the interruption."""
    history = [
        {"role": "user", "content": "Task:\nDo the thing"},
        {"role": "assistant", "content": "working"},
        {
            "role": "tool",
            "name": "read_file",
            "tool_call_id": "call_1",
            "content": "a.go",
        },
    ]
    with openai_server(lambda _: Reply("done")) as server:
        agent = task_agent(server.endpoint, tmp_path, history)
        logs = [f"{log['type']}:{log['content']}" for log in agent.start()]
    for entry in logs:
        assert not any(old in entry for old in ("Do the thing", "working", "a.go"))
    # The resume notice is new too, so it is logged
    assert len(logs) == 2
    assert RESUME_PROMPT in logs[0]
    assert logs[1] == "ai:done"


def test_task_agent_logs_the_system_prompt_on_a_fresh_run(tmp_path):
    with openai_server(lambda _: Reply("done")) as server:
        logs = list(task_agent(server.endpoint, tmp_path).start())
    assert logs[0]["type"] == "system"
    assert any("Do the thing" in str(log.get("content")) for log in logs)
