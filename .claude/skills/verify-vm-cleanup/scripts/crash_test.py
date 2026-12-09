"""Runs the real worker and API with a fake limactl, and kills them after each DB commit,
and before and after each sandbox limactl command. check.py starts it.

Each test has its own HOME and database, and a PATH without the real limactl."""

import dataclasses
import http.client
import json
import os
import shutil
import signal
import socket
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
READY = {"worker": "Worker ready", "api": "Application startup complete"}
API_TOKEN = "t" * 64
HANG_PHASES = {"first", "crash"}

# The first clone after a gate is added waits for gate-open, for 60 seconds at most. If there's a
# stop-fails, stopping a VM fails, but deleting it would still work.
FAKE_LIMACTL = """#!/bin/sh
for last; do :; done
vm="$TEST_DIR/vms/$last"
case "$1" in
list) echo "$FAKE_BASE" ;;
clone)
  if [ -e "$TEST_DIR/gate" ]; then
    : > "$TEST_DIR/clone-started"
    rm -f "$TEST_DIR/gate"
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
    "run that can't stop its VM": {"task": "finish", "stop_fails": True},
    # The worker is stopped during the run, as when the app updates. The next one
    # continues it.
    "run when the worker is stopped": {"task": "hang", "quit": True},
    "reply": {"chat": "finish"},
    "failed reply": {"chat": "fail"},
    # The client disconnects, as Stop does
    "stopped reply": {"chat": "hang", "cancel": True},
    "reply that can't stop its VM": {"chat": "finish", "stop_fails": True},
    # The API is stopped during the reply, as when the app quits
    "reply when the app quits": {"chat": "hang", "quit": True},
    # Another worker was killed during a run
    "startup": {"task": "hang", "interrupted": True},
    # Another API was killed during a reply
    "API killed during a reply": {"chat": "hang", "interrupted": True},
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


def should_hang(test_dir: Path, kind: str, text: str) -> bool:
    """The first time only, and not after a crash, so a continued run finishes."""
    marker = test_dir / f"ready-{kind}"
    if text != "hang" or marker.exists() or os.environ["PHASE"] not in HANG_PHASES:
        return False
    marker.touch()
    return True


def hang_once(test_dir: Path, kind: str, text: str, is_stopping) -> None:
    """Waits until stopped"""
    if not should_hang(test_dir, kind, text):
        return
    # Like the real agent, which stops at its next step
    deadline = time.monotonic() + TIMEOUT_SECONDS * 2
    while not is_stopping() and time.monotonic() < deadline:
        time.sleep(0.05)


def create_task_agent(run, test_dir: Path):
    """Replaces TaskAgent's model. It uses the real agent_context and ensure_sandbox."""
    from loom_code.core.agent.context import agent_context
    from loom_code.core.agent.tools.sandbox import ensure_sandbox
    from loom_code.core.sandbox.lima import LimaSandboxProvider

    class StubTaskAgent:
        def start(self, is_stopping=lambda: False, save_history=lambda _: None):
            with agent_context(run.id, "", None, LimaSandboxProvider()) as context:
                ensure_sandbox(context)
                hang_once(test_dir, "run", run.instruction, is_stopping)
                if run.instruction == "fail":
                    raise RuntimeError("Stub failure")
            yield {"type": "ai", "content": "done"}

    return StubTaskAgent()


def chat_agent_class(test_dir: Path) -> type:
    """Replaces ChatAgent's model. It keeps an AgentContext, as ChatAgent does, and uses
    the real ensure_sandbox."""
    from langchain.messages import AIMessage
    from loom_code.core.agent.chat import Done, Token
    from loom_code.core.agent.context import AgentContext
    from loom_code.core.agent.tools.sandbox import ensure_sandbox
    from loom_code.core.sandbox.lima import LimaSandboxProvider

    class StubChatAgent:
        def __init__(self, chat_id, *args, **kwargs):
            self._context = AgentContext(chat_id, "", None, LimaSandboxProvider())

        def reply(self, messages):
            ensure_sandbox(self._context)
            text = messages[-1].content
            if should_hang(test_dir, "reply", text):
                # A disconnect or ChatService.interrupt stops it at its next chunk
                deadline = time.monotonic() + TIMEOUT_SECONDS * 2
                while time.monotonic() < deadline:
                    yield Token(".")
                    time.sleep(0.05)
            if text == "fail":
                raise RuntimeError("Stub failure")
            yield Done([*messages, AIMessage("done")])

        def write_title(self, *args):
            return ""

        def close(self):
            self._context.close()

    return StubChatAgent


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
    from loom_code.core.api import api
    from loom_code.core.chats import service
    from loom_code.core.worker import process_lock, worker

    check_source(worker.__file__)
    worker.SCAN_SECONDS = 0.2
    worker.STOP_CHECK_SECONDS = 0.05
    process_lock.POLL_SECONDS = 0.05
    if role == "worker":
        worker.Worker._create_agent = lambda self, run: create_task_agent(run, test_dir)
        if timeout := os.environ.get("RUN_TIMEOUT_SECONDS"):
            do_run = worker.Worker.do_run
            minutes = float(timeout) / 60
            worker.Worker.do_run = lambda self, run: do_run(
                self, dataclasses.replace(run, timeout_minutes=minutes)
            )
        owner, name = worker.Worker, "start"
    else:
        service.ChatAgent = chat_agent_class(test_dir)
        owner, name = api, "_create_app"

    # Ignores setup, such as creating tables
    start = getattr(owner, name)

    def record_and_start(*args, **kwargs):
        install_points(role, test_dir)
        return start(*args, **kwargs)

    setattr(owner, name, record_and_start)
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


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Host:
    """A worker or API. Each has its own process group, as the app gives them."""

    def __init__(
        self, test: "Test", role: str, phase: str, crash_role: str, crash_at: int
    ):
        self.role = role
        self.phase = phase
        self.port = free_port()
        self.log = test.dir / f"{role}-{phase}.log"
        env = test.env | {
            "PHASE": phase,
            "CRASH_ROLE": crash_role,
            "CRASH_AT": str(crash_at),
            "LOOM_CODE_API_TOKEN": API_TOKEN,
            "HOST": "127.0.0.1",
            "PORT": str(self.port),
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
        """The worker marks its run as interrupted, then kills itself with its commands.
        The API saves its replies as interrupted, waits for their streams, then retires
        its chats' agents."""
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


class Reply:
    """POST /chats, in a thread, as the UI sends it. `stop` disconnects, as Stop does."""

    def __init__(self, host: Host, message: str):
        self.host = host
        self._connection: http.client.HTTPConnection | None = None
        self.done = threading.Event()
        threading.Thread(target=self._send, args=(host, message), daemon=True).start()

    def _send(self, host: Host, message: str):
        try:
            wait_until(lambda: host.is_ready() or not host.is_running(), "the API")
            self._connection = http.client.HTTPConnection(
                "127.0.0.1", host.port, timeout=TIMEOUT_SECONDS * 2
            )
            self._connection.request(
                "POST",
                "/chats",
                json.dumps({"message": message, "model": "stub"}),
                {
                    "Authorization": f"Bearer {API_TOKEN}",
                    "Content-Type": "application/json",
                },
            )
            self._connection.getresponse().read()
        except OSError, http.client.HTTPException, RuntimeError:
            # The API died, or this disconnected
            pass
        finally:
            self.done.set()

    def stop(self):
        if self._connection and self._connection.sock:
            try:
                self._connection.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                # Already disconnected
                pass


class Test:
    def __init__(self, folder: str, task: str | None = None, chat: str | None = None):
        from loom_code.core.sandbox.base_vm import _name
        from loom_code.core.settings.dto import LLMConfig
        from loom_code.core.settings.store import open_user_config_store
        from loom_code.core.tasks.dto import TaskDTO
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
        # The chat's agent needs it, though the stub doesn't call the LLM
        open_user_config_store(database).save_llm(
            LLMConfig.model_validate({"api_url": "http://127.0.0.1:9", "api_key": "x"})
        )
        self.task_id = task and self.tasks.create_task(
            TaskDTO(instruction=task, repos=["test/test"], model="stub")
        )
        self.chat = chat
        self.replies: list[Reply] = []
        self.hosts: list[Host] = []

    def start(
        self, role: str, phase: str, crash_role: str = "", crash_at: int = 0
    ) -> Host:
        host = Host(self, role, phase, crash_role, crash_at)
        self.hosts.append(host)
        if role == "api" and self.chat and not self.replies:
            self.replies.append(Reply(host, self.chat))
        return host

    def start_all(self, roles: list[str], phase: str, *crash) -> dict[str, Host]:
        return {role: self.start(role, phase, *crash) for role in roles}

    def close(self):
        (self.dir / "gate-open").touch()
        for host in self.hosts:
            host.kill_group()

    def wait_for(self, name: str):
        wait_until((self.dir / name).exists, name)

    def has_ended(self, host: Host) -> bool:
        if host.role == "worker":
            # The task's status is "cancelled" between mark_started and create_run
            runs = self.runs.list_runs(self.task_id, 1)["items"]
            if runs:
                return runs[0]["status"] not in {"running", "cancelling", "interrupted"}
            points = self.points(host)
            starting = sum(p.startswith("after mark_started") for p in points) > sum(
                p.startswith("after create_run") for p in points
            )
            status = self.tasks.get_task(self.task_id)["status"]
            return status != "pending" and not starting
        # The client can see the end before the API has saved the reply
        saved = {"after add_reply #1", "after add_failed_reply #1"}
        return all(
            reply.done.is_set()
            and (reply.host is not host or saved & set(self.points(host)))
            for reply in self.replies
        )

    def finish(self, hosts: dict[str, Host], cancel: bool = False):
        """Waits until each host has died or has nothing left to do."""

        def is_done():
            if cancel and (self.dir / "ready-run").exists():
                self.tasks.cancel_task(self.task_id)
            if cancel and (self.dir / "ready-reply").exists():
                for reply in self.replies:
                    reply.stop()
            return all(
                not host.is_running() or (host.is_ready() and self.has_ended(host))
                for host in hosts.values()
            )

        logs = "\n".join(host.log.read_text()[-2000:] for host in hosts.values())
        wait_until(is_done, f"work to end. Logs:\n{logs}")

    def vms(self) -> list[str]:
        return [p.name for p in (self.dir / "vms").iterdir()]

    def points(self, host: Host | str) -> list[str]:
        """A host's, or the crash phase's for a role"""
        role, phase = (
            (host, "crash") if isinstance(host, str) else (host.role, host.phase)
        )
        path = self.dir / f"points-{role}-{phase}.json"
        try:
            return json.loads(path.read_text())
        except FileNotFoundError, json.JSONDecodeError:
            # Not written yet, or being written
            return []


@contextmanager
def new_test(**kwargs):
    with tempfile.TemporaryDirectory(prefix="vm-cleanup-") as folder:
        test = Test(folder, **kwargs)
        try:
            yield test
        finally:
            test.close()


def run_scenario(name: str, role: str = "", crash_at: int = 0):
    try:
        return _run_scenario(name, role, crash_at)
    except Exception as error:
        raise RuntimeError(f"{name}, {role or 'no'} crash at {crash_at}") from error


def _run_scenario(name: str, role: str, crash_at: int):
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
            for r in roles:
                test.wait_for(f"ready-{'run' if r == 'worker' else 'reply'}")
            for host in first.values():
                host.kill()

        hosts = test.start_all(roles, "crash", role, crash_at)
        crashed = hosts.get(role)
        if options.get("quit"):
            for r, host in list(hosts.items()):
                ready = test.dir / f"ready-{'run' if r == 'worker' else 'reply'}"
                wait_until(
                    lambda ready=ready, host=host: (
                        ready.exists() or not host.is_running()
                    ),
                    f"the {r}",
                )
                if not host.is_running():
                    continue
                if host is crashed:
                    # It may die at its point while stopping
                    host.terminate()
                    host.process.wait(TIMEOUT_SECONDS)
                else:
                    host.stop()
                hosts[r] = test.start(r, "after-quit")
        test.finish(hosts, cancel)
        if crashed and role == "api":
            # It retires its chats' agents when it stops
            crashed.terminate()
        if crashed:
            try:
                code = crashed.process.wait(TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                code = None
            # It may have ended the work just before the point
            if code != -signal.SIGKILL:
                raise RuntimeError(
                    f"{name}: the {role} didn't reach point {crash_at} (exit code "
                    f"{code}). It got to {test.points(crashed)[-3:]}. Its log:\n"
                    f"{crashed.log.read_text()[-3000:]}"
                )
        for host in hosts.values():
            if host is not crashed:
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
    """The process dies on its own during a clone, which keeps running. The next worker
    continues the run, and finishes it before the clone does."""
    role = "worker" if kind == "run" else "api"
    with new_test(**{ROLES[role]: "finish"}) as test:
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
    """As the app stops them. The worker kills its clone. The API retires the chat's
    agent, which waits for the clone, then deletes the VM. The next worker continues the
    run."""
    role = "worker" if kind == "run" else "api"
    with new_test(**{ROLES[role]: "finish"}) as test:
        (test.dir / "gate").touch()
        first = test.start(role, "first")
        test.wait_for("clone-started")
        first.terminate()
        if role == "worker":
            first.stop()
        else:
            # Still waiting for the clone
            time.sleep(1)
        (test.dir / "gate-open").touch()
        if role == "api":
            first.stop()
        recovery = test.start(role, "recovery")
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
