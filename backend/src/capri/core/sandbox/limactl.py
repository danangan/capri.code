import subprocess


def limactl(*args: str, timeout: float | None = None) -> str:
    """Returns its output."""
    try:
        result = subprocess.run(
            ["limactl", *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"limactl {' '.join(args)} failed: {e}") from e
    if result.returncode != 0:
        message = result.stderr.strip() or f"exit status {result.returncode}"
        raise RuntimeError(f"limactl {' '.join(args)} failed: {message}")
    return result.stdout
