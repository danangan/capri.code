import pytest

from loom_code.core.integrations import notion
from loom_code.core.integrations.base import IntegrationError

PAGE = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def call(api_server, create_caller, monkeypatch):
    monkeypatch.setattr(notion, "API_URL", f"{api_server.url}/v1")
    return create_caller(notion.NotionIntegration(), token="my-hidden-token\n")


def text(value):
    return [{"plain_text": value}]


def test_search(api_server, call):
    page = {"object": "page", "id": PAGE, "url": "u", "last_edited_time": "t"}
    page["properties"] = {"Name": {"type": "title", "title": text("Plan")}}
    source = {"object": "data_source", "id": "2", "title": text("Tasks")}
    # Its columns also have a title, but it's not a name
    source["properties"] = {"Name": {"type": "title", "title": {}}}
    body = {"results": [page, source], "has_more": True, "next_cursor": "next"}
    api_server.add("POST", "/v1/search", body)
    result = call("search", title="Plan", type="page")
    assert [r["title"] for r in result["results"]] == ["Plan", "Tasks"]
    assert result["next_page"] == "next"
    assert api_server.requests[0][2] == {
        "query": "Plan",
        "page_size": 20,
        "filter": {"property": "object", "value": "page"},
    }
    assert api_server.headers["Authorization"] == "Bearer my-hidden-token"
    assert api_server.headers["Notion-Version"] == "2026-12-01"


def test_read(api_server, call):
    page = {"markdown": "# Plan", "truncated": True, "unknown_block_ids": ["x"]}
    api_server.add("GET", f"/v1/pages/{PAGE}/markdown", page)
    assert call("get_page", page_id=PAGE) == {
        "markdown": "# Plan",
        "truncated": True,
        "missing_block_ids": ["x"],
    }
    assert api_server.requests[0][1].endswith("?markdown_version=v2")

    comments = {"results": [{"created_time": "t", "rich_text": text("Hi")}]}
    api_server.add("GET", "/v1/comments", comments)
    result = call("list_comments", page_id=PAGE)
    assert result == {"comments": [{"created": "t", "text": "Hi"}]}

    api_server.add("POST", f"/v1/data_sources/{PAGE}/query", {"results": []})
    result = call("list_rows", data_source_id=PAGE, start_cursor="next")
    assert result == {"results": []}
    expected = {"page_size": 20, "result_type": "page", "start_cursor": "next"}
    assert api_server.requests[-1][2] == expected


def test_changes(api_server, call):
    api_server.add("POST", "/v1/pages", {"id": "new", "url": "u"})
    api_server.add("POST", "/v1/comments", {})
    result = call("create_page", parent_page_id=PAGE, title="Notes", markdown="Hi")
    assert result == {"id": "new", "url": "u"}
    call("add_comment", page_id=PAGE, comment="Done")
    page, comment = (body for _, _, body in api_server.requests)
    assert page == {
        "parent": {"page_id": PAGE},
        "properties": {"title": [{"text": {"content": "Notes"}}]},
        "markdown": "Hi",
        "markdown_version": "v2",
    }
    assert comment == {
        "parent": {"page_id": PAGE},
        "markdown": "Done",
        "markdown_version": "v2",
    }


@pytest.mark.parametrize("page_id", ["", "../users", f"{PAGE}/x", f"{PAGE}?a=b"])
def test_invalid_ids_are_never_sent(api_server, call, page_id):
    for name, args in (
        ("get_page", {"page_id": page_id}),
        ("list_comments", {"page_id": page_id}),
        ("list_rows", {"data_source_id": page_id}),
        ("add_comment", {"page_id": page_id, "comment": "Hi"}),
    ):
        with pytest.raises(IntegrationError, match="isn't a Notion ID"):
            call(name, **args)
    assert api_server.requests == []


def test_errors(api_server, call):
    path = f"/v1/pages/{PAGE}/markdown"
    error = {"code": "object_not_found", "message": "Could not find page"}
    api_server.add("GET", path, error, 404)
    with pytest.raises(IntegrationError, match="Could not find page. it doesn't exist"):
        call("get_page", page_id=PAGE)
    # It may have been saved
    error = {"code": "service_unavailable", "message": "Try later"}
    api_server.add("POST", "/v1/comments", error, 503)
    with pytest.raises(IntegrationError, match="check before trying again"):
        call("add_comment", page_id=PAGE, comment="Hi")
    api_server.add("POST", "/v1/search", error, 503)
    with pytest.raises(IntegrationError) as e:
        call("search", title="Plan")
    assert "made the change" not in str(e.value)
