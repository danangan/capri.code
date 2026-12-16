"""backend-go's cmd/capri and cmd/dbquery."""

import json

import pytest

from capri import dbquery, main
from capri.core.db.schema import upgrade


@pytest.fixture
def cleanups(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "capri.core.sandbox.cleanup.cleanup_sandboxes",
        lambda hours, delete: calls.append((hours, delete)) or 0,
    )
    return calls


def test_unknown_commands_print_the_usage(capsys):
    assert main.run(["api"]) == 2
    assert main.run([]) == 2
    assert main.USAGE in capsys.readouterr().err


@pytest.mark.parametrize(
    "options, expected",
    [
        ([], (24.0, False)),
        (["--delete"], (24.0, True)),
        (["--hours", "2", "--delete"], (2.0, True)),
    ],
)
def test_cleanup_sandboxes_reads_its_options(cleanups, options, expected):
    assert main.run(["cleanup-sandboxes", *options]) == 0
    assert cleanups == [expected]


@pytest.mark.parametrize(
    "options, error",
    [
        (["--hours"], "--hours needs a value"),
        (["--hours", "x"], "--hours needs a number"),
        (["--all"], "unknown argument --all"),
    ],
)
def test_cleanup_sandboxes_refuses_bad_options(cleanups, capsys, options, error):
    assert main.run(["cleanup-sandboxes", *options]) == 2
    assert error in capsys.readouterr().err
    assert not cleanups


def test_the_cleanup_worker_starts(monkeypatch):
    from capri.core.worker import cleanup

    started = []
    monkeypatch.setattr(cleanup.CleanupWorker, "start", lambda self: started.append(1))
    assert main.run(["cleanup-worker", "start"]) == 0
    assert started


def test_dbquery_prints_rows_as_json(tmp_path, capsys):
    path = tmp_path / "test.db"
    upgrade(path)
    assert dbquery.main([str(path), "SELECT 1 AS one, 'a' AS text"]) == 0
    assert json.loads(capsys.readouterr().out) == [{"one": 1, "text": "a"}]


def test_dbquery_is_read_only(tmp_path, capsys):
    path = tmp_path / "test.db"
    upgrade(path)
    assert dbquery.main([str(path), "CREATE TABLE x (a)"]) == 1
    assert dbquery.main([str(tmp_path / "missing.db"), "SELECT 1"]) == 1
    assert dbquery.main([]) == 2
