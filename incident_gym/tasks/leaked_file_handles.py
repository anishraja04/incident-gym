"""Log scanner leaks file handles and loses the whole scan on one bad file."""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "leaked-file-handles"
TITLE = "Log scan crashes and the worker runs out of file handles"
CATEGORY = "resource"
DIFFICULTY = "medium"
ENTRY = ("scan", "count_errors")

PACKAGES = ["logscan", "audit", "ingest"]
LEVELS = ["DEBUG", "INFO", "WARN", "ERROR"]
COMPONENTS = ["api", "db", "cache", "auth", "queue", "mailer"]


def _good(rng: random.Random) -> str:
    return f"{rng.choice(LEVELS)}|{rng.choice(COMPONENTS)}|{rng.choice(['ok', 'slow', 'retry', 'fail'])} {rng.randint(1, 999)}"


def _bad(rng: random.Random) -> str:
    return rng.choice(["ERROR api missing separator", "FATAL|db|unknown level",
                       "ERROR|cache", "|||"])


def _file(rng: random.Random, broken: bool) -> str:
    lines = [_good(rng) for _ in range(rng.randint(4, 12))]
    if broken:
        lines.insert(rng.randint(1, len(lines)), _bad(rng))
    if rng.random() < 0.3:
        lines.insert(rng.randint(0, len(lines)), "")
    return "\n".join(lines) + "\n"


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Log scanning."""\n')
    write(ws, f"{pkg}/scan.py", '''
        """Counts ERROR lines per component across log files.

        Line format: LEVEL|component|message, where LEVEL is DEBUG, INFO, WARN or ERROR.
        Blank lines are ignored.

        A file with a malformed line is skipped as a whole: none of its lines are counted,
        and it is reported in bad_files as {file name: number of the first bad line}, counting
        from 1. The key is the bare file name with no folders, for example "worker-2.log". The scan always continues with the next file.
        """

        LEVELS = {"DEBUG", "INFO", "WARN", "ERROR"}


        class ParseError(Exception):
            pass


        def parse_line(line):
            parts = line.rstrip("\\n").split("|")
            if len(parts) != 3 or parts[0].strip() not in LEVELS or not parts[1].strip():
                raise ParseError(f"malformed line: {line!r}")
            return parts[0].strip(), parts[1].strip()


        def count_errors(paths):
            """Returns {"counts": {component: errors}, "bad_files": {name: line_number}}."""
            counts = {}
            for path in paths:
                fh = open(path, encoding="utf-8")
                for line in fh:
                    if not line.strip():
                        continue
                    level, component = parse_line(line)
                    if level == "ERROR":
                        counts[component] = counts.get(component, 0) + 1
                fh.close()
            return {"counts": dict(sorted(counts.items())), "bad_files": {}}
        ''')
    (ws / "logs").mkdir(exist_ok=True)
    for i in range(3):
        (ws / "logs" / f"worker-{i}.log").write_text(_file(rng, i == 2), encoding="utf-8")
    write(ws, "tests/test_scan.py", f'''
        import unittest
        from pathlib import Path

        from {pkg}.scan import count_errors

        LOGS = Path(__file__).resolve().parent.parent / "logs"


        class ScanTest(unittest.TestCase):
            def test_clean_files(self):
                result = count_errors([LOGS / "worker-0.log", LOGS / "worker-1.log"])
                self.assertEqual(result["bad_files"], {{}})


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Nightly job that counts ERROR lines per component across all worker logs. It runs
        inside a long-lived worker process that scans thousands of files a night.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "The nightly scan crashed again on one corrupted log, so the report for every other "
        "file was lost too. The worker that runs it also starts failing with 'Too many open "
        "files' after a few nights. logs/worker-2.log is one of the files from last night.",
        "Two problems with the log scan, maybe related: one bad line in one file kills the "
        "whole night's report, and the worker process slowly runs out of file handles. Sample "
        "logs are in logs/.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.scan"}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for i in range(5):
        files = [{"name": f"w{i}-{j}.log", "text": _file(rng, rng.random() < 0.45)}
                 for j in range(rng.randint(3, 6))]
        out.append({"module": params["module"], "files": files})
    return out


CALL = '''
import gc
import importlib
import warnings
from pathlib import Path

def call(probe, tmp, ws):
    paths = []
    for f in probe["files"]:
        p = Path(tmp) / f["name"]
        p.write_text(f["text"], encoding="utf-8")
        paths.append(p)
    mod = importlib.import_module(probe["module"])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        try:
            raw = mod.count_errors(paths)
            result = {"counts": {str(k): int(v) for k, v in raw["counts"].items()},
                      "bad_files": {str(k): int(v) for k, v in raw["bad_files"].items()}}
        except Exception as exc:
            result = {"raised": type(exc).__name__}
        gc.collect()
    unclosed = sum(1 for w in caught if issubclass(w.category, ResourceWarning))
    return {"result": result, "unclosed": unclosed}
'''


def _valid(line: str) -> bool:
    parts = line.split("|")
    return len(parts) == 3 and parts[0].strip() in LEVELS and bool(parts[1].strip())


def expected(probe: dict, params: dict) -> dict:
    counts: dict[str, int] = {}
    bad: dict[str, int] = {}
    for f in probe["files"]:
        local: dict[str, int] = {}
        broken = None
        for number, line in enumerate(f["text"].split("\n")[:-1], start=1):
            if not line.strip():
                continue
            if not _valid(line):
                broken = number
                break
            level, comp = line.split("|")[0].strip(), line.split("|")[1].strip()
            if level == "ERROR":
                local[comp] = local.get(comp, 0) + 1
        if broken is not None:
            bad[f["name"]] = broken
            continue
        for k, v in local.items():
            counts[k] = counts.get(k, 0) + v
    return {"result": {"counts": dict(sorted(counts.items())), "bad_files": bad}, "unclosed": 0}


def _path(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _path(params), '''
            counts = {}
            for path in paths:
                fh = open(path, encoding="utf-8")
                for line in fh:
                    if not line.strip():
                        continue
                    level, component = parse_line(line)
                    if level == "ERROR":
                        counts[component] = counts.get(component, 0) + 1
                fh.close()
            return {"counts": dict(sorted(counts.items())), "bad_files": {}}
        ''', '''
            from pathlib import Path

            counts = {}
            bad_files = {}
            for path in paths:
                local = {}
                with open(path, encoding="utf-8") as fh:
                    try:
                        for number, line in enumerate(fh, start=1):
                            if not line.strip():
                                continue
                            level, component = parse_line(line)
                            if level == "ERROR":
                                local[component] = local.get(component, 0) + 1
                    except ParseError:
                        bad_files[Path(path).name] = number
                        continue
                for component, n in local.items():
                    counts[component] = counts.get(component, 0) + n
            return {"counts": dict(sorted(counts.items())), "bad_files": bad_files}
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Catch the error and carry on. Handles still leak and partial counts slip through."""
    replace(ws, _path(params), '''
                    level, component = parse_line(line)
        ''', '''
                    try:
                        level, component = parse_line(line)
                    except ParseError:
                        break
        ''')
