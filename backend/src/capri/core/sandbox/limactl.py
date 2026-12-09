import subprocess


def limactl(*args: str, timeout: float | None = None) -> str:
    """Returns its output."""
    result = subprocess.run(
        ["limactl", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"limactl {' '.join(args)} failed ({result.returncode}): "
            f"{result.stderr.strip()}"
        )
    return result.stdout
