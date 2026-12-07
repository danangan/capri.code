import logging
import re

import pytest
from langchain.messages import AIMessage, HumanMessage
from langchain.tools import tool
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from loom_code.core.agent.chat import ChatAgent, ChatAgentConfig
from loom_code.core.agent.task import TaskAgent
from loom_code.core.integrations.base import (
    IntegrationCategory,
    IntegrationError,
    IntegrationField,
    IntegrationStatus,
    is_change,
    makes_changes,
)
from loom_code.core.integrations.manager import (
    InstanceError,
    IntegrationManager,
    get_tool_name,
)
from loom_code.core.integrations.models import MAX_NAME_LENGTH, InstanceSettings
from loom_code.core.integrations.registry import INTEGRATIONS
from loom_code.core.integrations.store import InstanceStore
from loom_code.core.sandbox.workspace import WorkspaceSandboxProvider
from loom_code.core.security.encryption import DecryptionError
from loom_code.core.security.redaction import PLACEHOLDER
from loom_code.core.settings.models import LLMConfig
from loom_code.core.variables.store import Variable

ENABLED, DISABLED = IntegrationStatus.ENABLED, IntegrationStatus.DISABLED


LINKS = {"token": "WORK_TOKEN"}


class EchoIntegration:
    id = "echo"
    name = "Echo"
    category = IntegrationCategory.PROJECTS
    summary = "Repeats things."
    description = "A guide"
    fields = (
        IntegrationField("url", "URL", "Where it is", default="http://default"),
        IntegrationField("token", "Token", "From its settings", secret=True),
    )

    def __init__(self, read="token"):
        self._read = read

    def create_tools(self, get_value):
        @tool
        def echo_length() -> str:
            """Return the length of a value."""
            return f"length {len(get_value(self._read))}"

        @makes_changes
        @tool
        def echo_fail(kind: str) -> str:
            """Fail."""
            if kind == "expected":
                raise IntegrationError("The token is ghp_abcdefghijklmnopqrstuvwxyz")
            raise RuntimeError("my-hidden-value")

        return [echo_length, echo_fail]


@pytest.fixture
def create_manager(tmp_path, variable_store):
    def create(*integrations):
        return IntegrationManager(
            integrations, InstanceStore(tmp_path / "test.db"), variable_store
        )

    return create


@pytest.fixture
def set_up(variable_store):
    variable_store.save("WORK_TOKEN", Variable("12345", secret=True))
    variable_store.save("HOME_TOKEN", Variable("1234567", secret=True))


def settings(name="Work", status=ENABLED, secrets=None, static=None):
    links = LINKS if secrets is None else secrets
    return InstanceSettings(
        name=name, status=status, secrets=links, static=static or {}
    )


def names(manager):
    return [t.name for t in manager.create_tools()]


def get_instances(manager):
    return manager.list_integrations()[0]["instances"]


def test_each_enabled_instance_has_its_own_tools_and_values(create_manager, set_up):
    manager = create_manager(EchoIntegration())
    assert names(manager) == []
    work = manager.create_instance("echo", settings("Work"))
    manager.create_instance(
        "echo", settings("My home", ENABLED, {"token": "HOME_TOKEN"})
    )
    manager.create_instance("echo", settings("Off", DISABLED))

    tools = {t.name: t for t in create_manager(EchoIntegration()).create_tools()}
    assert list(tools) == [
        *("echo_work_length", "echo_work_fail"),
        *("echo_my_home_length", "echo_my_home_fail"),
    ]
    assert tools["echo_work_length"].invoke({}) == "length 5"
    assert tools["echo_my_home_length"].invoke({}) == "length 7"
    assert tools["echo_my_home_length"].description == (
        "[Echo: My home] Return the length of a value."
    )

    assert manager.update_instance(work, settings("Work", DISABLED))
    assert names(manager) == ["echo_my_home_length", "echo_my_home_fail"]
    assert manager.delete_instance(work)
    assert not manager.delete_instance(work)
    assert not manager.update_instance(work, settings())
    assert manager.create_instance("missing", settings()) is None
    assert [i["name"] for i in get_instances(manager)] == ["My home", "Off"]


def test_template_is_described_without_instances(create_manager):
    [integration] = create_manager(EchoIntegration()).list_integrations()
    assert (integration["id"], integration["description"]) == ("echo", "A guide")
    assert [f["key"] for f in integration["fields"]] == ["url", "token"]
    assert [f["required"] for f in integration["fields"]] == [False, True]
    assert integration["category"] == "Projects"
    assert integration["summary"] == "Repeats things."
    assert [(t["name"], t["makes_changes"]) for t in integration["tools"]] == [
        ("echo_length", False),
        ("echo_fail", True),
    ]
    assert integration["instances"] == []


def test_default_is_used_until_a_static_value_is_set(create_manager, set_up):
    manager = create_manager(EchoIntegration(read="url"))
    instance = manager.create_instance("echo", settings())
    assert manager.create_tools()[0].invoke({}) == f"length {len('http://default')}"

    assert manager.update_instance(instance, settings(static={"url": "http://x"}))
    assert manager.create_tools()[0].invoke({}) == "length 8"


def test_can_only_be_enabled_if_every_link_works(
    create_manager, variable_store, set_up
):
    manager = create_manager(EchoIntegration())
    variable_store.save("PLAIN", Variable("12345", secret=False))
    for links, problem in (
        ({}, "Token isn't linked"),
        ({"token": "MISSING"}, "MISSING isn't saved"),
        ({"token": "PLAIN"}, "PLAIN has to be a secret"),
    ):
        with pytest.raises(InstanceError, match=problem):
            manager.create_instance("echo", settings(secrets=links))
        # It can be finished later
        instance = manager.create_instance("echo", settings("Later", DISABLED, links))
        assert get_instances(manager)[0]["problems"] == [problem]
        with pytest.raises(InstanceError, match=problem):
            manager.update_instance(instance, settings("Later", ENABLED, links))
        assert get_instances(manager)[0]["status"] == DISABLED
        manager.delete_instance(instance)


def test_values_are_read_when_a_tool_runs(create_manager, variable_store, set_up):
    manager = create_manager(EchoIntegration())
    instance = manager.create_instance("echo", settings())
    tools = manager.create_tools()
    variable_store.save("WORK_TOKEN", Variable("123456789", secret=True))
    assert tools[0].invoke({}) == "length 9"
    variable_store.delete("WORK_TOKEN")
    with pytest.raises(IntegrationError, match="WORK_TOKEN isn't saved"):
        tools[0].invoke({})
    assert names(manager) == []
    # It can always be disabled
    assert manager.update_instance(instance, settings(status=DISABLED))


def test_unreadable_secret_is_a_problem(create_manager, set_up):
    class Broken:
        def get(self, name):
            raise DecryptionError(f"Could not decrypt {name}, save it again")

    manager = create_manager(EchoIntegration())
    manager.create_instance("echo", settings())
    manager._variables = Broken()
    problem = "Could not decrypt WORK_TOKEN, save it again"
    assert get_instances(manager)[0]["problems"] == [problem]


def test_tools_can_only_read_their_fields(create_manager, set_up):
    # It's saved, but it isn't one of the fields
    manager = create_manager(EchoIntegration(read="HOME_TOKEN"))
    manager.create_instance("echo", settings())
    with pytest.raises(IntegrationError, match="doesn't have a HOME_TOKEN field"):
        manager.create_tools()[0].invoke({})
    with pytest.raises(InstanceError, match="doesn't have a other field"):
        manager.create_instance("echo", settings("Other", secrets={"other": "X"}))


def test_tool_names_have_to_be_unique(create_manager, set_up):
    manager = create_manager(EchoIntegration())
    work = manager.create_instance("echo", settings("My work"))
    home = manager.create_instance("echo", settings("Home"))
    for name in ("my-WORK", "My  work", "my_work_"):
        with pytest.raises(InstanceError, match="already an instance"):
            manager.create_instance("echo", settings(name))
        with pytest.raises(InstanceError, match="already an instance"):
            manager.update_instance(home, settings(name))
    assert manager.update_instance(work, settings("MY WORK"))
    assert names(manager)[0] == "echo_my_work_length"


def test_tool_names_are_never_the_same_in_different_integrations(
    create_manager, set_up, caplog
):
    class OtherIntegration(EchoIntegration):
        id = "echo_a"

        def create_tools(self, get_value):
            @tool
            def echo_a_length() -> str:
                """Return something else."""
                return "other"

            return [echo_a_length]

    manager = create_manager(EchoIntegration(), OtherIntegration())
    manager.create_instance("echo", settings("A b"))
    manager.create_instance("echo_a", settings("B"))
    # Both would have echo_a_b_length
    assert names(manager) == ["echo_a_b_length", "echo_a_b_fail"]
    assert manager.create_tools()[0].invoke({}) == "length 5"
    assert "B of integration echo_a" in caplog.text


@pytest.mark.parametrize(
    ("attribute", "value"),
    [
        ("id", "Echo"),
        ("fields", [IntegrationField("Token", "", "")]),
        ("fields", [IntegrationField("a", "", ""), IntegrationField("a", "", "")]),
        ("fields", [IntegrationField("a", "", "", secret=True, default="x")]),
    ],
)
def test_invalid_templates_are_rejected(create_manager, attribute, value):
    integration = EchoIntegration()
    setattr(integration, attribute, value)
    with pytest.raises(ValueError):
        create_manager(integration)


def test_ids_have_to_be_unique(create_manager):
    with pytest.raises(ValueError, match="own ID"):
        create_manager(EchoIntegration(), EchoIntegration())


def test_broken_integration_does_not_affect_others(create_manager, set_up, caplog):
    class BrokenIntegration(EchoIntegration):
        id = "broken"

        # Its tools' names start with echo_

    manager = create_manager(BrokenIntegration(), EchoIntegration())
    manager.create_instance("broken", settings())
    manager.create_instance("echo", settings())
    assert names(manager) == ["echo_work_length", "echo_work_fail"]
    assert "integration broken" in caplog.text
    # The others can still be set up
    broken, echo = manager.list_integrations()
    assert (broken["tools"], len(echo["tools"])) == ([], 2)


def test_instances_of_a_removed_integration_are_ignored(create_manager, set_up):
    create_manager(EchoIntegration()).create_instance("echo", settings())
    manager = create_manager()
    assert (names(manager), manager.list_integrations()) == ([], [])


def test_every_tool_name_is_short_enough_for_llms():
    for integration in INTEGRATIONS:
        for created in integration.create_tools(lambda key: ""):
            name = get_tool_name(integration.id, "a" * MAX_NAME_LENGTH, created.name)
            assert re.fullmatch(r"[a-z0-9_]{1,64}", name)


def test_tools_that_make_changes_are_marked():
    """Their descriptions also tell the agent when it can use them."""
    for integration in INTEGRATIONS:
        for created in integration.create_tools(lambda key: ""):
            asks_first = "Only use this if you were asked to." in created.description
            assert is_change(created) == asks_first, created.name


def test_integration_api(client, variable_store):
    [jira] = [i for i in client.get("/integrations").json() if i["id"] == "jira"]
    assert jira["instances"] == []
    secrets, static = {}, {}
    for field in jira["fields"]:
        if field["secret"]:
            name = f"ANY_{field['key'].upper()}"
            secrets[field["key"]] = name
            variable_store.save(name, Variable("my-hidden-value", secret=True))
        else:
            static[field["key"]] = "my-value"

    url = "/integrations/jira/instances"
    body = {
        "name": "Web shop",
        "status": "enabled",
        "secrets": secrets,
        "static": static,
    }
    response = client.post(url, json=body)
    assert response.status_code == 201
    instance_url = f"/integration-instances/{response.json()['id']}"
    assert client.post(url, json=body).status_code == 409
    missing = body | {
        "name": "Other",
        "secrets": secrets | {"api_token": "MISSING"},
    }
    response = client.post(url, json=missing)
    assert response.status_code == 409
    assert response.json()["detail"] == "MISSING isn't saved"

    response = client.get("/integrations")
    [jira] = [i for i in response.json() if i["id"] == "jira"]
    [instance] = jira["instances"]
    assert (instance["name"], instance["status"]) == ("Web shop", "enabled")
    assert (instance["secrets"], instance["static"], instance["problems"]) == (
        secrets,
        static,
        [],
    )
    assert instance["tool_prefix"] == "jira_web_shop_"
    assert "my-hidden-value" not in response.text

    disabled = body | {"status": "disabled"}
    assert client.put(instance_url, json=disabled).status_code == 204
    assert client.delete(instance_url).status_code == 204
    assert client.delete(instance_url).status_code == 404
    assert client.put(instance_url, json=body).status_code == 404
    other = "/integrations/missing/instances"
    assert client.post(other, json=body).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"name": ""},
        {"name": " "},
        {"name": "-a"},
        {"name": "Café"},
        {"name": "a" * 31},
        {"status": "on"},
        {"secrets": "not-a-dict"},
    ],
)
def test_invalid_settings_are_rejected(client, change):
    body = {"name": "Work", "status": "disabled", "secrets": {}, "static": {}} | change
    response = client.post("/integrations/jira/instances", json=body)
    assert response.status_code == 422


@pytest.fixture
def run_agent(monkeypatch, tmp_path, create_manager):
    """Calls the tools, and returns their results and what the model was given."""

    def run(calls, enabled, chat):
        seen = {}

        class Model(GenericFakeChatModel):
            # It streams nothing for tool calls
            disable_streaming: bool = True

            def bind_tools(self, tools, **kwargs):
                seen["tools"] = [t.name for t in tools if hasattr(t, "name")]
                return self

            def _generate(self, messages, *args, **kwargs):
                seen["messages"] = messages
                return super()._generate(messages, *args, **kwargs)

        replies = [
            AIMessage("", tool_calls=[{"name": name, "args": args, "id": str(i)}])
            for i, (name, args) in enumerate(calls)
        ]
        monkeypatch.setattr(
            "loom_code.core.agent.model.init_chat_model",
            lambda **kwargs: Model(messages=iter([*replies, AIMessage("done")])),
        )
        monkeypatch.setattr(
            "loom_code.core.agent.chat.init_chat_model",
            lambda **kwargs: Model(messages=iter([*replies, AIMessage("done")])),
        )
        manager = create_manager(EchoIntegration())
        status = ENABLED if enabled else DISABLED
        manager.create_instance("echo", settings("Work", status))
        get_llm_config = lambda: LLMConfig.model_validate(
            {"api_url": "http://localhost", "api_key": "x"}
        )
        logs = []
        if chat:
            agent = ChatAgent(
                "chat",
                [],
                None,
                "model",
                config=ChatAgentConfig(
                    context_window=32_768, api_url="http://localhost", api_key="x"
                ),
                git_helper=None,  # ty: ignore[invalid-argument-type]
                sandbox_provider=WorkspaceSandboxProvider(tmp_path),
                integration_tools=manager.create_tools(),
            )
            list(agent.reply([HumanMessage("Hi")]))
        else:
            agent = TaskAgent(
                get_llm_config=get_llm_config,
                get_default_model=lambda: "model",
                context_window=32_768,
                git_helper=None,  # ty: ignore[invalid-argument-type]
                get_sandbox_provider=lambda: WorkspaceSandboxProvider(tmp_path),
                get_integration_tools=manager.create_tools,
            )
            result = agent.start_task("task", "Fix", "o/r", "main", on_log=logs.append)
            assert result == "done"
            # Middleware can add to it
            assert seen["messages"][0].text.startswith(logs[0]["content"])
        results = [m.text for m in seen["messages"] if m.type == "tool"]
        return seen["tools"], seen["messages"][0].text, results

    return run


@pytest.mark.parametrize("chat", [False, True])
def test_agent_gets_the_tools_of_enabled_instances(run_agent, set_up, chat):
    tools, prompt, results = run_agent([("echo_work_length", {})], True, chat)
    assert {"run_command", "echo_work_length", "echo_work_fail"} <= set(tools)
    assert "integrations: echo_work_length, echo_work_fail." in prompt
    assert results == ["length 5"]


@pytest.mark.parametrize("chat", [False, True])
def test_agent_does_not_get_the_tools_of_disabled_instances(run_agent, set_up, chat):
    tools, prompt, _ = run_agent([], False, chat)
    assert "run_command" in tools
    assert not any(name.startswith("echo_") for name in tools)
    assert "echo_" not in prompt


def test_integration_errors_do_not_end_the_task_or_show_secrets(
    run_agent, set_up, caplog
):
    caplog.set_level(logging.INFO)
    fail = "echo_work_fail"
    calls = [(fail, {"kind": "expected"}), (fail, {"kind": "other"})]
    _, _, results = run_agent(calls, True, False)
    assert results[0] == f"Error: The token is {PLACEHOLDER}"
    assert "failed unexpectedly (RuntimeError)" in results[1]
    assert "my-hidden-value" not in results[1] + caplog.text
