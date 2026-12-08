from deepeval.metrics import BaseMetric, GEval
from deepeval.models import AnthropicModel, DeepEvalBaseLLM, LocalModel
from deepeval.test_case import LLMTestCase, SingleTurnParams
from harness import PullRequestOutcome
from settings import JUDGE
from slim_trace import SlimTraceStepEfficiencyMetric, SlimTraceTaskCompletionMetric


def _create_judge() -> DeepEvalBaseLLM:
    # Not OpenAIModel: it strips the "Qwen/" from names like "Qwen/Qwen3-8B".
    model_class = AnthropicModel if JUDGE.llm_provider == "anthropic" else LocalModel
    return model_class(
        model=JUDGE.llm_model,
        api_key=JUDGE.api_key.get_secret_value(),
        base_url=JUDGE.api_base_url,
    )


judge = _create_judge()

LOOM_CODE_METRICS = [
    SlimTraceTaskCompletionMetric(model=judge, threshold=0.7),
    SlimTraceStepEfficiencyMetric(model=judge, threshold=0.5),
    GEval(
        name="Correctness",
        model=judge,
        threshold=0.7,
        evaluation_params=[
            SingleTurnParams.INPUT,
            SingleTurnParams.ACTUAL_OUTPUT,
            SingleTurnParams.EXPECTED_OUTPUT,
        ],
        evaluation_steps=[
            "If no pull request was opened, the score is 0.",
            "Check that the pull request diff implements every part of the task in the input.",
            (
                "Compare the diff with the expected output: equivalent changes in a different "
                "style are fine; missing or contradicting behavior is not."
            ),
            (
                "Penalize changes unrelated to the task, broken or removed existing behavior, "
                "and failing repository tests."
            ),
            "Reward tests added for the new behavior when the expected output asks for them.",
        ],
    ),
]


class PullRequestCheck(BaseMetric):
    """Deterministic: a PR was opened and the repo's tests pass on its branch."""

    def __init__(self, outcome: PullRequestOutcome):
        self.outcome = outcome
        # BaseMetric sets this to the type `List[SingleTurnParams]` instead of a list
        self._required_params = []  # ty: ignore[invalid-assignment]
        self.threshold = 1.0

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        if self.outcome.url is None:
            self.score, self.reason = 0.0, "No pull request was opened."
        elif not self.outcome.tests_passed:
            self.score = 0.0
            self.reason = f"Tests fail on the PR branch:\n{self.outcome.test_output}"
        else:
            self.score, self.reason = 1.0, "PR opened and tests pass."
        self.success = self.score == 1.0
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return bool(self.success)

    @property
    def __name__(self):
        return "PR Opened & Tests Pass"
