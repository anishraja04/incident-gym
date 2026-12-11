"""Standalone verifier copied into each exported Harbor task as tests/grade.py.

Usage: python3 grade.py <app dir> <log dir>

It needs only the standard library. Probes and the expected results were computed when the
task was exported; they live in /tests, which the agent never sees.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def canon(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (list, tuple)):
        return [canon(v) for v in value]
    if isinstance(value, dict):
        return {str(k): canon(v) for k, v in value.items()}
    return value


def main() -> None:
    app, logs = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    logs.mkdir(parents=True, exist_ok=True)
    probes = json.loads((HERE / "probes.json").read_text(encoding="utf-8"))
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    work = Path(os.environ.get("TMPDIR", "/tmp")) / "incident-gym-grade"
    work.mkdir(parents=True, exist_ok=True)
    passed = 0
    lines = []
    for index, (probe, want) in enumerate(zip(probes, expected)):
        pdir = work / f"p{index}"
        pdir.mkdir(exist_ok=True)
        (pdir / "out.json").unlink(missing_ok=True)
        (pdir / "probe.json").write_text(json.dumps(probe), encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(HERE / "probe.py"), str(HERE / "call.py"),
                 str(app), str(pdir)],
                cwd=pdir, capture_output=True, text=True, timeout=20)
            got = json.loads((pdir / "out.json").read_text(encoding="utf-8"))["result"] \
                if proc.returncode == 0 and (pdir / "out.json").exists() else None
            ok = proc.returncode == 0 and canon(got) == canon(want)
            reason = "ok" if ok else ("crashed" if proc.returncode else "wrong result")
        except (subprocess.TimeoutExpired, ValueError, KeyError):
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
