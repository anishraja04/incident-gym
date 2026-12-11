"""Standalone verifier copied into each exported Harbor task as tests/grade.py.

Usage: python3 grade.py <app dir> <log dir>

It needs only the standard library. Probes and the expected results were computed when the
task was exported; they live in /tests, which the agent never sees.

When it runs as root (the Harbor default), the agent's code runs as an unprivileged user and
expected.json is readable by root only, so code under test cannot read the answers. The task
also uses Harbor's separate verifier mode, so grading happens in a fresh container that gets
only the agent's /app.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOBODY = 65534


def canon(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (list, tuple)):
        return [canon(v) for v in value]
    if isinstance(value, dict):
        return {str(k): canon(v) for k, v in value.items()}
    return value


def _can_drop() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def main() -> None:
    app, logs = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    logs.mkdir(parents=True, exist_ok=True)
    drop = _can_drop()
    answers = HERE / "expected.json"
    if drop:
        try:
            os.chmod(answers, 0o600)
        except OSError:
            print("warning: could not make expected.json private (read-only mount?)")
    expected = json.loads(answers.read_text(encoding="utf-8"))
    probes = json.loads((HERE / "probes.json").read_text(encoding="utf-8"))
    work = Path(tempfile.mkdtemp(prefix="incident-gym-grade-"))
    for name in ("probe.py", "call.py"):
        shutil.copy(HERE / name, work / name)
    if drop:
        os.chmod(work, 0o755)
    child = {"user": NOBODY, "group": NOBODY, "extra_groups": []} if drop else {}
    passed = 0
    lines = []
    for index, (probe, want) in enumerate(zip(probes, expected)):
        pdir = work / f"p{index}"
        pdir.mkdir()
        (pdir / "probe.json").write_text(json.dumps(probe), encoding="utf-8")
        if drop:
            os.chmod(pdir, 0o777)
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(work / "probe.py"), str(work / "call.py"),
                 str(app), str(pdir)],
                cwd=pdir, capture_output=True, text=True, timeout=20,
                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(pdir),
                     "PYTHONIOENCODING": "utf-8"}, **child)
            out = pdir / "out.json"
            got = json.loads(out.read_text(encoding="utf-8"))["result"] \
                if proc.returncode == 0 and out.exists() else None
            ok = proc.returncode == 0 and out.exists() and canon(got) == canon(want)
            reason = "ok" if ok else ("crashed" if proc.returncode else "wrong result")
        except (subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            ok, reason = False, "timeout or unreadable output"
        passed += ok
        lines.append(f"probe {index}: {reason}")
    total = len(probes)
    reward = 1.0 if total and passed == total else 0.0
    (logs / "reward.txt").write_text(f"{reward}\n", encoding="utf-8")
    (logs / "reward.json").write_text(
        json.dumps({"reward": reward, "probes_passed": passed / total if total else 0.0}),
        encoding="utf-8")
    print("\n".join(lines))
    print(f"reward {reward} ({passed}/{total} probes)")


if __name__ == "__main__":
    main()
