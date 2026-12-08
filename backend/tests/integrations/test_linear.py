import pytest

from loom_code.core.integrations import linear
from loom_code.core.integrations.base import IntegrationError


@pytest.fixture
def call(api_server, create_caller, monkeypatch):
    monkeypatch.setattr(linear, "API_URL", f"{api_server.url}/graphql")
    return create_caller(linear.LinearIntegration(), api_key="my-hidden-key\n")


@pytest.fixture
def respond(api_server):
    def respond(data, **kwargs):
        body = data if "errors" in data else {"data": data}
        api_server.add("POST", "/graphql", body, **kwargs)

    return respond


def test_search(api_server, call, respond):
    issue = {"identifier": "ENG-1", "title": "Bug", "assignee": None}
    issue |= {"state": {"name": "Todo"}, "team": {"key": "ENG"}}
    more = {"hasNextPage": True, "endCursor": "next"}
    respond({"searchIssues": {"nodes": [issue], "pageInfo": more}})
    assert call("search_issues", query="login", max_results=5) == {
        "issues": [
            {"identifier": "ENG-1", "title": "Bug", "state": "Todo", "team": "ENG"}
        ],
        "next_page": "next",
    }
    body = api_server.requests[0][2]
    assert body["variables"] == {"term": "login", "first": 5, "after": None}
    # Linear's API keys aren't bearer tokens
    assert api_server.headers["Authorization"] == "my-hidden-key"


def test_get_issue(call, respond):
    comment = {"body": "Me too", "user": {"name": "Ann"}}
    issue = {"identifier": "ENG-1", "state": {"name": "Todo"}}
    issue |= {"labels": {"nodes": [{"name": "bug"}]}}
    issue["comments"] = {"nodes": [comment], "pageInfo": {"hasNextPage": True}}
    respond({"issue": issue})
    assert call("get_issue", issue_id="ENG-1") == {
        "identifier": "ENG-1",
        "state": "Todo",
        "labels": ["bug"],
        "comments": [{"body": "Me too", "user": "Ann"}],
        "has_more_comments": True,
    }


def test_list_teams(call, respond):
    team = {"key": "ENG", "name": "Eng", "states": {"nodes": [{"name": "Done"}]}}
    respond({"teams": {"nodes": [team], "pageInfo": {"hasNextPage": False}}})
    expected = {"teams": [{"key": "ENG", "name": "Eng", "statuses": ["Done"]}]}
    assert call("list_teams") == expected


def test_changes(api_server, call, respond):
    issue = {"identifier": "ENG-2", "url": "u"}
    states = [{"id": "1", "name": "Todo"}, {"id": "2", "name": "Done"}]
    answers = {
        "FindTeam": {"teams": {"nodes": [{"id": "team"}]}},
        "CreateIssue": {"issueCreate": {"success": True, "issue": issue}},
        "GetStates": {"issue": {"team": {"states": {"nodes": states}}}},
        "SetState": {
            "issueUpdate": {"success": True, "issue": {"state": {"name": "Done"}}}
        },
    }

    def answer(body):
        [data] = [data for name, data in answers.items() if name in body["query"]]
        return {"data": data}

    api_server.add("POST", "/graphql", answer)
    assert call("create_issue", team_key="eng", title="New") == issue
    assert call("update_status", issue_id="ENG-2", status="done") == "Moved to Done"
    assert [body["variables"] for _, _, body in api_server.requests] == [
        {"key": "ENG"},
        {"input": {"teamId": "team", "title": "New"}},
        {"id": "ENG-2"},
        {"id": "ENG-2", "stateId": "2"},
    ]

    respond({"commentCreate": {"success": True}})
    call("add_comment", issue_id="ENG-1", comment="Fixed")
    expected = {"input": {"issueId": "ENG-1", "body": "Fixed"}}
    assert api_server.requests[-1][2]["variables"] == expected
    respond({"commentCreate": {"success": False}})
    with pytest.raises(IntegrationError, match="didn't make the change"):
        call("add_comment", issue_id="ENG-1", comment="Fixed")


def test_unknown_team_and_status(api_server, call, respond):
    respond({"teams": {"nodes": []}})
    with pytest.raises(IntegrationError, match="no team OPS"):
        call("create_issue", team_key="ops", title="New")
    states = [{"id": "1", "name": "Todo"}, {"id": "2", "name": "Done"}]
    respond({"issue": {"team": {"states": {"nodes": states}}}})
    with pytest.raises(IntegrationError, match="Use one of: Todo, Done"):
        call("update_status", issue_id="ENG-1", status="Closed")
    assert not any("mutation" in r[2]["query"] for r in api_server.requests)


@pytest.mark.parametrize("status", [200, 400])
def test_errors_never_have_the_key(call, respond, status):
    respond({"errors": [{"message": "Entity not found"}]}, status=status)
    with pytest.raises(IntegrationError, match="Entity not found") as error:
        call("add_comment", issue_id="ENG-1", comment="Hi")
    assert "my-hidden-key" not in str(error.value)
