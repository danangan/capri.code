"""End-to-end evals of the task agent: each golden is a task on a fresh copy of a
fixture repo in Gitea.

    deepeval test run tests/evals/test_task_agent.py
"""

import uuid
from collections.abc import Callable

import pytest
from runner import GOLDEN_IDS, GOLDENS, evaluate
from utils.test_container import GiteaTestContainer

from loom_code.core.agent.task import TaskAgent


@pytest.mark.parametrize("golden", GOLDENS, ids=GOLDEN_IDS)
def test_task_agent(
    golden,
    gitea: GiteaTestContainer,
    make_task_agent: Callable[[str, str, str], TaskAgent],
):
    def run(repo: str, instruction: str) -> str:
        agent = make_task_agent(uuid.uuid4().hex, repo, instruction)
        return list(agent.start())[-1]["content"]

    evaluate(golden, gitea, "task-agent", run)
