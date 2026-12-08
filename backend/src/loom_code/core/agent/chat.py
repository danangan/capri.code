from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final

from langchain.agents.middleware import SummarizationMiddleware
from langchain.chat_models import init_chat_model
from langchain.messages import HumanMessage, SystemMessage, ToolCall
from langchain.tools import BaseTool
from langchain_core.globals import set_debug
from langchain_core.messages import BaseMessage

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

MAX_STEP_CHARS = 300
TITLE_TIMEOUT_SECONDS = 30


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
    api_url: str
    api_key: str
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
        integration_tools: list[BaseTool] | None = None,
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
        self._context = AgentContext(
            chat_id, self._repo, git_helper, sandbox_provider, base_branch
        )
        integration_tools = integration_tools or []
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
            init_chat_model(
                model_provider="openai",
                model=model,
                base_url=config.api_url,
                api_key=config.api_key,
                default_headers=(
                    {"x-opencode-session": chat_id}
                    if "opencode" in config.api_url.lower()
                    else None
                ),
            ),
            _join_prompts(
                [prompt], sandbox_provider.instructions, integration_tools, skills
            ),
            integration_tools,
            skills,
            config.context_window,
            # Unlike a task, a chat's first message isn't always the most important
            summarization=SummarizationMiddleware,
        )

    def reply(self, messages: list[BaseMessage]) -> Iterator[Token | Step | Done]:
        """Yields the reply's text as the model writes it, and its tool calls, then
        Done"""
        for mode, chunk in self._agent.stream(
            {"messages": messages},
            context=self._context,
            stream_mode=["messages", "updates", "values"],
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

    def write_title(self, message: str, reply: str) -> str:
        """Returns the model's raw answer, which may need cleaning up."""
        chat_model = init_chat_model(
            model_provider="openai",
            model=self._model,
            base_url=self._config.api_url,
            api_key=self._config.api_key,
            timeout=TITLE_TIMEOUT_SECONDS,
            max_retries=0,
        )
        transcript = f"<user>\n{message}\n</user>\n\n<assistant>\n{reply}\n</assistant>"
        answer = chat_model.invoke(
            [SystemMessage(TITLE_PROMPT), HumanMessage(transcript)]
        )
        return str(answer.text)

    def close(self):
        """Stops the sandbox, if the agent created one. The agent can't be used after."""
        self._context.close()
