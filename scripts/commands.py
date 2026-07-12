from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
RUFF_TARGETS = ["src", "tests", "scripts", "alembic"]


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "lint":
        return run_lint()
    if command == "lint:architecture":
        return run_many([[PYTHON, "-m", "scripts.architecture_lint", "all"]])
    if command == "lint:architecture:imports":
        return run_many([[PYTHON, "-m", "scripts.architecture_lint", "imports"]])
    if command == "lint:architecture:filesystem":
        return run_many([[PYTHON, "-m", "scripts.architecture_lint", "filesystem"]])
    if command == "verify:release":
        return run_many([[PYTHON, "-m", "scripts.commands", "lint"], [PYTHON, "-m", "pytest"]])

    print("Доступные команды:")
    for name in sorted(COMMANDS):
        print(f"  python -m scripts.commands {name}")
    return 2


def run_lint() -> int:
    return run_many(
        [
            [PYTHON, "-m", "ruff", "format", "--check", *RUFF_TARGETS],
            [PYTHON, "-m", "ruff", "check", *RUFF_TARGETS],
            [PYTHON, "-m", "scripts.architecture_lint", "all"],
        ]
    )


def run_many(commands: Sequence[Sequence[str]]) -> int:
    for command in commands:
        print("+ " + " ".join(command), flush=True)
        completed = subprocess.run(command, cwd=PROJECT_ROOT, check=False)
        if completed.returncode != 0:
            return completed.returncode
    return 0


COMMANDS = {
    "lint",
    "lint:architecture",
    "lint:architecture:filesystem",
    "lint:architecture:imports",
    "verify:release",
}


if __name__ == "__main__":
    raise SystemExit(main())
