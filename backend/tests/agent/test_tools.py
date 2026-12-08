from loom_code.core.agent.tools.git import _add_creds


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
