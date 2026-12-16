from capri import legacy
from capri.legacy import move_legacy_data


def _old_home(home):
    data = home / ".loom-code" / "data"
    data.mkdir(parents=True)
    for name in ("loom-code.db", "loom-code.db-wal", "loom-code.key"):
        (data / name).write_text(name)
    (data / "loom-code.db.before-0005").write_text("backup")
    (home / ".loom-code" / "sandbox" / "run-1").mkdir(parents=True)
    return home / ".capri" / "data" / "capri.db"


def test_moves_the_folder_and_renames_the_database(tmp_path):
    database = _old_home(tmp_path)

    assert move_legacy_data(database)

    data = database.parent
    assert not (tmp_path / ".loom-code").exists()
    assert sorted(p.name for p in data.iterdir()) == [
        "capri.db",
        "capri.db-wal",
        "capri.db.before-0005",
        "capri.key",
    ]
    # The key file still matches the database's name, as the engine expects
    assert database.with_suffix(".key").read_text() == "loom-code.key"
    assert (tmp_path / ".capri" / "sandbox" / "run-1").is_dir()


def test_keeps_new_data(tmp_path):
    database = _old_home(tmp_path)
    database.parent.mkdir(parents=True)

    assert not move_legacy_data(database)
    assert (tmp_path / ".loom-code" / "data" / "loom-code.db").exists()


def test_ignores_another_database_path(tmp_path):
    _old_home(tmp_path)

    assert not move_legacy_data(tmp_path / "custom" / "data" / "capri.db")
    assert not move_legacy_data(tmp_path / ".capri" / "data" / "other.db")
    assert (tmp_path / ".loom-code").exists()


def test_the_default_database_name_also_moves_the_old_folder(tmp_path):
    _old_home(tmp_path)
    assert move_legacy_data(tmp_path / ".capri" / "data" / "capri-go.db")
    assert (tmp_path / ".capri" / "sandbox" / "run-1").is_dir()


def test_without_old_data(tmp_path):
    assert not move_legacy_data(tmp_path / ".capri" / "data" / "capri.db")
    assert not (tmp_path / ".capri").exists()


def test_deletes_only_old_vms(monkeypatch):
    calls = []

    def fake_limactl(*args, timeout=None):
        calls.append(args)
        if args[0] == "list":
            return "loom-code-sandbox-ab12\nloom-code-base-1234abcd\ncapri-sandbox-cd34\nmine\n"
        return ""

    monkeypatch.setattr(legacy, "limactl", fake_limactl)
    legacy.delete_legacy_vms()

    assert [c for c in calls if c[0] == "delete"] == [
        ("delete", "--force", "loom-code-sandbox-ab12"),
        ("delete", "--force", "loom-code-base-1234abcd"),
    ]


def test_without_lima(monkeypatch):
    def missing(*args, timeout=None):
        raise FileNotFoundError("limactl")

    monkeypatch.setattr(legacy, "limactl", missing)
    legacy.delete_legacy_vms()
