"""How the agent answers tool calls that can't run, and the gateway model's streaming."""

from typing import Any

import pytest
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.language_models import BaseChatModel
from langchain_core.outputs import ChatGeneration, ChatResult
from openai_server import Reply, openai_server
from pydantic import Field

from capri.core.agent.base import build_agent
from capri.core.agent.binding import ToolBinding
from capri.core.llm import chat_model
from capri.core.llm.chat_model import create_chat_model

SYSTEM = "You help."


class Scripted(BaseChatModel):
    """Answers with `first`, then "done"."""

    first: AIMessage
    requests: list[Any] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.requests.append(messages)
        message = self.first if len(self.requests) == 1 else AIMessage("done")
        return ChatResult(generations=[ChatGeneration(message=message)])


ran: list[dict] = []
change = ToolBinding(
    name="change",
    description="Change something.",
    args_schema={"type": "object", "properties": {"what": {"type": "string"}}},
    run_fn=lambda context, args: ran.append(args) or "changed",
    needs_confirmation=True,
)


def call(name: str, args: dict | None = None) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args or {}, "id": "1"}])


def tool_result(first: AIMessage, confirm=None) -> ToolMessage:
    ran.clear()
    agent = build_agent(
        Scripted(first=first), SYSTEM, [change], 32_768, confirm=lambda: confirm
    )
    messages = agent.invoke({"messages": [HumanMessage("go")]})["messages"]
    [result] = [m for m in messages if isinstance(m, ToolMessage)]
    assert messages[-1].text == "done"
    return result


def test_an_unknown_tool_is_an_error_the_model_sees():
    result = tool_result(call("nope"))
    assert result.text == "Error: there's no tool called nope"
    assert result.status == "error"


def test_arguments_that_arent_json_are_an_error_the_model_sees():
    invalid = AIMessage(
        "",
        invalid_tool_calls=[
            {
                "name": "change",
                "args": '{"what": ',
                "id": "1",
                "error": "unexpected end",
                "type": "invalid_tool_call",
            }
        ],
    )
    result = tool_result(invalid)
    assert result.text.startswith("Error: the arguments aren't valid JSON")
    assert not ran


@pytest.mark.parametrize(
    "confirm, output",
    [
        (lambda _: True, "changed"),
        (
            lambda _: False,
            "The user cancelled this action. Don't try it again unless the user asks.",
        ),
    ],
)
def test_a_tool_runs_only_once_the_user_confirms(confirm, output):
    result = tool_result(call("change", {"what": "x"}), confirm)
    assert result.text == output
    assert bool(ran) == (output == "changed")


def test_without_a_way_to_confirm_the_tool_runs():
    assert tool_result(call("change")).text == "changed"


def test_a_failed_confirmation_is_an_error():
    def confirm(_):
        raise RuntimeError("the chat closed")

    result = tool_result(call("change"), confirm)
    assert result.text == "Error: the chat closed"
    assert not ran


@pytest.mark.parametrize("streaming", [False, True])
def test_the_models_reasoning_is_kept(streaming):
    with openai_server(lambda _: Reply("hi", reasoning="thinking")) as server:
        model = create_chat_model(server.endpoint, "model", "session")
        model.streaming = streaming
        message = model.invoke("hello")
    assert message.text == "hi"
    assert message.additional_kwargs["reasoning"] == "thinking"


def test_a_stream_whose_connection_died_is_sent_again(monkeypatch):
    monkeypatch.setattr(chat_model, "TRANSIENT_RETRY_DELAY_SECONDS", 0)
    answers = iter([Reply(drop=True), Reply("hi")])
    with openai_server(lambda _: next(answers)) as server:
        model = create_chat_model(server.endpoint, "model", "session", max_retries=0)
        chunks = list(model.stream("hello"))
    assert "".join(str(chunk.content) for chunk in chunks) == "hi"
    assert len(server.requests) == 2


def test_a_stream_is_sent_at_most_four_times(monkeypatch):
    monkeypatch.setattr(chat_model, "TRANSIENT_RETRY_DELAY_SECONDS", 0)
    with openai_server(lambda _: Reply(drop=True)) as server:
        model = create_chat_model(server.endpoint, "model", "session", max_retries=0)
        with pytest.raises(Exception):  # noqa: B017
            list(model.stream("hello"))
    assert len(server.requests) == chat_model.TRANSIENT_RETRIES + 1
