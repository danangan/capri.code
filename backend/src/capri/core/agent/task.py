from collections.abc import Callable, Iterator, Sequence

from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.globals import set_debug
from langchain_core.messages import BaseMessage

from ..agent_secret.dto import SecretEnv, SecretMeta
from ..api_integration.dto import ApiIntegration
from ..llm.chat_model import create_chat_model
from ..llm.gateway import Endpoint
from ..llm.history import from_history, to_history
from ..skills.dto import Skill
from ..tasks.run_context import RunContextTools
from ..tasks.task_discovery import TaskDiscoveryTools
from .base import build_agent
from .binding import ToolBinding
from .context import AgentContext, GitHelperProtocol, SandboxProviderProtocol
from .log import MessageLogger
from .prompts import (
    RESULTS_PROMPT,
    RESUME_PROMPT,
    RUN_CONTEXT_PROMPT,
    TASK_DISCOVERY_PROMPT,
    TASK_PROMPT,
    TASK_REPO_PROMPT,
    TASK_REPOS_PROMPT,
    TASK_RULES_PROMPT,
    USER_INSTRUCTIONS_END,
    USER_INSTRUCTIONS_START,
    fill_prompt,
    join_prompts,
    secrets_prompt_for,
)
from .signature import task_run_signature
from .tools.tools import (
    RUN_CONTEXT_TOOL,
    TASK_DISCOVERY_TOOL,
    create_task_tools,
    has_tool,
)
from .usage import TokenCounter, TokenUsage

# LangGraph's step limit. A task stops at its timeout instead.
RECURSION_LIMIT = 1 << 30


class TaskAgent:
    """Does a task in the background, with no one to ask. Its instructions can be the
    user's own. One for each run."""

    def __init__(
        self,
        task_id: str,
        run_id: str,
        model: str,
        repos: list[str],
        instruction: str,
        endpoint: Endpoint,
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
        tools: Sequence[ToolBinding] | None = None,
        secrets: Sequence[SecretEnv] = (),
        secret_metas: Sequence[SecretMeta] = (),
        signature_ids: bool = False,
        run_tools: RunContextTools | None = None,
        discovery: TaskDiscoveryTools | None = None,
    ):
        """`system_prompt` replaces the default task instructions, but not the base
        rules or task rules around them. `history` is the messages of an interrupted
        run, as llm.history saves them, which it continues. Without `tools`, it gets
        create_tools'."""
        set_debug(debug_mode)
        self.task_id = task_id
        self.run_id = run_id
        self.repos = repos
        self.repo = repos[0] if repos else ""
        text = f"Task:\n{instruction}"
        if repos:
            label = "Repository" if len(repos) == 1 else "Repositories"
            text = f"{label}: {', '.join(repos)}\n\n{text}"
        self.messages: list[BaseMessage] = [HumanMessage(text)]
        # Logged before it was interrupted
        self.logged: list[dict] = []
        if history is not None:
            self.logged = history
            self.messages = resume_messages(from_history(history))
        base_urls = {
            "git_base_url": git_base_url or "https://github.com",
            "api_base_url": api_base_url or "https://api.github.com",
        }
        # Each run needs its own session, as it does its own folder and VM
        chat_model = create_chat_model(endpoint, model, run_id)
        if tools is None:
            tools = create_task_tools(
                chat_model,
                context_window,
                api_integrations,
                skills,
                secret_metas,
                run_tools,
                discovery,
            )
        end = []
        # Only the agent with the tools is told about them
        if has_tool(tools, RUN_CONTEXT_TOOL):
            end.append(RUN_CONTEXT_PROMPT)
        if has_tool(tools, TASK_DISCOVERY_TOOL):
            end.append(TASK_DISCOVERY_PROMPT)
        end += [
            RESULTS_PROMPT,
            secrets_prompt_for(sandbox_provider, secrets),
            task_run_signature(task_id, run_id, signature_ids),
        ]
        self.system_prompt = join_prompts(
            create_task_prompt(system_prompt, repos, base_urls),
            sandbox_provider.instructions,
            api_integrations,
            skills,
            end,
        )
        # The run's ID, not the task's, since each run needs its own folder and VM
        self.context = AgentContext(run_id, self.repo, git_helper, sandbox_provider)
        # A finished task's VM is stopped, not deleted, so the run can be retried with
        # its files still there. The cleanup worker deletes it after long enough.
        self.context.retain_sandbox = True
        self.context.secrets = list(secrets)
        self.context.secret_metas = list(secret_metas)
        self._counter = TokenCounter()
        self._agent = build_agent(
            chat_model, self.system_prompt, tools, context_window, keep_first=True
        )

    def tokens(self) -> TokenUsage:
        """What the agent used since it was made, not since the run started."""
        return self._counter.tokens

    def start(
        self,
        is_stopping: Callable[[], bool] = lambda: False,
        save_history: Callable[[list[dict]], None] = lambda _: None,
    ) -> Iterator[dict]:
        """Yields a log of the whole system prompt, then one of each message as it's
        added. The last is the agent's final message. Stops at the next step if
        is_stopping becomes true. Passes the messages, as llm.history saves them, to
        save_history after each step, to continue from if it's interrupted. A
        continued run only logs new messages."""
        logger = MessageLogger()
        if self.logged:
            logger.mark(self.logged)
        else:
            yield {"type": "system", "content": self.system_prompt}
        try:
            save_history(to_history(self.messages))
            for state in self._agent.stream(
                {"messages": self.messages},
                context=self.context,
                stream_mode="values",
                config={
                    "callbacks": [self._counter],
                    "recursion_limit": RECURSION_LIMIT,
                },
            ):
                self.messages = state["messages"]
                history = to_history(self.messages)
                yield from logger.new_logs(history)
                save_history(history)
                if is_stopping():
                    break
        finally:
            self.context.close()


def create_task_prompt(
    custom: str | None, repos: list[str], base_urls: dict[str, str]
) -> list[str]:
    if custom is None:
        instructions = TASK_PROMPT
    else:
        # Not formatted, since it can have braces
        instructions = USER_INSTRUCTIONS_START + custom.strip() + USER_INSTRUCTIONS_END
    parts = [instructions, TASK_RULES_PROMPT]
    if len(repos) > 1:
        parts.append(
            fill_prompt(TASK_REPOS_PROMPT, {"repos": ", ".join(repos), **base_urls})
        )
    elif repos:
        parts.append(fill_prompt(TASK_REPO_PROMPT, {"repo": repos[0], **base_urls}))
    return parts


def resume_messages(messages: list[BaseMessage]) -> list[BaseMessage]:
    """Answers the tool calls that were interrupted, since the model needs a result for
    each, and tells it the run continues."""
    answered = {
        m.tool_call_id
        for m in messages
        if isinstance(m, ToolMessage) and m.tool_call_id
    }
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
