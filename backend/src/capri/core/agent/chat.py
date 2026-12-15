from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from typing import Final

from langchain.agents.middleware import SummarizationMiddleware
from langchain.messages import HumanMessage, SystemMessage, ToolCall
from langchain_core.globals import set_debug
from langchain_core.messages import BaseMessage

from ..api_integration.dto import ApiIntegration
from ..llm.chat_model import create_chat_model
from ..llm.gateway import Endpoint
from ..security.redaction import redact_log
from ..skills.dto import Skill
from .base import _join_prompts, build_agent
from .context import AgentContext, GitHelperProtocol, SandboxProviderProtocol
from .prompts import (
    CHAT_NO_REPO_PROMPT,
    CHAT_PROMPT,
    CHAT_REPO_PROMPT,
    CHAT_REPOS_PROMPT,
    TITLE_PROMPT,
)
from .usage import TokenCounter, TokenUsage, usage_of

MAX_STEP_CHARS = 300
TITLE_TIMEOUT_SECONDS = 30

Confirm = Callable[[ToolCall], bool]
"""Asks the user whether a tool call can go ahead."""


def _describe(tool_call: ToolCall) -> str:
    args = " ".join(
        a for a in redact_log(tool_call["args"]).values() if isinstance(a, str)
    )
    return f"{tool_call['name']} {args}".strip()[:MAX_STEP_CHARS]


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
    ):
        set_debug(config.debug)
        base_urls = {"git_base_url": git_base_url, "api_base_url": api_base_url}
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
        prompt = self.SYSTEM_PROMPT
        if len(repos) > 1:
            prompt += CHAT_REPOS_PROMPT.format(
                repos=", ".join(repos), base_branch=base_branch, **base_urls
            )
        elif repos:
            prompt += CHAT_REPO_PROMPT.format(
                repo=self._repo, base_branch=base_branch, **base_urls
            )
        else:
            prompt += CHAT_NO_REPO_PROMPT.format(**base_urls)
        self._agent = build_agent(
            create_chat_model(config.endpoint, model, chat_id),
            _join_prompts(
                [prompt], sandbox_provider.instructions, api_integrations, skills
            ),
            api_integrations,
            skills,
            config.context_window,
            # Unlike a task, a chat's first message isn't always the most important
            summarization=SummarizationMiddleware,
        )

    def reply(self, messages: list[BaseMessage]) -> Generator[Token | Step | Done]:
        """Yields the reply's text as the model writes it, and its tool calls, then
        Done"""
        for mode, chunk in self._agent.stream(
            {"messages": messages},
            context=self._context,
            stream_mode=["messages", "updates", "values"],
            config={"callbacks": [self._counter]},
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
                        yield Step(_describe(tool_call))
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
