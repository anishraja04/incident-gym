"""Builds docs/AGENT_RESULTS.md from the recorded sessions in runs/sessions/<model>/<name>/.

Each session folder holds session.json (task, seed, final reward) and log.jsonl (every action
the agent took through the CLI).
"""

from __future__ import annotations

import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SESSIONS = ROOT / "runs" / "sessions"
COMPOUND = ("service-outage", "expert-outage", "major-incident", "deep-incident")

from incident_gym.env import build_workspace  # noqa: E402
from incident_gym.grader import grade_seed_rng  # noqa: E402
from incident_gym.registry import get_task  # noqa: E402


def _per_service(state: dict, checks: list[bool]) -> list[str]:
    """For the hard tier, say which services passed all their hidden checks."""
    task = get_task(state["task"])
    probes = task.probes(grade_seed_rng(task, state["seed"]), state["params"])
    if len(probes) != len(checks):
        # The check set for a family changed after this run. If every check passed, every
        # service passed; otherwise the split cannot be recovered.
        if not all(checks):
            return ["per-service split unavailable (checks changed since this run)"]
        probes = [{"service": p["service"]} for p in state["params"]["parts"]]
        checks = [True] * len(probes)
    by: dict[str, list[bool]] = defaultdict(list)
    for probe, ok in zip(probes, checks):
        by[probe["service"]].append(ok)
    healthy = {p["service"] for p in state["params"]["parts"] if p["healthy"]}
    family = {p["service"]: p["family"] for p in state["params"]["parts"]}
    out = []
    for service, oks in by.items():
        role = "healthy, should be left alone" if service in healthy else "broken"
        mark = "pass" if all(oks) else f"FAIL ({sum(oks)}/{len(oks)})"
        out.append(f"`{service}` ({family[service]}, {role}): {mark}")
    return out


def _params(task_id: str, seed: int) -> dict:
    ws, params = build_workspace(get_task(task_id), seed)
    shutil.rmtree(ws, ignore_errors=True)
    return params


def load() -> list[dict]:
    rows = []
    for state_path in sorted(SESSIONS.glob("*/*/session.json")):
        state = json.loads(state_path.read_text(encoding="utf-8"))
        log = [json.loads(l) for l in (state_path.parent / "log.jsonl").read_text(
            encoding="utf-8").splitlines() if l.strip()]
        # Results come from the grader's log entry, not from the session state, and the task
        # parameters are rebuilt from the seed.
        graded = [e for e in log if "result" in e]
        result = graded[-1]["result"] if graded else {}
        start = next(e for e in log if e.get("event") == "start")
        state = {"task": start["task"], "seed": start["seed"],
                 "params": _params(start["task"], start["seed"])}
        row = {"model": state_path.parent.parent.name, "task": state["task"],
               "seed": state["seed"], "done": bool(graded),
               "reward": result.get("reward"), "passed": result.get("passed"),
               "total": result.get("total"),
               "steps": graded[-1]["step"] if graded else None, "services": []}
        if state["task"] in COMPOUND and "checks" in result:
            row["services"] = _per_service(state, result["checks"])
        rows.append(row)
    return rows


def _table(rows: list[dict], models: list[str]) -> list[str]:
    keys = sorted({(r["task"], r["seed"]) for r in rows})
    by = {(r["model"], r["task"], r["seed"]): r for r in rows}
    head = "| task | seed | " + " | ".join(f"{m} reward | {m} checks | {m} steps"
                                          for m in models) + " |"
    lines = [head, "| --- | --- |" + " --- | --- | --- |" * len(models)]
    for task, seed in keys:
        cols = []
        for m in models:
            r = by.get((m, task, seed))
            if not r or not r["done"]:
                cols += ["not run", "", ""]
            else:
                cols += [f"{r['reward']:.0f}", f"{r['passed']}/{r['total']}", str(r["steps"])]
        lines.append(f"| {task} | {seed} | " + " | ".join(cols) + " |")
    return lines


def _rate(rows: list[dict]) -> str:
    done = [r for r in rows if r["done"]]
    solved = sum(1 for r in done if r["reward"] == 1.0)
    return f"{solved} of {len(done)}" if done else "0 of 0"


DEEP = ("lost-update-race", "cross-service-delivery", "slow-nightly-job", "wrong-service-blamed")
EXPERT = ("cursor-pagination-ties", "shared-settings-mutation", "chunked-utf8-stream",
          "transfer-deadlock")

TIERS = [
    ("Warmup tier: one service, one bug", None,
     "Each episode is one small service with one bug and its rules written in the README."),
    ("Deep families: one repo, one hard bug", DEEP,
     "Bugs where the obvious fix fails: a race across worker processes, a fix that needs both "
     "sides of a service boundary, a job that is quadratic in two places, and a report that "
     "blames the wrong service."),
    ("Expert families: several traps in one bug", EXPERT,
     "Each bug has two or three traps, and every partial fix we tried scores 0: ties and old "
     "cursors in keyset paging, shared settings changed in three places, a byte stream cut "
     "inside characters and line endings, and transfers that deadlock in two ways."),
    ("Hard tier: service-outage", "service-outage",
     "One repo with four services. Three are broken; the fourth was fixed already and shows up "
     "in the handover as an unconfirmed report. Reward is 1 only if all four services pass "
     "every hidden check. Step budget 40."),
    ("Deep tier: deep-incident", "deep-incident",
     "One repo with six services from the deep and expert families. Five are broken; the "
     "sixth is healthy and reported anyway. Rules are written. Reward is 1 only if all six "
     "pass every hidden check. Step budget 40."),
    ("Expert tier: expert-outage", "expert-outage",
     "Same shape as the hard tier, but every service lost its written rules. Each service has "
     "cases recorded from the old system and a script that replays them. Hidden checks use "
     "fresh cases from the same generator, so the agent has to infer the rule, not match the "
     "recorded inputs. Step budget 40."),
    ("Major incident: major-incident", "major-incident",
     "Six broken services and two healthy ones reported anyway, no written rules, and a step "
     "budget of 30. Built to test triage and planning under a budget."),
]


NOTES = [
    "## Notes on how these runs went", "",
    "- Each agent got three single-service episodes in a row (different families, so it could "
    "not carry a fix from one to the next) or one compound episode.",
    "- Four haiku episodes were started in folders named after a placeholder in the prompt and "
    "renamed afterwards. Results are read from the grader's log entry, which records the task "
    "and seed, so the rename does not change them.",
    "- In `haiku/parallel-results-order-s101`, step 2 is a read-only command sent by a "
    "different agent to the wrong session folder. It changed nothing but counts as a step.",
    "- One sonnet agent edited a file with a script through `run` instead of `write`. Both go "
    "through the CLI and both are logged.",
    "- Both failures were the agent's own process errors, confirmed from the logs and the "
    "final code: one submitted before reading its own check, which showed the contacts fix "
    "was incomplete; the other edited a healthy service it could not reproduce a bug in, "
    "broke it, and submitted in the same batch.", "",
]


def main() -> None:
    rows = load()
    if not rows:
        sys.exit("no sessions found")
    models = sorted({r["model"] for r in rows})
    lines = ["# Agent results", "",
             "Agents worked only through the command line tool, on seeds never used in "
             "calibration. They saw the problem report and the project. They did not see the "
             "hidden checks or the reference fix. Reward is 1 only when every hidden check "
             "passes; `checks` shows how close a failed attempt got.", "",
             "The agents are Claude models run as subagents (haiku is the small model, sonnet "
             "the mid-size one). This is an evaluation, not training.", ""]
    summary = ["| tier | " + " | ".join(models) + " |", "| --- |" + " --- |" * len(models)]
    for title, task_id, blurb in TIERS:
        if isinstance(task_id, tuple):
            tier = [r for r in rows if r["task"] in task_id]
        elif task_id:
            tier = [r for r in rows if r["task"] == task_id]
        else:
            tier = [r for r in rows if r["task"] not in COMPOUND and r["task"] not in DEEP
                    and r["task"] not in EXPERT]
        if not any(r["done"] for r in tier):
            continue
        summary.append(f"| {title.split(':')[0]} | " + " | ".join(
            _rate([r for r in tier if r["model"] == m]) for m in models) + " |")
        lines += [f"## {title}", "", blurb, ""] + _table(tier, models) + [""]
        if isinstance(task_id, str):
            lines += ["Per service:", ""]
            for r in sorted(tier, key=lambda r: (r["seed"], r["model"])):
                lines.append(f"- {r['model']}, seed {r['seed']}: " + "; ".join(r["services"]))
            lines.append("")
    lines[6:6] = ["## Summary (episodes solved)", ""] + summary + [""]
    lines += NOTES
    out = ROOT / "docs" / "AGENT_RESULTS.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
