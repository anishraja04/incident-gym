"""IncidentEnv: the episode loop."""

from __future__ import annotations

import random
import shutil
import tempfile
from pathlib import Path
from types import ModuleType

from incident_gym import tools
from incident_gym.grader import GradeResult, grade
from incident_gym.registry import all_tasks, get_task
from incident_gym.taskkit import add_history


def build_workspace(task: ModuleType, seed: int, root: Path | None = None) -> tuple[Path, dict]:
    """Create a fresh copy of the broken project for this task and seed."""
    ws = Path(tempfile.mkdtemp(prefix=f"igym-{task.ID}-", dir=root))
    rng = random.Random(f"{task.ID}:build:{seed}")
    params = task.build(rng, ws)
    if "symptom" not in params:
        raise ValueError(f"{task.ID}.build must return a 'symptom'")
    add_history(random.Random(f"{task.ID}:history:{seed}"), ws)
    return ws, params


def render_reset(task: ModuleType, params: dict, ws: Path) -> str:
    return (
        "Problem report:\n\n"
        f"{params['symptom'].strip()}\n\n"
        "Find the cause and fix it in the project. Keep the public functions and their "
        "signatures as they are.\n\n"
        f"Project files:\n{tools.tree(ws)}\n\n{tools.TOOL_HELP}"
    )


class IncidentEnv:
    """Gym-style environment. reset() returns the first observation; step() takes a tool call."""

    def __init__(self, task_ids: list[str] | None = None, max_steps: int | None = None,
                 cmd_timeout: float = 30.0, grade_timeout: float = 20.0,
                 workspace_root: Path | None = None):
        self.tasks = [get_task(t) for t in task_ids] if task_ids else list(all_tasks())
        self.max_steps = max_steps
        self.cmd_timeout = cmd_timeout
        self.grade_timeout = grade_timeout
        self.workspace_root = workspace_root
        self.task: ModuleType | None = None
        self.params: dict = {}
        self.workspace: Path | None = None
        self.seed = 0
        self.steps = 0
        self.done = True
        self.trajectory: list[dict] = []
        self.result: GradeResult | None = None

    def reset(self, seed: int | None = None, task_id: str | None = None) -> str:
        self.close()
        self.seed = random.randrange(2**31) if seed is None else seed
        self.task = get_task(task_id) if task_id else self.tasks[self.seed % len(self.tasks)]
        self.workspace, self.params = build_workspace(self.task, self.seed, self.workspace_root)
        self.steps = 0
        self.done = False
        self.result = None
        self.trajectory = []
        return render_reset(self.task, self.params, self.workspace)

    def step(self, action: dict) -> tuple[str, float, bool, dict]:
        if self.done or self.workspace is None:
            raise RuntimeError("call reset() before step()")
        self.steps += 1
        name = action.get("tool")
        reward = 0.0
        info: dict = {"step": self.steps}
        try:
            if name == "run":
                obs = tools.run(self.workspace, str(action["cmd"]), self.cmd_timeout)
            elif name == "read":
                obs = tools.read(self.workspace, str(action["path"]))
            elif name == "write":
                obs = tools.write(self.workspace, str(action["path"]), str(action["content"]))
            elif name == "submit":
                obs, reward, info = self._finish(info)
            else:
                obs = f"unknown tool {name!r}. {tools.TOOL_HELP}"
        except tools.ToolError as err:
            obs = f"error: {err}"
        except KeyError as err:
            obs = f"error: missing field {err} for tool {name!r}"
        limit = self.max_steps or getattr(self.task, "MAX_STEPS", 40)
        if not self.done and self.steps >= limit:
            obs += "\n[step limit reached, grading now]"
            _, reward, info = self._finish(info)
        self.trajectory.append({"step": self.steps, "action": action, "observation": obs[:2000]})
        return obs, reward, self.done, info

    def _finish(self, info: dict) -> tuple[str, float, dict]:
        self.done = True
        self.result = grade(self.task, self.workspace, self.params, self.seed, self.grade_timeout)
        info.update(passed=self.result.passed, total=self.result.total,
                    fraction=self.result.fraction)
        return f"submitted. reward {self.result.reward}", self.result.reward, info

    def close(self) -> None:
        if self.workspace is not None:
            shutil.rmtree(self.workspace, ignore_errors=True)
            self.workspace = None
        self.done = True
