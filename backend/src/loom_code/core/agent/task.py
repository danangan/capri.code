from collections.abc import Callable, Iterator, Sequence

from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.globals import set_debug
from langchain_core.messages import BaseMessage, messages_from_dict, messages_to_dict

from ..api_integration.dto import ApiIntegration
from ..settings.dto import LLMConfig
from ..skills.dto import Skill
from .base import _join_prompts, build_agent
from .context import GitHelperProtocol, SandboxProviderProtocol, agent_context
from .log import MessageLogger
from .middleware import TaskSummarizationMiddleware
from .prompts import (
    RESULTS_PROMPT,
    RESUME_PROMPT,
    TASK_PROMPT,
    TASK_REPO_PROMPT,
    TASK_REPOS_PROMPT,
    TASK_RULES_PROMPT,
    USER_INSTRUCTIONS_END,
    USER_INSTRUCTIONS_START,
)


class TaskAgent:
    """Does a task in the background, with no one to ask. Its instructions can be the
    user's own. One for each run."""

    def __init__(
        self,
        task_id: str,
        model: str,
        repos: list[str],
        instruction: str,
        llm_config: LLMConfig,
        context_window: int,
        git_helper: GitHelperProtocol,
        sandbox_provider: SandboxProviderProtocol,
        system_prompt: str | None = None,
        debug_mode: bool = False,
        git_base_url: str = "https://github.com",
        api_base_url: str = "https://api.github.com",
        api_integrations: Sequence[ApiIntegration] = (),
        skills: Sequence[Skill] = (),
        history: list[dict] | None = None,
    ):
        """`system_prompt` replaces the default task instructions, but not the base
        rules or task rules around them. `history` is the messages of an interrupted
        run, which it continues."""
        set_debug(debug_mode)
        self._task_id = task_id
        self._repo = repos[0] if repos else ""
        text = f"Task:\n{instruction}"
        if repos:
            label = "Repository" if len(repos) == 1 else "Repositories"
            text = f"{label}: {', '.join(repos)}\n\n{text}"
        self._messages: list[BaseMessage] = [HumanMessage(text)]
        # Logged before it was interrupted
        self._logged: list[BaseMessage] = []
        if history is not None:
            self._logged = messages_from_dict(history)
            self._messages = _resume(self._logged)
        self._base_urls = {"git_base_url": git_base_url, "api_base_url": api_base_url}
        self._git_helper = git_helper
        self._sandbox_provider = sandbox_provider
        self._system_prompt = _join_prompts(
            self._create_task_prompt(system_prompt, repos),
            sandbox_provider.instructions,
            api_integrations,
            skills,
            end=[RESULTS_PROMPT],
        )
        self._agent = build_agent(
            init_chat_model(
                model_provider="openai",
                model=model,
                base_url=llm_config.api_url,
                api_key=llm_config.api_key.get_secret_value(),
                default_headers=(
                    {"x-opencode-session": task_id}
                    if "opencode" in (llm_config.api_url or "").lower()
                    else None
                ),
            ),
            self._system_prompt,
            api_integrations,
            skills,
            context_window,
            summarization=TaskSummarizationMiddleware,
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

    def start(
        self,
        is_stopping: Callable[[], bool] = lambda: False,
        save_history: Callable[[list[dict]], None] = lambda _: None,
    ) -> Iterator[dict]:
        """Yields a log of the whole system prompt, then one of each message as it's
        added. The last is the agent's final message. Stops at the next step if
        is_stopping becomes true. Passes the messages to save_history after each step,
        to continue from if it's interrupted. A continued run only logs new messages."""
        message_logger = MessageLogger()
        if self._logged:
            list(message_logger.new_logs(self._logged))
        else:
            yield {"type": "system", "content": self._system_prompt}
        with agent_context(
            self._task_id, self._repo, self._git_helper, self._sandbox_provider
        ) as context:
            save_history(messages_to_dict(self._messages))
            for state in self._agent.stream(
                {"messages": self._messages}, context=context, stream_mode="values"
            ):
                yield from message_logger.new_logs(state["messages"])
                save_history(messages_to_dict(state["messages"]))
                if is_stopping():
                    break


def _resume(messages: list[BaseMessage]) -> list[BaseMessage]:
    """Answers the tool calls that were interrupted, since the model needs a result for
    each, and tells it the run continues."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    resumed: list[BaseMessage] = []
    for message in messages:
        resumed.append(message)
        if isinstance(message, AIMessage):
            resumed += [
                ToolMessage(
                    "Interrupted: the worker stopped while this was running, so it may"
                    " or may not have taken effect.",
                    tool_call_id=call["id"],
                    name=call["name"],
                    status="error",
                )
                for call in message.tool_calls
                if call["id"] not in answered
            ]
    return [*resumed, HumanMessage(RESUME_PROMPT)]
