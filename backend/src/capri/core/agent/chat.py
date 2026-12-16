from collections.abc import Generator, Sequence
from dataclasses import dataclass
from typing import Final

from langchain.messages import HumanMessage, SystemMessage, ToolCall
from langchain_core.globals import set_debug
from langchain_core.messages import BaseMessage

from ..agent_secret.dto import SecretEnv, SecretMeta
from ..api_integration.dto import ApiIntegration
from ..llm.chat_model import create_chat_model
from ..llm.gateway import Endpoint
from ..security.redaction import redact, redact_values
from ..skills.dto import Skill
from ..tasks.task_discovery import TaskDiscoveryTools
from ..tasks.task_tools import TaskTools
from .base import build_agent
from .binding import ToolBinding
from .context import AgentContext, GitHelperProtocol, SandboxProviderProtocol
from .middleware import Confirm, secret_values
from .prompts import (
    CHAT_NO_REPO_PROMPT,
    CHAT_PROMPT,
    CHAT_REPO_PROMPT,
    CHAT_REPOS_PROMPT,
    TASK_DISCOVERY_PROMPT,
    TASK_TOOLS_PROMPT,
    TITLE_PROMPT,
    fill_prompt,
    join_prompts,
    secrets_prompt_for,
)
from .signature import chat_signature
from .task import RECURSION_LIMIT
from .tools.tools import TASK_DISCOVERY_TOOL, TASK_TOOL, create_chat_tools, has_tool
from .usage import TokenCounter, TokenUsage, usage_of

MAX_STEP_CHARS = 300
TITLE_TIMEOUT_SECONDS = 30


def describe_call(tool_call: ToolCall, secrets: list[str]) -> str:
    """The step a chat shows for a tool call, without secrets."""
    args = " ".join(a for a in tool_call["args"].values() if isinstance(a, str))
    description = redact_values(f"{tool_call['name']} {args}".strip(), secrets)
    return redact(description)[:MAX_STEP_CHARS]


@dataclass(frozen=True)
class Token:
    """Part of the reply's text"""

    text: str


@dataclass(frozen=True)
class Step:
    """A tool call"""

    description: str


@dataclass(frozen=True)
class Done:
    messages: list[BaseMessage]
    """With the reply added. They may have been summarized."""


@dataclass(frozen=True)
class ChatAgentConfig:
    context_window: int
    endpoint: Endpoint
    debug: bool = False


class ChatAgent:
    """A LangChain agent for a chat, with the chat's settings. Its sandbox lasts until
    close, across replies. Its system prompt is fixed: the user can't change it,
    unlike a task's instructions."""

    SYSTEM_PROMPT: Final = CHAT_PROMPT

    def __init__(
        self,
        chat_id: str,
        repos: list[str],
        base_branch: str | None,
        model: str,
        config: ChatAgentConfig,
        git_helper: GitHelperProtocol,
        sandbox_provider: SandboxProviderProtocol,
        api_integrations: Sequence[ApiIntegration] = (),
        skills: Sequence[Skill] = (),
        git_base_url: str = "https://github.com",
        api_base_url: str = "https://api.github.com",
        tools: Sequence[ToolBinding] | None = None,
        secrets: Sequence[SecretEnv] = (),
        secret_metas: Sequence[SecretMeta] = (),
        signature_ids: bool = False,
        task_tools: TaskTools | None = None,
        discovery: TaskDiscoveryTools | None = None,
    ):
        """Without `tools`, it gets create_chat_tools', with `task_tools` and
        `discovery`."""
        set_debug(config.debug)
        base_urls = {
            "git_base_url": git_base_url or "https://github.com",
            "api_base_url": api_base_url or "https://api.github.com",
        }
        self._chat_id = chat_id
        self._repo = repos[0] if repos else ""
        self._base_branch = base_branch
        self._model = model
        self._config = config
        self._counter = TokenCounter()
        self.confirm: Confirm | None = None
        """Set for each reply, by the chat service, for tools that ask first."""
        self._context = AgentContext(
            chat_id, self._repo, git_helper, sandbox_provider, base_branch
        )
        self._context.secrets = list(secrets)
        self._context.secret_metas = list(secret_metas)
        prompt = self.SYSTEM_PROMPT
        branch = {"base_branch": base_branch or ""}
        if len(repos) > 1:
            prompt += fill_prompt(
                CHAT_REPOS_PROMPT, {"repos": ", ".join(repos), **branch, **base_urls}
            )
        elif repos:
            prompt += fill_prompt(
                CHAT_REPO_PROMPT, {"repo": self._repo, **branch, **base_urls}
            )
        else:
            prompt += fill_prompt(CHAT_NO_REPO_PROMPT, base_urls)
        chat_model = create_chat_model(config.endpoint, model, chat_id)
        if tools is None:
            tools = create_chat_tools(
                chat_model,
                config.context_window,
                api_integrations,
                skills,
                secret_metas,
                task_tools,
                discovery,
            )
        end = []
        # Only the agent with the tools is told about them
        if has_tool(tools, TASK_TOOL):
            end.append(TASK_TOOLS_PROMPT)
        if has_tool(tools, TASK_DISCOVERY_TOOL):
            end.append(TASK_DISCOVERY_PROMPT)
        end += [
            secrets_prompt_for(sandbox_provider, secrets),
            chat_signature(chat_id, signature_ids),
        ]
        self.system_prompt = join_prompts(
            [prompt], sandbox_provider.instructions, api_integrations, skills, end
        )
        self._agent = build_agent(
            chat_model,
            self.system_prompt,
            tools,
            config.context_window,
            # Unlike a task, a chat's first message isn't always the most important
            keep_first=False,
            confirm=lambda: self.confirm,
        )

    def reply(self, messages: list[BaseMessage]) -> Generator[Token | Step | Done]:
        """Yields the reply's text as the model writes it, and its tool calls, then
        Done"""
        for mode, chunk in self._agent.stream(
            {"messages": messages},
            context=self._context,
            stream_mode=["messages", "updates", "values"],
            config={"callbacks": [self._counter], "recursion_limit": RECURSION_LIMIT},
        ):
            if mode == "messages":
                message, metadata = chunk
                # Not the summaries, which middleware writes with the model
                if metadata.get("langgraph_node") == "model" and message.text:
                    yield Token(message.text)
            elif mode == "values":
                messages = chunk["messages"]
            else:
                for message in (chunk.get("model") or {}).get("messages", []):
                    for tool_call in getattr(message, "tool_calls", []):
                        yield Step(
                            describe_call(tool_call, secret_values(self._context))
                        )
        yield Done(messages)

    def tokens(self) -> TokenUsage:
        """What the agent used since it was made."""
        return self._counter.tokens

    def write_title(self, message: str, reply: str) -> tuple[str, TokenUsage]:
        """Returns the model's raw answer, which may need cleaning up, and its usage."""
        chat_model = create_chat_model(
            self._config.endpoint,
            self._model,
            self._chat_id,
            timeout=TITLE_TIMEOUT_SECONDS,
            max_retries=0,
        )
        transcript = f"<user>\n{message}\n</user>\n\n<assistant>\n{reply}\n</assistant>"
        answer = chat_model.invoke(
            [SystemMessage(TITLE_PROMPT), HumanMessage(transcript)]
        )
        return str(answer.text), usage_of(answer)

    def close(self):
        """Stops the sandbox, if the agent created one. The agent can't be used after."""
        self._context.close()
