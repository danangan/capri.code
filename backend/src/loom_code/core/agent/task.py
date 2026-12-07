from collections.abc import Callable, Sequence

from deepeval.integrations.langchain import CallbackHandler
from langchain.messages import HumanMessage
from langchain.tools import BaseTool
from langchain_core.globals import set_debug
from langchain_core.messages import BaseMessage

from ..config import Config
from ..git.github import GitHubHelper
from ..integrations.manager import IntegrationManager
from ..integrations.registry import INTEGRATIONS
from ..integrations.store import InstanceStore
from ..llm import LLMClient
from ..sandbox.provider import create_sandbox_provider
from ..settings.models import LLMConfig
from ..settings.store import open_cipher, open_user_config_store
from ..skills.models import Skill
from ..skills.store import SkillStore
from ..variables.store import VariableStore
from .base import _join_prompts, build_agent
from .context import GitHelperProtocol, SandboxProviderProtocol, agent_context
from .log import MessageLogger, OnLog
from .middleware import TaskSummarizationMiddleware
from .model import DynamicChatModel
from .prompts import (
    RESULTS_PROMPT,
    TASK_PROMPT,
    TASK_REPO_PROMPT,
    TASK_REPOS_PROMPT,
    TASK_RULES_PROMPT,
    USER_INSTRUCTIONS_END,
    USER_INSTRUCTIONS_START,
)


class TaskAgent:
    """Does a task in the background, with no one to ask. Its instructions can be the
    user's own."""

    def __init__(
        self,
        get_llm_config: Callable[[], LLMConfig],
        get_default_model: Callable[[], str],
        context_window: int,
        git_helper: GitHelperProtocol,
        get_sandbox_provider: Callable[[], SandboxProviderProtocol],
        debug_mode: bool = False,
        git_base_url: str = "https://github.com",
        api_base_url: str = "https://api.github.com",
        get_integration_tools: Callable[[], list[BaseTool]] = list,
        get_skills: Callable[[], Sequence[Skill]] = list,
    ):
        set_debug(debug_mode)
        self._get_llm_config = get_llm_config
        self._get_default_model = get_default_model
        self._context_window = context_window
        self._base_urls = {"git_base_url": git_base_url, "api_base_url": api_base_url}
        self._git_helper = git_helper
        self._get_sandbox_provider = get_sandbox_provider
        self._get_integration_tools = get_integration_tools
        self._get_skills = get_skills

    def _resolver(
        self, model: str | Callable[[], str | None] | None
    ) -> Callable[[], str]:
        """The task's model, read on each call, or else the LLM server's default.
        Resolved late, since the server may only be reachable when it runs."""
        return lambda: (
            (model() if callable(model) else model) or self._get_default_model()
        )

    def _create_task_prompt(self, custom: str | None, repos: list[str]) -> list[str]:
        if custom is None:
            instructions = TASK_PROMPT
        else:
            # Not formatted, since it can have braces
            instructions = (
                USER_INSTRUCTIONS_START + custom.strip() + USER_INSTRUCTIONS_END
            )
        parts = [instructions, TASK_RULES_PROMPT]
        if len(repos) > 1:
            parts.append(
                TASK_REPOS_PROMPT.format(repos=", ".join(repos), **self._base_urls)
            )
        elif repos:
            parts.append(TASK_REPO_PROMPT.format(repo=repos[0], **self._base_urls))
        return parts

    def start_task(
        self,
        task_id: str,
        instruction: str,
        repo: str | None,
        model: str | Callable[[], str | None] | None = None,
        system_prompt: str | None = None,
        on_log: OnLog = lambda log: None,
        repos: list[str] | None = None,
        is_stopping: Callable[[], bool] = lambda: False,
    ) -> str:
        """`system_prompt` replaces the default task instructions, but not the base
        rules or task rules around them. Calls on_log with the whole system prompt and
        each message as it's added. Stops at the next step if is_stopping becomes
        true."""
        repos = repos or ([repo] if repo else [])
        # Used for the whole task, even if the settings change
        sandbox_provider = self._get_sandbox_provider()
        integration_tools = self._get_integration_tools()
        skills = self._get_skills()
        full_prompt = _join_prompts(
            self._create_task_prompt(system_prompt, repos),
            sandbox_provider.instructions,
            integration_tools,
            skills,
            end=[RESULTS_PROMPT],
        )
        agent = build_agent(
            DynamicChatModel(
                resolver=self._resolver(model),
                get_llm_config=self._get_llm_config,
                session_id=task_id,
            ),
            full_prompt,
            integration_tools,
            skills,
            self._context_window,
            has_repo=bool(repos),
            summarization=TaskSummarizationMiddleware,
        )
        text = f"Task:\n{instruction}"
        if repos:
            label = "Repository" if len(repos) == 1 else "Repositories"
            text = f"{label}: {', '.join(repos)}\n\n{text}"
        message = HumanMessage(text)
        on_log({"type": "system", "content": full_prompt})
        message_logger = MessageLogger(on_log)
        messages: list[BaseMessage] = [message]
        with agent_context(
            task_id, repo or "", self._git_helper, sandbox_provider
        ) as context:
            for state in agent.stream(
                {"messages": messages},
                context=context,
                config={"callbacks": [CallbackHandler()]},
                stream_mode="values",
            ):
                messages = state["messages"]
                message_logger.log(messages)
                if is_stopping():
                    break
        return str(messages[-1].text)


def create(config: Config) -> TaskAgent:
    user_config_store = open_user_config_store(config.database_path)
    integration_manager = IntegrationManager(
        INTEGRATIONS,
        InstanceStore(config.database_path),
        VariableStore(config.database_path, open_cipher(config.database_path)),
    )
    return TaskAgent(
        get_llm_config=user_config_store.get_llm,
        get_default_model=LLMClient(user_config_store.get_llm).get_default_model,
        git_helper=GitHubHelper(
            user_config_store.get_github, config.gh_author_name, config.gh_author_email
        ),
        context_window=config.llm_context_window,
        get_sandbox_provider=lambda: create_sandbox_provider(user_config_store),
        debug_mode=config.debug,
        get_integration_tools=integration_manager.create_tools,
        get_skills=SkillStore(config.database_path).list_enabled,
    )
