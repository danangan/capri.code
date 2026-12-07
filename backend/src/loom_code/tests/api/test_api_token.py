import os

import pytest

from loom_code.core.api.token import TOKEN_ENV, take_token
from loom_code.tests.conftest import API_TOKEN


def endpoints(client):
    return [
        (method, path)
        for path, methods in client.app.openapi()["paths"].items()
        for method in methods
    ]


@pytest.mark.parametrize(
    "authorization",
    [None, "", "Bearer", "Bearer ", "Bearer wrong", f"Basic {API_TOKEN}", API_TOKEN],
)
def test_everything_but_the_health_check_needs_the_token(client, authorization):
    del client.headers["Authorization"]
    headers = {} if authorization is None else {"Authorization": authorization}
    checked = endpoints(client)
    assert len(checked) > 15
    assert ("put", "/config/sandbox") in checked
    assert ("post", "/chats") in checked
    for method, path in checked:
        response = client.request(method, path, headers=headers)
        expected = 200 if path == "/healthz" else 401
        assert (path, response.status_code) == (path, expected)


def test_non_ascii_token_is_rejected(client):
    headers = {"Authorization": "Bearer tökén".encode()}
    assert client.get("/config", headers=headers).status_code == 401


def test_rejected_changes_are_not_made(client, user_config_store):
    headers = {"Authorization": "Bearer wrong"}
    response = client.put("/config/sandbox", json={"enabled": False}, headers=headers)
    assert response.status_code == 401
    assert user_config_store.get().sandbox.enabled

    assert client.put("/config/sandbox", json={"enabled": False}).status_code == 204
    assert not user_config_store.get().sandbox.enabled


def test_token_is_taken_from_the_environment(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, " " + "a" * 64 + "\n")
    assert take_token() == "a" * 64
    assert TOKEN_ENV not in os.environ


@pytest.mark.parametrize("value", [None, "", "short"])
def test_missing_or_short_token_is_not_accepted(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(TOKEN_ENV, raising=False)
    else:
        monkeypatch.setenv(TOKEN_ENV, value)
    with pytest.raises(ValueError, match=TOKEN_ENV):
        take_token()
