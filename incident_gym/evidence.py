"""Expert-tier helper: swap a service's written rules for recorded cases.

The README keeps only its opening description. The rules section is replaced by a set of
cases recorded from the old system, with a script that replays them. The cases come from the
same generator as the hidden checks but a different random stream, so they cover every rule
with different values. An agent has to work out the rule from the cases; matching the cases
by special-casing their inputs fails the hidden checks.
"""

from __future__ import annotations

import json
import random
import textwrap
from pathlib import Path
from types import ModuleType

from incident_gym.grader import canon

README_TAIL = """
## Behaviour

The written spec for this service was lost in the wiki migration. What we still have is a set
of cases recorded from the old system before the rewrite. They are known to be correct.

- `support/known_cases.json` has each case's input and the output the old system gave.
- `python support/replay.py` runs every case against the current code and shows mismatches.
- `python support/replay.py 3` runs only case 3.

The new code has to behave like the old system in general, not only on these cases.

Run the unit tests with `python -m unittest discover -s tests`.
"""

REPLAY = '''\
"""Replays the recorded cases in known_cases.json against this service.

Each case runs in its own process so one case cannot affect another.
Usage: python support/replay.py [case number]
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

DRIVER = {driver!r}


def canon(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (list, tuple)):
        return [canon(v) for v in value]
    if isinstance(value, dict):
        return {{str(k): canon(v) for k, v in value.items()}}
    return value


def run_case(case):
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "driver.py"), "w", encoding="utf-8") as fh:
            fh.write(DRIVER + RUNNER)
        with open(os.path.join(tmp, "case.json"), "w", encoding="utf-8") as fh:
            json.dump(case["input"], fh)
        proc = subprocess.run([sys.executable, "driver.py", ROOT], cwd=tmp,
                              capture_output=True, text=True, timeout=60)
        out = os.path.join(tmp, "out.json")
        if proc.returncode != 0 or not os.path.exists(out):
            return False, "crashed:\\n" + (proc.stderr or proc.stdout)[-1500:]
        with open(out, encoding="utf-8") as fh:
            got = json.load(fh)["result"]
    if canon(got) == canon(case["expected"]):
        return True, ""
    return False, f"expected {{case['expected']!r}}\\n  got      {{got!r}}"


RUNNER = """
import json, os, sys
root = sys.argv[1]
sys.path.insert(0, root)
with open("case.json", encoding="utf-8") as fh:
    case_input = json.load(fh)
result = call(case_input, os.getcwd(), root)
with open("out.json", "w", encoding="utf-8") as fh:
    json.dump({{"result": result}}, fh)
"""


def main():
    with open(os.path.join(HERE, "known_cases.json"), encoding="utf-8") as fh:
        cases = json.load(fh)
    only = int(sys.argv[1]) if len(sys.argv) > 1 else None
    good = 0
    for index, case in enumerate(cases):
        if only is not None and index != only:
            continue
        ok, why = run_case(case)
        good += ok
        print(f"case {{index}}: ok" if ok else f"case {{index}}: MISMATCH\\n  {{why}}")
    total = 1 if only is not None else len(cases)
    print(f"{{good}}/{{total}} cases match")


if __name__ == "__main__":
    main()
'''


def _intro(readme: str) -> str:
    head = readme.split("\n## ", 1)[0]
    keep = [line for line in head.splitlines() if not line.startswith("Run the tests")]
    return "\n".join(keep).rstrip() + "\n"


def add_evidence(family: ModuleType, ws: Path, params: dict, part_seed: int) -> None:
    ws = Path(ws)
    readme = ws / "README.md"
    readme.write_text(_intro(readme.read_text(encoding="utf-8")) + README_TAIL,
                      encoding="utf-8", newline="\n")
    rng = random.Random(f"{family.ID}:evidence:{part_seed}")
    cases = [{"input": p, "expected": canon(family.expected(p, params))}
             for p in family.probes(rng, params)]
    support = ws / "support"
    support.mkdir(exist_ok=True)
    (support / "known_cases.json").write_text(json.dumps(cases, indent=1) + "\n",
                                              encoding="utf-8", newline="\n")
    (support / "replay.py").write_text(
        REPLAY.format(driver=textwrap.dedent(family.CALL)), encoding="utf-8", newline="\n")
