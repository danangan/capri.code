import json

import pytest

from loom_code.core.integrations.base import IntegrationError
from loom_code.core.integrations.sentry import SentryIntegration

ISSUES = "/api/0/organizations/my-team/issues"


@pytest.fixture
def create_call(api_server, create_caller):
    def create(organization="my-team"):
        return create_caller(
            SentryIntegration(),
            base_url=f"{api_server.url}/",
            organization=organization,
            token="my-hidden-token\n",
        )

    return create


@pytest.fixture
def call(create_call):
    return create_call()


@pytest.mark.parametrize("has_more", ["true", "false"])
def test_search(api_server, call, has_more):
    issue = {"id": "1", "shortId": "WEB-1", "project": {"slug": "web"}, "other": 1}
    link = (
        '<https://elsewhere.example/?cursor=a>; rel="previous"; results="false";'
        ' cursor="a", <https://elsewhere.example/?cursor=b>; rel="next";'
        f' results="{has_more}"; cursor="0:100:0"'
    )
    api_server.add("GET", f"{ISSUES}/", [issue], Link=link)
    result = call("search_issues", query="WEB-1", period="7d")
    assert result["issues"] == [{"id": "1", "shortId": "WEB-1", "project": "web"}]
    # There's always a next link
    assert result.get("next_page") == ("0:100:0" if has_more == "true" else None)
    [(_, path, _)] = api_server.requests
    assert "query=WEB-1&statsPeriod=7d" in path and "shortIdLookup=1" in path
    assert api_server.headers["Authorization"] == "Bearer my-hidden-token"


def test_private_data_is_left_out(api_server, call):
    frames = [{"function": f"f{i}", "vars": {"a": "private"}} for i in range(24)]
    frames.append(
        {
            "filename": "app.py",
            "lineNo": 7,
            "function": "run",
            "inApp": True,
            "context": [[6, "x = 1"], [7, "run(x)"]],
            "vars": {"password": "private"},
        }
    )
    value = {"type": "KeyError", "value": "'x'", "stacktrace": {"frames": frames}}
    value |= {"rawStacktrace": "private", "mechanism": {"data": "private"}}
    event = {
        "eventID": "e",
        "title": "KeyError",
        "release": {"version": "1.2", "data": "private"},
        "user": {"email": "private"},
        "context": {"a": "private"},
        "contexts": {"a": "private"},
        "tags": [{"key": "user", "value": "private"}],
        "entries": [
            {"type": "exception", "data": {"values": [value]}},
            {"type": "request", "data": {"cookies": "private", "headers": "private"}},
            {"type": "breadcrumbs", "data": {"values": ["private"]}},
        ],
    }
    issue = {"id": "1", "title": "KeyError", "metadata": "private"}
    api_server.add("GET", f"{ISSUES}/1/", issue)
    api_server.add("GET", f"{ISSUES}/1/events/latest/", event)
    result = call("get_issue", issue_id="1")
    assert "private" not in json.dumps(result)
    [exception] = result["latest_event"]["exceptions"]
    assert (exception["type"], exception["message"]) == ("KeyError", "'x'")
    assert (len(exception["frames"]), exception["omitted_frames"]) == (20, 5)
    assert exception["frames"][-1] == {
        "file": "app.py",
        "line": 7,
        "function": "run",
        "in_app": True,
        "code": "6: x = 1\n7: run(x)",
    }
    assert result["latest_event"]["release"] == "1.2"


def test_update_status_only_sends_the_status(api_server, call):
    api_server.add("PUT", f"{ISSUES}/1/", {})
    assert call("update_status", issue_id="1", status="resolved")
    assert api_server.requests == [("PUT", f"{ISSUES}/1/", {"status": "resolved"})]


def test_invalid_values_are_never_sent(api_server, call, create_call):
    for issue_id in ("", "WEB-1", "../1", "1/x", "1?a=b"):
        with pytest.raises(IntegrationError, match="isn't an issue's id"):
            call("get_issue", issue_id=issue_id)
        with pytest.raises(IntegrationError, match="isn't an issue's id"):
            call("update_status", issue_id=issue_id, status="resolved")
    for organization in ("", "..", "a/b", "a?b"):
        with pytest.raises(IntegrationError, match="isn't an organization's slug"):
            create_call(organization)("search_issues")
    assert api_server.requests == []


@pytest.mark.parametrize("detail", ["Not allowed", {"message": "Not allowed"}])
def test_errors(api_server, call, detail):
    api_server.add("GET", f"{ISSUES}/", {"detail": detail}, 403)
    with pytest.raises(IntegrationError, match="Not allowed. the token isn't") as e:
        call("search_issues")
    assert "my-hidden-token" not in str(e.value)
