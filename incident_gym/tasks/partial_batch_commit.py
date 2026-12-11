"""Stock import saves half a batch before failing on a bad row."""

from __future__ import annotations

import random
import re
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "partial-batch-commit"
TITLE = "Stock import leaves half a batch behind after an error"
CATEGORY = "error-handling"
DIFFICULTY = "medium"
ENTRY = ("loader", "load_batch")

PACKAGES = ["stockload", "inventory", "warehouse"]
WAREHOUSES = ["BLR-1", "DEL-2", "BOM-1", "HYD-3", "MAA-1"]
SKU_RE = re.compile(r"^[A-Za-z0-9-]+$")
PRICE_RE = re.compile(r"^\d+(\.\d{1,2})?$")


def first_error(row: dict, allowed: list[str]) -> str | None:
    sku = row.get("sku")
    if not isinstance(sku, str) or not SKU_RE.match(sku):
        return "sku"
    qty = row.get("qty")
    if type(qty) is not int or qty < 0:
        return "qty"
    price = row.get("price")
    if not isinstance(price, str) or not PRICE_RE.match(price) or float(price) <= 0:
        return "price"
    if row.get("warehouse") not in allowed:
        return "warehouse"
    return None


def _row(rng: random.Random, allowed: list[str], bad: bool) -> dict:
    row = {"sku": f"{rng.choice(['TSH', 'CAP', 'BAG', 'MUG'])}-{rng.randint(10, 999)}",
           "qty": rng.randint(0, 500),
           "price": f"{rng.randint(1, 9999)}.{rng.randint(0, 99):02d}",
           "warehouse": rng.choice(allowed)}
    if bad:
        field = rng.choice(["sku", "qty", "price", "warehouse"])
        row[field] = {"sku": rng.choice(["", "TSH 10", "CAP/7", None]),
                      "qty": rng.choice([-3, "12", 2.5, None]),
                      "price": rng.choice(["0", "-1.00", "12.345", "free", 5]),
                      "warehouse": rng.choice(["XXX-9", "blr-1", ""])}[field]
    return row


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    allowed = sorted(rng.sample(WAREHOUSES, 3))
    write(ws, f"{pkg}/__init__.py", '"""Stock level import."""\n')
    write(ws, f"{pkg}/loader.py", f'''
        """Loads stock rows from supplier files into the store.

        A batch is all or nothing. If any row is invalid, nothing from the batch is saved and
        the report lists every invalid row, not just the first one:

            {{"saved": 0, "errors": [{{"row": <index from 0>, "field": <first bad field>}}, ...]}}

        If every row is valid, all rows are saved in order:

            {{"saved": <number of rows>, "errors": []}}

        Fields are checked in this order: sku, qty, price, warehouse.
        """

        import re

        ALLOWED_WAREHOUSES = {allowed!r}
        SKU_PATTERN = re.compile(r"^[A-Za-z0-9-]+$")
        PRICE_PATTERN = re.compile(r"^\\d+(\\.\\d{{1,2}})?$")


        class ValidationError(Exception):
            def __init__(self, field):
                super().__init__(f"invalid {{field}}")
                self.field = field


        def validate(row):
            """Raise ValidationError for the first invalid field of a row."""
            sku = row.get("sku")
            if not isinstance(sku, str) or not SKU_PATTERN.match(sku):
                raise ValidationError("sku")
            qty = row.get("qty")
            if type(qty) is not int or qty < 0:
                raise ValidationError("qty")
            price = row.get("price")
            if not isinstance(price, str) or not PRICE_PATTERN.match(price) or float(price) <= 0:
                raise ValidationError("price")
            if row.get("warehouse") not in ALLOWED_WAREHOUSES:
                raise ValidationError("warehouse")


        def load_batch(store, rows):
            """Save a batch of rows through store.insert(row). See the module docstring."""
            saved = 0
            for row in rows:
                validate(row)
                store.insert(row)
                saved += 1
            return {{"saved": saved, "errors": []}}
        ''')
    write(ws, "tests/test_loader.py", f'''
        import unittest

        from {pkg}.loader import load_batch


        class Store:
            def __init__(self):
                self.rows = []

            def insert(self, row):
                self.rows.append(row)


        class LoaderTest(unittest.TestCase):
            def test_clean_batch(self):
                store = Store()
                rows = [{{"sku": "TSH-1", "qty": 3, "price": "199.00", "warehouse": "{allowed[0]}"}}]
                self.assertEqual(load_batch(store, rows), {{"saved": 1, "errors": []}})
                self.assertEqual(len(store.rows), 1)


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Imports supplier stock files. The rules for a batch are in the docstring at the top
        of `loader.py`.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "A supplier file with one bad row crashed the import, but the rows before it were "
        "already saved. Now stock levels are half old and half new, and the supplier cannot "
        "tell which rows to fix because we only ever report the first problem.",
        "When an import fails we end up with a partial batch in the database, which is worse "
        "than nothing. Suppliers also complain they fix one row, resend, and get told about "
        "the next bad row, one at a time.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.loader", "allowed": allowed}


STORE = '''
class GraderStore:
    def __init__(self):
        self.rows = []

    def insert(self, row):
        self.rows.append(dict(row))
'''


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for i in range(7):
        n = rng.randint(3, 9)
        bad_rate = 0.0 if i in (0, 4) else 0.35
        rows = [_row(rng, params["allowed"], rng.random() < bad_rate) for _ in range(n)]
        if i in (2, 5):
            rows[-1] = _row(rng, params["allowed"], True)
        out.append({"module": params["module"], "rows": rows})
    return out


CALL = '''
import importlib

STORE = __STORE__

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    ns = {}
    exec(STORE, ns)
    store = ns["GraderStore"]()
    try:
        report = mod.load_batch(store, [dict(r) for r in probe["rows"]])
        report = {"saved": report["saved"],
                  "errors": [{"row": e["row"], "field": e["field"]} for e in report["errors"]]}
    except Exception as exc:
        report = {"raised": type(exc).__name__}
    return {"report": report, "stored": [r.get("sku") for r in store.rows]}
'''.replace("__STORE__", repr(STORE))


def expected(probe: dict, params: dict) -> dict:
    errors = []
    for index, row in enumerate(probe["rows"]):
        field = first_error(row, params["allowed"])
        if field:
            errors.append({"row": index, "field": field})
    if errors:
        return {"report": {"saved": 0, "errors": errors}, "stored": []}
    return {"report": {"saved": len(probe["rows"]), "errors": []},
            "stored": [r["sku"] for r in probe["rows"]]}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


BUGGY_LOOP = '''
    saved = 0
    for row in rows:
        validate(row)
        store.insert(row)
        saved += 1
    return {"saved": saved, "errors": []}
'''


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), BUGGY_LOOP, '''
    errors = []
    for index, row in enumerate(rows):
        try:
            validate(row)
        except ValidationError as exc:
            errors.append({"row": index, "field": exc.field})
    if errors:
        return {"saved": 0, "errors": errors}
    for row in rows:
        store.insert(row)
    return {"saved": len(rows), "errors": []}
''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Skip bad rows and keep going. No crash, but the batch is no longer all or nothing."""
    replace(ws, _file(params), BUGGY_LOOP, '''
    saved = 0
    errors = []
    for index, row in enumerate(rows):
        try:
            validate(row)
        except ValidationError as exc:
            errors.append({"row": index, "field": exc.field})
            continue
        store.insert(row)
        saved += 1
    return {"saved": saved, "errors": errors}
''')
