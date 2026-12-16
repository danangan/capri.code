import hashlib
import logging
import queue
import re
import threading
import time
import uuid
from collections.abc import Callable, Generator
from contextlib import closing
from dataclasses import dataclass, field

from langchain.messages import AIMessage, HumanMessage, ToolCall
from langchain_core.messages import BaseMessage

from ..agent.chat import ChatAgent, ChatAgentConfig, Done, Step, Token
from ..agent.context import GitHelperProtocol
from ..agent.usage import TokenUsage
from ..agent_secret.service import AgentSecretService
from ..api_integration.service import ApiIntegrationService
from ..db.store import Page, Row
from ..llm.gateway import Endpoint
from ..llm.history import from_history, to_history
from ..sandbox.provider import create_sandbox_provider, delete_sandbox
from ..security.redaction import redact
from ..settings.store import UserConfigStore
from ..skills.store import SkillStore
from ..tasks.service import TaskService
from ..tasks.task_discovery import TaskDiscoveryTools
from ..tasks.task_tools import TaskTools
from .dto import MAX_TITLE_CHARS, ChatContext, ChatRepos, NewChat, ReplyStatus
from .store import ChatStore, default_title

logger = logging.getLogger(__name__)

AGENT_TTL_SECONDS = 60 * 60
"""How long a chat's agent, and its sandbox, are kept after it was last used."""
SWEEP_SECONDS = 60
INTERRUPTED = "The app stopped before this reply finished"
STOPPED = "The reply was stopped"
_WAIT_SECONDS = 0.1
"""How often a confirmation that's waiting checks whether the reply stopped."""
_END = object()


class ChatBusyError(Exception):
    def __init__(self):
        super().__init__("Wait for the current reply to finish")


class ChatNotFoundError(Exception):
    def __init__(self):
        super().__init__("Chat not found")


@dataclass
class CachedAgent:
    agent: ChatAgent
    checksum: str
    """Of what the agent was built with that can change, see _checksum."""
    used_at: float


@dataclass
class _Reply:
    message: str
    steps: list[str] = field(default_factory=list)
    saved: bool = False
    """Set by whichever saves it first: the reply, interrupt, or deleting the chat."""
    stop: threading.Event = field(default_factory=threading.Event)
    """Set when the chat is deleted."""
    disconnected: threading.Event = field(default_factory=threading.Event)
    """Set when the client stops reading."""

    def cancelled(self) -> bool:
        return self.stop.is_set() or self.disconnected.is_set()


@dataclass
class _Confirmation:
    chat_id: str
    answer: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=1))


class ChatService:
    """Chats with the user. A reply runs in a thread of its own, with the chat's agent,
    and streams through a queue. Agents are kept for AGENT_TTL_SECONDS after their last
    reply, then retired, which stops their sandbox. Call close when the API stops."""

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
        task_service: TaskService | None = None,
        agent_secret_service: AgentSecretService | None = None,
    ):
        """With a task service, the agent can create, edit and read tasks. With an
        agent secret service, its sandbox gets the user's secrets."""
        self._chat_store = chat_store
        self._get_context_window = get_context_window
        self._get_endpoint = get_endpoint
        self._debug = debug
        self._user_config_store = user_config_store
        self._git_helper = git_helper
        self._api_integration_service = api_integration_service
        self._skill_store = skill_store
        self._task_service = task_service
        self._agent_secret_service = agent_secret_service
        self._lock = threading.Lock()
        # By chat ID, while replying
        self._replies: dict[str, _Reply] = {}
        # By chat ID. One per chat, since the sandbox ID is the chat's.
        self._agents: dict[str, CachedAgent] = {}
        # By confirmation ID, while a tool waits for the user
        self._confirmations: dict[str, _Confirmation] = {}
        self._closed = threading.Event()
        threading.Thread(target=self._sweep, daemon=True).start()

    def close(self):
        """Retires all agents."""
        self._closed.set()
        with self._lock:
            agents = [cached.agent for cached in self._agents.values()]
            self._agents.clear()
        _retire(agents)

    def interrupt(self):
        """Saves the replies in progress as interrupted, for when the API stops. They
        stop at their next step."""
        with self._lock:
            replies = {
                chat_id: reply
                for chat_id, reply in self._replies.items()
                if not reply.saved
            }
            for reply in replies.values():
                reply.saved = True
        for chat_id, reply in replies.items():
            logger.info("The reply was interrupted", extra={"chat": chat_id})
            try:
                self._chat_store.add_failed_reply(
                    chat_id,
                    reply.message,
                    INTERRUPTED,
                    list(reply.steps),
                    ReplyStatus.INTERRUPTED,
                )
            except Exception:
                logger.exception("Could not save the reply", extra={"chat": chat_id})

    def has_active_reply(self) -> bool:
        with self._lock:
            return bool(self._replies)

    def create_chat(self, chat: NewChat) -> Generator[dict]:
        """See reply."""
        chat_id = self._chat_store.create_chat(
            chat.message, chat.repos, chat.base_branch, chat.model
        )
        return self.reply(chat_id, chat.message)

    def reply(self, chat_id: str, message: str) -> Generator[dict]:
        """Streams the reply as OpenAI chat.completion.chunk dicts, with the chat's ID
        added. A step in a delta is a tool call, and a confirmation is a tool asking
        the user first. The reply is saved, and the title written, before the end.
        Closing the generator stops the reply. Raises ChatNotFoundError, or
        ChatBusyError during another reply, before it returns."""
        context = self._chat_store.get_context(chat_id)
        if context is None:
            raise ChatNotFoundError
        with self._lock:
            if chat_id in self._replies:
                raise ChatBusyError
            reply = self._replies[chat_id] = _Reply(message)
        events: queue.Queue = queue.Queue()
        producer = threading.Thread(
            target=self._produce, args=(context, reply, events), daemon=True
        )
        producer.start()
        return self._consume(reply, events, producer)

    @staticmethod
    def _consume(
        reply: _Reply, events: queue.Queue, producer: threading.Thread
    ) -> Generator[dict]:
        try:
            while (event := events.get()) is not _END:
                yield event
        finally:
            # Stops the reply if the client went away, then waits for it to save
            reply.disconnected.set()
            producer.join()

    def _produce(self, context: ChatContext, reply: _Reply, events: queue.Queue):
        chat_id = context.chat_id
        try:
            self._stream(context, reply, events.put)
        except Exception:
            logger.exception("The reply failed", extra={"chat": chat_id})
        finally:
            with self._lock:
                self._replies.pop(chat_id, None)
                deleted = reply.stop.is_set()
                # The reply may have made an agent after delete_chat retired the last
                agents = self._pop_agent(chat_id) if deleted else []
            if deleted:
                _retire(agents)
                _delete_sandbox(chat_id)
            events.put(_END)

    def _stream(
        self, context: ChatContext, reply: _Reply, send: Callable[[dict], None]
    ):
        chat_id = context.chat_id
        completion_id = f"chatcmpl-{uuid.uuid4().hex}"

        def chunk(delta: dict, finish_reason: str | None = None) -> dict:
            return _chunk(context, completion_id, delta, finish_reason)

        def error(message: str) -> dict:
            return {"chat_id": chat_id, "error": {"message": message}}

        send(chunk({"role": "assistant", "content": ""}))
        if reply.stop.is_set():
            return
        messages = [
            *from_history(context.history),
            *(_to_message(m) for m in context.new_messages),
            HumanMessage(reply.message),
        ]
        try:
            agent = self._get_agent(context)
        except Exception as e:  # noqa: BLE001
            text = redact(str(e)) or "The reply failed"
            if self._claim(reply):
                self._fail(context, reply.message, text, reply.steps)
                send(error(text))
            else:
                send(error(INTERRUPTED))
            return

        agent.confirm = self._make_confirm(chat_id, reply, send)
        before = agent.tokens()
        result: list[BaseMessage] | None = None
        failure: Exception | None = None
        try:
            with closing(agent.reply(messages)) as stream:
                for event in stream:
                    if reply.saved or reply.cancelled():
                        break
                    if isinstance(event, Token):
                        send(chunk({"content": event.text}))
                    elif isinstance(event, Step):
                        reply.steps.append(event.description)
                        send(chunk({"step": event.description}))
                    elif isinstance(event, Done):
                        result = event.messages
        except Exception as e:  # noqa: BLE001
            failure = e
        finally:
            agent.confirm = None
            self._cancel_confirmations(chat_id)
            # Also when it failed, since the calls it made were still paid for
            self._add_usage(chat_id, agent.tokens().since(before))

        if self._is_saved(reply):
            send(error(INTERRUPTED))
            return
        # The client went away before the reply finished
        stopped = failure is None and result is None
        if stopped or (failure is not None and reply.disconnected.is_set()):
            if self._claim(reply):
                self._fail(context, reply.message, STOPPED, reply.steps)
            return
        if failure is not None:
            logger.warning(
                "The chat failed to reply: %s",
                redact(str(failure)),
                extra={"chat": chat_id},
            )
            text = redact(str(failure)) or "The reply failed"
            if self._claim(reply):
                self._fail(context, reply.message, text, reply.steps)
                send(error(text))
            else:
                send(error(INTERRUPTED))
            return
        if not self._claim(reply):
            send(error(INTERRUPTED))
            return
        assert result is not None
        content = str(result[-1].text) if result else ""
        try:
            self._chat_store.add_reply(
                chat_id, reply.message, content, reply.steps, to_history(result)
            )
        except Exception:
            logger.exception("Could not save the reply", extra={"chat": chat_id})
        send(chunk({}, "stop"))
        if not context.history:
            first = next(
                (m["content"] for m in context.new_messages if m["role"] == "user"),
                reply.message,
            )
            self._write_title(agent, context, first, content)

    def confirm(self, chat_id: str, confirmation_id: str, confirmed: bool) -> bool:
        """Answers a tool that asked first. False if it isn't waiting anymore."""
        with self._lock:
            pending = self._confirmations.get(confirmation_id)
            if pending is None or pending.chat_id != chat_id:
                return False
            del self._confirmations[confirmation_id]
        _answer(pending, confirmed)
        return True

    def _make_confirm(
        self, chat_id: str, reply: _Reply, send: Callable[[dict], None]
    ) -> Callable[[ToolCall], bool]:
        def confirm(call: ToolCall) -> bool:
            """Asks in the reply's stream, and waits for confirm."""
            confirmation_id = str(uuid.uuid4())
            pending = _Confirmation(chat_id)
            with self._lock:
                self._confirmations[confirmation_id] = pending
            delta = {
                "confirmation": {
                    "id": confirmation_id,
                    "tool": call["name"],
                    "args": call["args"],
                }
            }
            send(
                {
                    "chat_id": chat_id,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
                }
            )
            while True:
                try:
                    return pending.answer.get(timeout=_WAIT_SECONDS)
                except queue.Empty:
                    if reply.cancelled():
                        self._cancel_confirmation(confirmation_id)
                        raise RuntimeError(STOPPED) from None

        return confirm

    def _cancel_confirmation(self, confirmation_id: str):
        with self._lock:
            pending = self._confirmations.pop(confirmation_id, None)
        if pending is not None:
            _answer(pending, False)

    def _cancel_confirmations(self, chat_id: str):
        with self._lock:
            ids = [i for i, c in self._confirmations.items() if c.chat_id == chat_id]
            pending = [self._confirmations.pop(i) for i in ids]
        for confirmation in pending:
            _answer(confirmation, False)

    def _get_agent(self, context: ChatContext) -> ChatAgent:
        """The chat's agent, if it was used in the last AGENT_TTL_SECONDS and what it
        was built with hasn't changed since, or else a new one. Skills and API
        integrations changed in between apply after that."""
        endpoint = self._get_endpoint()
        context_window = self._get_context_window(context.model)
        signature_ids = self._user_config_store.signature_ids()
        checksum = _checksum(context, endpoint, context_window, signature_ids)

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
        _retire(expired)

        if cached:
            agent = cached.agent
        else:
            secrets, tasks = self._agent_secret_service, self._task_service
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
                # As of now, so a new reply gets the secrets the user changed since
                secrets=secrets.environment() if secrets else (),
                secret_metas=secrets.metas() if secrets else (),
                signature_ids=signature_ids,
                task_tools=TaskTools(tasks) if tasks else None,
                discovery=TaskDiscoveryTools(tasks) if tasks else None,
            )
        with self._lock:
            self._agents[context.chat_id] = CachedAgent(
                agent, checksum, time.monotonic()
            )
        return agent

    def list_chats(
        self,
        limit: int,
        offset: int = 0,
        search: str = "",
        has_repo: bool | None = None,
        pinned: bool | None = None,
    ) -> Page[Row]:
        return self._chat_store.list_chats(limit, offset, search, has_repo, pinned)

    def get_chat(self, chat_id: str) -> dict | None:
        """With the model's context window."""
        chat = self._chat_store.get_chat(chat_id)
        if chat is not None:
            chat["context_window"] = self._get_context_window(chat["model"])
        return chat

    def update_model(self, chat_id: str, model: str) -> dict | None:
        return self._changed(self._chat_store.update_model(chat_id, model), chat_id)

    def update_repos(self, chat_id: str, repos: ChatRepos) -> dict | None:
        """The agent is rebuilt with them at the next reply."""
        changed = self._chat_store.update_repos(chat_id, repos.repos, repos.base_branch)
        return self._changed(changed, chat_id)

    def rename_chat(self, chat_id: str, title: str) -> dict | None:
        return self._changed(self._chat_store.rename_chat(chat_id, title), chat_id)

    def set_pinned(self, chat_id: str, pinned: bool) -> dict | None:
        return self._changed(self._chat_store.set_pinned(chat_id, pinned), chat_id)

    def _changed(self, changed: bool, chat_id: str) -> dict | None:
        return self.get_chat(chat_id) if changed else None

    def delete_chat(self, chat_id: str) -> bool:
        """Returns False if the chat doesn't exist. Deletes the chat's sandbox: its VM
        and workspace folder. A reply in progress stops without being saved, and
        deletes the sandbox once it has, so its commands aren't using it."""
        with self._lock:
            reply = self._replies.get(chat_id)
            # Not stopped yet: the chat can be deleted again before the reply ends
            if reply is not None and not reply.stop.is_set():
                # So neither the reply nor interrupt saves it into the deleted chat
                reply.saved = True
                reply.stop.set()
            agents = self._pop_agent(chat_id)
        self._cancel_confirmations(chat_id)
        _retire(agents)
        deleted = self._chat_store.delete_chat(chat_id)
        if deleted and reply is None:
            # Also without a cached agent, whose VM a crash may have left running
            _delete_sandbox(chat_id)
        return deleted

    def _claim(self, reply: _Reply) -> bool:
        """Whether this reply should save itself, which it can only do once."""
        with self._lock:
            claimed, reply.saved = not reply.saved, True
        return claimed

    def _is_saved(self, reply: _Reply) -> bool:
        with self._lock:
            return reply.saved

    def _add_usage(self, chat_id: str, used: TokenUsage):
        if not (used.input_tokens or used.output_tokens or used.context_tokens):
            return
        try:
            self._chat_store.add_usage(
                chat_id, used.input_tokens, used.output_tokens, used.context_tokens
            )
        except Exception:
            logger.exception("Could not save the token usage", extra={"chat": chat_id})

    def _fail(self, context: ChatContext, message: str, error: str, steps: list[str]):
        # The next reply starts with a new agent
        with self._lock:
            agents = self._pop_agent(context.chat_id)
        _retire(agents)
        try:
            self._chat_store.add_failed_reply(context.chat_id, message, error, steps)
        except Exception:
            logger.exception(
                "Could not save the failed reply", extra={"chat": context.chat_id}
            )

    def _write_title(
        self, agent: ChatAgent, context: ChatContext, message: str, content: str
    ):
        """The title still defaults to the first message unless the user renamed the
        chat."""
        try:
            text, used = agent.write_title(message, content)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "Couldn't write a title: %s",
                redact(str(e)),
                extra={"chat": context.chat_id},
            )
            return
        self._add_usage(
            context.chat_id, TokenUsage(used.input_tokens, used.output_tokens)
        )
        if title := clean_title(text):
            self._chat_store.replace_title(
                context.chat_id, default_title(message), title
            )

    def _sweep(self):
        while not self._closed.wait(SWEEP_SECONDS):
            with self._lock:
                expired = self._pop_expired()
            _retire(expired)

    def _pop_expired(self) -> list[ChatAgent]:
        """Leaves those of chats that are replying. Hold the lock."""
        cutoff = time.monotonic() - AGENT_TTL_SECONDS
        expired = [
            chat_id
            for chat_id, cached in self._agents.items()
            if cached.used_at <= cutoff and chat_id not in self._replies
        ]
        return [self._agents.pop(chat_id).agent for chat_id in expired]

    def _pop_agent(self, chat_id: str) -> list[ChatAgent]:
        """Hold the lock."""
        cached = self._agents.pop(chat_id, None)
        return [cached.agent] if cached else []


def _answer(confirmation: _Confirmation, confirmed: bool):
    try:
        confirmation.answer.put_nowait(confirmed)
    except queue.Full:
        pass


def _checksum(
    context: ChatContext, endpoint: Endpoint, context_window: int, signature_ids: bool
) -> str:
    token_hash = hashlib.sha256(endpoint.token.encode()).hexdigest()
    parts = [
        context.chat_id,
        context.model,
        endpoint.url,
        token_hash,
        *context.repos,
        context.base_branch or "",
        str(context_window),
        str(signature_ids).lower(),
    ]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def _retire(agents: list[ChatAgent]):
    """Outside the lock, since stopping a sandbox takes a while."""
    for agent in agents:
        agent.close()


def _delete_sandbox(chat_id: str):
    try:
        delete_sandbox(chat_id)
    except Exception:
        logger.exception("Could not delete the sandbox", extra={"chat": chat_id})


def _chunk(
    context: ChatContext, completion_id: str, delta: dict, finish_reason: str | None
) -> dict:
    return {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": context.model,
        "chat_id": context.chat_id,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }


def _to_message(message: dict) -> BaseMessage:
    if message["role"] == "user":
        return HumanMessage(message["content"])
    return AIMessage(
        f"[My reply failed: {message['content']}. Anything I did before that, such as"
        " changing files, may still be there.]"
    )


def clean_title(text: str) -> str:
    line = next((line for line in text.split("\n") if line.strip()), "")
    line = re.sub(r"^\s*title\s*:", "", line, flags=re.IGNORECASE)
    line = re.sub(r"[\"“”`*#]", "", line).strip().strip("'‘’").strip()
    return line[:MAX_TITLE_CHARS].strip()
