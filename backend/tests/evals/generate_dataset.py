"""Regenerates .dataset.json with `deepeval generate --method contexts`.

Each fixture repo's files form one context, so every golden is a task on that
repo; its name is stored in `additional_metadata.fixture`.

    uv run python src/loom_code/tests/evals/generate_dataset.py
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from settings import DATASET_PATH, FIXTURES_DIR, judge_env

GOLDENS_PER_FIXTURE = 5

STYLING = [
    "--scenario",
    (
        "A developer hands a coding task on a small Python repository to an autonomous "
        "coding agent, which must implement it and open a pull request"
    ),
    "--task",
    (
        "Change the repository's code to fulfil the request (bug fix, new feature, "
        "behavior change, refactor, or tests) while keeping the existing tests passing"
    ),
    "--input-format",
    (
        "An imperative task description of one to three sentences, written like an issue, "
        "that names concrete functions, modules, CLI flags or behaviors in the repository "
        "and states the desired behavior. It is a request for a code change, never a question"
    ),
    "--expected-output-format",
    (
        "A short description of the code changes a correct pull request contains and how "
        "the repository behaves afterwards, including any tests that should be added"
    ),
]


def _context(fixture: Path) -> list[str]:
    files = sorted(
        p for p in fixture.rglob("*") if p.is_file() and "__pycache__" not in p.parts
    )
    return [f"File: {p.relative_to(fixture)}\n\n{p.read_text()}" for p in files]


def _generate(fixture: Path, out_dir: Path) -> list[dict]:
    contexts_file = out_dir / "contexts.json"
    contexts_file.write_text(json.dumps([_context(fixture)]))
    subprocess.run(
        [
            "deepeval", "generate",
            "--method", "contexts",
            "--variation", "single-turn",
            "--contexts-file", str(contexts_file),
            "--max-goldens-per-context", str(GOLDENS_PER_FIXTURE),
            *STYLING,
            "--output-dir", str(out_dir),
            "--file-name", "goldens",
        ],
        check=True,
        env=os.environ | judge_env(),
    )  # fmt: skip
    return json.loads((out_dir / "goldens.json").read_text())


def main() -> None:
    goldens = []
    for fixture in sorted(p for p in FIXTURES_DIR.iterdir() if p.is_dir()):
        with tempfile.TemporaryDirectory() as tmp:
            for golden in _generate(fixture, Path(tmp)):
                # The repo source is the context; the agent reads it from the repo itself.
                golden.pop("context", None)
                golden.pop("source_file", None)
                golden["additional_metadata"] = {
                    **(golden.get("additional_metadata") or {}),
                    "fixture": fixture.name,
                }
                goldens.append(golden)
    DATASET_PATH.write_text(json.dumps(goldens, indent=2) + "\n")
    print(f"Wrote {len(goldens)} goldens to {DATASET_PATH}")


if __name__ == "__main__":
    main()
