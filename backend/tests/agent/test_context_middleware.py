from typing import Any

import pytest
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain.tools import tool
from langchain_core.language_models import BaseChatModel
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from capri.core.agent.base import build_agent
from capri.core.agent.binding import ToolBinding

CONTEXT_WINDOW = 32_768
SYSTEM = "You fix bugs."
TASK = "Repository: owner/repo\nBase branch: main\n\nTask:\nFix the bug"


class FakeModel(BaseChatModel):
    """Makes `turns` rounds of tool calls, then finishes."""

    turns: int
    calls_per_turn: int = 1
    tool_name: str = "big_output"
    requests: list[Any] = Field(default_factory=list)
    summary_prompts: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if "Summarize the conversation so far" in messages[0].text:
            self.summary_prompts.append(messages[1].text)
            message = AIMessage(f"SUMMARY {len(self.summary_prompts)}")
        else:
            self.requests.append(messages)
            turn = len(self.requests)
            message = AIMessage(
                "" if turn <= self.turns else "done",
                tool_calls=[
                    {"name": self.tool_name, "args": {}, "id": f"{turn}-{i}"}
                    for i in range(self.calls_per_turn)
                ]
                if turn <= self.turns
                else [],
            )
        return ChatResult(generations=[ChatGeneration(message=message)])


big_output = ToolBinding(
    name="big_output",
    description="Return far more text than fits in the context window.",
    args_schema={"type": "object", "properties": {}},
    run_fn=lambda context, args: "HEAD" + "x" * 1_000_000 + "TAIL",
)


@tool
def file_listing() -> list[dict]:
    """Return JSON that LangChain treats as content blocks."""
    return [{"type": "file", "name": "x" * 100}] * 10_000


def run(model: FakeModel):
    agent = build_agent(
        model, SYSTEM, [big_output, file_listing], CONTEXT_WINDOW, keep_first=True
    )
    return agent.invoke({"messages": [HumanMessage(TASK)]}, {"recursion_limit": 200})


def chars(messages) -> int:
    return sum(len(m.text) for m in messages)


@pytest.mark.parametrize("calls", [1, 8])
def test_tool_output_is_capped_per_turn(calls: int):
    model = FakeModel(turns=1, calls_per_turn=calls)
    run(model)

    outputs = [m for m in model.requests[-1] if isinstance(m, ToolMessage)]
    assert len(outputs) == calls
    assert chars(outputs) < CONTEXT_WINDOW // 2 + 200 * calls
    for output in outputs:
        assert output.text.startswith("HEAD")
        assert output.text.endswith("TAIL")
        assert "characters omitted" in output.text


def test_block_like_json_output_is_capped():
    model = FakeModel(turns=1, tool_name="file_listing")
    run(model)

    output = model.requests[-1][-1]
    assert isinstance(output.content, str)
    assert len(output.content) < CONTEXT_WINDOW // 2 + 200


def test_long_runs_are_summarized_and_keep_the_task():
    model = FakeModel(turns=30)
    result = run(model)

    assert result["messages"][-1].text == "done"
    assert len(model.summary_prompts) > 1
    # The task stays as it is, so it isn't summarized
    assert not any("Fix the bug" in prompt for prompt in model.summary_prompts)
    for request in model.requests:
        assert [m.text for m in request[:2]] == [SYSTEM, TASK]
        assert [m.text for m in request].count(TASK) == 1
        # Within the window even at 3 characters per token
        assert chars(request) < CONTEXT_WINDOW * 3

        # Every tool result must still follow the call that produced it
        call_ids = set()
        for message in request:
            if isinstance(message, AIMessage):
                call_ids.update(call["id"] for call in message.tool_calls)
            elif isinstance(message, ToolMessage):
                assert message.tool_call_id in call_ids
    assert all(len(p) < CONTEXT_WINDOW * 3 for p in model.summary_prompts)
