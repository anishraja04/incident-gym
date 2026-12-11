"""Upload planner treats names as different when the target sees them as the same file."""

from __future__ import annotations

import random
import unicodedata
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "case-insensitive-sync"
TITLE = "Files overwrite each other after upload"
CATEGORY = "platform"
DIFFICULTY = "medium"
ENTRY = ("plan", "plan_uploads")

PACKAGES = ["syncplan", "uploader", "mirror"]
STEMS = ["report", "invoice", "Straße", "café", "résumé", "notes", "Photo", "naïve", "Øre",
         "budget", "Ελλάδα", "data"]
EXTS = [".pdf", ".txt", ".csv", ".jpg"]


def _key(path: str, case_sensitive: bool) -> str:
    k = unicodedata.normalize("NFC", path.replace("\\", "/"))
    return k if case_sensitive else k.casefold()


def _variant(rng: random.Random, path: str) -> str:
    choice = rng.randrange(5)
    if choice == 0:
        return path.upper()
    if choice == 1:
        return unicodedata.normalize("NFD", path)
    if choice == 2:
        return path.replace("/", "\\")
    if choice == 3:
        return path.replace("ß", "SS").replace("Straße", "STRASSE")
    return path.swapcase()


def _paths(rng: random.Random) -> list[str]:
    base = []
    for _ in range(rng.randint(5, 8)):
        folder = rng.choice(["", "docs/", "2026/q3/", "shared/team/"])
        base.append(folder + rng.choice(STEMS) + rng.choice(EXTS))
    out = list(dict.fromkeys(base))
    for p in list(out):
        if rng.random() < 0.6:
            out.append(_variant(rng, p))
    rng.shuffle(out)
    return list(dict.fromkeys(out))


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Plans which local files to upload."""\n')
    write(ws, f"{pkg}/plan.py", '''
        """Decides which local files to upload to a storage target.

        Two local files that would end up with the same name on the target are a conflict.
        The first one in the input order is uploaded and the later one is reported.
        """


        def target_name(path, target):
            return path


        def plan_uploads(paths, target):
            """paths: list of relative paths, in the order the user selected them.
            target: {"case_sensitive": bool}

            Returns {"upload": [paths to upload], "conflicts": [[kept, dropped], ...]}.
            Paths in the result are exactly as given in the input.
            """
            seen = {}
            upload = []
            conflicts = []
            for path in paths:
                name = target_name(path, target)
                if name in seen:
                    conflicts.append([seen[name], path])
                    continue
                seen[name] = path
                upload.append(path)
            return {"upload": upload, "conflicts": conflicts}
        ''')
    write(ws, "tests/test_plan.py", f'''
        import unittest

        from {pkg}.plan import plan_uploads


        class PlanTest(unittest.TestCase):
            def test_exact_duplicate_is_a_conflict(self):
                result = plan_uploads(["a.txt", "b.txt", "a.txt"], {{"case_sensitive": True}})
                self.assertEqual(result["upload"], ["a.txt", "b.txt"])
                self.assertEqual(result["conflicts"], [["a.txt", "a.txt"]])


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Plans uploads from a user's machine to cloud storage.

        How the storage target names files:

        - Paths use `/` between folders. Uploads from Windows may arrive with `\\`.
        - Names are stored in Unicode NFC form, so `café` typed on a Mac (decomposed) and
          `café` typed on Windows (composed) are the same name.
        - When the target is not case sensitive, names that differ only by case are the same
          file, using full Unicode case rules (`Straße` and `STRASSE` are the same).

        Run the tests with `python -m unittest discover -s tests`
        """)
    selection = _paths(rng)
    (ws / "data").mkdir(exist_ok=True)
    (ws / "data" / "last_selection.txt").write_text(
        "".join(p + "\n" for p in selection), encoding="utf-8")
    symptom = rng.choice([
        "After a sync to the company storage, some files are missing and others have the "
        "wrong content. It looks like two local files landed on the same name and one "
        "silently replaced the other. The upload plan said there were no conflicts. The user's selection is in "
        "data/last_selection.txt.",
        "Users on Mac and Windows syncing the same folder end up with files overwriting each "
        "other on the storage side. Our planner reported zero conflicts for that sync.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.plan"}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for i in range(8):
        out.append({"module": params["module"], "paths": _paths(rng),
                    "target": {"case_sensitive": i % 3 == 0}})
    return out


CALL = '''
import importlib

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    result = mod.plan_uploads(list(probe["paths"]), dict(probe["target"]))
    return {"upload": list(result["upload"]),
            "conflicts": [list(c) for c in result["conflicts"]]}
'''


def expected(probe: dict, params: dict) -> dict:
    seen: dict[str, str] = {}
    upload, conflicts = [], []
    for p in probe["paths"]:
        k = _key(p, probe["target"]["case_sensitive"])
        if k in seen:
            conflicts.append([seen[k], p])
            continue
        seen[k] = p
        upload.append(p)
    return {"upload": upload, "conflicts": conflicts}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        def target_name(path, target):
            return path
        ''', '''
        import unicodedata


        def target_name(path, target):
            name = unicodedata.normalize("NFC", path.replace("\\\\", "/"))
            return name if target["case_sensitive"] else name.casefold()
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        def target_name(path, target):
            return path
        ''', '''
        def target_name(path, target):
            return path if target["case_sensitive"] else path.lower()
        ''')
