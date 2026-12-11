"""Exports task variants as Harbor task directories.

Harbor is the task format used by Terminal-Bench and loaded by Prime Intellect's `verifiers`
(Harbor taskset). Each exported directory is one task at one seed:

    instruction.md          the bug report the agent sees
    task.toml               Harbor schema 1.4
    environment/Dockerfile  python:3.12-slim with the broken project at /app
    environment/app/        the broken project
    tests/test.sh           runs grade.py; writes /logs/verifier/reward.txt and reward.json
    tests/...               probes, precomputed expected results, the probe runner
    solution/solve.sh       writes the reference fix into /app
"""

from __future__ import annotations

import base64
import filecmp
import json
import shutil
import textwrap
from pathlib import Path
from types import ModuleType

from incident_gym.env import build_workspace
from incident_gym.grader import PROBE_SCRIPT, grade_seed_rng

HERE = Path(__file__).resolve().parent

DOCKERFILE = """\
FROM python:3.12-slim
WORKDIR /app
COPY app/ /app/
"""

TEST_SH = """\
#!/bin/bash
mkdir -p /logs/verifier
python3 /tests/grade.py /app /logs/verifier
"""

SOLVE_TEMPLATE = """\
#!/bin/bash
# Writes the reference fix into the project.
APP_DIR="${{APP_DIR:-/app}}" python3 - <<'PYEOF'
import base64, os, pathlib
app = pathlib.Path(os.environ["APP_DIR"])
files = {files}
for rel, data in files.items():
    path = app / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(base64.b64decode(data))
PYEOF
"""

TOML = """\
schema_version = "1.4"

# The verifier runs in a fresh container built from the same image. Only /app is carried
# over from the agent's container, so nothing else the agent changed is present at grading.
artifacts = ["/app"]

[task]
name = "incident-gym/{name}"
description = "{title}"
authors = [{{ name = "Md Anish Ahamad" }}]
keywords = ["debugging", "python", "{category}", "incident-gym"]

[metadata]
difficulty = "{difficulty}"
category = "{category}"
seed = {seed}
generator = "incident-gym"

[verifier]
timeout_sec = 300.0
environment_mode = "separate"

[agent]
timeout_sec = 1800.0

[environment]
build_timeout_sec = 600.0
cpus = 1
memory_mb = 2048
storage_mb = 4096
allow_internet = false
"""


def _instruction(params: dict) -> str:
    return (
        "Problem report:\n\n"
        f"{params['symptom'].strip()}\n\n"
        "The project is in /app. Find the cause and fix it. Keep the public functions and "
        "their signatures as they are. Each project's README.md says how to run its tests.\n"
    )


def _changed_files(before: Path, after: Path) -> dict[str, str]:
    changed = {}
    for path in sorted(after.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(after)
        old = before / rel
        if not old.exists() or not filecmp.cmp(old, path, shallow=False):
            changed[rel.as_posix()] = base64.b64encode(path.read_bytes()).decode()
    return changed


def export_one(task: ModuleType, seed: int, out_root: Path) -> Path:
    name = f"{task.ID}-s{seed}"
    out = Path(out_root) / name
    if out.exists():
        shutil.rmtree(out)
    ws, params = build_workspace(task, seed)
    fixed, _ = build_workspace(task, seed)
    try:
        task.solve(fixed, params)
        app = out / "environment" / "app"
        shutil.copytree(ws, app, ignore=shutil.ignore_patterns("__pycache__"))
        # The verifier runs the project as an unprivileged user, so everything must be readable.
        for path in [app, *app.rglob("*")]:
            path.chmod(0o755 if path.is_dir() else 0o644)
        (out / "environment" / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
        (out / "instruction.md").write_text(_instruction(params), encoding="utf-8")
        (out / "task.toml").write_text(TOML.format(
            name=name, title=task.TITLE.replace('"', "'"), category=task.CATEGORY,
            difficulty=task.DIFFICULTY, seed=seed), encoding="utf-8")
        tests = out / "tests"
        tests.mkdir(parents=True)
        probes = task.probes(grade_seed_rng(task, seed), params)
        (tests / "probes.json").write_text(json.dumps(probes), encoding="utf-8")
        (tests / "expected.json").write_text(
            json.dumps([task.expected(p, params) for p in probes]), encoding="utf-8")
        (tests / "call.py").write_text(textwrap.dedent(task.CALL), encoding="utf-8")
        shutil.copy(PROBE_SCRIPT, tests / "probe.py")
        shutil.copy(HERE / "harbor_grade.py", tests / "grade.py")
        (tests / "test.sh").write_text(TEST_SH, encoding="utf-8", newline="\n")
        solution = out / "solution"
        solution.mkdir()
        files = _changed_files(ws, fixed)
        (solution / "solve.sh").write_text(SOLVE_TEMPLATE.format(files=repr(files)),
                                           encoding="utf-8", newline="\n")
    finally:
        shutil.rmtree(ws, ignore_errors=True)
        shutil.rmtree(fixed, ignore_errors=True)
    return out


def export(tasks: list[ModuleType], seeds: list[int], out_root: Path) -> list[Path]:
    Path(out_root).mkdir(parents=True, exist_ok=True)
    return [export_one(t, s, out_root) for t in tasks for s in seeds]
