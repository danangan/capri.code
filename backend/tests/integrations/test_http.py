import pytest

from loom_code.core.integrations.base import IntegrationError
from loom_code.core.integrations.http import ApiClient


def create_client(url, **kwargs):
    return ApiClient("Test", url, lambda body: [body["message"]], **kwargs)


def test_saved_logins_are_never_sent(api_server, tmp_path, monkeypatch):
    netrc = tmp_path / "netrc"
    netrc.write_text("machine 127.0.0.1 login me password my-saved-login\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    api_server.add("GET", "/x", {})
    create_client(api_server.url, headers={"Authorization": "Bearer mine"}).get("/x")
    assert api_server.headers["Authorization"] == "Bearer mine"
    create_client(api_server.url).get("/x")
    assert api_server.headers["Authorization"] is None


def test_redirects_are_not_followed(api_server):
    api_server.add("GET", "/x", {}, 302, Location=f"{api_server.url}/other")
    with pytest.raises(IntegrationError, match="redirected the request"):
        create_client(api_server.url, headers={"Private": "mine"}).get("/x")
    assert len(api_server.requests) == 1


@pytest.mark.parametrize("body", ["<html>", [], {}, {"message": None}, "null"])
def test_unexpected_errors_are_still_errors(api_server, body):
    api_server.add("GET", "/x", body, 500)
    with pytest.raises(IntegrationError) as error:
        create_client(api_server.url).get("/x")
    assert str(error.value) == "Test returned an error (500)"


def test_long_errors_are_shortened(api_server):
    api_server.add("GET", "/x", {"message": "a" * 5000}, 400)
    with pytest.raises(IntegrationError) as error:
        create_client(api_server.url).get("/x")
    assert len(str(error.value)) < 1100


@pytest.mark.parametrize("header", ["my-hidden\nkey", "my-hidden-kéy "])
def test_invalid_secrets_are_not_in_the_error(api_server, header):
    client = create_client(api_server.url, headers={"Authorization": header})
    with pytest.raises(IntegrationError, match="Could not get a response") as error:
        client.get("/x")
    assert "hidden" not in str(error.value)
    assert api_server.requests == []
