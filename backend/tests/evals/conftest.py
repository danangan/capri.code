import uuid
from collections.abc import Callable

import pytest
from git_helper import GiteaHelper
from harness import BASE_BRANCH, OWNER
from settings import ChatAgentSettings, TaskAgentSettings
from utils.test_container import GiteaTestContainer

from capri.core.agent.chat import ChatAgent, ChatAgentConfig
from capri.core.agent.task import TaskAgent
from capri.core.sandbox.lima import LimaSandboxProvider

# Fixture repos are agent inputs, not tests of this project.
collect_ignore = ["repo_fixtures"]


@pytest.fixture(scope="session")
def gitea():
    with GiteaTestContainer() as container:
        yield container


@pytest.fixture(scope="session")
def forge(gitea: GiteaTestContainer) -> dict:
    """What an agent needs to use Gitea in place of GitHub."""
    port = gitea.get_url().rsplit(":", 1)[1]
    # git runs inside the Lima VM, the API calls run on the host
    git_base_url = f"http://host.lima.internal:{port}"
    return {
        "git_helper": GiteaHelper(gitea, OWNER, git_base_url),
        "git_base_url": git_base_url,
        "api_base_url": f"{gitea.get_url()}/api/v1",
    }


@pytest.fixture(scope="session")
def make_task_agent(forge: dict) -> Callable[[str, str, str], TaskAgent]:
    """Makes a task agent for a run of an instruction on a repository."""
    settings = TaskAgentSettings()

    def make(task_id: str, repo: str, instruction: str) -> TaskAgent:
        return TaskAgent(
            task_id,
            # Each run has its own sandbox
            uuid.uuid4().hex,
            settings.llm_model,
            [repo],
            instruction,
            endpoint=settings.to_endpoint(),
            context_window=settings.context_window,
            # Always isolated, whatever the app's sandbox setting
            sandbox_provider=LimaSandboxProvider(),
            signature_ids=True,
            **forge,
        )

    return make


@pytest.fixture(scope="session")
def make_chat_agent(forge: dict) -> Callable[[str, str], ChatAgent]:
    """Makes a chat agent for a chat about a repository. Close it after use."""
    settings = ChatAgentSettings()
    config = ChatAgentConfig(
        context_window=settings.context_window,
        endpoint=settings.to_endpoint(),
    )

    def make(chat_id: str, repo: str) -> ChatAgent:
        return ChatAgent(
            chat_id,
            [repo],
            BASE_BRANCH,
            settings.llm_model,
            config=config,
            sandbox_provider=LimaSandboxProvider(),
            signature_ids=True,
            **forge,
        )

    return make
