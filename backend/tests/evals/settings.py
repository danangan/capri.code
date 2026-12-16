from pathlib import Path
from typing import Literal

from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from capri.core.llm import Endpoint

EVALS_DIR = Path(__file__).parent
DATASET_PATH = EVALS_DIR / ".dataset.json"
FIXTURES_DIR = EVALS_DIR / "repo_fixtures"
ENV_FILE = EVALS_DIR.parent / ".test.env"


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_ignore_empty=True,
        extra="ignore",
        # Validation errors would otherwise print other values from the env file
        hide_input_in_errors=True,
    )


class AgentSettings(EnvSettings):
    """The LLM server of an agent being tested, instead of the one in the app."""

    # The agents only call OpenAI-compatible APIs
    llm_provider: Literal["openai"] = "openai"
    llm_model: str
    api_key: SecretStr
    api_base_url: str
    context_window: PositiveInt = 32_768

    def to_endpoint(self) -> Endpoint:
        """The server itself in place of the gateway, which takes the same requests."""
        return Endpoint(url=self.api_base_url, token=self.api_key.get_secret_value())


class TaskAgentSettings(AgentSettings):
    model_config = SettingsConfigDict(env_prefix="TASK_AGENT_")


class ChatAgentSettings(AgentSettings):
    model_config = SettingsConfigDict(env_prefix="CHAT_AGENT_")


class JudgeSettings(EnvSettings):
    model_config = SettingsConfigDict(env_prefix="EVAL_JUDGE_")

    # "openai" is any OpenAI-compatible API
    llm_provider: Literal["openai", "anthropic"]
    llm_model: str
    api_key: SecretStr
    api_base_url: str
    # Must not exceed the context size the judge's server runs with
    context_window: PositiveInt = 32_768

    @property
    def max_input_chars(self) -> int:
        """Half the window at 2 chars/token, since code tokenizes poorly. The rest is
        for the metric's prompt and the response."""
        return self.context_window


JUDGE = JudgeSettings()


def judge_env() -> dict[str, str]:
    """Env vars that point the `deepeval` CLI at the judge model."""
    api_key = JUDGE.api_key.get_secret_value()
    return {
        "USE_LOCAL_MODEL": "1",
        "LOCAL_MODEL_NAME": JUDGE.llm_model,
        "LOCAL_MODEL_API_KEY": api_key,
        "LOCAL_MODEL_BASE_URL": JUDGE.api_base_url,
    }
