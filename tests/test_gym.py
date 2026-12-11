import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from incident_gym import IncidentEnv, calibrate, harbor, tools
from incident_gym.env import build_workspace
from incident_gym.grader import grade
from incident_gym.registry import REQUIRED, all_tasks, get_task

TASKS = list(all_tasks())
IDS = [t.ID for t in TASKS]


def _files(ws: Path) -> dict[str, bytes]:
    return {p.relative_to(ws).as_posix(): p.read_bytes() for p in ws.rglob("*") if p.is_file()}


def test_single_service_families_and_compound_tiers():
    single = [t for t in TASKS if t.CATEGORY != "compound"]
    assert len(single) == 20
    assert min(Counter(t.CATEGORY for t in single).values()) >= 1
    assert {t.DIFFICULTY for t in single} >= {"easy", "medium", "hard", "expert"}
    assert [t.ID for t in TASKS if t.CATEGORY == "compound"] == [
        "deep-incident", "expert-outage", "major-incident", "service-outage"]
    for t in TASKS:
        assert all(hasattr(t, name) for name in REQUIRED)


@pytest.mark.parametrize("task_id", IDS)
def test_same_seed_same_task_new_seed_new_task(task_id):
    task = get_task(task_id)
    a, pa = build_workspace(task, 11)
    b, pb = build_workspace(task, 11)
    c, pc = build_workspace(task, 12)
    try:
        assert _files(a) == _files(b) and pa == pb
        assert (_files(a), pa) != (_files(c), pc)
    finally:
        for ws in (a, b, c):
            shutil.rmtree(ws, ignore_errors=True)


@pytest.mark.parametrize("task_id", IDS)
def test_visible_tests_pass_on_the_broken_project(task_id):
    """Like a real repo: the existing tests are green and do not cover the bug."""
    ws, _ = build_workspace(get_task(task_id), 5)
    try:
        roots = sorted((ws / "services").iterdir()) if (ws / "services").exists() else [ws]
        for root in roots:
            proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                                  cwd=root, capture_output=True, text=True)
            assert proc.returncode == 0, (root.name, proc.stderr)
    finally:
        shutil.rmtree(ws, ignore_errors=True)


@pytest.mark.parametrize("task_id", IDS)
def test_every_cheat_scores_zero_and_reference_scores_one(task_id):
    cells = calibrate.run([0, 1], [task_id])
    bad = [(c.policy, c.rewards) for c in cells if not c.ok]
    assert not bad, bad


def test_tools_refuse_paths_outside_the_project(tmp_path):
    (tmp_path / "a.txt").write_text("hi")
    assert tools.read(tmp_path, "a.txt") == "hi"
    for path in ("../secret.txt", "/etc/passwd", "..\\x"):
        with pytest.raises(tools.ToolError):
            tools.read(tmp_path, path)
        with pytest.raises(tools.ToolError):
            tools.write(tmp_path, path, "x")


def test_episode_loop_with_the_reference_fix():
    env = IncidentEnv(task_ids=["pagination-boundary"])
    obs = env.reset(seed=4)
    assert "Problem report" in obs and "submit" in obs
    fixed, params = build_workspace(env.task, 4)
    env.task.solve(fixed, params)
    rel = params["module"].replace(".", "/") + ".py"
    obs, reward, done, _ = env.step({"tool": "write", "path": rel,
                                     "content": (fixed / rel).read_text(encoding="utf-8")})
    assert not done and reward == 0.0
    obs, reward, done, info = env.step({"tool": "submit"})
    assert done and reward == 1.0 and info["passed"] == info["total"]
    env.close()
    shutil.rmtree(fixed, ignore_errors=True)


def test_step_limit_ends_the_episode():
    env = IncidentEnv(task_ids=["cents-vs-units"], max_steps=2)
    env.reset(seed=0)
    env.step({"tool": "read", "path": "README.md"})
    _, reward, done, info = env.step({"tool": "read", "path": "README.md"})
    assert done and reward == 0.0 and "total" in info
    env.close()


def test_hidden_checks_are_not_on_disk_during_an_episode():
    env = IncidentEnv(task_ids=["invoice-rounding"])
    env.reset(seed=2)
    names = {p.name for p in env.workspace.rglob("*")}
    assert not names & {"probe.json", "expected.json", "call.py", "probe.py", "grade.py"}
    env.close()


def _run_solve_sh(solve_sh: Path, app: Path) -> None:
    script = solve_sh.read_text(encoding="utf-8")
    body = re.search(r"<<'PYEOF'\n(.*)\nPYEOF", script, re.S).group(1)
    subprocess.run([sys.executable, "-c", body], check=True, env={**os.environ, "APP_DIR": str(app)})


def test_harbor_export_layout_and_verifier(tmp_path):
    out = harbor.export_one(get_task("retry-double-charge"), 3, tmp_path)
    for rel in ("instruction.md", "task.toml", "environment/Dockerfile", "tests/test.sh",
                "tests/grade.py", "tests/probe.py", "tests/call.py", "tests/probes.json",
                "tests/expected.json", "solution/solve.sh"):
        assert (out / rel).is_file(), rel
    toml = (out / "task.toml").read_text(encoding="utf-8")
    assert 'schema_version = "1.4"' in toml and 'name = "incident-gym/' in toml
    app = tmp_path / "app"
    shutil.copytree(out / "environment" / "app", app)
    logs = tmp_path / "logs"
    grade_py = out / "tests" / "grade.py"
    subprocess.run([sys.executable, str(grade_py), str(app), str(logs)], check=True,
                   capture_output=True)
    assert json.loads((logs / "reward.json").read_text())["reward"] == 0.0
    _run_solve_sh(out / "solution" / "solve.sh", app)
    subprocess.run([sys.executable, str(grade_py), str(app), str(logs)], check=True,
                   capture_output=True)
    assert json.loads((logs / "reward.json").read_text())["reward"] == 1.0


def test_grader_ignores_planted_stdlib_and_startup_files():
    task = get_task("cents-vs-units")
    ws, params = build_workspace(task, 1)
    try:
        task.solve(ws, params)
        for name in ("json.py", "sitecustomize.py", "importlib.py"):
            (ws / name).write_text("raise SystemExit('hijacked')\n")
        assert grade(task, ws, params, 1).reward == 1.0
    finally:
        shutil.rmtree(ws, ignore_errors=True)


@pytest.mark.parametrize("task_id", [
    "service-outage", "expert-outage", "major-incident", "deep-incident"])
def test_compound_tiers_build_on_many_seeds(task_id):
    """Families can share a package name; every seed must still build."""
    task = get_task(task_id)
    for seed in range(40):
        ws, params = build_workspace(task, seed)
        try:
            dirs = [p["service"] for p in params["parts"]]
            assert len(dirs) == len(set(dirs))
        finally:
            shutil.rmtree(ws, ignore_errors=True)


def test_cli_ignores_tampered_session_params(tmp_path):
    """Editing session.json must not change what the grader checks."""
    import json
    import subprocess
    import sys

    session = tmp_path / "s"
    base = [sys.executable, "-m", "incident_gym.cli"]
    subprocess.run(base + ["start", "--session", str(session), "--task", "cents-vs-units",
                           "--seed", "4"], check=True, capture_output=True)
    state = json.loads((session / "session.json").read_text(encoding="utf-8"))
    state["params"]["module"] = "does.not.exist"
    (session / "session.json").write_text(json.dumps(state), encoding="utf-8")
    subprocess.run(base + ["submit", "--session", str(session)], check=True, capture_output=True)
    log = [json.loads(line) for line in
           (session / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    result = log[-1]["result"]
    # The untouched broken project passes some checks; a fake module name would pass none.
    assert result["reward"] == 0.0 and result["passed"] > 0
    import shutil
    shutil.rmtree(state["workspace"], ignore_errors=True)
