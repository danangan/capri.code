import pytest

from capri.core.agent_secret.dto import AgentSecretUpdate, NewAgentSecret
from capri.core.agent_secret.service import (
    AgentSecretNotFoundError,
    AgentSecretService,
    DuplicateNameError,
)
from capri.core.agent_secret.store import AgentSecretStore
from capri.core.security.encryption import SecretCipher


@pytest.fixture
def path(tmp_path):
    return tmp_path / "secrets.db"


@pytest.fixture
def store(path):
    return AgentSecretStore(path, SecretCipher(b"k" * 32, b"salt"))


@pytest.fixture
def service(store):
    return AgentSecretService(store)


def secret(name="OPENAI_API_KEY", description="For the evals", value="sk-test-value"):
    return NewAgentSecret(name=name, description=description, value=value)


def values(store):
    return [s.value for s in store.list_with_values()]


def test_secrets_keep_their_values_encrypted(store, path):
    created = store.create(secret())
    assert (created["name"], created["description"]) == (
        "OPENAI_API_KEY",
        "For the evals",
    )
    assert "value" not in created
    [listed] = store.list_secrets()
    assert "value" not in listed
    assert values(store) == ["sk-test-value"]
    assert b"sk-test-value" not in path.read_bytes()
    with pytest.raises(DuplicateNameError):
        store.create(secret(description="Again", value="other"))


def test_update_keeps_the_value_unless_given(store):
    created = store.create(secret())
    updated = store.update(created["id"], AgentSecretUpdate("OPENAI_KEY", "Renamed"))
    assert (updated["name"], updated["description"]) == ("OPENAI_KEY", "Renamed")
    assert values(store) == ["sk-test-value"]
    store.update(
        created["id"], AgentSecretUpdate("OPENAI_KEY", "Renamed", "sk-new-value")
    )
    assert values(store) == ["sk-new-value"]
    assert store.update("missing", AgentSecretUpdate("X", "Y")) is None


def test_renaming_to_another_secrets_name_is_refused(store):
    store.create(secret("ONE"))
    other = store.create(secret("TWO"))
    with pytest.raises(DuplicateNameError):
        store.update(other["id"], AgentSecretUpdate("ONE", "Taken"))


def test_delete_removes_the_secret(service, store):
    created = store.create(secret("TOKEN"))
    service.delete(created["id"])
    with pytest.raises(AgentSecretNotFoundError):
        service.delete(created["id"])
    assert store.list_secrets() == []


def test_update_of_a_missing_secret_is_not_found(service):
    with pytest.raises(AgentSecretNotFoundError):
        service.update("missing", AgentSecretUpdate("X", "Y"))


def test_environment_leaves_out_names_a_shell_cant_set(service, store):
    for name in ["OPENAI_API_KEY", "with-dash"]:
        store.create(secret(name, value="value"))
    [env] = service.environment()
    assert (env.name, env.value) == ("OPENAI_API_KEY", "value")


def test_metas_say_which_secrets_the_sandbox_gets(tmp_path):
    from capri.core.agent_secret.dto import NewAgentSecret, SecretMeta
    from capri.core.agent_secret.service import AgentSecretService
    from capri.core.agent_secret.store import AgentSecretStore
    from capri.core.settings.store import open_cipher

    path = tmp_path / "test.db"
    service = AgentSecretService(AgentSecretStore(path, open_cipher(path)))
    service.create(NewAgentSecret("OPENAI_API_KEY", "For the evals", "sk-x"))
    service.create(NewAgentSecret("not-a-shell-name", "Imported", "v"))
    assert service.metas() == [
        SecretMeta("OPENAI_API_KEY", "For the evals", True),
        SecretMeta("not-a-shell-name", "Imported", False),
    ]
