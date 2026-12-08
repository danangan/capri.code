import pytest

from loom_code.core.db.engine import connect
from loom_code.core.security.encryption import DecryptionError
from loom_code.core.settings.store import open_cipher
from loom_code.core.variables.dto import Variable
from loom_code.core.variables.store import VariableStore

SECRET = Variable("my-hidden-value", secret=True)
PLAIN = Variable("https://example.com", secret=False)


def test_variables_persist_and_secrets_are_encrypted(variable_store, tmp_path):
    path = tmp_path / "test.db"
    variable_store.save("MY_TOKEN", SECRET)
    variable_store.save("MY_URL", PLAIN)
    store = VariableStore(path, open_cipher(path))
    assert (store.get("MY_TOKEN"), store.get("MY_URL")) == (SECRET, PLAIN)
    assert store.get("MISSING") is None
    assert SECRET.value.encode() not in path.read_bytes()
    # SQLCipher encrypts the rest
    assert PLAIN.value.encode() not in path.read_bytes()
    assert SECRET.value not in repr(SECRET)

    assert store.delete("MY_TOKEN")
    assert not store.delete("MY_TOKEN")
    assert [v["name"] for v in store.list_variables()] == ["MY_URL"]


def test_secret_needs_the_same_salt(variable_store, tmp_path):
    variable_store.save("MY_TOKEN", SECRET)
    variable_store.save("MY_URL", PLAIN)
    with connect(tmp_path / "test.db") as conn:
        conn.execute("DELETE FROM system_data")
    store = VariableStore(tmp_path / "test.db", open_cipher(tmp_path / "test.db"))
    with pytest.raises(DecryptionError, match="MY_TOKEN, save it again"):
        store.get("MY_TOKEN")
    assert store.get("MY_URL") == PLAIN
    assert len(store.list_variables()) == 2


def test_api_never_returns_secrets(client, variable_store):
    def save(name, variable):
        body = {"value": variable.value, "secret": variable.secret}
        assert client.put(f"/variables/{name}", json=body).status_code == 204

    save("MY_TOKEN", SECRET)
    save("MY_URL", PLAIN)
    response = client.get("/variables")
    assert SECRET.value not in response.text
    assert [(v["name"], v["value"], v["secret"]) for v in response.json()] == [
        ("MY_TOKEN", None, True),
        ("MY_URL", PLAIN.value, False),
    ]

    # It can't become a variable without its value
    response = client.put("/variables/MY_TOKEN", json={"secret": False})
    assert response.status_code == 422
    assert variable_store.get("MY_TOKEN") == SECRET

    assert client.delete("/variables/MY_TOKEN").status_code == 204
    assert client.delete("/variables/MY_TOKEN").status_code == 404


@pytest.mark.parametrize("name", ["lower", "1ST", "A-B", "A B", "A" * 101])
def test_invalid_names_are_rejected(client, variable_store, name):
    body = {"value": "x", "secret": False}
    assert client.put(f"/variables/{name}", json=body).status_code == 422
    assert variable_store.list_variables() == []


def test_empty_values_are_rejected(client):
    body = {"value": "", "secret": True}
    assert client.put("/variables/MY_TOKEN", json=body).status_code == 422


def test_api_needs_the_token(client):
    headers = {"Authorization": "Bearer wrong"}
    for path in ("/variables", "/integrations"):
        assert client.get(path, headers=headers).status_code == 401
