"""Runs a golden against an agent and grades the pull request it opens."""

import uuid
from collections.abc import Callable

from deepeval import assert_test
from deepeval.dataset import ConversationalGolden, EvaluationDataset, Golden
from deepeval.tracing import observe, update_current_trace
from harness import inspect_pull_request, seed_repo
from metrics import LOOM_CODE_METRICS, PullRequestCheck
from settings import DATASET_PATH, FIXTURES_DIR
from utils.test_container import GiteaTestContainer

RunAgent = Callable[[str, str], str]
"""Takes the repository and the instruction, and returns the agent's final message."""

_dataset = EvaluationDataset()
_dataset.add_goldens_from_json_file(file_path=str(DATASET_PATH))
GOLDENS = _dataset.goldens


def _fixture(golden: Golden | ConversationalGolden) -> str:
    return (golden.additional_metadata or {})["fixture"]


GOLDEN_IDS = [f"{_fixture(g)}-{i}" for i, g in enumerate(GOLDENS)]


def evaluate(golden: Golden, gitea: GiteaTestContainer, name: str, run_agent: RunAgent):
    """Seeds a fresh copy of the golden's fixture repo, asks the agent for a pull
    request, and asserts the metrics. `name` labels the trace."""
    fixture = _fixture(golden)
    repo = seed_repo(gitea, FIXTURES_DIR / fixture, f"{fixture}-{uuid.uuid4().hex[:8]}")

    @observe(type="agent", name=name)
    def run():
        try:
            # The metrics grade the pull request, which agents only open when asked
            final_message = run_agent(
                repo, f"{golden.input}\n\nOpen a pull request with the change."
            )
        except Exception as e:  # noqa: BLE001
            # Score the failure instead of erroring the test.
            final_message = f"Agent failed: {type(e).__name__}: {e}"
        outcome = inspect_pull_request(gitea, repo)
        update_current_trace(input=golden.input, output=outcome.render(final_message))
        return outcome

    outcome = run()
    assert_test(golden=golden, metrics=[*LOOM_CODE_METRICS, PullRequestCheck(outcome)])
