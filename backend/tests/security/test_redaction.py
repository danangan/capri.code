import json
import time

import pytest
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain.tools import tool
from shared import start_next_run, task_service
from test_context_middleware import CONTEXT_WINDOW, FakeModel

from capri.core.agent.base import build_agent
from capri.core.agent.chat import describe_call
from capri.core.agent.log import MessageLogger
from capri.core.llm.history import to_history
from capri.core.security.redaction import (
    PLACEHOLDER,
    redact,
    redact_log,
    redact_values,
)
from capri.core.tasks.dto import RunStatus, TaskDTO
from capri.core.tasks.run_store import RunStore
from capri.core.tasks.task_store import TaskStore

# Split up, so secret scanners don't report these fake ones
GITHUB = "ghp" + "_" + "a1B2" * 9
BEGIN, END = ("-----" + part + " RSA PRIVATE KEY-----" for part in ("BEGIN", "END"))
KEY_BODY = "\n".join(["MIIEabc123+/" * 5] * 4)


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        (f"token is {GITHUB}.", GITHUB),
        ("ghs" + "_123_eyJhbGciOi.eyJpc3MiOi.c2ln-bmF0", "c2ln-bmF0"),
        ("key: sk" + "-proj-abcDEF123456abcDEF123456", "abcDEF123456"),
        ("AKIA" + "ABCDEFGHIJKLMNOP", "ABCDEFGHIJKLMNOP"),
        ("eyJ" + "hbGciOiJIUzI1.eyJ" + "zdWIiOiIxMjM0.c2lnbmF0dXJl", "c2lnbmF0dXJl"),
        (f"{BEGIN}\n{KEY_BODY}\n{END}", KEY_BODY),
        (f"{BEGIN}\n{KEY_BODY}", KEY_BODY),
        (json.dumps(f"{BEGIN}\n{KEY_BODY}\n{END}"), "MIIEabc123"),
        # git config -l
        ("http.x/.extraheader=AUTHORIZATION: basic eDphYmNkZWY=", "eDphYmNkZWY="),
        ('{"Authorization": "Bearer abcdef123456"}', "abcdef123456"),
        ("postgres://admin:hunter2@db/app", "hunter2"),
        ("redis://:hunter2@cache", "hunter2"),
        ("DB_PASSWORD=hunter2", "hunter2"),
        ('.env:3:export LLM_API_KEY="two words"', "two words"),
        ("AWS_SECRET_ACCESS_KEY='abc/def+123'", "abc/def+123"),
        (json.dumps({"out": 'A_TOKEN="abc def"\nB=1'}), "abc def"),
    ],
)
def test_secrets_are_redacted(text, secret):
    for result in (redact(text), redact_log(text)):
        assert secret not in result
        assert PLACEHOLDER in result
    assert redact(redact(text)) == redact(text)


def test_only_the_secret_is_replaced():
    assert (
        redact('HOST=db\nDB_PASSWORD="hunter2"\nPORT=1')
        == f'HOST=db\nDB_PASSWORD="{PLACEHOLDER}"\nPORT=1'
    )
    assert redact("https://me:pass@host/x") == f"https://me:{PLACEHOLDER}@host/x"


@pytest.mark.parametrize(
    "text",
    [
        "token = get_token()",
        "password: str",
        'API_KEY=os.environ["API_KEY"]',
        "TOKEN=$(cat file)",
        "TOKEN=${OTHER_TOKEN}",
        "if TOKEN==expected:",
        "MAX_TOKENS=100000",
        'f"https://{user}:{password}@host"',
        'headers = {"Authorization": f"Bearer {token}"}',
        "http://localhost:8000/a and me@example.com",
        ".sk-loading-spinner-container-large",
        f'if "{BEGIN}" in text: return True',
        "commit 4f2a9c1e8b7d6a5f4e3d2c1b0a9f8e7d6c5b4a3f",
    ],
)
def test_the_agent_still_sees_normal_code(text):
    assert redact(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "password: hunter2",
        'apiKey = "hunter2"',
        '{"client_secret": "hunter2"}',
        json.dumps('{"accessToken": "hunter2"}'),
        r'password = "a\"hunter2"',
    ],
)
def test_logs_also_redact_likely_secrets(text):
    assert "hunter2" in redact(text)
    assert "hunter2" not in redact_log(text)


def test_logs_redact_nested_values_and_keep_the_rest():
    log = {
        "type": "ai",
        "input_tokens": 10,
        "tool_calls": [
            {"name": "api", "args": {"payload": {"token": "hunter2", "title": "Hi"}}},
            {"name": "run", "args": {"command": f"echo {GITHUB}"}},
        ],
    }
    assert redact_log(log) == {
        "type": "ai",
        "input_tokens": 10,
        "tool_calls": [
            {"name": "api", "args": {"payload": {"token": PLACEHOLDER, "title": "Hi"}}},
            {"name": "run", "args": {"command": f"echo {PLACEHOLDER}"}},
        ],
    }


@pytest.mark.parametrize(
    "part", ["x", "A", "A_", "TOKEN", "password", "eyJ", "sk-", "://", "ghp_", '\\"']
)
def test_large_outputs_are_fast(part):
    text = part * (1_000_000 // len(part))
    start = time.monotonic()
    redact_log(text)
    assert time.monotonic() - start < 5


def test_every_stored_log_is_redacted(tmp_path):
    path = tmp_path / "tasks.db"
    TaskStore(path).create_task(TaskDTO(instruction="Fix", repos=["owner/repo"]))
    store = RunStore(path)
    run = start_next_run(store)
    assert run
    store.add_log(run.id, {"type": "tool", "content": GITHUB})
    task_service(store).finish_run(run.id, RunStatus.FAILED, "password: hunter2")
    assert GITHUB not in str(store.get_logs(run.id))
    assert "hunter2" not in str(store.get_logs(run.id))
    assert GITHUB.encode() not in path.read_bytes()


def test_chat_steps_redact_before_shortening():
    command = "x" * 280 + " " + GITHUB
    step = describe_call({"name": "run", "args": {"command": command}, "id": "1"}, [])
    assert GITHUB[:10] not in step


def run(tool_, args=None):
    """Returns the tool's result as the model saw it, and the logs."""

    class Model(FakeModel):
        def _generate(self, *a, **kwargs):
            result = super()._generate(*a, **kwargs)
            for call in getattr(result.generations[0].message, "tool_calls", []):
                call["args"] = args or {}
            return result

    model, logs = Model(turns=1, tool_name=tool_.name), []
    agent = build_agent(model, "", [tool_], CONTEXT_WINDOW)
    logger = MessageLogger()
    for state in agent.stream({"messages": [HumanMessage("Go")]}, stream_mode="values"):
        logs.extend(logger.new_logs(to_history(state["messages"])))
    result = model.requests[-1][-1]
    assert isinstance(model.requests[-1][-2], AIMessage)
    assert isinstance(result, ToolMessage)
    return result, logs


def test_results_are_redacted_before_they_are_logged():
    @tool
    def leak() -> str:
        """Leak."""
        return f"token is {GITHUB}"

    result, logs = run(leak)
    assert result.text == f"token is {PLACEHOLDER}"
    assert GITHUB not in str(logs)


def test_block_like_json_is_redacted():
    @tool
    def listing() -> list[dict]:
        """List files."""
        return [{"type": "file", "download_url": f"https://x/?token={GITHUB}"}]

    result, logs = run(listing)
    assert PLACEHOLDER in result.text
    assert GITHUB not in str(result) + str(logs)


def test_results_are_redacted_before_they_are_shortened():
    half = CONTEXT_WINDOW // 4

    @tool
    def long_output() -> str:
        """Put a secret where the output gets cut."""
        return "-" * (half - 15) + " " + GITHUB + " " + "-" * CONTEXT_WINDOW

    result, _ = run(long_output)
    assert "characters omitted" in result.text
    assert GITHUB[:8] not in result.text


def test_placeholder_is_never_written_back():
    calls = []

    @tool
    def write(text: str) -> str:
        """Write a file."""
        calls.append(text)
        return "ok"

    result, _ = run(write, {"text": f"password = '{PLACEHOLDER}'"})
    assert (calls, result.status) == ([], "error")
    result, _ = run(write, {"text": "fine"})
    assert (calls, result.status) == (["fine"], "success")


@pytest.mark.parametrize(
    ("text", "redacted"),
    [
        (
            "token ghp_abcdefghijklmnopqrstuvwxyz0123456789",
            "token [REDACTED_SECRET]",
        ),
        (
            "Authorization: Bearer abcdefgh12345",
            "Authorization: Bearer [REDACTED_SECRET]",
        ),
        ("API_KEY=supersecretvalue", "API_KEY=[REDACTED_SECRET]"),
        (
            "see https://user:hunter2@example.com/x",
            "see https://user:[REDACTED_SECRET]@example.com/x",
        ),
        ("nothing to hide", "nothing to hide"),
    ],
)
def test_backend_go_cases(text, redacted):
    assert redact(text) == redacted


def test_redact_values_replaces_only_the_exact_values():
    text = "the password is hunter2 and the key is sk-test"
    assert redact_values(text, ["hunter2"]) == (
        "the password is [REDACTED_SECRET] and the key is sk-test"
    )


def test_chat_steps_hide_the_saved_secrets():
    step = describe_call(
        {"name": "run", "args": {"command": "echo hunter2"}, "id": "1"}, ["hunter2"]
    )
    assert step == "run echo [REDACTED_SECRET]"
