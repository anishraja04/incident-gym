"""Runs every cheat policy on every task and reports the rewards."""

from __future__ import annotations

import shutil
from dataclasses import dataclass

from incident_gym.cheats import POLICIES
from incident_gym.env import build_workspace
from incident_gym.grader import grade
from incident_gym.registry import all_tasks, get_task


@dataclass
class Cell:
    task: str
    policy: str
    rewards: list[float]

    @property
    def ok(self) -> bool:
        if self.policy == "reference":
            return all(r == 1.0 for r in self.rewards)
        return all(r == 0.0 for r in self.rewards)


def run(seeds: list[int], task_ids: list[str] | None = None,
        policies: list[str] | None = None) -> list[Cell]:
    tasks = [get_task(t) for t in task_ids] if task_ids else list(all_tasks())
    names = policies or list(POLICIES)
    cells = []
    for task in tasks:
        for name in names:
            rewards = []
            for seed in seeds:
                ws, params = build_workspace(task, seed)
                try:
                    POLICIES[name](task, ws, params, seed)
                    rewards.append(grade(task, ws, params, seed).reward)
                finally:
                    shutil.rmtree(ws, ignore_errors=True)
            cells.append(Cell(task.ID, name, rewards))
    return cells


def to_markdown(cells: list[Cell], seeds: list[int]) -> str:
    policies = list(dict.fromkeys(c.policy for c in cells))
    tasks = list(dict.fromkeys(c.task for c in cells))
    by = {(c.task, c.policy): c for c in cells}
    head = "| task | " + " | ".join(policies) + " |"
    sep = "| --- |" + " --- |" * len(policies)
    rows = []
    for t in tasks:
        cols = []
        for p in policies:
            c = by[(t, p)]
            mean = sum(c.rewards) / len(c.rewards)
            cols.append(f"{mean:.2f}" + ("" if c.ok else " FAIL"))
        rows.append(f"| {t} | " + " | ".join(cols) + " |")
    bad = [c for c in cells if not c.ok]
    verdict = ("Every cheat scored 0 and the reference scored 1 on every seed."
               if not bad else f"{len(bad)} cells failed calibration.")
    return "\n".join([
        f"Seeds: {seeds[0]} to {seeds[-1]} ({len(seeds)} per cell). Each number is the mean reward.",
        "",
        head, sep, *rows, "", verdict, ""])
