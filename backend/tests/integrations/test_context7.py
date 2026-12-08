import pytest

from loom_code.core.integrations import context7
from loom_code.core.integrations.base import IntegrationError

SEARCH = "/api/v3/search"


@pytest.fixture
def call(api_server, create_caller, monkeypatch):
    monkeypatch.setattr(context7, "API_URL", f"{api_server.url}/api")
    integration = context7.Context7Integration()
    return create_caller(integration, api_key="my-hidden-key\n")


def test_search(api_server, call):
    api_server.add("GET", SEARCH, "Use useState — it's a hook")
    result = call("search_docs", question="How do I use state?", library="react")
    assert result == "Use useState — it's a hook"
    [(_, path, _)] = api_server.requests
    assert path == f"{SEARCH}?query=How+do+I+use+state%3F&type=txt&library=react"
    assert api_server.headers["Authorization"] == "Bearer my-hidden-key"


def test_says_if_the_version_is_missing(api_server, call):
    args = {"question": "Routes?", "library": "next.js", "version": "15.4"}
    api_server.add("GET", SEARCH, "Docs")
    assert call("search_docs", **args) == "Docs"
    headers = {"X_Context7_Search_Version": "unverified"}
    api_server.add("GET", SEARCH, "Docs", **headers)
    expected = "15.4 wasn't found, so this may be for another version.\n\nDocs"
    assert call("search_docs", **args) == expected
    with pytest.raises(IntegrationError, match="Add the library"):
        call("search_docs", question="Routes?", version="15.4")


def test_errors(api_server, call):
    error = {"error": "no_documentation_found"}
    api_server.add("GET", SEARCH, error, 404)
    assert call("search_docs", question="?") == "No documentation was found."
    api_server.add("GET", SEARCH, "<html>", 404)
    with pytest.raises(IntegrationError, match=r"error \(404\)"):
        call("search_docs", question="?")
    api_server.add("GET", SEARCH, {}, 429, Retry_After="30")
    with pytest.raises(IntegrationError, match="try again in 30 seconds"):
        call("search_docs", question="?")
