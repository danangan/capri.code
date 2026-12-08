from collections.abc import Callable
from pathlib import Path

import pytest
from git_helper import GiteaHelper
from harness import OWNER
from loom_code.tests.utils.test_container import GiteaTestContainer
from settings import AgentLLMSettings

from loom_code.core.agent.task import TaskAgent
from loom_code.core.config import Config
from loom_code.core.llm import LLMClient
from loom_code.core.sandbox.lima import LimaSandboxProvider
from loom_code.core.settings.store import UserConfigStore, open_user_config_store

# Fixture repos are agent inputs, not tests of this project.
collect_ignore = ["repo_fixtures"]


@pytest.fixture(scope="session")
def gitea():
    with GiteaTestContainer() as container:
        yield container


@pytest.fixture(scope="session")
def user_config_store(test_database_path: Path) -> UserConfigStore:
    """Has the LLM server from .env, instead of the one in the app."""
    store = open_user_config_store(test_database_path)
    store.save_llm(AgentLLMSettings().to_config())
    return store


@pytest.fixture(scope="session")
def make_agent(
    user_config_store: UserConfigStore, gitea: GiteaTestContainer
) -> Callable[[str, str, str], TaskAgent]:
    """Makes an agent for a run of an instruction on a repository."""
    config = Config()
    port = gitea.get_url().rsplit(":", 1)[1]
    # git runs inside the Lima VM, the API calls run on the host
    git_base_url = f"http://host.lima.internal:{port}"

    git_helper = GiteaHelper(gitea, OWNER, git_base_url)
    # Always isolated, whatever the app's sandbox setting
    sandbox_provider = LimaSandboxProvider()

    llm_config = user_config_store.get_llm()
    model = LLMClient(user_config_store.get_llm).get_default_model()

    def make(task_id: str, repo: str, instruction: str) -> TaskAgent:
        return TaskAgent(
            task_id,
            model,
            [repo],
            instruction,
            llm_config=llm_config,
            context_window=config.llm_context_window,
            git_helper=git_helper,
            sandbox_provider=sandbox_provider,
            git_base_url=git_base_url,
            api_base_url=f"{gitea.get_url()}/api/v1",
        )

    return make
