import stat
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlcipher3
from pydantic import SecretStr

from capri.core.db.engine import connect
from capri.core.settings.dto import GitHubConfig, LLMProvider, UserConfig
from capri.core.settings.store import NotConfiguredError, open_user_config_store
from capri.core.tasks.dto import TaskDTO
from capri.core.tasks.task_store import TaskStore

PROVIDER = {"name": "p", "api_url": "http://llm/v1", "api_key": "llm-secret"}
SAVED = LLMProvider.model_validate(PROVIDER | {"type": "openai"})


@pytest.fixture
def github():
    return {"api_token": "ghp_secret"}


def test_settings_persist(user_config_store, tmp_path, github):
    assert user_config_store.get() == UserConfig()
    user_config_store.save_providers([SAVED])
    user_config_store.save_github(GitHubConfig.model_validate(github))

    store = open_user_config_store(tmp_path / "test.db")
    assert store.get_providers() == [SAVED]
    assert store.get_github() == GitHubConfig.model_validate(github)


def test_the_old_single_llm_section_is_ignored(user_config_store, tmp_path):
    with connect(tmp_path / "test.db") as conn:
        conn.execute(
            "INSERT INTO user_config VALUES"
            ' (1, json(\'{"llm": {"api_url": "http://llm/v1"}}\'), \'\')'
        )
    assert user_config_store.get() == UserConfig()


def test_missing_settings(user_config_store):
    assert user_config_store.get_providers() == []
    with pytest.raises(NotConfiguredError, match="GitHub"):
        user_config_store.get_github()


def test_concurrent_saves_keep_both_sections(tmp_path, github):
    github_config = GitHubConfig.model_validate(github)
    for i in range(10):
        store = open_user_config_store(tmp_path / f"{i}.db")
        with ThreadPoolExecutor(2) as pool:
            saves = [
                pool.submit(store.save_providers, [SAVED]),
                pool.submit(store.save_github, github_config),
            ]
        for save in saves:
            save.result()
        assert store.get() == UserConfig(providers=[SAVED], github=github_config)


def test_database_is_private_and_only_accepts_one_row(user_config_store, tmp_path):
    path = tmp_path / "test.db"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with connect(path) as conn, pytest.raises(sqlcipher3.IntegrityError):
        conn.execute("INSERT INTO user_config VALUES (2, '{}', '')")


def test_shares_a_database_with_tasks(user_config_store, tmp_path):
    (tmp_path / "test.db").chmod(0o644)
    tasks = TaskStore(tmp_path / "test.db")
    assert stat.S_IMODE((tmp_path / "test.db").stat().st_mode) == 0o600
    task_id = tasks.create_task(TaskDTO(instruction="Fix", repos=["owner/repo"]))
    user_config_store.save_providers([SAVED])
    assert tasks.get_task(task_id)
    assert user_config_store.get_providers() == [SAVED]


DEFAULTS = {
    "providers": [],
    "github": None,
    "sandbox": {"enabled": True},
    "agent": {"default_model": None, "context_windows": {}},
    "worker": {"max_concurrent_runs": 1},
    "updater": {"enabled": True, "last_checked_at": None},
    "quit_warning": {"disabled": False},
}


def test_api_never_returns_secrets(client, github):
    assert client.get("/config").json() == DEFAULTS
    assert client.post("/config/providers", json=PROVIDER).status_code == 201
    assert client.put("/config/github", json=github).status_code == 204
    assert client.get("/config").json() == DEFAULTS | {
        "providers": [{"name": "p", "type": "openai", "api_url": "http://llm/v1"}],
        "github": {"signature_ids": True},
    }


def test_secrets_are_hidden_when_logged(github):
    config = UserConfig.model_validate(
        {"providers": [PROVIDER | {"type": "openai"}], "github": github}
    )
    assert "llm-secret" not in repr(config)
    assert "ghp_secret" not in repr(config)


def test_saved_api_key_is_not_reused_for_another_server(client, user_config_store):
    assert client.post("/config/providers", json=PROVIDER).status_code == 201
    same = {"api_url": "http://llm/v1"}
    attacker = {"api_url": "http://attacker/v1"}
    assert client.put("/config/providers/p", json=same).status_code == 204
    response = client.put("/config/providers/p", json=attacker)
    assert response.status_code == 422
    assert response.json() == {
        "detail": "Enter the API key, which is required for a new URL"
    }
    assert user_config_store.get_providers() == [SAVED]

    new = attacker | {"api_key": "new-secret"}
    assert client.put("/config/providers/p", json=new).status_code == 204
    assert user_config_store.get_providers()[0].api_key == SecretStr("new-secret")


def test_providers_are_found_by_name(client):
    assert (
        client.put(
            "/config/providers/gone", json={"api_url": "http://x/v1"}
        ).status_code
        == 404
    )
    assert client.delete("/config/providers/gone").status_code == 404
    client.post("/config/providers", json=PROVIDER)
    assert client.post("/config/providers", json=PROVIDER).status_code == 422
    assert client.delete("/config/providers/P").status_code == 204
    assert client.get("/config").json()["providers"] == []


def test_api_token_is_saved_and_kept_if_omitted(client, user_config_store):
    assert client.put("/config/github", json={}).status_code == 422

    assert (
        client.put("/config/github", json={"api_token": " ghp_x "}).status_code == 204
    )
    assert user_config_store.get_github().api_token == SecretStr("ghp_x")
    assert client.put("/config/github", json={}).status_code == 204
    assert user_config_store.get_github().api_token == SecretStr("ghp_x")


def test_a_saved_github_app_is_dropped(user_config_store, tmp_path):
    user_config_store.save_providers([SAVED])
    app = '{"auth_type": "app", "app_client_id": "id", "app_private_key": "x"}'
    with connect(tmp_path / "test.db") as conn:
        conn.execute(
            "UPDATE user_config SET config = json_set(config, '$.github', json(?))",
            (app,),
        )
    assert user_config_store.get() == UserConfig(providers=[SAVED])


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "providers", PROVIDER | {"api_url": "llm/v1"}),
        ("POST", "providers", PROVIDER | {"api_key": " "}),
        ("POST", "providers", PROVIDER | {"name": "a/b"}),
        ("POST", "providers", PROVIDER | {"type": "other"}),
        ("PUT", "github", {"api_token": " "}),
        ("PUT", "worker", {"max_concurrent_runs": 11}),
    ],
)
def test_invalid_settings_are_rejected(client, user_config_store, method, path, body):
    response = client.request(method, f"/config/{path}", json=body)
    assert response.status_code == 422
    assert user_config_store.get() == UserConfig()


def test_the_other_sections_are_saved(client):
    for path, body in [
        ("sandbox", {"enabled": False}),
        ("worker", {"max_concurrent_runs": 3}),
        ("updater", {"enabled": False}),
        ("quit-warning", {"disabled": True}),
    ]:
        assert client.put(f"/config/{path}", json=body).status_code == 204
    assert client.get("/config").json() == DEFAULTS | {
        "sandbox": {"enabled": False},
        "worker": {"max_concurrent_runs": 3},
        "updater": {"enabled": False, "last_checked_at": None},
        "quit_warning": {"disabled": True},
    }
    assert client.post("/config/updater/check").json() == {"check": False}
