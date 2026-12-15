"""Ports of backend-go's api_test.go and router tests not covered by the packages'
own tests."""

from fastapi.testclient import TestClient

from capri.core.agent_secret.store import AgentSecretStore
from capri.core.settings.store import open_cipher
from capri.core.tasks.dto import TaskDTO
from capri.core.tasks.task_store import TaskStore

TASK = {"instruction": "Do it", "model": "test-model"}


def test_auth_is_required_except_for_health(client):
    bare = TestClient(client.app, base_url="http://127.0.0.1:8000")
    health = bare.get("/healthz")
    assert health.status_code == 200
    # No gateway runs in these tests
    assert health.json()["llm_gateway"] is False
    assert bare.get("/config").status_code == 401


def test_other_hosts_are_refused(client):
    response = client.get("/healthz", headers={"Host": "evil.example"})
    assert (response.status_code, response.json()) == (
        400,
        {"detail": "Invalid host header"},
    )


def test_unexpected_failures_dont_echo_internal_errors(client, monkeypatch):
    from capri.core.tasks.service import TaskService

    def fail(*args, **kwargs):
        raise RuntimeError("/secret/path/test.db is locked")

    monkeypatch.setattr(TaskService, "list_tasks", fail)
    failing = TestClient(
        client.app,
        base_url="http://127.0.0.1:8000",
        headers=dict(client.headers),
        raise_server_exceptions=False,
    )
    response = failing.get("/tasks")
    assert (response.status_code, response.json()) == (
        500,
        {"detail": "Internal server error"},
    )


def test_agent_secrets_keep_their_value(client, tmp_path):
    response = client.post(
        "/secrets",
        json={
            "name": "OPENAI_API_KEY",
            "description": "For the evals",
            "value": " sk-test-value ",
        },
    )
    assert response.status_code == 201
    assert "sk-test-value" not in response.text
    created = response.json()
    assert (created["name"], created["description"]) == (
        "OPENAI_API_KEY",
        "For the evals",
    )
    listed = client.get("/secrets")
    assert listed.status_code == 200
    assert "sk-test-value" not in listed.text

    for body, status in [
        ({"name": "OPENAI_API_KEY", "description": "Again", "value": "o"}, 409),
        ({"name": "not a name", "description": "Bad", "value": "v"}, 422),
        ({"name": "NO_DESCRIPTION", "description": " ", "value": "v"}, 422),
        ({"name": "NO_VALUE", "description": "Empty", "value": " "}, 422),
    ]:
        assert client.post("/secrets", json=body).status_code == status

    # A saved value stays when the update doesn't have one
    renamed = {"name": "OPENAI_KEY", "description": "Renamed"}
    assert client.put(f"/secrets/{created['id']}", json=renamed).status_code == 200
    path = tmp_path / "test.db"
    [stored] = AgentSecretStore(path, open_cipher(path)).list_with_values()
    assert (stored.name, stored.value) == ("OPENAI_KEY", "sk-test-value")
    assert b"sk-test-value" not in path.read_bytes()

    missing = {"name": "MISSING", "description": "Missing"}
    assert client.put("/secrets/missing", json=missing).status_code == 404
    assert client.delete(f"/secrets/{created['id']}").status_code == 204
    assert client.delete(f"/secrets/{created['id']}").status_code == 404


def test_status_reports_whether_work_is_running(client):
    assert client.get("/status").json() == {"running": False}
    client.post("/tasks", json=TASK)
    assert client.get("/status").json() == {"running": False}


def created_task(client, body) -> str:
    response = client.post("/tasks", json=body)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_pin_chats_and_tasks(client):
    assert client.post("/chats", json={"message": "Keep", **TASK}).status_code == 200
    created_task(client, {"title": "Keep this task", **TASK})
    chat_id = client.get("/chats").json()["items"][0]["id"]
    task = client.get("/tasks").json()["items"][0]
    task_id = task["id"]
    assert not task["pinned"]

    for path in (f"/chats/{chat_id}/pin", f"/tasks/{task_id}/pin"):
        pinned = client.post(path)
        assert pinned.status_code == 200
        assert pinned.json()["pinned"] and pinned.json()["pinned_at"]
    for kind, id in (("chats", chat_id), ("tasks", task_id)):
        page = client.get(f"/{kind}?pinned=true&limit=100").json()
        assert page["total"] == 1
        assert page["items"][0]["id"] == id
        assert client.get(f"/{kind}?pinned=invalid").status_code == 422

    title = {"title": "Renamed pinned chat"}
    assert client.patch(f"/chats/{chat_id}/title", json=title).status_code == 200
    edited = {"title": "Renamed", "instruction": "Do something else", "model": "m"}
    assert client.patch(f"/tasks/{task_id}", json=edited).status_code == 200
    for kind in ("chats", "tasks"):
        assert client.get(f"/{kind}?pinned=true").json()["total"] == 1

    order = {
        "items": [{"kind": "task", "id": task_id}, {"kind": "chat", "id": chat_id}]
    }
    assert client.put("/pinned/order", json=order).status_code == 204
    chat_pin = client.get(f"/chats/{chat_id}").json()["pinned_at"]
    task_pin = client.get(f"/tasks/{task_id}").json()["pinned_at"]
    assert task_pin < chat_pin
    assert client.put("/pinned/order", json={"items": []}).status_code == 422
    bad = {"items": [{"kind": "note", "id": "x"}]}
    assert client.put("/pinned/order", json=bad).status_code == 422

    assert client.post(f"/chats/{chat_id}/unpin").status_code == 200
    assert client.post(f"/tasks/{task_id}/unpin").status_code == 200
    for kind in ("chats", "tasks"):
        assert client.get(f"/{kind}?pinned=true").json()["total"] == 0
    assert client.post("/chats/missing/pin").status_code == 404
    assert client.post("/tasks/missing/unpin").status_code == 404

    assert client.post(f"/tasks/{task_id}/pin").status_code == 200
    assert client.delete(f"/tasks/{task_id}").status_code == 204
    assert client.get("/tasks?pinned=true").json()["total"] == 0


def test_worker_runs_limit(client):
    def limit():
        return client.get("/config").json()["worker"]["max_concurrent_runs"]

    assert limit() == 1
    worker = {"max_concurrent_runs": 3}
    assert client.put("/config/worker", json=worker).status_code == 204
    assert limit() == 3
    for refused in (0, 11, -1):
        worker = {"max_concurrent_runs": refused}
        assert client.put("/config/worker", json=worker).status_code == 422
    assert limit() == 3


def test_updater_settings(client):
    def updater():
        return client.get("/config").json()["updater"]

    def check() -> bool:
        response = client.post("/config/updater/check")
        assert response.status_code == 200
        return response.json()["check"]

    assert updater()["enabled"] and updater()["last_checked_at"] is None
    assert check()
    # Once a day
    assert not check()
    checked = updater()["last_checked_at"]
    assert checked is not None
    disable = {"enabled": False, "last_checked_at": checked}
    assert client.put("/config/updater", json=disable).status_code == 204
    assert updater() == {**updater(), "enabled": False, "last_checked_at": None}
    assert not check()


def scheduled(timezone=None) -> dict:
    body = {"instruction": "Daily report", "model": "m", "schedule": "0 9 * * *"}
    if timezone is not None:
        body["timezone"] = timezone
    return body


def test_task_timezones_are_normalized(client):
    def timezone_of(task_id):
        return client.get(f"/tasks/{task_id}").json()["timezone"]

    # A missing time zone and an empty one both store UTC
    missing = created_task(client, scheduled())
    assert timezone_of(missing) == "UTC"
    empty = created_task(client, scheduled(""))
    assert timezone_of(empty) == "UTC"

    assert client.patch(f"/tasks/{missing}", json=scheduled("")).status_code == 200
    assert timezone_of(missing) == "UTC"
    jakarta = created_task(client, scheduled("Asia/Jakarta"))
    changed = client.patch(f"/tasks/{jakarta}", json=scheduled("Asia/Jakarta"))
    assert changed.status_code == 200
    assert timezone_of(jakarta) == "Asia/Jakarta"

    for timezone in ("   ", "Mars/Olympus"):
        assert client.post("/tasks", json=scheduled(timezone)).status_code == 422
        refused = client.patch(f"/tasks/{empty}", json=scheduled(timezone))
        assert refused.status_code == 422
    assert timezone_of(empty) == "UTC"


def test_tasks_only_take_the_schedules_the_form_offers(client, tmp_path):
    for schedule in ("0 9 15 * *", "0 9 * * 1/2"):
        body = {"instruction": "Report", "model": "m", "schedule": schedule}
        assert client.post("/tasks", json=body).status_code == 422

    # A task saved before then keeps its schedule when it's edited
    old = "0 9 * * 1/2"
    task_id = TaskStore(tmp_path / "test.db").create_task(
        TaskDTO(
            instruction="Old report",
            model="m",
            timeout_minutes=15,
            schedule=old,
            timezone="UTC",
        )
    )
    edit = {"instruction": "Renamed", "model": "m", "timezone": "UTC"}
    kept = client.patch(f"/tasks/{task_id}", json={**edit, "schedule": old})
    assert kept.status_code == 200
    new = client.patch(f"/tasks/{task_id}", json={**edit, "schedule": "0 9 15 * *"})
    assert new.status_code == 422


def test_skill_folders(client, tmp_path):
    # An empty list, so the page shows the form
    assert client.get("/skill-folders").json() == []
    folder = tmp_path / "skills"
    (folder / "review-code").mkdir(parents=True)
    (folder / "review-code" / "SKILL.md").write_text(
        "---\nname: review-code\ndescription: Review a change\n---\nLook closely."
    )
    added = client.post("/skill-folders", json={"path": str(folder)})
    assert added.status_code in (200, 201), added.text
    [skill] = client.get("/skills").json()
    assert (skill["name"], skill["folder"]) == ("review-code", str(folder))
    # The page shows when each skill was last seen, and what the scan left out
    assert skill["last_seen_at"]
    [listed] = client.get("/skill-folders").json()
    assert listed["problems"] == []
    relative = client.post("/skill-folders", json={"path": "relative"})
    assert relative.status_code == 422
    assert client.post("/skill-folders/rescan").status_code == 200
    params = {"path": str(folder)}
    assert client.delete("/skill-folders", params=params).status_code == 204
    assert client.delete("/skill-folders", params=params).status_code == 404
    assert client.get("/skills").json() == []


def test_provider_keys_are_trimmed_and_required(client):
    before = client.get("/config").json()["providers"]
    blank = {"name": "extra", "api_url": "https://api.example.com/v1", "api_key": " "}
    assert client.post("/config/providers", json=blank).status_code == 422
    assert client.get("/config").json()["providers"] == before

    trimmed = {**blank, "api_key": "  sk-test  "}
    assert client.post("/config/providers", json=trimmed).status_code == 201
    providers = client.get("/config").json()["providers"]
    assert any(
        p["name"] == "extra" and p["api_url"] == "https://api.example.com/v1"
        for p in providers
    )

    # The saved key must not follow the URL to another server
    moved = {"api_url": "https://other.example.com/v1"}
    assert client.put("/config/providers/extra", json=moved).status_code == 422
    moved["api_key"] = "sk-new"
    assert client.put("/config/providers/extra", json=moved).status_code == 204

    assert client.delete("/config/providers/extra").status_code == 204
    assert client.delete("/config/providers/extra").status_code == 404
    assert client.get("/config").json()["providers"] == before


def test_the_api_stops_when_the_app_is_gone(monkeypatch):
    import os
    import signal
    import subprocess

    from capri.core.api import api

    app = subprocess.Popen(["true"])
    app.wait()
    monkeypatch.setenv(api.APP_PID_ENV, str(app.pid))
    signals = []
    monkeypatch.setattr(
        api.os, "kill", lambda pid, sig: signals.append((pid, sig)) or _gone(sig)
    )
    api.watch_app(interval=0)
    assert signals[-1] == (os.getpid(), signal.SIGTERM)


def _gone(sig):
    if sig == 0:
        raise ProcessLookupError


def test_the_api_doesnt_watch_without_an_app(monkeypatch):
    from capri.core.api import api

    monkeypatch.delenv(api.APP_PID_ENV, raising=False)
    api.watch_app(interval=0)
