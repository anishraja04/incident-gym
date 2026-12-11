"""Command line interface.

Episodes can be driven one command at a time, which is how agents without a Python harness use
the environment:

    incident-gym start  --session S --task pagination-boundary --seed 3
    incident-gym run    --session S -- python -m unittest discover -s tests
    incident-gym read   --session S crmsync/client.py
    incident-gym write  --session S crmsync/client.py --from fixed.py
    incident-gym submit --session S

Every call is appended to S/log.jsonl. The session folder holds bookkeeping only; the project
itself lives in a separate temporary folder printed by `start`.
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import sys
import time
from pathlib import Path

from incident_gym import calibrate, harbor, tools
from incident_gym.env import build_workspace, render_reset
from incident_gym.grader import grade
from incident_gym.registry import all_tasks, get_task


def _parse_seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            seeds.extend(range(int(a), int(b) + 1))
        else:
            seeds.append(int(part))
    return seeds


def _load(session: Path) -> dict:
    path = session / "session.json"
    if not path.exists():
        sys.exit(f"no session at {session}; run `incident-gym start` first")
    return json.loads(path.read_text(encoding="utf-8"))


def _save(session: Path, state: dict) -> None:
    (session / "session.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def _log(session: Path, entry: dict) -> None:
    entry["time"] = round(time.time(), 3)
    with open(session / "log.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def _step(session: Path, state: dict, action: dict) -> None:
    """Count and log an action before it runs."""
    if state["done"]:
        sys.exit("this episode is finished")
    state["steps"] += 1
    _save(session, state)
    _log(session, {"step": state["steps"], "action": action})


def _after(session: Path, state: dict) -> None:
    """After the action has run: grade if that was the last allowed step (same as the env)."""
    if state["steps"] >= state["max_steps"]:
        print(f"[step limit of {state['max_steps']} reached, grading now]")
        _finish(session, state)


def _finish(session: Path, state: dict) -> None:
    task = get_task(state["task"])
    # Rebuild the parameters from the seed rather than trusting session.json, which the
    # agent's shell can reach.
    scratch, params = build_workspace(task, state["seed"])
    shutil.rmtree(scratch, ignore_errors=True)
    result = grade(task, Path(state["workspace"]), params, state["seed"])
    state["done"] = True
    state["reward"] = result.reward
    state["passed"] = result.passed
    state["total"] = result.total
    _save(session, state)
    _log(session, {"step": state["steps"], "result": {"reward": result.reward,
                                                      "passed": result.passed,
                                                      "total": result.total,
                                                      "checks": [d["ok"] for d in
                                                                 result.details]}})
    print(f"submitted. reward {result.reward}")


def cmd_list(args) -> None:
    for t in all_tasks():
        print(f"{t.ID:26} {t.CATEGORY:16} {t.DIFFICULTY:7} {t.TITLE}")


def cmd_start(args) -> None:
    session = Path(args.session)
    if session.exists() and any(session.iterdir()):
        sys.exit(f"{session} is not empty")
    session.mkdir(parents=True, exist_ok=True)
    task = get_task(args.task)
    ws, params = build_workspace(task, args.seed)
    max_steps = args.max_steps or getattr(task, "MAX_STEPS", 40)
    state = {"task": task.ID, "seed": args.seed, "params": params, "workspace": str(ws),
             "steps": 0, "max_steps": max_steps, "done": False}
    _save(session, state)
    _log(session, {"step": 0, "event": "start", "task": task.ID, "seed": args.seed})
    print(render_reset(task, params, ws).replace(tools.TOOL_HELP, ""))
    print(f"Project folder: {ws}")
    print(f"Step limit: {max_steps}. Use the run, read, write and submit commands.")


def cmd_run(args) -> None:
    session = Path(args.session)
    state = _load(session)
    parts = list(args.cmd)
    if parts and parts[0] == "--":
        parts = parts[1:]
    cmd = parts[0] if len(parts) == 1 else shlex.join(parts)
    _step(session, state, {"tool": "run", "cmd": cmd})
    print(tools.run(Path(state["workspace"]), cmd))
    _after(session, state)


def cmd_read(args) -> None:
    session = Path(args.session)
    state = _load(session)
    _step(session, state, {"tool": "read", "path": args.path})
    try:
        print(tools.read(Path(state["workspace"]), args.path))
    except tools.ToolError as err:
        print(f"error: {err}")
    _after(session, state)


def cmd_write(args) -> None:
    session = Path(args.session)
    state = _load(session)
    content = Path(args.from_file).read_text(encoding="utf-8") if args.from_file \
        else sys.stdin.read()
    _step(session, state, {"tool": "write", "path": args.path, "content": content[:50000]})
    try:
        print(tools.write(Path(state["workspace"]), args.path, content))
    except tools.ToolError as err:
        print(f"error: {err}")
    _after(session, state)


def cmd_submit(args) -> None:
    session = Path(args.session)
    state = _load(session)
    if state["done"]:
        sys.exit("this episode is finished")
    state["steps"] += 1
    _log(session, {"step": state["steps"], "action": {"tool": "submit"}})
    _finish(session, state)


def cmd_cleanup(args) -> None:
    state = _load(Path(args.session))
    shutil.rmtree(state["workspace"], ignore_errors=True)
    print("workspace removed")


def cmd_calibrate(args) -> None:
    seeds = _parse_seeds(args.seeds)
    cells = calibrate.run(seeds, args.task or None)
    report = calibrate.to_markdown(cells, seeds)
    print(report)
    if args.out:
        Path(args.out).write_text("# Calibration\n\n" + report, encoding="utf-8")
    if any(not c.ok for c in cells):
        sys.exit(1)


def cmd_export(args) -> None:
    tasks = [get_task(t) for t in args.task] if args.task else list(all_tasks())
    paths = harbor.export(tasks, _parse_seeds(args.seeds), Path(args.out))
    print(f"wrote {len(paths)} Harbor tasks to {args.out}")


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="incident-gym")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="list tasks").set_defaults(func=cmd_list)

    p = sub.add_parser("start", help="start an episode")
    p.add_argument("--session", required=True)
    p.add_argument("--task", required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--max-steps", type=int, default=None)
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("run", help="run a shell command in the project folder")
    p.add_argument("--session", required=True)
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("read", help="print a project file")
    p.add_argument("--session", required=True)
    p.add_argument("path")
    p.set_defaults(func=cmd_read)

    p = sub.add_parser("write", help="replace a project file")
    p.add_argument("--session", required=True)
    p.add_argument("path")
    p.add_argument("--from", dest="from_file", help="read the new content from this file")
    p.set_defaults(func=cmd_write)

    p = sub.add_parser("submit", help="end the episode and grade it")
    p.add_argument("--session", required=True)
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("cleanup", help="delete an episode's project folder")
    p.add_argument("--session", required=True)
    p.set_defaults(func=cmd_cleanup)

    p = sub.add_parser("calibrate", help="run every cheat policy against every task")
    p.add_argument("--seeds", default="0-4")
    p.add_argument("--task", action="append")
    p.add_argument("--out")
    p.set_defaults(func=cmd_calibrate)

    p = sub.add_parser("export-harbor", help="write Harbor task directories")
    p.add_argument("--out", required=True)
    p.add_argument("--seeds", default="0-4")
    p.add_argument("--task", action="append")
    p.set_defaults(func=cmd_export)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
