import base64

import pytest

from loom_code.core.integrations.base import IntegrationError
from loom_code.core.integrations.confluence import ConfluenceIntegration

API = "/wiki/api/v2"


@pytest.fixture(params=["", "/wiki", "/wiki/"])
def call(request, api_server, create_caller):
    return create_caller(
        ConfluenceIntegration(),
        base_url=f"{api_server.url}{request.param}",
        email="me@example.com",
        api_token="my-hidden-token\n",
    )


def storage(value):
    return {"storage": {"value": value}}


def test_search(api_server, call):
    item = {"content": {"id": "1", "type": "page"}, "title": "Deploying"}
    # Only its cursor is used
    links = {"next": "https://elsewhere.example/rest/api/search?cursor=a%3Db&limit=1"}
    body = {"results": [item, {"entityType": "space"}], "_links": links}
    api_server.add("GET", "/wiki/rest/api/search", body)
    result = call("search", cql='text ~ "deploy"')
    assert [(r["id"], r["type"]) for r in result["results"]] == [
        ("1", "page"),
        (None, "space"),
    ]
    assert result["next_page"] == "a=b"
    call("search", cql="type = page", cursor="a=b")
    assert "cursor=a%3Db" in api_server.requests[1][1]
    expected = base64.b64encode(b"me@example.com:my-hidden-token").decode()
    assert api_server.headers["Authorization"] == f"Basic {expected}"


def test_read(api_server, call):
    page = {"id": "1", "title": "Plan", "version": {"number": 3}}
    api_server.add("GET", f"{API}/pages/1", page | {"body": storage("<p>Hi</p>")})
    result = call("get_page", page_id="1")
    assert (result["content"], result["version"]) == ("<p>Hi</p>", 3)
    comment = {"version": {"createdAt": "t"}, "body": storage("<p>Yes</p>")}
    for kind in ("footer", "inline"):
        path = f"{API}/pages/1/{kind}-comments"
        api_server.add("GET", path, {"results": [comment]})
        result = call("list_comments", page_id="1", inline=kind == "inline")
        assert result == {"comments": [{"created": "t", "content": "<p>Yes</p>"}]}


def test_changes_escape_html(api_server, call):
    api_server.add("GET", f"{API}/spaces", {"results": [{"id": "9"}]})
    api_server.add("POST", f"{API}/pages", {"id": "2", "title": "New"})
    api_server.add("POST", f"{API}/footer-comments", {}, 201)
    text = "a < b\nline\n\n<script>"
    args = {"space_key": "DEV", "title": "New", "text": text, "parent_id": "1"}
    assert call("create_page", **args) == {"id": "2", "title": "New"}
    call("add_comment", page_id="2", comment="Done")
    _, page, comment = (body for _, _, body in api_server.requests)
    value = "<p>a &lt; b<br/>line</p><p>&lt;script&gt;</p>"
    assert page == {
        "spaceId": "9",
        "status": "current",
        "title": "New",
        "body": {"representation": "storage", "value": value},
        "parentId": "1",
    }
    assert comment["pageId"] == "2"
    assert comment["body"]["value"] == "<p>Done</p>"


def test_invalid_values_never_change_anything(api_server, call):
    for page_id in ("", "../1", "1/x", "1?a=b", "١"):
        with pytest.raises(IntegrationError, match="isn't a page ID"):
            call("get_page", page_id=page_id)
        with pytest.raises(IntegrationError, match="isn't a page ID"):
            call("add_comment", page_id=page_id, comment="Hi")
    assert api_server.requests == []
    api_server.add("GET", f"{API}/spaces", {"results": []})
    with pytest.raises(IntegrationError, match="no space OPS"):
        call("create_page", space_key="OPS", title="New", text="Hi")
    assert [method for method, _, _ in api_server.requests] == ["GET"]


def test_errors(api_server, call):
    error = {"errors": [{"title": "Not found", "detail": "No page"}]}
    api_server.add("GET", f"{API}/pages/1", error, 404)
    with pytest.raises(IntegrationError, match="Not found: No page. it doesn't exist"):
        call("get_page", page_id="1")
    api_server.add("GET", "/wiki/rest/api/search", {"message": "Bad CQL"}, 400)
    with pytest.raises(IntegrationError, match="Bad CQL"):
        call("search", cql="x")
