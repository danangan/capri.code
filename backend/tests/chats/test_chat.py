import json
import time
from threading import Event, Thread

import anyio
import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import Field

from capri.core.agent.chat import ChatAgent, ChatAgentConfig, Done, Step, Token
from capri.core.agent.usage import TokenUsage
from capri.core.api.router.chats import _stream
from capri.core.chats import service as service_module
from capri.core.chats.dto import ChatRepos, NewChat, ReplyStatus
from capri.core.chats.service import (
    INTERRUPTED,
    ChatBusyError,
    ChatNotFoundError,
    ChatService,
)
from capri.core.llm import Endpoint, load_endpoint, save_endpoint
from capri.core.sandbox.workspace import WorkspaceSandboxProvider

NO_USAGE = TokenUsage()


class FakeAgent:
    """Replies with `reply()`, after adding a step. Titles are empty, so they're
    ignored, unless `title()` is given."""

    def __init__(self, reply=lambda: "Hello", title=lambda: "", usage=NO_USAGE):
        self.calls = []
        self.title_calls = []
        self.closed = False
        self.confirm = None
        self._reply = reply
        self._title = title
        self._usage = usage
        self._tokens = TokenUsage()

    def tokens(self):
        return self._tokens

    def reply(self, messages):
        self.calls.append((messages,))
        u = self._usage
        self._tokens = TokenUsage(
            self._tokens.input_tokens + u.input_tokens,
            self._tokens.output_tokens + u.output_tokens,
            u.context_tokens,
        )
        yield Step("run_command ls")
        text = self._reply()
        yield Token(text)
        yield Done([*messages, AIMessage(text)])

    def write_title(self, message, reply):
        self.title_calls.append((message, reply))
        return self._title(), TokenUsage()

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def gateway(tmp_path):
    """Agents are created with its endpoint, also through the API"""
    save_endpoint(tmp_path / "test.db", Endpoint(url="http://localhost", token="x"))


@pytest.fixture
def chat_service(
    monkeypatch,
    tmp_path,
    chat_store,
    user_config_store,
    api_integration_service,
    skill_store,
):
    """Replies with the agents `use` gives it, a new FakeAgent by default. A function
    in their place is called with the chat's settings. `created` has them."""
    agents = []
    created = []
    deleted_sandboxes = []

    def create_agent(*settings, **kwargs):
        created.append(settings)
        agent = agents.pop(0) if agents else FakeAgent()
        return agent if isinstance(agent, FakeAgent) else agent(*settings)

    monkeypatch.setattr(service_module, "ChatAgent", create_agent)
    monkeypatch.setattr(service_module, "delete_sandbox", deleted_sandboxes.append)
    service = ChatService(
        chat_store,
        user_config_store,
        None,  # ty: ignore[invalid-argument-type]
        api_integration_service,
        skill_store,
        get_context_window=lambda _model: 32_768,
        get_endpoint=lambda: load_endpoint(tmp_path / "test.db"),
    )
    service.use = lambda *new: agents.extend(new) or service  # ty: ignore[unresolved-attribute]
    service.created = created  # ty: ignore[unresolved-attribute]
    service.deleted_sandboxes = deleted_sandboxes  # ty: ignore[unresolved-attribute]
    return service


def create(service, message="Hi", repos=(), base_branch="main"):
    """Returns the chat after the reply"""
    chunks = list(
        service.create_chat(
            NewChat(
                repos=list(repos),
                base_branch=base_branch,
                message=message,
                model="model-a",
            )
        )
    )
    return service.get_chat(chunks[0]["chat_id"])


def send(service, chat_id, message):
    """Returns the chat after the reply"""
    list(service.reply(chat_id, message))
    return service.get_chat(chat_id)


def read_events(response):
    """The chunks of a streamed reply, and whether it ended with [DONE]"""
    data = [
        line.removeprefix("data: ")
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    return [json.loads(d) for d in data if d != "[DONE]"], data[-1] == "[DONE]"


def last(chat):
    return chat["messages"][-1]


def fail():
    raise RuntimeError("LLM is down")


def texts(messages):
    return [(m.type, m.text) for m in messages]


def test_reply_is_saved_and_the_agent_remembers_earlier_messages(chat_service):
    agent = FakeAgent()
    chat = create(chat_service.use(agent), "Hi\nthere", ["owner/repo"])

    assert (chat["title"], chat["repo"], chat["base_branch"]) == (
        "Hi",
        "owner/repo",
        "main",
    )
    assert "history" not in chat
    assert [(m["role"], m["content"], m["status"]) for m in chat["messages"]] == [
        ("user", "Hi\nthere", ReplyStatus.SUCCESS),
        ("assistant", "Hello", ReplyStatus.SUCCESS),
    ]
    assert last(chat)["steps"] == ["run_command ls"]

    send(chat_service, chat["id"], "More")
    assert texts(agent.calls[1][0]) == [
        ("human", "Hi\nthere"),
        ("ai", "Hello"),
        ("human", "More"),
    ]
    assert chat_service.created == [(chat["id"], ["owner/repo"], "main", "model-a")]


def test_agent_is_told_about_failed_replies(chat_service):
    chat = create(chat_service.use(FakeAgent(fail)), "First")
    assert (last(chat)["status"], last(chat)["content"]) == (
        ReplyStatus.FAILED,
        "LLM is down",
    )

    agent = FakeAgent()
    send(chat_service.use(agent), chat["id"], "Second")
    first, failure, second = texts(agent.calls[0][0])
    assert (first, second) == (("human", "First"), ("human", "Second"))
    assert failure[0] == "ai"
    assert "LLM is down" in failure[1]

    send(chat_service, chat["id"], "Third")
    assert len(agent.calls[1][0]) == 5


def test_a_failing_agent_fails_the_reply(chat_service, monkeypatch):
    def create_agent(*args, **kwargs):
        raise RuntimeError("no LLM settings")

    monkeypatch.setattr(service_module, "ChatAgent", create_agent)
    chat = create(chat_service)
    assert (last(chat)["status"], last(chat)["content"]) == (
        ReplyStatus.FAILED,
        "no LLM settings",
    )


def test_chat_has_one_reply_at_a_time(chat_service):
    started, finish = Event(), Event()

    def reply():
        started.set()
        finish.wait(10)
        return "Hello"

    chat_id = create(chat_service.use(FakeAgent(lambda: "Hi")))["id"]
    other = create(chat_service)["id"]
    # A new agent for a new model
    chat_service.update_model(chat_id, "model-b")
    chat_service.use(FakeAgent(reply))
    thread = Thread(target=send, args=(chat_service, chat_id, "Slow"))
    thread.start()
    assert started.wait(10)
    with pytest.raises(ChatBusyError):
        chat_service.reply(chat_id, "Too soon")
    # Other chats reply at the same time
    assert last(send(chat_service, other, "Meanwhile"))["status"] == ReplyStatus.SUCCESS
    finish.set()
    thread.join()
    assert len(chat_service.get_chat(chat_id)["messages"]) == 4
    assert chat_service.delete_chat(chat_id)


def test_changing_repos_rebuilds_the_agent_with_them(chat_service):
    first, second = FakeAgent(), FakeAgent()
    chat_id = create(chat_service.use(first, second))["id"]
    chat = chat_service.update_repos(
        chat_id, ChatRepos(["owner/api", "owner/web"], "dev")
    )
    assert (chat["repo"], chat["repos"], chat["base_branch"]) == (
        "owner/api",
        ["owner/api", "owner/web"],
        "dev",
    )
    send(chat_service, chat_id, "Now with two")
    assert first.closed
    assert chat_service.created[-1][1:3] == (["owner/api", "owner/web"], "dev")

    chat = chat_service.update_repos(chat_id, ChatRepos([], "main"))
    assert (chat["repo"], chat["repos"], chat["base_branch"]) == (None, [], None)
    assert chat_service.update_repos("missing", ChatRepos([], "main")) is None


def test_chats_are_separate_and_listed_by_latest_activity(chat_service):
    agent = FakeAgent()
    first = create(chat_service.use(agent, agent), "One")["id"]
    second = create(chat_service, "Two")["id"]
    assert texts(agent.calls[1][0]) == [("human", "Two")]

    def ids():
        return [c["id"] for c in chat_service.list_chats(10, 0, "", None)["items"]]

    assert ids() == [second, first]
    send(chat_service, first, "Again")
    assert ids() == [first, second]
    for offset, expected in [(0, [first]), (1, [second]), (2, [])]:
        page = chat_service.list_chats(1, offset, "", None)
        assert [c["id"] for c in page["items"]] == expected
        assert page["total"] == 2


def test_chats_can_be_searched_and_filtered(chat_store):
    def search(text="", has_repo=None):
        page = chat_store.list_chats(10, 0, text, has_repo)
        assert page["total"] == len(page["items"])
        return [chat["id"] for chat in page["items"]]

    plain = chat_store.create_chat("Explain Docker", [], "main", "m")
    repo = chat_store.create_chat("Fix the build", ["acme/docker-app"], "main", "m")
    assert search() == [repo, plain]
    assert search("DOCKER") == [repo, plain]
    assert search("build") == [repo]
    assert search("%") == []
    assert search(has_repo=True) == [repo]
    assert search("docker", has_repo=False) == [plain]


def test_delete(chat_service):
    chat_id = create(chat_service)["id"]
    assert chat_service.delete_chat(chat_id)
    assert chat_service.get_chat(chat_id) is None
    assert chat_service.deleted_sandboxes == [chat_id]
    assert not chat_service.delete_chat(chat_id)
    # A missing chat has no sandbox to delete
    assert chat_service.deleted_sandboxes == [chat_id]
    with pytest.raises(ChatNotFoundError):
        chat_service.reply(chat_id, "Gone")


def test_delete_ends_the_chat_even_if_its_sandbox_cannot_be_deleted(
    chat_service, monkeypatch
):
    chat_id = create(chat_service)["id"]

    def stuck(id):
        raise RuntimeError("limactl is stuck")

    monkeypatch.setattr(service_module, "delete_sandbox", stuck)
    assert chat_service.delete_chat(chat_id)
    assert chat_service.get_chat(chat_id) is None


def test_a_chat_keeps_its_agent_for_a_while_and_for_its_model(
    chat_service, monkeypatch
):
    first, second, third = FakeAgent(), FakeAgent(), FakeAgent()
    chat_id = create(chat_service.use(first, second, third))["id"]
    send(chat_service, chat_id, "Again")
    assert len(first.calls) == 2
    assert not first.closed

    # The new model's agent replaces the old one, which has the same sandbox
    chat_service.update_model(chat_id, "model-b")
    send(chat_service, chat_id, "With another model")
    assert len(second.calls) == 1
    assert chat_service.created[-1][3] == "model-b"
    assert first.closed

    monkeypatch.setattr(service_module, "AGENT_TTL_SECONDS", 0)
    send(chat_service, chat_id, "Later")
    assert len(third.calls) == 1
    assert second.closed


def test_changing_the_gateway_rebuilds_the_agent(chat_service, tmp_path):
    first, second, third, fourth = FakeAgent(), FakeAgent(), FakeAgent(), FakeAgent()
    chat_id = create(chat_service.use(first, second, third, fourth))["id"]

    def save(url, token):
        save_endpoint(tmp_path / "test.db", Endpoint(url=url, token=token))

    save("http://localhost", "x")
    send(chat_service, chat_id, "Same settings")
    assert (len(first.calls), first.closed) == (2, False)

    save("http://other", "x")
    send(chat_service, chat_id, "New URL")
    assert first.closed
    assert len(second.calls) == 1

    save("http://other", "y")
    send(chat_service, chat_id, "New token")
    assert second.closed
    assert len(third.calls) == 1


def test_the_agent_gets_its_models_window_and_is_rebuilt_when_it_changes(
    chat_service, monkeypatch
):
    windows = {"model-a": 65_536}
    built = []

    def create_agent(*settings, config, **kwargs):
        built.append(config.context_window)
        return FakeAgent()

    monkeypatch.setattr(service_module, "ChatAgent", create_agent)
    chat_service._get_context_window = lambda model: windows[model]
    chat_id = create(chat_service)["id"]

    send(chat_service, chat_id, "First")
    send(chat_service, chat_id, "Same window")
    windows["model-a"] = 8_192
    send(chat_service, chat_id, "New window")
    assert built == [65_536, 8_192]


def test_expired_agents_are_retired_in_the_background(chat_service, monkeypatch):
    agent = FakeAgent()
    create(chat_service.use(agent))
    monkeypatch.setattr(service_module, "AGENT_TTL_SECONDS", 0)
    chat_service._closed.set()
    with chat_service._lock:
        expired = chat_service._pop_expired()
    assert expired == [agent]


def test_sweeping_skips_chats_that_are_replying(chat_service, monkeypatch):
    agent = FakeAgent()
    chat_id = create(chat_service.use(agent))["id"]
    monkeypatch.setattr(service_module, "AGENT_TTL_SECONDS", 0)
    with chat_service._lock:
        chat_service._replies[chat_id] = service_module._Reply("Hi")
        assert chat_service._pop_expired() == []


def test_agents_are_retired_with_their_chat_and_when_closing(chat_service):
    deleted, kept = FakeAgent(), FakeAgent()
    chat_id = create(chat_service.use(deleted))["id"]
    create(chat_service.use(kept))
    assert chat_service.delete_chat(chat_id)
    assert deleted.closed
    assert not kept.closed
    chat_service.close()
    assert kept.closed


def test_a_failed_reply_retires_the_agent(chat_service):
    failing, agent = FakeAgent(fail), FakeAgent()
    chat_id = create(chat_service.use(failing, agent))["id"]
    assert failing.closed
    send(chat_service, chat_id, "Again")
    assert (len(failing.calls), len(agent.calls)) == (1, 1)


def test_title_is_written_after_the_first_successful_reply(chat_service):
    chat_id = create(
        chat_service.use(FakeAgent(fail)), "Fix the login bug\nIt fails on Safari"
    )["id"]
    assert chat_service.get_chat(chat_id)["title"] == "Fix the login bug"

    titles = iter(['Title: "Safari login fix"\nMore text', "Second title"])
    agent = FakeAgent(title=lambda: next(titles))
    send(chat_service.use(agent), chat_id, "Try again")
    assert chat_service.get_chat(chat_id)["title"] == "Safari login fix"
    assert agent.title_calls == [("Fix the login bug\nIt fails on Safari", "Hello")]

    send(chat_service, chat_id, "Thanks")
    assert chat_service.get_chat(chat_id)["title"] == "Safari login fix"
    assert len(agent.title_calls) == 1


def test_titles_are_capped(chat_service):
    chat = create(chat_service.use(FakeAgent(title=lambda: "y" * 100)))
    assert chat["title"] == "y" * 80


def test_renaming_wins_over_the_written_title(chat_service):
    class RenamingAgent(FakeAgent):
        def reply(self, messages):
            chat_id = chat_service.created[-1][0]
            chat_service.rename_chat(chat_id, "Mine")
            yield from super().reply(messages)

    agent = RenamingAgent(title=lambda: "Greeting the agent")
    chat = create(chat_service.use(agent))
    assert len(agent.title_calls) == 1
    assert chat["title"] == "Mine"


def test_title_failures_are_ignored(chat_service, caplog):
    def broken_title():
        raise RuntimeError("title model is down")

    chat = create(chat_service.use(FakeAgent(title=broken_title)))
    assert chat["title"] == "Hi"
    assert (last(chat)["status"], last(chat)["content"]) == (
        ReplyStatus.SUCCESS,
        "Hello",
    )
    assert "Couldn't write a title: title model is down" in caplog.text


class FakeModel(GenericFakeChatModel):
    # It streams nothing for tool calls
    disable_streaming: bool = True
    seen: list = Field(default_factory=list)
    tools: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        self.tools.append({tool.name for tool in tools})
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(messages)
        return super()._generate(messages, *args, **kwargs)


class Provider(WorkspaceSandboxProvider):
    def __init__(self, root, error=None):
        super().__init__(root)
        self.stopped, self.discarded = [], []
        self._error = error

    def create(self, id):
        if self._error:
            raise RuntimeError(self._error)
        super().create(id)

    def stop(self, id):
        self.stopped.append(id)

    def discard(self, id):
        self.discarded.append(id)


def tool_call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": name}])


@pytest.fixture
def make_agent(monkeypatch):
    """Returns a function that creates real agents for a chat's settings, and the model
    they share"""

    def make(provider, *replies):
        model = FakeModel(messages=iter(replies), seen=[], tools=[])
        for module in ("task", "chat"):
            monkeypatch.setattr(
                f"capri.core.agent.{module}.create_chat_model",
                lambda *args, **kwargs: model,
            )

        def create(chat_id, repos, base_branch, model_name):
            return ChatAgent(
                chat_id,
                repos,
                base_branch,
                model_name,
                config=ChatAgentConfig(
                    context_window=32_768,
                    endpoint=Endpoint(url="http://localhost", token="x"),
                ),
                git_helper=None,  # ty: ignore[invalid-argument-type]
                sandbox_provider=provider,
            )

        return create, model

    return make


def test_real_agent_keeps_tool_results_and_files_between_replies(
    chat_service, make_agent, tmp_path
):
    provider = Provider(tmp_path / "sandbox")
    agent, model = make_agent(
        provider,
        tool_call("run_command", command="echo saved > file; echo output"),
        AIMessage("Saved"),
        AIMessage('"Saving a file"'),
        tool_call("run_command", command="cat file"),
        AIMessage("It's there"),
    )
    chat = create(chat_service.use(agent), "Save a file")
    assert last(chat)["content"] == "Saved"
    assert last(chat)["steps"] == ["run_command echo saved > file; echo output"]
    assert chat["title"] == "Saving a file"
    title_prompt, transcript = model.seen[2]
    assert title_prompt.text.startswith("You write titles for chats.")
    assert (
        transcript.text
        == "<user>\nSave a file\n</user>\n\n<assistant>\nSaved\n</assistant>"
    )

    chat = send(chat_service, chat["id"], "Is it there?")
    # The sandbox lasts as long as the agent, which then deletes it, since the next
    # agent for the chat starts a new one
    assert provider.discarded == []
    chat_service.close()
    assert (provider.discarded, provider.stopped) == ([chat["id"]], [])
    assert last(chat)["content"] == "It's there"
    assert len(model.seen) == 5

    # The second reply's first call has the first reply's tool output
    tool_outputs = [m.text for m in model.seen[3] if isinstance(m, ToolMessage)]
    assert "exit code: 0\noutput\n" in tool_outputs
    assert any(isinstance(m, ToolMessage) and "saved" in m.text for m in model.seen[-1])


def test_a_sandbox_that_fails_to_start_is_the_agents_to_handle(
    chat_service, make_agent, tmp_path
):
    provider = Provider(tmp_path, error="VM failed to start")
    agent, model = make_agent(
        provider,
        tool_call("run_command", command="ls"),
        AIMessage("The sandbox didn't start"),
    )
    chat = create(chat_service.use(agent))
    assert last(chat)["content"] == "The sandbox didn't start"
    # The reply's second call; the title's comes after it
    [result] = [m for m in model.seen[1] if isinstance(m, ToolMessage)]
    assert (result.text, result.status) == ("Error: VM failed to start", "error")


def test_real_agent_streams_its_reply(monkeypatch, tmp_path):
    model = FakeModel(
        messages=iter([AIMessage("Hello there")]), disable_streaming=False
    )
    monkeypatch.setattr(
        "capri.core.agent.chat.create_chat_model", lambda *args, **kwargs: model
    )
    agent = ChatAgent(
        "id",
        [],
        None,
        "m",
        config=ChatAgentConfig(
            context_window=32_768, endpoint=Endpoint(url="http://localhost", token="x")
        ),
        git_helper=None,  # ty: ignore[invalid-argument-type]
        sandbox_provider=Provider(tmp_path),
    )
    events = list(agent.reply([HumanMessage("Hi")]))
    tokens = [event.text for event in events if isinstance(event, Token)]
    assert len(tokens) > 1
    assert "".join(tokens) == "Hello there"
    assert isinstance(events[-1], Done)
    assert events[-1].messages[-1].text == "Hello there"


def test_git_tools_work_with_or_without_a_repo(make_agent, tmp_path):
    for repo in (None, "owner/repo"):
        create_agent, model = make_agent(Provider(tmp_path), AIMessage("Hello"))
        agent = create_agent("id", [repo] if repo else [], "dev", "m")
        list(agent.reply([HumanMessage("Hi")]))
        assert {"run_github_command", "call_github_api"} <= model.tools[0]
        prompt = model.seen[0][0].text
        assert ("git clone https://github.com/owner/repo.git" in prompt) == bool(repo)
        assert ("No repository is chosen" in prompt) == (not repo)
        assert WorkspaceSandboxProvider.instructions in prompt
        assert "{" not in prompt


def test_chat_api(client, chat_agent):
    body = {
        "message": " Hi ",
        "repo": "owner/repo",
        "base_branch": "dev",
        "model": "model-a",
    }
    response = client.post("/chats", json=body)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    chunks, done = read_events(response)
    assert done
    chat_id = chunks[0]["chat_id"]
    assert {c["object"] for c in chunks} == {"chat.completion.chunk"}
    assert {(c["chat_id"], c["model"]) for c in chunks} == {(chat_id, "model-a")}
    assert len({c["id"] for c in chunks}) == 1
    assert [c["choices"][0]["delta"] for c in chunks] == [
        {"role": "assistant", "content": ""},
        {"step": "step"},
        {"content": "Done"},
        {},
    ]
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    chat = client.get(f"/chats/{chat_id}").json()
    assert (chat["model"], chat["base_branch"]) == ("model-a", "dev")
    assert [(m["content"], m["status"]) for m in chat["messages"]] == [
        ("Hi", "success"),
        ("Done", "success"),
    ]
    page = client.get("/chats").json()
    assert ([c["id"] for c in page["items"]], page["total"]) == ([chat["id"]], 1)
    assert client.get("/chats?offset=1").json() == {"items": [], "total": 1}
    assert client.get("/chats?offset=-1").status_code == 422

    url = f"/chats/{chat['id']}/messages"
    assert client.post(url, json={"message": " "}).status_code == 422
    response = client.post(url, json={"message": "More"})
    assert response.status_code == 200
    assert read_events(response)[0][-1]["choices"][0]["finish_reason"] == "stop"
    assert len(client.get(f"/chats/{chat['id']}").json()["messages"]) == 4
    assert client.delete(f"/chats/{chat['id']}").status_code == 204

    assert client.get(f"/chats/{chat['id']}").status_code == 404
    assert client.delete(f"/chats/{chat['id']}").status_code == 404
    assert client.post(url, json={"message": "More"}).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"model": "m"},
        {"message": "Hi"},
        {"message": "", "model": "m"},
        {"message": "Hi", "model": ""},
        {"message": "Hi", "repo": "x", "model": "m"},
    ],
)
def test_invalid_chats_are_rejected(client, body):
    assert client.post("/chats", json=body).status_code == 422


def new_chat_id(client):
    response = client.post("/chats", json={"message": "Hi", "model": "m"})
    return read_events(response)[0][0]["chat_id"]


def test_a_failed_reply_streams_an_error(client, chat_agent):
    chat_agent.error = RuntimeError("LLM is down")
    response = client.post("/chats", json={"message": "Hi", "model": "m"})
    chunks, done = read_events(response)
    assert done
    assert chunks[-1] == {
        "chat_id": chunks[0]["chat_id"],
        "error": {"message": "LLM is down"},
    }


def slow():
    time.sleep(0.3)
    return "Hello"


def test_a_stopped_reply_is_saved_as_failed(chat_service):
    chat_id = create(chat_service.use(FakeAgent(slow)))["id"]
    chunks = chat_service.reply(chat_id, "Long task")
    next(chunks)
    next(chunks)
    # As when the client disconnects
    chunks.close()
    chat = chat_service.get_chat(chat_id)
    assert (last(chat)["status"], last(chat)["content"]) == (
        ReplyStatus.FAILED,
        "The reply was stopped",
    )
    # The chat isn't busy anymore
    assert last(send(chat_service, chat_id, "Again"))["status"] == ReplyStatus.SUCCESS


def test_a_disconnect_closes_the_reply_at_its_next_chunk():
    closed = Event()

    def reply():
        try:
            yield {"content": "a"}
            time.sleep(0.3)
            yield {"content": "b"}
            yield {"content": "never sent"}
        finally:
            closed.set()

    chunks = reply()
    sent = []

    async def receive():
        await anyio.sleep(0.1)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"spec_version": "2.3"}}
    anyio.run(_stream(chunks), scope, receive, send)
    # Still referenced, so it wasn't closed by being garbage collected
    assert chunks and closed.is_set()
    assert b"never sent" not in b"".join(m.get("body", b"") for m in sent)


def test_repo_is_optional(client):
    chat = client.get(f"/chats/{new_chat_id(client)}").json()
    assert (chat["repo"], chat["base_branch"]) == (None, None)


def test_chat_model_can_be_updated(client):
    chat_id = new_chat_id(client)
    response = client.patch(f"/chats/{chat_id}/model?model=model-b")
    assert response.status_code == 200
    assert response.json()["model"] == "model-b"
    assert client.patch("/chats/missing/model?model=model-b").status_code == 404


def test_chat_repos_can_be_updated(client):
    chat_id = new_chat_id(client)
    url = f"/chats/{chat_id}/repos"
    response = client.patch(url, json={"repos": ["owner/api"], "base_branch": "dev"})
    assert response.status_code == 200
    assert response.json()["repos"] == ["owner/api"]
    assert client.get("/chats?has_repo=true").json()["total"] == 1
    assert client.patch(url, json={"repos": ["not a repo"]}).status_code == 422
    assert client.patch("/chats/missing/repos", json={}).status_code == 404


def test_chat_can_be_renamed(client):
    chat_id = new_chat_id(client)
    url = f"/chats/{chat_id}/title"
    response = client.patch(url, json={"title": "  Plan the release  "})
    assert response.status_code == 200
    assert response.json()["title"] == "Plan the release"
    assert client.get("/chats").json()["items"][0]["title"] == "Plan the release"
    assert client.patch(url, json={"title": "x" * 80}).status_code == 200
    for body in ({"title": "   "}, {"title": ""}, {"title": "x" * 81}, {}):
        assert client.patch(url, json=body).status_code == 422
    assert client.get(f"/chats/{chat_id}").json()["title"] == "x" * 80
    assert (
        client.patch("/chats/missing/title", json={"title": "New"}).status_code == 404
    )


def test_an_interrupted_reply_is_saved_once_and_stops(chat_service):
    chat_id = create(chat_service.use(FakeAgent(slow)))["id"]
    chunks = chat_service.reply(chat_id, "Long task")
    next(chunks)
    next(chunks)
    chat_service.interrupt()
    chat = chat_service.get_chat(chat_id)
    assert [(m["role"], m["status"], m["content"]) for m in chat["messages"][-2:]] == [
        ("user", ReplyStatus.SUCCESS, "Long task"),
        ("assistant", ReplyStatus.INTERRUPTED, INTERRUPTED),
    ]
    assert last(chat)["steps"] == ["run_command ls"]
    # The reply stops at its next chunk, without saving it again
    assert list(chunks) == [{"chat_id": chat_id, "error": {"message": INTERRUPTED}}]
    assert chat_service.get_chat(chat_id) == chat
    # It's in the next reply's context, like a failed one
    assert last(send(chat_service, chat_id, "Long task"))["status"] == "success"


def test_interrupting_without_replies_saves_nothing(chat_service):
    chat_id = create(chat_service)["id"]
    before = chat_service.get_chat(chat_id)
    chat_service.interrupt()
    assert chat_service.get_chat(chat_id) == before


# Ported from backend-go's chats/store_test.go, api/router/chats_test.go and the chat
# tests of api/api_test.go


def test_search_matches_any_of_a_chats_repos(chat_store):
    """Search matched only the first, so a chat was missing from its own repo's
    results (danangan/capri.code#168)."""
    chat_store.create_chat("hello", ["acme/one", "acme/two"], "", "m")
    chat_store.create_chat("other", ["acme/one"], "", "m")
    chat_store.create_chat("find-me", ["acme/first"], "", "m")
    for search, titles in [
        ("acme/one", {"hello", "other"}),
        ("one", {"hello", "other"}),
        ("acme/two", {"hello"}),
        ("two", {"hello"}),
        ("find-me", {"find-me"}),
        ("acme/first", {"find-me"}),
    ]:
        page = chat_store.list_chats(20, 0, search)
        assert {chat["title"] for chat in page["items"]} == titles


def test_lists_preview_the_latest_successful_message(chat_store):
    chat_id = chat_store.create_chat("hello", [], "", "m")

    def preview():
        return chat_store.list_chats(10)["items"][0]["preview"]

    assert preview() is None
    chat_store.add_reply(chat_id, "hello", "the answer", [], [])
    assert preview() == "the answer"
    chat_store.add_failed_reply(chat_id, "again", "LLM down", [], ReplyStatus.FAILED)
    assert preview() == "again"


def test_an_empty_message_has_an_empty_default_title(chat_store):
    chat_id = chat_store.create_chat("", [], "", "m")
    assert chat_store.get_chat(chat_id)["title"] == ""


def test_the_history_is_saved_as_backend_go_saves_it(chat_service, chat_store):
    chat_id = create(chat_service)["id"]
    history = chat_store.get_context(chat_id).history
    assert history == [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
    ]


def test_a_reply_continues_a_history_backend_go_saved(chat_service, chat_store):
    """Written by backend-go, with a tool call and its result."""
    chat_id = chat_store.create_chat("Hi", [], "", "model-a")
    history = [
        {"role": "user", "content": "List the files"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "c1", "name": "run_command", "args": '{"cmd":"ls"}'}],
            "input_tokens": 10,
            "output_tokens": 2,
        },
        {
            "role": "tool",
            "content": "a.txt",
            "tool_call_id": "c1",
            "name": "run_command",
        },
        {"role": "assistant", "content": "There's a.txt"},
    ]
    chat_store.add_reply(chat_id, "List the files", "There's a.txt", [], history)
    agent = FakeAgent()
    send(chat_service.use(agent), chat_id, "Thanks")
    messages = agent.calls[0][0]
    assert [m.type for m in messages] == ["human", "ai", "tool", "ai", "human"]
    assert messages[1].tool_calls[0]["args"] == {"cmd": "ls"}
    assert chat_store.get_context(chat_id).history[:4] == history


def test_the_chat_counts_its_tokens(chat_service):
    usage = TokenUsage(100, 10, 110)
    chat = create(chat_service.use(FakeAgent(usage=usage)))
    assert (
        chat["input_tokens"],
        chat["output_tokens"],
        chat["context_tokens"],
        chat["context_window"],
    ) == (100, 10, 110, 32_768)
    chat = send(chat_service, chat["id"], "Again")
    assert (chat["input_tokens"], chat["context_tokens"]) == (200, 110)


def test_deleting_a_chat_stops_its_reply(chat_service):
    started, finish = Event(), Event()

    def reply():
        started.set()
        finish.wait(10)
        return "Never saved"

    chat_id = create(chat_service.use(FakeAgent(), FakeAgent(reply)))["id"]
    chat_service.update_model(chat_id, "model-b")
    chunks = []
    thread = Thread(target=lambda: chunks.extend(chat_service.reply(chat_id, "Slow")))
    thread.start()
    assert started.wait(10)
    assert chat_service.has_active_reply()
    assert chat_service.delete_chat(chat_id)
    # Again before the reply has ended
    assert not chat_service.delete_chat(chat_id)
    finish.set()
    thread.join(10)
    assert chunks[-1] == {"chat_id": chat_id, "error": {"message": INTERRUPTED}}
    assert chat_service.get_chat(chat_id) is None
    # Once the reply has ended
    assert chat_service.deleted_sandboxes == [chat_id]
    assert not chat_service.has_active_reply()


class ConfirmingAgent(FakeAgent):
    def reply(self, messages):
        self.calls.append((messages,))
        call = {"id": "c1", "name": "delete_file", "args": {"path": "a.txt"}}
        confirmed = self.confirm(call)
        yield Token("Deleted" if confirmed else "Kept")
        yield Done([*messages, AIMessage("Deleted" if confirmed else "Kept")])


@pytest.mark.parametrize("confirmed, reply", [(True, "Deleted"), (False, "Kept")])
def test_a_tool_asks_before_it_goes_ahead(chat_service, confirmed, reply):
    chat_id = create(chat_service)["id"]
    chat_service.update_model(chat_id, "model-b")
    chat_service.use(ConfirmingAgent())
    asked = []
    for chunk in chat_service.reply(chat_id, "Delete a.txt"):
        delta = (chunk.get("choices") or [{}])[0].get("delta", {})
        if confirmation := delta.get("confirmation"):
            asked.append(confirmation)
            assert not chat_service.confirm("other-chat", confirmation["id"], True)
            assert chat_service.confirm(chat_id, confirmation["id"], confirmed)
            assert not chat_service.confirm(chat_id, confirmation["id"], confirmed)
    assert [(c["tool"], c["args"]) for c in asked] == [
        ("delete_file", {"path": "a.txt"})
    ]
    assert last(chat_service.get_chat(chat_id))["content"] == reply


def test_the_api_confirms_only_waiting_tools(client):
    response = client.post(
        "/chats/chat-id/confirmations/missing", json={"confirmed": True}
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Confirmation not found"}


@pytest.mark.parametrize("query", ["?model=", "", "?model=%20%20%20"])
def test_the_model_must_not_be_empty(client, query):
    chat_id = new_chat_id(client)
    response = client.patch(f"/chats/{chat_id}/model{query}")
    assert response.status_code == 422
    assert response.json() == {"detail": [{"msg": "model must not be empty"}]}
    assert client.get(f"/chats/{chat_id}").json()["model"] == "m"


def test_a_blank_base_branch_is_main(client):
    response = client.post(
        "/chats",
        json={"message": "hello", "model": "m", "repos": ["o/r"], "base_branch": "  "},
    )
    chat_id = read_events(response)[0][0]["chat_id"]
    assert client.get(f"/chats/{chat_id}").json()["base_branch"] == "main"
    url = f"/chats/{chat_id}/repos"
    for branch, saved in ((" \t ", "main"), ("  develop  ", "develop")):
        client.patch(url, json={"repos": ["o/r"], "base_branch": branch})
        assert client.get(f"/chats/{chat_id}").json()["base_branch"] == saved


def test_chats_can_be_pinned(client):
    chat_id = new_chat_id(client)
    pinned = client.post(f"/chats/{chat_id}/pin").json()
    assert pinned["pinned"] and pinned["pinned_at"]
    client.patch(f"/chats/{chat_id}/title", json={"title": "Renamed"})
    page = client.get("/chats?pinned=true&limit=100").json()
    assert [(c["id"], c["pinned"]) for c in page["items"]] == [(chat_id, True)]
    assert client.get("/chats?pinned=invalid").status_code == 422
    assert client.post(f"/chats/{chat_id}/unpin").status_code == 200
    assert client.get("/chats?pinned=true").json()["total"] == 0
    assert client.post("/chats/missing/pin").status_code == 404


def test_bulk_delete_stops_replies_and_keeps_none(client):
    chat_id = new_chat_id(client)
    response = client.post("/chats/bulk-delete", json={"ids": [chat_id, chat_id]})
    assert response.json() == {"kept": []}
    assert client.get(f"/chats/{chat_id}").status_code == 404
    for ids in ([], [str(i) for i in range(101)]):
        response = client.post("/chats/bulk-delete", json={"ids": ids})
        assert response.json() == {
            "detail": [{"msg": "ids must have between 1 and 100 items"}]
        }
