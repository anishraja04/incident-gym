"""Scores a workspace by running hidden probes against it in separate processes."""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

PROBE_SCRIPT = Path(__file__).with_name("probe.py")


@dataclass
class GradeResult:
    reward: float
    passed: int
    total: int
    details: list[dict] = field(default_factory=list)

    @property
    def fraction(self) -> float:
        return self.passed / self.total if self.total else 0.0


def canon(value):
    """Normalise a value for comparison: floats to 6 places, tuples to lists."""
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (list, tuple)):
        return [canon(v) for v in value]
    if isinstance(value, dict):
        return {str(k): canon(v) for k, v in value.items()}
    return value


def _child_env() -> dict:
    keep = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME",
            "USERPROFILE", "LANG", "LC_ALL")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def grade_seed_rng(task: ModuleType, seed: int) -> random.Random:
    return random.Random(f"{task.ID}:grade:{seed}")


def grade(task: ModuleType, workspace: Path, params: dict, seed: int,
          timeout: float = 20.0) -> GradeResult:
    """Run every probe for this task and seed. Reward is 1.0 only if all of them match."""
    probes = task.probes(grade_seed_rng(task, seed), params)
    details: list[dict] = []
    passed = 0
    with tempfile.TemporaryDirectory(prefix="igym-grade-") as tmp:
        root = Path(tmp)
        call_path = root / "call.py"
        call_path.write_text(textwrap.dedent(task.CALL), encoding="utf-8")
        for index, probe in enumerate(probes):
            probe_dir = root / f"p{index}"
            probe_dir.mkdir()
            (probe_dir / "probe.json").write_text(json.dumps(probe), encoding="utf-8")
            outcome = {"probe": index, "ok": False, "reason": ""}
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", str(PROBE_SCRIPT), str(call_path),
                     str(Path(workspace).resolve()), str(probe_dir)],
                    cwd=probe_dir, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=timeout, env=_child_env(),
                )
            except subprocess.TimeoutExpired:
                outcome["reason"] = "timeout"
                details.append(outcome)
                continue
            out_file = probe_dir / "out.json"
            if proc.returncode != 0 or not out_file.exists():
                tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-1:] or [""]
                outcome["reason"] = f"crashed: {tail[0][:200]}"
                details.append(outcome)
                continue
            try:
                got = json.loads(out_file.read_text(encoding="utf-8"))["result"]
            except (ValueError, KeyError, TypeError):
                outcome["reason"] = "unreadable output"
                details.append(outcome)
                continue
            want = task.expected(probe, params)
            if canon(got) == canon(want):
                outcome["ok"] = True
                passed += 1
            else:
                outcome["reason"] = "wrong result"
            details.append(outcome)
    total = len(probes)
    reward = 1.0 if total and passed == total else 0.0
    return GradeResult(reward=reward, passed=passed, total=total, details=details)
