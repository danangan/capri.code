"""Ported from backend-go's agent/prompts_test.go."""

import pytest

from capri.core.agent.chat import ChatAgent, ChatAgentConfig
from capri.core.agent.prompts import (
    RUN_CONTEXT_PROMPT,
    TASK_TOOLS_PROMPT,
    secrets_prompt,
    secrets_prompt_for,
)
from capri.core.agent.signature import (
    SIGNATURE_AUTHOR,
    SIGNATURE_ONLY_RULE,
    chat_signature,
    signature_id,
    task_run_signature,
)
from capri.core.agent.task import TaskAgent
from capri.core.agent_secret.dto import SecretEnv
from capri.core.llm import Endpoint

TASK_ID = "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed"
RUN_ID = "3f2a7c10-9e4d-4b8a-8f21-1c5d6e7f8a90"
CHAT_ID = "9c8b7a65-4321-4fed-8cba-9876543210fe"
ENDPOINT = Endpoint(url="http://localhost", token="x")


class Provider:
    """A sandbox without secrets in its environment"""

    instructions = ""

    def create(self, id): ...

    def stop(self, id): ...

    def discard(self, id): ...

    def run_command(self, id, command, secrets=()): ...


class KeyValueProvider(Provider):
    def set_secret_env(self, secrets): ...


def task_prompt(ids: bool, provider=None, secrets=()) -> str:
    return TaskAgent(
        TASK_ID,
        RUN_ID,
        "gpt-test",
        [],
        "Do the thing",
        ENDPOINT,
        0,
        None,  # ty: ignore[invalid-argument-type]
        provider or Provider(),  # ty: ignore[invalid-argument-type]
        secrets=secrets,
        signature_ids=ids,
    ).system_prompt


def chat_prompt(ids: bool) -> str:
    return ChatAgent(
        CHAT_ID,
        [],
        None,
        "gpt-test",
        ChatAgentConfig(0, ENDPOINT),
        None,  # ty: ignore[invalid-argument-type]
        Provider(),  # ty: ignore[invalid-argument-type]
        signature_ids=ids,
    ).system_prompt


def test_secrets_prompt_names_the_variables_without_values():
    got = secrets_prompt([SecretEnv("OPENAI_API_KEY", "sk-test-value")])
    assert "OPENAI_API_KEY" in got
    assert "sk-test-value" not in got
    assert "list_secrets" in got


def test_secrets_prompt_is_left_out_without_secrets():
    assert secrets_prompt([]) == ""


def test_secrets_prompt_for_leaves_them_out_without_a_sandbox_that_gets_them():
    secrets = [SecretEnv("OPENAI_API_KEY", "sk-test-value")]
    assert secrets_prompt_for(Provider(), secrets) == ""
    assert "OPENAI_API_KEY" in secrets_prompt_for(KeyValueProvider(), secrets)
    assert "OPENAI_API_KEY" in task_prompt(False, KeyValueProvider(), secrets)
    assert "OPENAI_API_KEY" not in task_prompt(False, Provider(), secrets)


def test_run_context_prompt_names_the_tools():
    for name in ("get_current_run", "get_previous_runs", "get_run_detail"):
        assert name in RUN_CONTEXT_PROMPT


def test_task_tools_prompt_mentions_confirmation():
    lower = TASK_TOOLS_PROMPT.lower()
    assert "confirm" in lower
    assert "cancel" in lower
    for name in ("create_task", "edit_task"):
        assert name in TASK_TOOLS_PROMPT


def test_signature_lines_link_the_full_id_and_show_five_characters():
    assert signature_id(TASK_ID) == "1b9d6"
    run = task_run_signature(TASK_ID, RUN_ID, True)
    for want in (
        "Authored by: Capri\n",
        f"Task: [1b9d6](capri://tasks/{TASK_ID})",
        f"Run: [3f2a7](capri://runs/{RUN_ID})",
    ):
        assert want in run
    assert "Chat:" not in run
    chat = chat_signature(CHAT_ID, True)
    assert "Authored by: Capri\n" in chat
    assert f"Chat: [9c8b7](capri://chats/{CHAT_ID})" in chat
    assert "Task:" not in chat and "Run:" not in chat


def test_signature_id_shows_a_short_id_whole():
    assert signature_id("abc") == "abc"


def test_agent_prompts_end_with_their_signature():
    task = task_prompt(True)
    assert task.endswith(task_run_signature(TASK_ID, RUN_ID, True).strip())
    assert "Chat:" not in task
    chat = chat_prompt(True)
    assert chat.endswith(chat_signature(CHAT_ID, True).strip())
    assert "Task:" not in chat


def test_signature_without_ids_is_the_author_line_alone():
    for signature in (
        task_run_signature(TASK_ID, RUN_ID, False),
        chat_signature(CHAT_ID, False),
    ):
        assert SIGNATURE_AUTHOR in signature
        for unwanted in ("Task:", "Run:", "Chat:", TASK_ID, RUN_ID, CHAT_ID):
            assert unwanted not in signature


@pytest.mark.parametrize("prompt", [task_prompt, chat_prompt])
def test_agent_prompt_signature_follows_the_setting(prompt):
    assert "the 5-character link text" in prompt(True)
    without = prompt(False)
    assert f"\n{SIGNATURE_AUTHOR}\n\n{SIGNATURE_ONLY_RULE}" in without
    assert "the 5-character link text" not in without
    for unwanted in (TASK_ID, RUN_ID, CHAT_ID):
        assert unwanted not in without
