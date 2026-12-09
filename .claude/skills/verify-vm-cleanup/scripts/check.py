#!/usr/bin/env python3
"""Checks the VM cleanup model and the real code. See SKILL.md.

Exits with 0 if only the known findings fail, 1 if anything else does, and 2 if the only
problem is that the covered code has changed since the sync commit."""

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
REPO = SKILL.parents[2]
PYTHON = REPO / "backend/.venv/bin/python"
PACKAGE = "backend/src/loom_code"
MODEL = SKILL / "model"
RESULTS = SKILL / "results"

TLC_VERSION = "1.7.4"
TLC_SHA256 = "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"
TLC_URL = (
    f"https://github.com/tlaplus/tlaplus/releases/download/v{TLC_VERSION}/tla2tools.jar"
)
INVARIANT = "NoForgottenVM"
VIOLATION_EXIT_CODE = 12

# Changes to baseline.cfg, and whether the property should hold
CODE = {"baseline": ({}, True)}
FINDINGS = {
    "late-command": ({"LateCommand": "TRUE"}, False),
}
# Found, but not accepted or fixed: the check fails while they happen
BUGS = {
    "api-crash": ({"ApiCrash": "TRUE"}, False),
}
BROKEN = {
    name.replace("_", "-"): ({"Variant": f'"{name}"'}, False)
    for name in (
        "no_lock",
        "no_startup_discard",
        "recover_before_discard",
        "list_running_only",
        "kill_worker_only",
        "save_before_stop",
        "no_delete_if_stop_fails",
        "delete_running",
        "stop_while_creating",
        "create_after_close",
        "no_close_on_shutdown",
    )
}

# Where the real code leaves a VM
KNOWN_CRASHES = {
    "late command: run": "late-command",
    "late command: reply": "late-command",
}


def known_bug(name: str) -> str | None:
    """Where the real code leaves a VM because of a bug in BUGS"""
    if name == "API killed during a reply: no crash" or ": api " in name:
        return "api-crash"
    return None


def symbols(code: str) -> dict[str, str]:
    """Ignores comments and formatting."""
    found = {}

    def add(nodes: list[ast.stmt], prefix: str = ""):
        for node in nodes:
            names = []
            if isinstance(node, ast.FunctionDef | ast.ClassDef):
                names = [node.name]
            elif isinstance(node, ast.Assign):
                names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            for name in names:
                found[prefix + name] = ast.dump(node)
            if isinstance(node, ast.ClassDef):
                add(node.body, f"{prefix}{node.name}.")

    add(ast.parse(code).body)
    return found


def check_coverage(source: Path) -> list[str]:
    coverage = json.loads((SKILL / "coverage.json").read_text())
    commit = coverage["sync_commit"]
    changed = []
    for file, names in coverage["covered"].items():
        shown = subprocess.run(
            ["git", "show", f"{commit}:{PACKAGE}/{file}"],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        old = symbols(shown.stdout) if shown.returncode == 0 else {}
        path = source / "loom_code" / file
        new = symbols(path.read_text()) if path.exists() else {}
        changed += [
            f"{file}: {name}"
            for name in names
            if name not in old or old[name] != new.get(name)
        ]
    return changed


def get_tlc() -> Path:
    path = SKILL / f".cache/tla2tools-{TLC_VERSION}.jar"
    if not path.exists():
        print(f"Downloading {TLC_URL}")
        with urllib.request.urlopen(TLC_URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() == TLC_SHA256:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != TLC_SHA256:
        sys.exit(f"TLC's checksum is wrong: {path}")
    return path


def run_tlc(jar: Path, name: str, changes: dict[str, str]) -> tuple[bool | None, str]:
    """Returns whether the property holds, or None for any other error."""
    config = (MODEL / "baseline.cfg").read_text()
    for constant, value in changes.items():
        config, count = re.subn(
            rf"^(\s+{constant} = ).*$", rf"\g<1>{value}", config, flags=re.M
        )
        if count != 1:
            sys.exit(f"baseline.cfg needs one {constant}")
    config_path = RESULTS / f"{name}.cfg"
    config_path.write_text(config)
    with tempfile.TemporaryDirectory() as folder:
        result = subprocess.run(
            [
                *("java", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"),
                *("-workers", "1", "-metadir", folder),
                *("-config", str(config_path), "VmCleanup.tla"),
            ],
            cwd=MODEL,
            capture_output=True,
            text=True,
        )
    output = result.stdout + result.stderr
    (RESULTS / f"{name}.out").write_text(output)
    if result.returncode == 0 and "No error has been found" in output:
        states = re.findall(r"(\d+) distinct states found", output)[-1]
        return True, f"holds in all {states} states"
    if (
        result.returncode == VIOLATION_EXIT_CODE
        and f"Invariant {INVARIANT} is violated" in output
    ):
        steps = re.findall(r"^State \d+: <(\w+)", output, flags=re.M)[1:]
        return False, " > ".join(steps)
    return None, f"TLC failed, see {RESULTS / name}.out"


def check_model() -> bool:
    jar = get_tlc()
    ok = True
    for title, checks in (
        ("Current code, without the known findings and bugs", CODE),
        ("Known findings (should fail)", FINDINGS),
        ("Broken versions (should fail)", BROKEN),
    ):
        print(f"\n{title}")
        for name, (changes, expected) in checks.items():
            holds, detail = run_tlc(jar, name, changes)
            as_expected = holds is expected
            ok &= as_expected
            print(f"  {'ok        ' if as_expected else 'UNEXPECTED'} {name}: {detail}")
    print("\nBugs (fail the check until they're fixed or accepted)")
    for name, (changes, _) in BUGS.items():
        holds, detail = run_tlc(jar, name, changes)
        ok &= holds is True
        label = (
            "fixed     " if holds else "BUG       " if holds is False else "UNEXPECTED"
        )
        print(f"  {label} {name}: {detail}")
    return ok


def check_code(source: Path) -> bool:
    print("\nReal code (takes a few minutes)", flush=True)
    env = os.environ | {
        "SOURCE": str(source),
        "PYTHONPATH": str(source),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DEEPEVAL_DISABLE_DOTENV": "1",
    }
    result = subprocess.run(
        [str(PYTHON), str(SKILL / "scripts/crash_test.py")],
        env=env,
        capture_output=True,
        text=True,
    )
    (RESULTS / "crash-test.out").write_text(result.stdout + result.stderr)
    if result.returncode != 0:
        print(f"  UNEXPECTED the crash test failed:\n{result.stderr[-3000:]}")
        return False
    report = json.loads(result.stdout)
    left = report["left"]
    print(f"  Stopped it at {len(report['points'])} points")
    for name in left:
        finding, bug = KNOWN_CRASHES.get(name), known_bug(name)
        label = f"known ({finding})" if finding else f"BUG ({bug})" if bug else "NEW"
        print(f"  {label}: VM left by {name}")
    fixed = [name for name in KNOWN_CRASHES if name not in left]
    for name in fixed:
        print(f"  CHANGED: no VM left by {name}, or it's no longer tested")
    return not fixed and all(name in KNOWN_CRASHES for name in left)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        type=Path,
        default=REPO / "backend/src",
        help="Check another copy of backend/src",
    )
    source = parser.parse_args().source.resolve()
    if not PYTHON.exists():
        sys.exit("From the repo root, run: cd backend && uv sync")
    RESULTS.mkdir(exist_ok=True)

    changed = check_coverage(source)
    print(
        "Covered code changed since the sync commit"
        if changed
        else "Covered code is unchanged"
    )
    for name in changed:
        print(f"  REVIEW {name}")
    model_ok = check_model()
    code_ok = check_code(source)

    if not (model_ok and code_ok):
        print("\nFAILED: a known bug still happens, or something else changed")
        sys.exit(1)
    if changed:
        print("\nREVIEW NEEDED: the model may not describe the changed code")
        sys.exit(2)
    print("\nONLY THE KNOWN FINDINGS FAILED")


if __name__ == "__main__":
    main()
