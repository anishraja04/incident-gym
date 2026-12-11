"""Finds task modules under incident_gym.tasks."""

from __future__ import annotations

import importlib
import pkgutil
from functools import lru_cache
from types import ModuleType

import incident_gym.tasks as _tasks_pkg

REQUIRED = ("ID", "TITLE", "CATEGORY", "DIFFICULTY", "ENTRY", "CALL",
            "build", "probes", "expected", "solve", "wrong_fix")


@lru_cache(maxsize=None)
def all_tasks() -> tuple[ModuleType, ...]:
    found = []
    for info in pkgutil.iter_modules(_tasks_pkg.__path__):
        if info.name.startswith("_"):
            continue
        mod = importlib.import_module(f"incident_gym.tasks.{info.name}")
        missing = [name for name in REQUIRED if not hasattr(mod, name)]
        if missing:
            raise TypeError(f"task module {info.name} is missing {missing}")
        found.append(mod)
    found.sort(key=lambda m: m.ID)
    ids = [m.ID for m in found]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate task ids: {ids}")
    return tuple(found)


def get_task(task_id: str) -> ModuleType:
    for mod in all_tasks():
        if mod.ID == task_id:
            return mod
    raise KeyError(f"unknown task {task_id!r}; known: {[m.ID for m in all_tasks()]}")
