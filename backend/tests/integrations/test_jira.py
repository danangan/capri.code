import base64
import json

import pytest
import requests

from loom_code.core.integrations.base import IntegrationError
from loom_code.core.integrations.jira.adf import from_adf, to_adf
from loom_code.core.integrations.jira.integration import JiraIntegration

API = "/rest/api/3"
EMAIL, TOKEN = "me@example.com", "my-hidden-token"


@pytest.fixture
def jira(api_server):
    add = api_server.add
    api_server.add = lambda method, path, *args, **kwargs: add(
        method, f"{API}{path}", *args, **kwargs
    )
    return api_server


@pytest.fixture
def call(jira):
    def call(name, base_url=jira.url, **args):
        values = {
            "base_url": base_url,
            "email": EMAIL,
            "api_token": f"{TOKEN}\n",
        }
        tools = {t.name: t for t in JiraIntegration().create_tools(values.__getitem__)}
        return tools[f"jira_{name}"].invoke(args)

    return call


def test_search(jira, call):
    fields = {
        "summary": "Broken login",
        "status": {"name": "To Do"},
        "assignee": {"displayName": "Sam", "accountId": "1"},
        "priority": None,
    }
    page = {"issues": [{"key": "WEB-1", "fields": fields}], "nextPageToken": "next"}
    jira.add("GET", "/search/jql", page)
    assert call("search_issues", jql="project = WEB", max_results=5) == {
        "issues": [
            {
                "key": "WEB-1",
                "summary": "Broken login",
                "status": "To Do",
                "assignee": "Sam",
            }
        ],
        "next_page_token": "next",
    }
    path = jira.requests[0][1]
    assert "jql=project+%3D+WEB&maxResults=5&fields=summary%2Cstatus" in path
    assert (
        jira.headers["Authorization"]
        == f"Basic {base64.b64encode(f'{EMAIL}:{TOKEN}'.encode()).decode()}"
    )

    jira.add("GET", "/search/jql", {"issues": []})
    assert call("search_issues", jql="a", next_page_token="next") == {"issues": []}
    assert jira.requests[1][1].endswith("&nextPageToken=next")


def test_get_issue_with_comments(jira, call):
    fields = {"summary": "Login", "description": to_adf("Steps"), "labels": []}
    jira.add("GET", "/issue/WEB-1", {"key": "WEB-1", "fields": fields})
    comment = {"author": {"displayName": "Sam"}, "created": "1", "body": to_adf("Hi")}
    jira.add("GET", "/issue/WEB-1/comment", {"comments": [comment], "total": 12})
    assert call("get_issue", issue_key=" web-1 ") == {
        "key": "WEB-1",
        "summary": "Login",
        "description": "Steps",
        "comments": [{"author": "Sam", "created": "1", "body": "Hi"}],
        "total_comments": 12,
    }
    assert "orderBy=-created&maxResults=10" in jira.requests[1][1]


def test_create_issue_and_comment(jira, call):
    jira.add("POST", "/issue", {"key": "WEB-2"}, 201)
    created = call(
        "create_issue",
        project_key="WEB",
        issue_type="Bug",
        summary="Login",
        description="Steps",
    )
    assert created == {"key": "WEB-2"}
    assert jira.requests[0][2] == {
        "fields": {
            "project": {"key": "WEB"},
            "issuetype": {"name": "Bug"},
            "summary": "Login",
            "description": to_adf("Steps"),
        }
    }
    jira.add("POST", "/issue/WEB-2/comment", {"id": "1"}, 201)
    assert call("add_comment", issue_key="WEB-2", comment="Hi") == "Comment added"
    assert jira.requests[1][2] == {"body": to_adf("Hi")}
    with pytest.raises(IntegrationError, match="empty"):
        call("add_comment", issue_key="WEB-2", comment=" ")
    assert len(jira.requests) == 2


def test_transition(jira, call):
    transitions = [
        {"id": "1", "name": "Start", "to": {"name": "In Progress"}},
        {"id": "2", "name": "Finish", "to": {"name": "Done"}},
        {"id": "3", "name": "Reject", "to": {"name": "Done"}},
    ]
    path = "/issue/WEB-1/transitions"
    jira.add("GET", path, {"transitions": transitions})
    jira.add("POST", path, None, 204)

    def move(transition):
        return call("transition_issue", issue_key="WEB-1", transition=transition)

    assert move("in progress") == "Moved to In Progress"
    assert move("Reject") == "Moved to Done"
    posts = [body for method, _, body in jira.requests if method == "POST"]
    assert posts == [{"transition": {"id": "1"}}, {"transition": {"id": "3"}}]

    with pytest.raises(IntegrationError, match="several.*Finish .to Done., Reject"):
        move("Done")
    with pytest.raises(IntegrationError, match="isn't available. Available: Start"):
        move("Blocked")
    assert len([r for r in jira.requests if r[0] == "POST"]) == 2


@pytest.mark.parametrize("key", ["", "WEB", "WEB-1/comment", "../WEB-1", "WEB-1?a=b"])
def test_invalid_issue_keys_are_never_sent(jira, call, key):
    with pytest.raises(IntegrationError, match="isn't an issue key"):
        call("get_issue", issue_key=key)
    assert jira.requests == []


def test_errors(jira, call):
    def error(status, body=None, **headers):
        jira.add("GET", "/search/jql", body or {}, status, **headers)
        with pytest.raises(IntegrationError) as e:
            call("search_issues", jql="a")
        assert TOKEN not in str(e.value)
        return str(e.value)

    body = {"errorMessages": ["Bad JQL"], "errors": {"summary": "is required"}}
    assert error(400, body).endswith("(400): Bad JQL; summary: is required")
    assert "check the email and API token" in error(401, "<html>")
    assert "isn't allowed" in error(403)
    assert "try again in 7 seconds" in error(429, Retry_After="7")
    assert error(503, ["unexpected"]) == "Jira returned an error (503)"
    assert "isn't JSON" in error(200, "<html>Sign in</html>")


def test_redirects_are_not_followed(jira, call):
    for status in (301, 302, 307, 308):
        target = f"{jira.url}/elsewhere"
        jira.add("GET", "/search/jql", {}, status, Location=target)
        with pytest.raises(IntegrationError, match="redirected"):
            call("search_issues", jql="a")
    assert not any("elsewhere" in path for _, path, _ in jira.requests)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.atlassian.net",
        "http://127.0.0.1.example.com",
        "ftp://example.com",
        "example.atlassian.net",
        "https://user:password@example.com",
        "https://example.com?a=b",
        "https://[broken",
        "",
    ],
)
def test_unsafe_urls_are_rejected(call, monkeypatch, url):
    monkeypatch.setattr(requests, "request", lambda *a, **k: pytest.fail("Sent"))
    with pytest.raises(IntegrationError, match="site URL"):
        call("search_issues", base_url=url, jql="a")


def test_base_url_for_tokens_with_scopes(call, monkeypatch):
    class Sent(Exception):
        pass

    def send(method, url, **kwargs):
        assert url == f"https://api.atlassian.com/ex/jira/cloud-id{API}/search/jql"
        assert kwargs["allow_redirects"] is False
        raise Sent

    monkeypatch.setattr(requests, "request", send)
    with pytest.raises(Sent):
        base_url = "https://api.atlassian.com/ex/jira/cloud-id/"
        call("search_issues", base_url=base_url, jql="a")


def test_agent_is_warned_that_a_failed_change_may_have_worked(jira, call, monkeypatch):
    comment = {"issue_key": "WEB-1", "comment": "Hi"}
    jira.add("POST", "/issue/WEB-1/comment", {}, 502)
    with pytest.raises(IntegrationError, match="may still have made the change"):
        call("add_comment", **comment)

    def time_out(*args, **kwargs):
        raise requests.ReadTimeout(f"secret {TOKEN}")

    monkeypatch.setattr(requests, "request", time_out)
    with pytest.raises(IntegrationError, match="ReadTimeout.*check before") as e:
        call("add_comment", **comment)
    assert TOKEN not in str(e.value)
    with pytest.raises(IntegrationError) as e:
        call("search_issues", jql="a")
    assert "made the change" not in str(e.value)


@pytest.mark.parametrize(
    "text",
    [
        "One line",
        "Two\nlines",
        "Intro\n```python\nx = 1\n\ny = 2\n```\nOutro",
        "```\ncode\n```",
    ],
)
def test_text_survives_conversion(text):
    assert from_adf(to_adf(text)) == text


def test_to_adf():
    assert to_adf("a\nb\n\n```js\nx\n```") == {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "a"},
                    {"type": "hardBreak"},
                    {"type": "text", "text": "b"},
                ],
            },
            {
                "type": "codeBlock",
                "attrs": {"language": "js"},
                "content": [{"type": "text", "text": "x"}],
            },
        ],
    }
    # ADF doesn't allow empty text
    assert '"text": ""' not in json.dumps(to_adf("a\n\n\n\nb\n```\n```\n"))


def test_from_adf_keeps_what_matters():
    def node(type, *content, **attrs):
        return {"type": type, "content": list(content), "attrs": attrs}

    def text(value, *marks):
        return {"type": "text", "text": value, "marks": list(marks)}

    link = {"type": "link", "attrs": {"href": "https://x.com"}}
    item = node("listItem", node("paragraph", text("Item")))
    document = node(
        "doc",
        node("heading", text("Title")),
        node("bulletList", item, item),
        node("paragraph", node("mention", text="@Sam"), text(" see "), text("X", link)),
        node("unknown", node("paragraph", text("Kept"))),
        node("paragraph", node("inlineCard", url="https://card")),
    )
    expected = "Title\n- Item\n- Item\n@Sam see [X](https://x.com)\nKept\nhttps://card"
    assert from_adf(document) == expected
    assert from_adf(None) == ""
    assert from_adf("plain") == "plain"
