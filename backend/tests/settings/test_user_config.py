import stat
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlcipher3
from pydantic import SecretStr

from capri.core.db.engine import connect
from capri.core.settings.dto import GitHubConfig, LLMConfig, UserConfig
from capri.core.settings.store import NotConfiguredError, open_user_config_store
from capri.core.tasks.dto import TaskDTO
from capri.core.tasks.task_store import TaskStore

LLM = {"api_url": "http://llm/v1", "api_key": "llm-secret"}


@pytest.fixture
def github():
    return {"api_token": "ghp_secret"}


def test_settings_persist(user_config_store, tmp_path, github):
    assert user_config_store.get() == UserConfig()
    user_config_store.save_llm(LLMConfig.model_validate(LLM))
    user_config_store.save_github(GitHubConfig.model_validate(github))

    store = open_user_config_store(tmp_path / "test.db")
    assert store.get_llm() == LLMConfig.model_validate(LLM)
    assert store.get_github() == GitHubConfig.model_validate(github)


def test_settings_saved_with_a_provider_still_load(user_config_store, tmp_path):
    user_config_store.save_llm(LLMConfig.model_validate(LLM))
    with connect(tmp_path / "test.db") as conn:
        conn.execute(
            "UPDATE user_config SET config = json_set(config, '$.llm.provider', 'openai')"
        )
    assert user_config_store.get_llm() == LLMConfig.model_validate(LLM)


def test_missing_settings(user_config_store):
    with pytest.raises(NotConfiguredError, match="LLM"):
        user_config_store.get_llm()
    with pytest.raises(NotConfiguredError, match="GitHub"):
        user_config_store.get_github()


def test_concurrent_saves_keep_both_sections(tmp_path, github):
    llm_config = LLMConfig.model_validate(LLM)
    github_config = GitHubConfig.model_validate(github)
    for i in range(10):
        store = open_user_config_store(tmp_path / f"{i}.db")
        with ThreadPoolExecutor(2) as pool:
            saves = [
                pool.submit(store.save_llm, llm_config),
                pool.submit(store.save_github, github_config),
            ]
        for save in saves:
            save.result()
        assert store.get() == UserConfig(llm=llm_config, github=github_config)


def test_database_is_private_and_only_accepts_one_json_row(user_config_store, tmp_path):
    path = tmp_path / "test.db"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with connect(path) as conn:
        for row in [(1, "not json"), (2, "{}")]:
            with pytest.raises(sqlcipher3.IntegrityError):
                conn.execute("INSERT INTO user_config VALUES (?, ?, '')", row)


def test_shares_a_database_with_tasks(user_config_store, tmp_path):
    (tmp_path / "test.db").chmod(0o644)
    tasks = TaskStore(tmp_path / "test.db")
    assert stat.S_IMODE((tmp_path / "test.db").stat().st_mode) == 0o600
    task_id = tasks.create_task(TaskDTO(instruction="Fix", repos=["owner/repo"]))
    user_config_store.save_llm(LLMConfig.model_validate(LLM))
    assert tasks.get_task(task_id)
    assert user_config_store.get_llm().api_url == LLM["api_url"]


def test_api_never_returns_secrets(client, github):
    assert client.get("/config").json() == {
        "llm": None,
        "github": None,
        "sandbox": {"enabled": True},
        "agent": {"default_model": None, "context_windows": {}},
    }
    assert client.put("/config/llm", json=LLM).status_code == 204
    assert client.put("/config/github", json=github).status_code == 204
    assert client.get("/config").json() == {
        "llm": {"api_url": "http://llm/v1"},
        "github": {},
        "sandbox": {"enabled": True},
        "agent": {"default_model": None, "context_windows": {}},
    }


def test_secrets_are_hidden_when_logged(github):
    config = UserConfig.model_validate({"llm": LLM, "github": github})
    assert "llm-secret" not in repr(config)
    assert "ghp_secret" not in repr(config)


def test_saved_api_key_is_not_reused_for_another_server(client, user_config_store):
    change = {"api_url": "http://attacker/v1"}
    unchanged = {k: v for k, v in LLM.items() if k != "api_key"}
    assert client.put("/config/llm", json=unchanged).status_code == 422

    client.put("/config/llm", json=LLM)
    assert client.put("/config/llm", json=unchanged).status_code == 204
    assert client.put("/config/llm", json=unchanged | change).status_code == 422
    assert user_config_store.get_llm() == LLMConfig.model_validate(LLM)

    new = LLM | change | {"api_key": "new-secret"}
    assert client.put("/config/llm", json=new).status_code == 204
    assert user_config_store.get_llm().api_key == SecretStr("new-secret")


def test_api_token_is_saved_and_kept_if_omitted(client, user_config_store):
    assert client.put("/config/github", json={}).status_code == 422

    assert (
        client.put("/config/github", json={"api_token": " ghp_x "}).status_code == 204
    )
    assert user_config_store.get_github().api_token == SecretStr("ghp_x")
    assert client.put("/config/github", json={}).status_code == 204
    assert user_config_store.get_github().api_token == SecretStr("ghp_x")


def test_a_saved_github_app_is_dropped(user_config_store, tmp_path):
    user_config_store.save_llm(LLMConfig.model_validate(LLM))
    app = '{"auth_type": "app", "app_client_id": "id", "app_private_key": "x"}'
    with connect(tmp_path / "test.db") as conn:
        conn.execute(
            "UPDATE user_config SET config = json_set(config, '$.github', json(?))",
            (app,),
        )
    assert user_config_store.get() == UserConfig(llm=LLMConfig.model_validate(LLM))


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("llm", LLM | {"api_url": "llm/v1"}),
        ("llm", LLM | {"api_key": ""}),
        ("github", {"api_token": " "}),
    ],
)
def test_invalid_settings_are_rejected(client, user_config_store, path, body):
    assert client.put(f"/config/{path}", json=body).status_code == 422
    assert user_config_store.get() == UserConfig()
