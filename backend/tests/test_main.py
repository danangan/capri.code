import os
import signal
import subprocess
import sys
from pathlib import Path

import capri.main

SCRIPT = (
    "import sys, time, types\n"
    "from capri.core.worker import worker\n"
    "def start(self):\n"
    "    print('busy', flush=True)\n"
    "    time.sleep(60)\n"
    "import subprocess\n"
    "subprocess.Popen(['sleep', '60'])\n"
    "worker.Worker.start = start\n"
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
            "CAPRI_GO_DATABASE_PATH": str(tmp_path / "test.db"),
            "CAPRI_ENV_FILE": str(env_file),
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


def test_runs_as_a_script(tmp_path):
    """PyInstaller runs main.py as a file, outside the capri package."""
    process = subprocess.Popen(
        [sys.executable, Path(capri.main.__file__), "worker", "start"],
        stdin=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        env={
            "PATH": "/usr/bin:/bin",
            "CAPRI_GO_DATABASE_PATH": str(tmp_path / "test.db"),
            "CAPRI_ENV_FILE": os.devnull,
            "DEBUG": "false",
            "GH_AUTHOR_NAME": "t",
            "GH_AUTHOR_EMAIL": "t@example.invalid",
        },
    )
    try:
        output = ""
        for line in process.stderr:
            output += line
            if "Worker ready" in line:
                break
        assert "Worker ready" in output, output
    finally:
        process.kill()
        process.wait()
