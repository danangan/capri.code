"""Ports of backend-go's tools_test.go, task_tools_test.go and run_context_test.go,
where they test the agent's tools rather than the services behind them."""

import json
import subprocess
from pathlib import Path

import pytest

from capri.core.agent.binding import ToolBinding
from capri.core.agent.context import AgentContext
from capri.core.agent.prompts import TASK_DISCOVERY_PROMPT
from capri.core.agent.tools.api_integration import API_AUTH_ENV
from capri.core.agent.tools.gh import gh_command, gh_refusal, run_gh_command
from capri.core.agent.tools.git import refusal
from capri.core.agent.tools.tools import (
    TASK_DISCOVERY_TOOL,
    TASK_TOOL,
    create_chat_tools,
    create_task_tools,
    create_tools,
    has_tool,
)
from capri.core.agent_secret.dto import SecretMeta
from capri.core.api_integration.dto import ApiIntegration
from capri.core.tasks.dto import TaskDTO
from capri.core.tasks.run_context import RunContextTools
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.service import TaskService
from capri.core.tasks.task_discovery import TaskDiscoveryTools
from capri.core.tasks.task_store import TaskStore
from capri.core.tasks.task_tools import TaskTools

TOOLS_DIR = Path(__file__).parents[2] / "src/capri/core/agent/tools"
TASK_TOOL_NAMES = {"create_task", "edit_task"}
DISCOVERY_TOOL_NAMES = {
    "list_tasks",
    "get_task",
    "list_task_runs",
    "get_task_run",
    "get_task_run_logs",
    "search_task_run_logs",
}
RUN_TOOL_NAMES = {"get_current_run", "get_previous_runs", "get_run_detail"}


class Git:
    def request(self, method, url, payload=None):
        return None

    def identity_command(self, args):
        return args

    def auth_command(self, args):
        return args

    def default_branch(self, repo):
        return "main"

    def token(self):
        return "token"


class RecordingSandbox:
    instructions = ""

    def __init__(self):
        self.commands: list[str] = []
        self.secrets: list[list] = []

    def create(self, id): ...

    def stop(self, id): ...

    def discard(self, id): ...

    def run_command(self, id, command, secrets=()):
        self.commands.append(command)
        self.secrets.append(list(secrets))
        return subprocess.CompletedProcess(command, 0, "", "")


def by_name(tools: list[ToolBinding]) -> dict[str, ToolBinding]:
    return {tool.name: tool for tool in tools}


def names(tools: list[ToolBinding]) -> set[str]:
    return {tool.name for tool in tools}


@pytest.fixture
def sandbox():
    return RecordingSandbox()


@pytest.fixture
def context(sandbox):
    return AgentContext("task", "", Git(), sandbox)


def test_non_push_git_commands_work_without_a_repo(context):
    assert not refusal(context, "git status", "")
    assert "set repo" in (refusal(context, "git push origin feature", "") or "")
    assert "base or default" in (refusal(context, "git push origin main", "o/r") or "")


def test_list_secrets_is_offered_only_when_secrets_exist(context):
    assert "list_secrets" not in names(create_tools(None, 1024))
    metas = [
        SecretMeta("OPENAI_API_KEY", "Key for evals", True),
        SecretMeta("NOT_SET", "missing", False),
    ]
    tool = by_name(create_tools(None, 1024, secret_metas=metas))["list_secrets"]
    context.secret_metas = metas
    got = tool.run_fn(context, {})
    for want in ("OPENAI_API_KEY", "Key for evals", "set_in_env", "NOT_SET"):
        assert want in got
    for bad in ("sk-", "value", "secret_value"):
        assert bad not in got.lower()


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "list", "-R", "o/r", "--json", "number,title"],
        ["api", "repos/o/r/issues", "--jq", ".[].title"],
        ["pr", "view", "1", "-R", "o/r"],
        ["pr", "merge", "1", "-R", "o/r", "--squash", "--delete-branch"],
    ],
)
def test_gh_allows(args):
    assert gh_refusal(args) == ""


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["auth", "token"],
        ["config", "set", "pager", "sh"],
        ["extension", "install", "x/y"],
        ["my-alias"],
        ["repo", "clone", "o/r"],
        ["api", "--hostname", "evil.example", "user"],
        ["api", "--hostname=evil.example", "user"],
    ],
)
def test_gh_refuses(args):
    assert gh_refusal(args)


def test_gh_command_quotes_args_and_keeps_the_token_out():
    command = gh_command(["issue", "list", "--jq", ".[] | .title; rm -rf /"])
    assert 'env GH_TOKEN="$GH_TOKEN" GH_CONFIG_DIR="$dir/config"' in command
    assert "GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1" in command
    assert 'cd /; rm -rf "$dir"; exit $status' in command
    assert "gh issue list --jq '.[] | .title; rm -rf /'" in command


def test_run_gh_command_drops_quotes_around_arguments(context, sandbox):
    """Some models quote each argument, though they aren't run through a shell."""
    raw = ['"issue"', '"list"', '"-R"', '"o/r"', '"--json"', '"number,title"']
    out = run_gh_command().run_fn(context, {"args": raw})
    assert not out.startswith(("Refused:", "Error:"))
    assert len(sandbox.commands) == 1
    assert "gh issue list -R o/r --json number,title" in sandbox.commands[0]


def test_run_gh_command_passes_the_token_as_a_command_secret(context, sandbox):
    out = run_gh_command().run_fn(context, {"args": ["issue", "list", "-R", "o/r"]})
    assert not out.startswith(("Refused:", "Error:"))
    assert len(sandbox.commands) == 1
    assert "token" not in sandbox.commands[0]
    [secret] = sandbox.secrets[0]
    assert (secret.name, secret.value) == ("GH_TOKEN", "token")


def test_authenticated_curl_passes_the_secret_as_a_command_secret(context, sandbox):
    integration = ApiIntegration(
        "gitlab",
        "GitLab",
        "bearer_token",  # ty: ignore[invalid-argument-type]
        "https://gitlab.example.com/api/v4",
        "super-secret",
    )
    curl = by_name(create_tools(None, 1024, [integration]))["authenticated_curl"]
    out = curl.run_fn(context, {"name": "gitlab", "path": "/projects", "method": "GET"})
    assert "super-secret" not in out
    assert len(sandbox.commands) == 1
    assert "super-secret" not in sandbox.commands[0]
    assert "${CAPRI_API_INTEGRATION_BEARER}" in sandbox.commands[0]
    [secret] = sandbox.secrets[0]
    assert (secret.name, secret.value) == (API_AUTH_ENV, "super-secret")


@pytest.mark.parametrize(
    "path, forbidden",
    [
        ("gh.py", ["GH_TOKEN=`", "shell_quote(token)"]),
        (
            "api_integration.py",
            ['Bearer " + integration.secret', "shell_quote(integration.secret)"],
        ),
    ],
)
def test_secret_commands_have_no_raw_interpolation(path, forbidden):
    """The secrets would be in the host process's argv."""
    source = (TOOLS_DIR / path).read_text()
    for bad in forbidden:
        assert bad not in source


@pytest.fixture
def service(tmp_path):
    path = tmp_path / "tasks.db"
    return TaskService(TaskStore(path), RunStore(path))


@pytest.fixture
def chat_tools(service):
    return by_name(
        create_chat_tools(
            None,
            1024,
            task_tools=TaskTools(service),
            discovery=TaskDiscoveryTools(service),
        )
    )


def create_task(chat_tools, **args) -> dict:
    created = chat_tools["create_task"].run_fn(
        None, {"instruction": "Bump the patch versions", "model": "gpt-5", **args}
    )
    return json.loads(created)


def test_chat_tools_create_and_edit_tasks(chat_tools):
    assert chat_tools["create_task"].needs_confirmation
    assert chat_tools["edit_task"].needs_confirmation
    task = create_task(
        chat_tools, repos=["owner/repo"], title="Patch", timeout_minutes=20.0
    )
    assert task["title"] == "Patch"
    updated = chat_tools["edit_task"].run_fn(
        None, {"task_id": task["id"], "instruction": "Bump the minor versions"}
    )
    assert "Bump the minor versions" in updated
    assert json.loads(updated)["title"] == "Patch"


def test_create_task_needs_an_instruction_and_a_model(chat_tools):
    with pytest.raises(ValueError):
        chat_tools["create_task"].run_fn(None, {"model": "gpt-5"})
    with pytest.raises(ValueError):
        chat_tools["create_task"].run_fn(None, {"instruction": "Do it"})


def test_edit_task_needs_a_task_id(chat_tools):
    with pytest.raises(ValueError, match="task_id"):
        chat_tools["edit_task"].run_fn(None, {"instruction": "Do it"})


def test_task_tools_are_only_there_with_a_task_service(chat_tools):
    without = create_chat_tools(None, 1024)
    assert not names(without) & (TASK_TOOL_NAMES | DISCOVERY_TOOL_NAMES)
    assert has_tool(list(chat_tools.values()), TASK_TOOL)
    assert not has_tool(create_tools(None, 1024), TASK_TOOL)


def test_task_runs_dont_get_the_task_tools():
    assert not names(create_task_tools(None, 1024)) & TASK_TOOL_NAMES


def test_chat_tools_discover_tasks_read_only(chat_tools, service):
    assert DISCOVERY_TOOL_NAMES <= set(chat_tools)
    task_id = create_task(chat_tools, title="Patch")["id"]
    assert task_id in chat_tools["list_tasks"].run_fn(None, {"search": "Patch"})
    assert task_id in chat_tools["get_task"].run_fn(None, {"task_id": task_id})
    runs = chat_tools["list_task_runs"].run_fn(None, {"task_id": task_id})
    assert "No runs found" in runs
    for name in ("get_task_run", "get_task_run_logs", "search_task_run_logs"):
        with pytest.raises(ValueError, match="run_id"):
            chat_tools[name].run_fn(None, {})
    with pytest.raises(ValueError, match="text"):
        chat_tools["search_task_run_logs"].run_fn(None, {"run_id": "x"})
    service.get_task(task_id)
    assert service.list_tasks(10, 0)["total"] == 1


def test_the_chat_prompt_names_the_discovery_tools(chat_tools):
    assert has_tool(list(chat_tools.values()), TASK_DISCOVERY_TOOL)
    assert not has_tool(create_tools(None, 1024), TASK_DISCOVERY_TOOL)
    for name in DISCOVERY_TOOL_NAMES:
        assert name in TASK_DISCOVERY_PROMPT


@pytest.fixture
def run_tools(service, tmp_path):
    task_id = service.create_task(TaskDTO(instruction="Say hello", timeout_minutes=5))
    run_id = RunStore(tmp_path / "tasks.db").create_run(task_id)
    return RunContextTools(service, run_id)


def test_run_context_tools_are_bound(service, run_tools):
    tools = by_name(create_task_tools(None, 1024, run_tools=run_tools))
    assert "run_id" in tools["get_current_run"].run_fn(None, {})
    assert "first run" in tools["get_previous_runs"].run_fn(None, {})
    with pytest.raises(ValueError, match="no run"):
        tools["get_run_detail"].run_fn(None, {"id": "no-such-run"})


def test_chat_tools_have_no_run_context_tools():
    assert not names(create_tools(None, 1024)) & RUN_TOOL_NAMES


def test_task_tools_add_the_run_context_tools(run_tools):
    with_run = create_task_tools(None, 1024, run_tools=run_tools)
    assert names(with_run) == names(create_tools(None, 1024)) | RUN_TOOL_NAMES
