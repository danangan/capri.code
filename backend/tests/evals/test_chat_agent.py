"""End-to-end evals of the chat agent: each golden is the first message of a chat
about a fresh copy of a fixture repo in Gitea.

    deepeval test run tests/evals/test_chat_agent.py
"""

import uuid
from collections.abc import Callable

import pytest
from langchain.messages import HumanMessage
from runner import GOLDEN_IDS, GOLDENS, evaluate
from utils.test_container import GiteaTestContainer

from loom_code.core.agent.chat import ChatAgent, Done


@pytest.mark.parametrize("golden", GOLDENS, ids=GOLDEN_IDS)
def test_chat_agent(
    golden,
    gitea: GiteaTestContainer,
    make_chat_agent: Callable[[str, str], ChatAgent],
):
    def run(repo: str, instruction: str) -> str:
        agent = make_chat_agent(uuid.uuid4().hex, repo)
        try:
            events = list(agent.reply([HumanMessage(instruction)]))
        finally:
            agent.close()
        done = next(e for e in events if isinstance(e, Done))
        return str(done.messages[-1].text)

    evaluate(golden, gitea, "chat-agent", run)
