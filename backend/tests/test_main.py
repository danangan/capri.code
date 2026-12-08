import os
import signal
import subprocess
import sys

SCRIPT = (
    "import sys, time, types\n"
    "from loom_code.core.worker import run as worker\n"
    "def run_worker(*_):\n"
    "    print('busy', flush=True)\n"
    "    time.sleep(60)\n"
    "import subprocess\n"
    "subprocess.Popen(['sleep', '60'])\n"
    "worker.run_worker = run_worker\n"
    "worker.create_agent = lambda config: None\n"
    "worker.run()\n"
)


def test_worker_kills_its_process_group_on_sigterm(tmp_path):
    env_file = tmp_path / "test.env"
    env_file.write_text(
        "DEBUG=false\nGH_AUTHOR_NAME=t\nGH_AUTHOR_EMAIL=t@example.invalid\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", SCRIPT],
        stdout=subprocess.PIPE,
        text=True,
        # Like launchd, which gives it its own group
        start_new_session=True,
        env={
            "PATH": "/usr/bin:/bin",
            "DATABASE_PATH": str(tmp_path / "test.db"),
            "LOOM_CODE_ENV_FILE": str(env_file),
        },
    )
    try:
        assert process.stdout.readline() == "busy\n"
        process.terminate()
        assert process.wait(10) == -signal.SIGKILL
        # Its command was killed too
        wait = subprocess.run(
            ["pgrep", "-g", str(process.pid)], check=False, capture_output=True
        )
        assert wait.returncode == 1, wait.stdout
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
