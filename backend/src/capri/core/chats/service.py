import hashlib
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable, Generator, Iterator
from contextlib import closing
from dataclasses import dataclass, field

from langchain.messages import AIMessage, HumanMessage
from langchain_core.messages import BaseMessage, messages_from_dict, messages_to_dict

from ..agent.chat import ChatAgent, ChatAgentConfig, Done, Step, Token
from ..agent.context import GitHelperProtocol
from ..api_integration.service import ApiIntegrationService
from ..db.store import Page, Row
from ..llm.gateway import Endpoint
from ..sandbox.provider import create_sandbox_provider, delete_sandbox
from ..security.redaction import redact
from ..settings.store import UserConfigStore
from ..skills.store import SkillStore
from .dto import MAX_TITLE_CHARS, ChatContext, ChatRepos, NewChat, ReplyStatus
from .store import ChatStore, default_title

logger = logging.getLogger(__name__)

# How long a chat's agent, and its sandbox, are kept after it was last used
AGENT_TTL_SECONDS = 60 * 60
SWEEP_SECONDS = 60
INTERRUPTED = "The app stopped before this reply finished"


class ChatBusyError(Exception):
    pass


class ChatNotFoundError(Exception):
    pass


@dataclass
class CachedAgent:
    agent: ChatAgent
    checksum: str
    """Of what the agent was built with that can change, see ChatService._checksum"""
    used_at: float


@dataclass
class _Reply:
    message: str
    steps: list[str] = field(default_factory=list)
    saved: bool = False
    """Set by whichever saves it first: the reply, or interrupt."""


class ChatService:
    """Chats with the user. A reply runs in the request, with the chat's agent. Agents
    are kept for AGENT_TTL_SECONDS after their last reply, then retired, which stops
    their sandbox. Call close when the API stops."""

    def __init__(
        self,
        chat_store: ChatStore,
        user_config_store: UserConfigStore,
        git_helper: GitHelperProtocol,
        api_integration_service: ApiIntegrationService,
        skill_store: SkillStore,
        get_context_window: Callable[[str], int],
        get_endpoint: Callable[[], Endpoint],
        debug: bool = False,
    ):
        self._chat_store = chat_store
        self._get_context_window = get_context_window
        self._get_endpoint = get_endpoint
        self._debug = debug
        self._user_config_store = user_config_store
        self._git_helper = git_helper
        self._api_integration_service = api_integration_service
        self._skill_store = skill_store
        self._lock = threading.Lock()
        self._busy: set[str] = set()
        # By chat ID, while replying
        self._replies: dict[str, _Reply] = {}
        # By chat ID. One per chat, since the sandbox ID is the chat's.
        self._agents: dict[str, CachedAgent] = {}
        self._closed = threading.Event()
        threading.Thread(target=self._sweep, daemon=True).start()

    def close(self):
        """Retires all agents"""
        self._closed.set()
        with self._lock:
            agents = [cached.agent for cached in self._agents.values()]
            self._agents.clear()
        self._retire(agents)

    def interrupt(self):
        """Saves the replies in progress as interrupted, for when the API stops. They
        stop at their next chunk."""
        with self._lock:
            replies = {
                chat_id: reply
                for chat_id, reply in self._replies.items()
                if not reply.saved
            }
            for reply in replies.values():
                reply.saved = True
        for chat_id, reply in replies.items():
            logger.warning("The reply in chat %s was interrupted", chat_id)
            try:
                self._chat_store.add_failed_reply(
                    chat_id,
                    reply.message,
                    INTERRUPTED,
                    list(reply.steps),
                    ReplyStatus.INTERRUPTED,
                )
            except Exception:
                logger.exception("Could not save the reply in chat %s", chat_id)

    def create_chat(self, chat: NewChat) -> Generator[dict]:
        """See reply"""
        chat_id = self._chat_store.create_chat(
            chat.message, chat.repos, chat.base_branch, chat.model
        )
        return self.reply(chat_id, chat.message)

    def reply(self, chat_id: str, message: str) -> Generator[dict]:
        """Replies to the message with the chat's history, as OpenAI chat.completion.chunk
        dicts, with the chat's ID added. A step in a delta is a tool call. The reply is
        saved, and the title written, before the end. Raises ChatNotFoundError, or
        ChatBusyError during another reply, before the first chunk."""
        chunks = self._stream(chat_id, message)
        # Runs the checks
        first = next(chunks)

        def all_chunks() -> Generator[dict]:
            # Unlike itertools.chain, passes close on, which stops the reply
            yield first
            yield from chunks

        return all_chunks()

    def _get_agent(self, context: ChatContext) -> ChatAgent:
        """The chat's agent, if it was used in the last AGENT_TTL_SECONDS and the chat's
        model and LLM server haven't changed since, or else a new one. Skills and API
        integrations changed in between apply after that."""
        endpoint = self._get_endpoint()

        context_window = self._get_context_window(context.model)
        checksum = self._checksum(context, endpoint, context_window)

        with self._lock:
            expired = self._pop_expired()
            cached = self._agents.get(context.chat_id)
            # The chat is replying, so _pop_expired leaves its agent
            if cached and (
                cached.checksum != checksum
                or cached.used_at <= time.monotonic() - AGENT_TTL_SECONDS
            ):
                expired.append(self._agents.pop(context.chat_id).agent)
                cached = None
        self._retire(expired)

        if cached:
            agent = cached.agent
        else:
            agent = ChatAgent(
                context.chat_id,
                context.repos or ([context.repo] if context.repo else []),
                context.base_branch,
                context.model,
                config=ChatAgentConfig(
                    context_window=context_window,
                    endpoint=endpoint,
                    debug=self._debug,
                ),
                git_helper=self._git_helper,
                sandbox_provider=create_sandbox_provider(self._user_config_store),
                api_integrations=self._api_integration_service.list_for_agent(),
                skills=self._skill_store.list_skills(),
            )
        with self._lock:
            self._agents[context.chat_id] = CachedAgent(
                agent, checksum, time.monotonic()
            )
        return agent

    def list_chats(
        self, limit: int, offset: int, search: str, has_repo: bool | None
    ) -> Page[Row]:
        return self._chat_store.list_chats(limit, offset, search, has_repo)

    def get_chat(self, chat_id: str) -> dict | None:
        return self._chat_store.get_chat(chat_id)

    def update_model(self, chat_id: str, model: str) -> dict | None:
        if not self._chat_store.update_model(chat_id, model):
            return None
        return self._chat_store.get_chat(chat_id)

    def update_repos(self, chat_id: str, repos: ChatRepos) -> dict | None:
        """The agent is rebuilt with them at the next reply."""
        if not self._chat_store.update_repos(chat_id, repos.repos, repos.base_branch):
            return None
        return self._chat_store.get_chat(chat_id)

    def rename_chat(self, chat_id: str, title: str) -> dict | None:
        if not self._chat_store.rename_chat(chat_id, title):
            return None
        return self._chat_store.get_chat(chat_id)

    def delete_chat(self, chat_id: str) -> bool:
        """Returns False if the chat doesn't exist. Raises ChatBusyError during a
        reply. Deletes the chat's sandbox: its VM and workspace folder."""
        with self._lock:
            if chat_id in self._busy:
                raise ChatBusyError
            agents = self._pop_agent(chat_id)
        self._retire(agents)
        deleted = self._chat_store.delete_chat(chat_id)
        if deleted:
            # Also without a cached agent, whose VM a crash may have left running
            try:
                delete_sandbox(chat_id)
            except Exception:
                logger.exception("Could not delete the sandbox of chat %s", chat_id)
        return deleted

    def _stream(self, chat_id: str, message: str) -> Iterator[dict]:
        with self._lock:
            if chat_id in self._busy:
                raise ChatBusyError
            self._busy.add(chat_id)
            reply = self._replies[chat_id] = _Reply(message)
        try:
            context = self._chat_store.get_context(chat_id)
            if context is None:
                raise ChatNotFoundError
            completion_id = f"chatcmpl-{uuid.uuid4().hex}"

            def chunk(delta: dict, finish_reason: str | None = None) -> dict:
                return self._chunk(context, completion_id, delta, finish_reason)

            yield chunk({"role": "assistant", "content": ""})
            yield from self._reply(context, reply, chunk)
        finally:
            with self._lock:
                self._busy.discard(chat_id)
                self._replies.pop(chat_id, None)

    def _claim(self, reply: _Reply) -> bool:
        """Whether this reply should save itself, which it can only do once."""
        with self._lock:
            claimed, reply.saved = not reply.saved, True
        return claimed

    def _reply(self, context: ChatContext, reply: _Reply, chunk) -> Iterator[dict]:
        message, steps = reply.message, reply.steps
        interrupted = {"chat_id": context.chat_id, "error": {"message": INTERRUPTED}}
        messages = (
            messages_from_dict(context.history)
            + [self._to_message(m) for m in context.new_messages]
            + [HumanMessage(message)]
        )
        try:
            agent = self._get_agent(context)
            with closing(agent.reply(messages)) as events:
                for event in events:
                    if reply.saved:
                        yield interrupted
                        return
                    yield from self._event(event, steps, chunk)
                    if isinstance(event, Done):
                        messages = event.messages
        except GeneratorExit:
            # The client disconnected
            if self._claim(reply):
                self._fail(context, message, "The reply was stopped", steps)
            raise
        except Exception as e:
            logger.exception("Chat %s failed to reply", context.chat_id)
            error = redact(str(e)) or type(e).__name__
            if self._claim(reply):
                self._fail(context, message, error, steps)
                yield {"chat_id": context.chat_id, "error": {"message": error}}
            else:
                yield interrupted
            return
        if not self._claim(reply):
            yield interrupted
            return
        content = str(messages[-1].text)
        self._chat_store.add_reply(
            context.chat_id, message, content, steps, messages_to_dict(messages)
        )
        yield chunk({}, "stop")
        if not context.history:
            first = next(
                (m["content"] for m in context.new_messages if m["role"] == "user"),
                message,
            )
            self._write_title(agent, context, first, content)

    @staticmethod
    def _event(event, steps: list[str], chunk) -> Iterator[dict]:
        if isinstance(event, Token):
            yield chunk({"content": event.text})
        elif isinstance(event, Step):
            steps.append(event.description)
            yield chunk({"step": event.description})

    def _fail(self, context: ChatContext, message: str, error: str, steps: list[str]):
        # The next reply starts with a new agent
        with self._lock:
            agents = self._pop_agent(context.chat_id)
        self._retire(agents)
        self._chat_store.add_failed_reply(context.chat_id, message, error, steps)

    def _write_title(
        self, agent: ChatAgent, context: ChatContext, message: str, content: str
    ):
        """The title still defaults to the first message unless the user renamed the
        chat"""
        try:
            title = self._clean_title(agent.write_title(message, content))
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "Couldn't write a title for chat %s: %s",
                context.chat_id,
                redact(str(e)),
            )
            return
        if title:
            self._chat_store.replace_title(
                context.chat_id, default_title(message), title
            )

    def _sweep(self):
        while not self._closed.wait(SWEEP_SECONDS):
            with self._lock:
                expired = self._pop_expired()
            self._retire(expired)

    def _pop_expired(self) -> list[ChatAgent]:
        """Leaves those of chats that are replying. Hold the lock."""
        cutoff = time.monotonic() - AGENT_TTL_SECONDS
        expired = [
            chat_id
            for chat_id, cached in self._agents.items()
            if cached.used_at <= cutoff and chat_id not in self._busy
        ]
        return [self._agents.pop(chat_id).agent for chat_id in expired]

    def _pop_agent(self, chat_id: str) -> list[ChatAgent]:
        """Hold the lock."""
        cached = self._agents.pop(chat_id, None)
        return [cached.agent] if cached else []

    @staticmethod
    def _checksum(context: ChatContext, endpoint: Endpoint, context_window: int) -> str:
        token_hash = hashlib.sha256(endpoint.token.encode()).hexdigest()
        parts = [
            context.chat_id,
            context.model,
            endpoint.url,
            token_hash,
            *context.repos,
            context.base_branch or "",
            str(context_window),
        ]
        return hashlib.sha256("\0".join(parts).encode()).hexdigest()

    @staticmethod
    def _retire(agents: list[ChatAgent]):
        """Outside the lock, since stopping a sandbox takes a while"""
        for agent in agents:
            agent.close()

    @staticmethod
    def _chunk(
        context: ChatContext,
        completion_id: str,
        delta: dict,
        finish_reason: str | None,
    ) -> dict:
        return {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": context.model,
            "chat_id": context.chat_id,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
        }

    @staticmethod
    def _to_message(message: dict) -> BaseMessage:
        if message["role"] == "user":
            return HumanMessage(message["content"])
        return AIMessage(
            f"[My reply failed: {message['content']}. Anything I did before that, such "
            "as changing files, may still be there.]"
        )

    @staticmethod
    def _clean_title(text: str) -> str:
        line = next((line for line in text.splitlines() if line.strip()), "")
        line = re.sub(r"^\s*title\s*:", "", line, flags=re.IGNORECASE)
        line = re.sub(r"[\"“”`*#]", "", line).strip().strip("'‘’").strip()
        return line[:MAX_TITLE_CHARS].strip()
