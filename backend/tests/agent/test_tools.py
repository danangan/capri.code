import json
from types import SimpleNamespace

import pytest

from capri.core.agent.tools.git import call_github_api
from capri.core.git.github import ForeignURLError
from capri.core.git.guard import add_creds as _add_creds


def auth(args):
    return [args[0], "-c", "http.extraheader=AUTH: basic tok", *args[1:]]


def test_credentials_are_added_to_each_git_in_a_chain():
    command = (
        "git clone https://github.com/o/r.git . && git checkout main && git remote -v"
    )
    result = _add_creds(command, auth)
    assert result.count("-c 'http.extraheader=AUTH: basic tok'") == 3
    # Operators stay unquoted so the shell still chains the commands
    assert " && " in result
    assert "'&&'" not in result


def test_non_git_commands_are_left_alone():
    assert _add_creds("echo hi && git status", lambda a: a) == "echo hi && git status"


def test_semicolons_and_pipes_are_preserved():
    result = _add_creds("git fetch; git log | head", auth)
    assert "; " in result
    assert " | " in result
    assert result.count("http.extraheader") == 2


@pytest.mark.parametrize(
    "response",
    [
        # A directory listing: langchain treats a returned list of these as file
        # content blocks, which chat completions rejects
        [{"name": "ci.yml", "type": "file", "url": "https://api.github.com/x"}],
        {"name": "ci.yml", "type": "file", "content": "aGk="},
        ForeignURLError("Not the git host's API"),
    ],
)
def test_github_api_responses_are_text(response):
    def request(method, url, payload):
        if isinstance(response, Exception):
            raise response
        return response

    context = SimpleNamespace(git_helper=SimpleNamespace(request=request))
    result = call_github_api().run_fn(
        context,  # ty: ignore[invalid-argument-type]
        {"method": "GET", "url": "https://api.github.com/x"},
    )
    assert isinstance(result, str)
    parsed = json.loads(result)
    if isinstance(response, Exception):
        assert "error" in parsed
    else:
        assert parsed == response
