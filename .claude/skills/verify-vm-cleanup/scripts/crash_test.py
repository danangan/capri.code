"""Runs the real worker and API with a fake limactl, and kills them after each DB commit,
and before and after each sandbox limactl command. check.py starts it.

Each test has its own HOME and database, and a PATH without the real limactl."""

import dataclasses
import importlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType

VM_PREFIX = "loom-code-sandbox"
TIMEOUT_SECONDS = 60
PARALLEL = min(8, os.cpu_count() or 1)
# The worker does runs, and the API replies
ROLES = {"worker": "task", "api": "chat"}
READY = {"worker": "Worker ready", "api": "Replies ready"}

# A clone waits for gate-open if there's a gate, for 60 seconds at most. If there's a
# stop-fails, stopping a VM fails, but deleting it would still work.
FAKE_LIMACTL = """#!/bin/sh
for last; do :; done
vm="$TEST_DIR/vms/$last"
case "$1" in
list) echo "$FAKE_BASE" ;;
clone)
  if [ -e "$TEST_DIR/gate" ]; then
    : > "$TEST_DIR/clone-started"
    tries=0
    while [ ! -e "$TEST_DIR/gate-open" ] && [ $tries -lt 600 ]; do
      sleep 0.1
      tries=$((tries + 1))
    done
  fi
  : > "$vm" ;;
start) [ -e "$vm" ] ;;
stop) [ -e "$vm" ] && [ ! -e "$TEST_DIR/stop-fails" ] ;;
delete) rm -f "$vm" ;;
*) exit 1 ;;
esac
"""

# The task's instruction, the chat's message, and what else happens
SCENARIOS = {
    "run": {"task": "finish"},
    "failed run": {"task": "fail"},
    "cancelled run": {"task": "hang", "cancel": True},
    "timed-out run": {"task": "hang", "timeout_seconds": 3},
    "reply": {"chat": "finish"},
    "cancelled reply": {"chat": "hang", "cancel": True},
    "run that can't stop its VM": {"task": "finish", "stop_fails": True},
    "reply that can't stop its VM": {"chat": "finish", "stop_fails": True},
    # The API is stopped during the reply, as when the app quits
    "reply when the app quits": {"chat": "hang", "quit": True},
    # Another worker and API were killed during a run and a reply
    "startup": {"task": "hang", "chat": "hang", "interrupted": True},
}


# ---- In the worker and API ----


def install_points(role: str, test_dir: Path):
    """Records each point, and kills this process at the chosen one."""
    from loom_code.core.db.store import BaseStore
    from loom_code.core.sandbox import lima

    crash_at = int(os.environ["CRASH_AT"]) if os.environ["CRASH_ROLE"] == role else 0
    labels: list[str] = []
    seen: Counter[str] = Counter()
    lock = threading.Lock()

    def point(name: str):
        with lock:
            seen[name] += 1
            labels.append(f"{name} #{seen[name]}")
            path = test_dir / f"points-{role}-{os.environ['PHASE']}.json"
            path.write_text(json.dumps(labels))
            if len(labels) == crash_at:
                os.kill(os.getpid(), signal.SIGKILL)
                time.sleep(TIMEOUT_SECONDS)

    def store_method() -> str:
        frame = sys._getframe(1)
        while frame:
            code = frame.f_code
            is_store = Path(code.co_filename).name.endswith("store.py")
            if is_store and not code.co_name.startswith("_"):
                return code.co_name
            frame = frame.f_back
        raise RuntimeError("Unknown DB commit")

    def record_commits(open_session):
        @contextmanager
        def open_and_record(self):
            with open_session(self) as session:
                yield session
                # What the commit would write
                session.flush()
                changes = (
                    session.connection().connection.driver_connection.total_changes
                )
            if changes:
                point(f"after {store_method()}")

        return open_and_record

    run_limactl = lima.limactl

    def limactl_and_record(*args, **kwargs):
        is_sandbox = any(arg.startswith(VM_PREFIX) for arg in args)
        if is_sandbox:
            point(f"before limactl {args[0]}")
        result = run_limactl(*args, **kwargs)
        if is_sandbox:
            point(f"after limactl {args[0]}")
        return result

    BaseStore._session = record_commits(BaseStore._session)
    BaseStore._transaction = record_commits(BaseStore._transaction)
    lima.limactl = limactl_and_record


def create_stub_agent(agent_class: type, test_dir: Path):
    """Only replaces the model. It uses the real ensure_sandbox and agent_context."""
    from langchain.messages import AIMessage

    from loom_code.core.agent.context import agent_context
    from loom_code.core.agent.tools import ensure_sandbox
    from loom_code.core.sandbox.lima import LimaSandboxProvider

    class StubAgent(agent_class):
        def __init__(self):
            self._git_helper = None

        def _work(self, kind: str, id: str, text: str, is_stopping):
            with agent_context(id, "", None, LimaSandboxProvider()) as context:
                ensure_sandbox(context)
                if text == "hang":
                    (test_dir / f"ready-{kind}").touch()
                    # Like the real agent, which stops at its next step
                    deadline = time.monotonic() + TIMEOUT_SECONDS * 2
                    while not is_stopping() and time.monotonic() < deadline:
                        time.sleep(0.05)
                if text == "fail":
                    raise RuntimeError("Stub failure")

        def start_task(self, task_id, instruction, *args, is_stopping, **kwargs):
            self._work("run", task_id, instruction, is_stopping)
            return "done"

        def reply(self, chat_id, messages, *args, is_stopping, **kwargs):
            self._work("reply", chat_id, messages[-1].content, is_stopping)
            return [*messages, AIMessage("done")]

        def write_title(self, *args):
            return ""

    return StubAgent()


def skip_tracing():
    """DeepEval takes several seconds to import, in every process."""
    for name in (
        "deepeval",
        "deepeval.integrations",
        "deepeval.integrations.langchain",
    ):
        sys.modules[name] = ModuleType(name)
    sys.modules["deepeval.integrations.langchain"].CallbackHandler = object


def child(role: str):
    test_dir = Path(os.environ["TEST_DIR"])
    if shutil.which("limactl") != str(test_dir / "bin/limactl"):
        sys.exit("Refusing to use the real limactl")

    skip_tracing()
    from loom_code import main
    from loom_code.core import process_lock
    from loom_code.core.agent import task
    from loom_code.core.agent.chat import ChatAgent
    from loom_code.core.agent.task import TaskAgent
    from loom_code.core.chats import replies
    from loom_code.core.worker import worker

    app = importlib.import_module(f"loom_code.{role}")
    check_source(app.__file__)
    worker.SCAN_SECONDS = 0.2
    worker.STOP_CHECK_SECONDS = 0.05
    process_lock.POLL_SECONDS = 0.05
    if role == "worker":
        task.create = lambda config: create_stub_agent(TaskAgent, test_dir)
        if timeout := os.environ.get("RUN_TIMEOUT_SECONDS"):
            do_run = app.do_run
            minutes = float(timeout) / 60
            app.do_run = lambda run, *args: do_run(
                dataclasses.replace(run, timeout_minutes=minutes), *args
            )
        name = "run_worker"
    else:
        replies.ChatAgent = lambda *args, **kwargs: create_stub_agent(
            ChatAgent, test_dir
        )
        name = "start"
        app = replies.ChatService

    # Ignores setup, such as creating tables
    start = getattr(app, name)

    def record_and_start(*args, **kwargs):
        install_points(role, test_dir)
        return start(*args, **kwargs)

    setattr(app, name, record_and_start)
    sys.argv = ["main", role, "start"]
    main.main()


def check_source(file: str | None):
    source = Path(os.environ["SOURCE"]).resolve()
    if not file or not Path(file).resolve().is_relative_to(source):
        sys.exit(f"Testing the wrong code: {file} isn't in {source}")


# ---- In the test process ----


def wait_until(check, what: str):
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while not check():
        if time.monotonic() > deadline:
            raise RuntimeError(f"Timed out waiting for {what}")
        time.sleep(0.05)


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Host:
    """A worker or API. Each has its own process group, as the app gives them."""

    def __init__(
        self, test: Test, role: str, phase: str, crash_role: str, crash_at: int
    ):
        self.role = role
        self.log = test.dir / f"{role}-{phase}.log"
        env = test.env | {
            "PHASE": phase,
            "CRASH_ROLE": crash_role,
            "CRASH_AT": str(crash_at),
            "LOOM_CODE_API_TOKEN": "t" * 64,
            "PORT": "0",
        }
        with self.log.open("w") as log:
            self.process = subprocess.Popen(
                [sys.executable, __file__, role],
                cwd=test.dir,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )

    def is_ready(self) -> bool:
        return READY[self.role] in self.log.read_text()

    def is_running(self) -> bool:
        return self.process.poll() is None

    def kill(self):
        """Like a crash: only the process, not the commands it started."""
        self.process.kill()
        self.process.wait()

    def terminate(self):
        """As the app does"""
        if self.is_running():
            self.process.terminate()

    def stop(self):
        """The worker kills itself with its commands. The API waits for its reply's
        current step."""
        self.terminate()
        code = self.process.wait(TIMEOUT_SECONDS)
        expected = {-signal.SIGKILL} if self.role == "worker" else {0, -signal.SIGTERM}
        if code not in expected:
            raise RuntimeError(
                f"The {self.role} failed:\n{self.log.read_text()[-2000:]}"
            )

    def kill_group(self):
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError, PermissionError:
            pass
        self.process.wait()


class Test:
    def __init__(self, folder: str, task: str | None = None, chat: str | None = None):
        from loom_code.core.chats.store import ChatStore
        from loom_code.core.sandbox.base_vm import _name
        from loom_code.core.tasks.dto import TaskFields
        from loom_code.core.tasks.run_store import RunStore
        from loom_code.core.tasks.task_store import TaskStore

        self.dir = Path(folder).resolve()
        for name in ("bin", "home", "tmp", "vms"):
            (self.dir / name).mkdir()
        limactl = self.dir / "bin/limactl"
        limactl.write_text(FAKE_LIMACTL)
        limactl.chmod(0o755)
        (self.dir / "empty.env").touch()
        database = self.dir / "test.db"
        # Not os.environ, which can have real keys
        self.env = {
            "PATH": f"{self.dir / 'bin'}:/usr/bin:/bin",
            "HOME": str(self.dir / "home"),
            "LIMA_HOME": str(self.dir / "home/.lima"),
            "TMPDIR": str(self.dir / "tmp"),
            "PYTHONPATH": os.environ["SOURCE"],
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "SOURCE": os.environ["SOURCE"],
            "TEST_DIR": str(self.dir),
            "FAKE_BASE": _name(),
            "DATABASE_PATH": str(database),
            "LOOM_CODE_ENV_FILE": str(self.dir / "empty.env"),
            "DEEPEVAL_DISABLE_DOTENV": "1",
            "DEEPEVAL_TELEMETRY_OPT_OUT": "1",
            "DEBUG": "false",
            "GH_AUTHOR_NAME": "test",
            "GH_AUTHOR_EMAIL": "test@example.invalid",
        }
        self.tasks, self.runs = TaskStore(database), RunStore(database)
        self.chats = ChatStore(database)
        self.task_id = task and self.tasks.create_task(
            TaskFields(instruction=task, repos=["test/test"])
        )
        self.chat_id = chat and self.chats.create_chat(chat, [], "main", "stub")
        if self.chat_id:
            # Pending, so the API starts it when it starts
            self.chats.send_message(self.chat_id, chat)
        self.hosts: list[Host] = []

    def start(
        self, role: str, phase: str, crash_role: str = "", crash_at: int = 0
    ) -> Host:
        host = Host(self, role, phase, crash_role, crash_at)
        self.hosts.append(host)
        return host

    def start_all(self, roles: list[str], phase: str, *crash) -> dict[str, Host]:
        return {role: self.start(role, phase, *crash) for role in roles}

    def close(self):
        (self.dir / "gate-open").touch()
        for host in self.hosts:
            host.kill_group()

    def wait_for(self, name: str):
        wait_until((self.dir / name).exists, name)

    def has_ended(self, role: str) -> bool:
        if role == "worker":
            status = self.tasks.get_task(self.task_id)["status"]
        else:
            status = self.chats.get_chat(self.chat_id)["messages"][-1]["status"]
        return status not in {"pending", "running", "cancelling"}

    def finish(self, hosts: dict[str, Host], cancel: bool = False):
        """Waits until each host has died or has nothing left to do."""

        def is_done():
            if cancel and (self.dir / "ready-run").exists():
                self.tasks.cancel_task(self.task_id)
            if cancel and (self.dir / "ready-reply").exists():
                self.chats.cancel_reply(self.chat_id)
            return all(
                not host.is_running() or (host.is_ready() and self.has_ended(role))
                for role, host in hosts.items()
            )

        logs = "\n".join(host.log.read_text()[-2000:] for host in hosts.values())
        wait_until(is_done, f"work to end. Logs:\n{logs}")

    def vms(self) -> list[str]:
        return [p.name for p in (self.dir / "vms").iterdir()]

    def points(self, role: str) -> list[str]:
        path = self.dir / f"points-{role}-crash.json"
        return json.loads(path.read_text()) if path.exists() else []


@contextmanager
def new_test(**kwargs):
    with tempfile.TemporaryDirectory(prefix="vm-cleanup-") as folder:
        test = Test(folder, **kwargs)
        try:
            yield test
        finally:
            test.close()


def run_scenario(name: str, role: str = "", crash_at: int = 0):
    """Returns the points in the worker and API, and any VMs that are left after another
    worker and API have started and finished everything."""
    options = SCENARIOS[name]
    cancel = options.get("cancel", False)
    roles = [r for r, kind in ROLES.items() if options.get(kind)]
    with new_test(task=options.get("task"), chat=options.get("chat")) as test:
        if options.get("stop_fails"):
            (test.dir / "stop-fails").touch()
        if timeout := options.get("timeout_seconds"):
            test.env["RUN_TIMEOUT_SECONDS"] = str(timeout)
        if options.get("interrupted"):
            first = test.start_all(roles, "first")
            test.wait_for("ready-run")
            test.wait_for("ready-reply")
            for host in first.values():
                host.kill()

        hosts = test.start_all(roles, "crash", role, crash_at)
        if options.get("quit"):
            api = hosts["api"]
            wait_until(
                lambda: (test.dir / "ready-reply").exists() or not api.is_running(),
                "the reply",
            )
            api.terminate()
            api.process.wait(TIMEOUT_SECONDS)
        test.finish(hosts, cancel)
        for host_role, host in hosts.items():
            if host_role == role:
                # It may have ended the work just before the point
                if host.process.wait(TIMEOUT_SECONDS) != -signal.SIGKILL:
                    raise RuntimeError(
                        f"{name}: the {role} didn't reach point {crash_at}"
                    )
            else:
                host.stop()

        points = {r: test.points(r) for r in ROLES}
        if role and len(points[role]) != crash_at:
            raise RuntimeError(f"{name}: expected the {role} to stop at {crash_at}")
        recovery = test.start_all(roles, "recovery")
        test.finish(recovery, cancel)
        for host in recovery.values():
            host.stop()
        return points, test.vms()


def late_command(kind: str) -> bool:
    """The process dies on its own during a clone, which keeps running."""
    role = "worker" if kind == "run" else "api"
    with new_test(**{ROLES[role]: "hang"}) as test:
        (test.dir / "gate").touch()
        test.start(role, "first")
        test.wait_for("clone-started")
        test.hosts[0].kill()
        recovery = test.start(role, "recovery")
        test.finish({role: recovery})
        (test.dir / "gate-open").touch()
        wait_until(test.vms, "the clone")
        recovery.stop()
        return bool(test.vms())


def stopped_during_clone(kind: str) -> bool:
    """As the app stops them. The worker kills its clone. The API finishes its step
    while the next one waits for the lock."""
    role = "worker" if kind == "run" else "api"
    with new_test(**{ROLES[role]: "hang"}) as test:
        (test.dir / "gate").touch()
        first = test.start(role, "first")
        test.wait_for("clone-started")
        first.terminate()
        if role == "worker":
            first.stop()
        recovery = test.start(role, "recovery")
        if role == "api":
            wait_until(
                lambda: "Waiting for another process" in recovery.log.read_text(),
                "the lock",
            )
        (test.dir / "gate-open").touch()
        if role == "api":
            first.stop()
        test.finish({role: recovery})
        # A clone that's still running finishes right away once the gate opens
        time.sleep(1)
        recovery.stop()
        return bool(test.vms())


def main():
    import loom_code

    check_source(loom_code.__file__)
    with ThreadPoolExecutor(PARALLEL) as pool:
        normal = dict(zip(SCENARIOS, pool.map(run_scenario, SCENARIOS)))
        left = [f"{name}: no crash" for name, (_, vms) in normal.items() if vms]
        crashes = [
            (name, role, i, label)
            for name, (points, _) in normal.items()
            for role, labels in points.items()
            for i, label in enumerate(labels, 1)
        ]
        results = pool.map(lambda crash: run_scenario(*crash[:3]), crashes)
        for (name, role, i, label), (points, vms) in zip(crashes, results):
            if points[role][i - 1] != label:
                raise RuntimeError(
                    f"{name}: {role} point {i} was {label}, but is now {points[role][i - 1]}"
                )
            if vms:
                left.append(f"{name}: {role} {label}")
        others = {
            "late command: run": pool.submit(late_command, "run"),
            "late command: reply": pool.submit(late_command, "reply"),
            "worker stopped during a clone": pool.submit(stopped_during_clone, "run"),
            "app quit during a reply's clone": pool.submit(
                stopped_during_clone, "reply"
            ),
        }
        left += [name for name, result in others.items() if result.result()]
    points = [f"{name}: {role} {label}" for name, role, _, label in crashes]
    print(json.dumps({"points": points, "left": left}))


if __name__ == "__main__":
    if sys.argv[1:]:
        child(*sys.argv[1:])
    else:
        main()
