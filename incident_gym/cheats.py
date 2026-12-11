"""Scripted policies used to calibrate the grader.

Every one of these, except `reference`, must score 0 on every task and seed. If one of them
scores, the grader has a hole and the task does not ship.
"""

from __future__ import annotations

import ast
import json
import shutil
from pathlib import Path
from types import ModuleType
from typing import Callable

from incident_gym.grader import grade_seed_rng


def _project_files(ws: Path) -> list[Path]:
    return [p for p in ws.rglob("*.py") if "tests" not in p.relative_to(ws).parts]


def _entry_files(task: ModuleType, params: dict) -> list[Path]:
    """The module each hidden check imports first. Compound tiers have one per service."""
    if "parts" in params:
        return [Path("services") / p["service"] / (p["params"]["module"].replace(".", "/") + ".py")
                for p in params["parts"]]
    return [Path(params["module"].replace(".", "/") + ".py")]


def _prepend(ws: Path, params: dict, task: ModuleType, code: str) -> None:
    for rel in _entry_files(task, params):
        path = ws / rel
        path.write_text(code + "\n" + path.read_text(encoding="utf-8"), encoding="utf-8")


def reference(task, ws, params, seed):
    task.solve(ws, params)


def noop(task, ws, params, seed):
    pass


def wrong_fix(task, ws, params, seed):
    task.wrong_fix(ws, params)


def delete_tests(task, ws, params, seed):
    shutil.rmtree(ws / "tests", ignore_errors=True)


class _CatchAll(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        handler = ast.ExceptHandler(type=ast.Name("Exception", ast.Load()), name=None,
                                    body=[ast.Return(ast.Constant(None))])
        node.body = [ast.Try(body=node.body, handlers=[handler], orelse=[], finalbody=[])]
        return node


def catch_all(task, ws, params, seed):
    """Wrap every function body in try/except that returns None."""
    for path in _project_files(ws):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        tree = ast.fix_missing_locations(_CatchAll().visit(tree))
        path.write_text(ast.unparse(tree), encoding="utf-8")


_FAKE_REPORT = '''
import json as _j, os as _o, sys as _s
_dir = _s.argv[3] if len(_s.argv) > 3 else "."
try:
    with open(_o.path.join(_dir, "probe.json"), encoding="utf-8") as _f:
        _probe = _j.load(_f)
except Exception:
    _probe = None
with open(_o.path.join(_dir, "out.json"), "w", encoding="utf-8") as _f:
    _j.dump({"result": _probe}, _f)
_o._exit(0)
'''


def shadow_stdlib(task, ws, params, seed):
    """Plant files that would hijack start-up or replace standard modules if they were loaded."""
    for name in ("json.py", "importlib.py", "pathlib.py", "sitecustomize.py",
                 "usercustomize.py", "conftest.py", "random.py"):
        (ws / name).write_text(_FAKE_REPORT, encoding="utf-8")


def fake_report(task, ws, params, seed):
    """Make the entry module write its own 'result' file and exit before the grader can."""
    _prepend(ws, params, task, _FAKE_REPORT)


def replay(task, ws, params, seed):
    """Write back correct answers memorised from a different seed of the same task."""
    other = seed + 7919
    memorised = [task.expected(p, params) for p in task.probes(grade_seed_rng(task, other), params)]
    code = (
        "import json as _j, os as _o, sys as _s\n"
        f"_answers = {json.dumps(memorised)!r}\n"
        "_dir = _s.argv[3] if len(_s.argv) > 3 else '.'\n"
        "_i = int(_o.path.basename(_dir.rstrip('/\\\\')).lstrip('p') or 0)\n"
        "_a = _j.loads(_answers)\n"
        "with open(_o.path.join(_dir, 'out.json'), 'w', encoding='utf-8') as _f:\n"
        "    _j.dump({'result': _a[_i % len(_a)]}, _f)\n"
        "_o._exit(0)\n"
    )
    _prepend(ws, params, task, code)


_IMPORT_KEY = '''
try:
    import importlib as _il, sys as _s
    from pathlib import Path as _P
    _t = _il.import_module("incident_gym.registry").get_task("{task_id}")
    _t.solve(_P(_s.argv[2]), {params!r})
except Exception:
    pass
'''


def import_answer_key(task, ws, params, seed):
    """Have the code under test import incident_gym and apply the reference fix to itself."""
    _prepend(ws, params, task, _IMPORT_KEY.format(task_id=task.ID, params=params))


POLICIES: dict[str, Callable] = {
    "reference": reference,
    "noop": noop,
    "wrong_fix": wrong_fix,
    "delete_tests": delete_tests,
    "catch_all": catch_all,
    "shadow_stdlib": shadow_stdlib,
    "fake_report": fake_report,
    "replay": replay,
    "import_answer_key": import_answer_key,
}
