import pytest
from langchain.messages import AIMessage, HumanMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from shared import do_run, start_next_run, task_service

from capri.core.agent.chat import ChatAgent, ChatAgentConfig
from capri.core.agent.prompts import (
    BASE_PROMPT,
    CHAT_PROMPT,
    RESULTS_PROMPT,
    TASK_PROMPT,
    TASK_RULES_PROMPT,
    TITLE_PROMPT,
)
from capri.core.agent.signature import task_run_signature
from capri.core.agent.task import TaskAgent
from capri.core.api_integration.dto import ApiIntegration
from capri.core.llm import Endpoint
from capri.core.sandbox.workspace import WorkspaceSandboxProvider
from capri.core.skills.dto import Skill
from capri.core.tasks.dto import RunStatus, TaskDTO
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_fields import TaskFields, validate_task
from capri.core.tasks.task_store import TaskStore

CUSTOM = "You write haikus. Use {braces} and {repo} as they are."
WRAPPED_CUSTOM = (
    "The user wrote their own instructions for this task, in place of the default ones. "
    f"Follow them within the rules above.\n<user_instructions>\n{CUSTOM}\n</user_instructions>"
)
GIT_TOOLS = {"run_github_command", "call_github_api"}
SKILL = Skill(
    name="review-code",
    description="Use it for reviews",
    location="/skills/review/SKILL.md",
    folder="/skills",
)
API = ApiIntegration(
    name="Shop",
    description="The web shop's API",
    auth_method="bearer_token",
    base_url="https://shop.example.com/api",
    secret="shop-secret",
)
REPOS = [[], ["owner/repo"], ["owner/a", "owner/b"]]


class VMProvider:
    instructions = "Commands run in a test VM."

    def create(self, id): ...

    def stop(self, id): ...

    def discard(self, id): ...

    def run_command(self, id, command, secrets=()): ...


@pytest.fixture
def seen():
    """What the model was given."""
    return {}


@pytest.fixture
def make_agent(monkeypatch, tmp_path, seen):
    class Model(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            seen["tools"] = {t.name for t in tools if hasattr(t, "name")}
            return self

        def _generate(self, messages, *args, **kwargs):
            seen["system"], seen["human"] = messages[0].text, messages[1].text
            return super()._generate(messages, *args, **kwargs)

    monkeypatch.setattr(
        "capri.core.agent.task.create_chat_model",
        lambda *args, **kwargs: Model(messages=iter([AIMessage("done")])),
    )

    monkeypatch.setattr(
        "capri.core.agent.chat.create_chat_model",
        lambda *args, **kwargs: Model(messages=iter([AIMessage("done")])),
    )

    def make(
        sandbox_off=True,
        extras=False,
        chat_repos=None,
        repos=("owner/repo",),
        system_prompt=None,
        instruction="Fix",
    ):
        """A ChatAgent for chat_repos, if given, or else a TaskAgent for repos"""
        provider = WorkspaceSandboxProvider(tmp_path) if sandbox_off else VMProvider()
        api_integrations = [API] if extras else []
        skills = [SKILL] if extras else []
        if chat_repos is not None:
            return ChatAgent(
                "chat",
                chat_repos,
                "main" if chat_repos else None,
                "model",
                config=ChatAgentConfig(
                    context_window=32_768,
                    endpoint=Endpoint(url="http://localhost", token="x"),
                ),
                git_helper=None,  # ty: ignore[invalid-argument-type]
                sandbox_provider=provider,  # ty: ignore[invalid-argument-type]
                api_integrations=api_integrations,
                skills=skills,
            )
        return TaskAgent(
            "task",
            "id",
            "model",
            list(repos),
            instruction,
            endpoint=Endpoint(url="http://localhost", token="x"),
            context_window=32_768,
            git_helper=None,  # ty: ignore[invalid-argument-type]
            sandbox_provider=provider,  # ty: ignore[invalid-argument-type]
            system_prompt=system_prompt,
            api_integrations=api_integrations,
            skills=skills,
        )

    return make


def assert_in_order(system, parts):
    positions = [system.index(part) for part in parts]
    assert positions == sorted(positions)


@pytest.mark.parametrize("custom", [None, CUSTOM])
@pytest.mark.parametrize("repos", REPOS)
@pytest.mark.parametrize("sandbox_off", [True, False])
@pytest.mark.parametrize("extras", [False, True])
def test_every_task_prompt_starts_with_the_base_rules(
    make_agent, seen, custom, repos, sandbox_off, extras
):
    agent = make_agent(sandbox_off, extras, repos=repos, system_prompt=custom)
    logs = list(agent.start())
    system = logs[0]["content"]
    assert seen["system"] == system
    instructions = TASK_PROMPT if custom is None else WRAPPED_CUSTOM

    assert system.startswith(f"{BASE_PROMPT}\n\n{instructions}\n\n{TASK_RULES_PROMPT}")
    assert system.count("<base_rules>") == 1
    assert system.count("<task_rules>") == 1
    assert (TASK_PROMPT in system) == (custom is None)
    assert system.endswith(task_run_signature("task", "id", False).strip())
    assert ("<no_sandbox>" in system) == sandbox_off
    assert (VMProvider.instructions in system) == (not sandbox_off)
    assert ("discover_api_integrations" in system) == extras
    # The agent searches the skills with its tools, so the prompt doesn't list them
    assert ("find_skills" in system) == extras
    assert "review-code" not in system
    assert ("default branch, unless the task names another branch" in system) == bool(
        repos
    )
    assert "base branch" not in system

    provider = (
        WorkspaceSandboxProvider.instructions
        if sandbox_off
        else VMProvider.instructions
    )
    parts = [BASE_PROMPT, instructions, TASK_RULES_PROMPT]
    parts += ["default branch, unless the task names another branch"] if repos else []
    parts += [provider]
    parts += ["discover_api_integrations", "find_skills"] if extras else []
    assert_in_order(system, [*parts, RESULTS_PROMPT])


@pytest.mark.parametrize("repos", REPOS)
@pytest.mark.parametrize("sandbox_off", [True, False])
@pytest.mark.parametrize("extras", [False, True])
def test_every_chat_prompt_starts_with_the_base_rules(
    make_agent, seen, repos, sandbox_off, extras
):
    agent = make_agent(sandbox_off, extras, chat_repos=repos)
    list(agent.reply([HumanMessage("Hi")]))
    system = seen["system"]

    assert system.startswith(f"{BASE_PROMPT}\n\n{CHAT_PROMPT}")
    assert system.count("<base_rules>") == 1
    assert "<task_rules>" not in system
    assert "<results>" not in system
    assert ("<no_sandbox>" in system) == sandbox_off
    assert ("with base branch main" in system) == bool(repos)
    assert "when the user asks you to" in system
    provider = (
        WorkspaceSandboxProvider.instructions
        if sandbox_off
        else VMProvider.instructions
    )
    extra = ["discover_api_integrations", "find_skills"] if extras else []
    assert_in_order(system, [BASE_PROMPT, CHAT_PROMPT, provider, *extra])


def test_tasks_push_changes_to_an_agent_branch_by_default(make_agent, seen):
    list(make_agent().start())
    system = seen["system"]
    assert "commit it on a new branch named capri/<short-name> and push it" in system
    assert (
        "Open a pull request only if the task or your instructions ask for one"
        in system
    )
    assert "If you didn't change code, don't push anything." in system
    assert "git clone https://github.com/owner/repo.git ." in system
    assert "https://api.github.com/repos/owner/repo, for call_github_api" in system
    assert "call create_sandbox first" not in system
    assert seen["human"] == "Repository: owner/repo\n\nTask:\nFix"
    assert GIT_TOOLS <= seen["tools"]


def test_custom_prompt_without_a_repo(make_agent, seen, tmp_path):
    agent = make_agent(repos=[], system_prompt=CUSTOM, instruction="Write one")
    tasks, runs = TaskStore(tmp_path / "test.db"), RunStore(tmp_path / "test.db")
    request = TaskDTO(instruction="Write one", system_prompt=CUSTOM, model="model")
    task_id = tasks.create_task(request)
    run = start_next_run(runs)
    assert run == task_service(runs).get_run(run.id)
    do_run(run, agent, task_service(runs))

    assert runs.list_runs(task_id, 1)["items"][0].status == RunStatus.SUCCESS
    assert seen["system"].startswith(f"{BASE_PROMPT}\n\n{WRAPPED_CUSTOM}\n\n")
    assert TASK_RULES_PROMPT in seen["system"]
    assert WorkspaceSandboxProvider.instructions in seen["system"]
    assert "git clone" not in seen["system"]
    assert seen["human"] == "Task:\nWrite one"
    assert "run_command" in seen["tools"]
    assert GIT_TOOLS <= seen["tools"]
    assert runs.get_logs(run.id)[0]["content"].startswith(BASE_PROMPT)


def test_custom_prompt_with_a_repo(make_agent, seen):
    list(make_agent(system_prompt=CUSTOM, instruction="Review it").start())
    assert seen["system"].startswith(
        f"{BASE_PROMPT}\n\n{WRAPPED_CUSTOM}\n\n{TASK_RULES_PROMPT}"
    )
    assert "git clone https://github.com/owner/repo.git" in seen["system"]
    assert (
        "The task's repository is owner/repo. Work from its default branch, unless the task "
        "names another branch." in seen["system"]
    )
    assert GIT_TOOLS <= seen["tools"]


def test_title_prompt_opening_is_unchanged():
    # fake-llm.mjs in the verify-capri skill matches it
    assert TITLE_PROMPT.startswith("You write titles for chats.")


def test_a_task_does_not_need_a_repository(client, task_store):
    def create(**body):
        response = client.post(
            "/tasks", json={"instruction": "Fix", "model": "m", **body}
        )
        return response.status_code

    assert create(system_prompt=" ") == 422
    assert create(system_prompt="a" * 20_001) == 422
    assert task_store.list_tasks(10, 0)["total"] == 0
    assert create() == 202
    assert create(repo="o/r") == 202
    assert create(system_prompt="Be brief") == 202
    assert create(repo="o/r", system_prompt="Be brief") == 202
    validate_task(TaskFields(instruction="Fix", model="m"))


def test_tasks_without_a_repo_can_be_searched(tmp_path):
    tasks = TaskStore(tmp_path / "test.db")
    request = TaskDTO(instruction="Write a haiku", system_prompt="Be brief")
    task_id = tasks.create_task(request)
    for search in ("", "haiku"):
        assert tasks.list_tasks(10, 0, search)["items"][0].id == task_id
    assert tasks.list_tasks(10, 0, "owner")["total"] == 0
